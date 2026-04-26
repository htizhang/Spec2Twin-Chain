"""Deterministic adversary-policy evaluator for the Phase 9 joint-system twin."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .fixture_loader import AttackScenario

_VALID_ATTACK_CHANNELS: frozenset[str] = frozenset({
    "tx_pool",
    "peer_network",
    "block_candidate",
    "validator_timing",
    "replacement_stream",
})


class ImpossibleAdversarialStateError(ValueError):
    """Raised when a structurally invalid attack vector is encountered."""


@dataclass(frozen=True, slots=True)
class AdversaryPolicyEvaluation:
    """Result returned by ``AdversaryPolicyEvaluator.evaluate()``."""

    disruption_magnitude: float
    detectability_anomaly_score: float
    attack_cost: float
    defender_cost: float
    stability_impact: float
    invalid_state_violations: list[str]
    runtime_metrics: dict[str, float]


@dataclass(frozen=True, slots=True)
class AdversaryPolicyEvaluator:
    """Deterministic adversary-policy evaluator.

    All fields are package-scoped adversarial parameters consumed by
    ``evaluate()``.  No random, clock, or I/O calls are made — the
    evaluation is a pure function of (policy, scenario).
    """

    adversary_intensity: float
    concealment_strength: float
    attack_timing_offset_ms: float
    observation_rate: float
    disturbance_amplitude: float
    defense_threshold: float
    detection_sensitivity: float
    adversary_budget: float

    def evaluate(self, scenario: AttackScenario) -> AdversaryPolicyEvaluation:
        """Evaluate this policy against *scenario*.

        Raises
        ------
        ImpossibleAdversarialStateError
            When the policy parameters are structurally incompatible with the
            scenario (e.g., policy budget exceeds scenario ceiling, unknown
            attack channel, negative observation_rate).
        """
        self._check_impossible_states(scenario)

        disruption_vals = tuple(p.disruption for p in scenario.expected_disruption_profile)
        anomaly_vals = tuple(p.anomaly_score for p in scenario.expected_detectability_profile)
        timing_shift_blocks = max(0, int(round(float(self.attack_timing_offset_ms) / 1000.0)))

        achieved_disruption_profile = _shift_and_scale_profile(
            disruption_vals,
            shift_blocks=timing_shift_blocks,
            scale=max(0.0, float(self.adversary_intensity) * float(self.disturbance_amplitude)),
        )
        achieved_detectability_profile = _shift_and_scale_profile(
            anomaly_vals,
            shift_blocks=timing_shift_blocks,
            scale=_detectability_scale(
                scenario_concealment=float(scenario.concealment_level),
                concealment_strength=float(self.concealment_strength),
                observation_rate=float(self.observation_rate),
            ),
        )

        # RMS magnitude of the achieved disruption trajectory.
        disruption_magnitude = _rms(achieved_disruption_profile)
        disruption_magnitude = max(0.0, disruption_magnitude)

        # Detectability anomaly score: mean of the achieved detectability trajectory.
        mean_anomaly = _mean(anomaly_vals) if anomaly_vals else 0.0
        detectability_anomaly_score = _mean(achieved_detectability_profile)
        detectability_anomaly_score = max(0.0, min(1.0, detectability_anomaly_score))

        # Attack cost: fraction of adversary budget consumed by intensity.
        budget_used_fraction = min(1.0, float(self.adversary_intensity))
        attack_cost = float(self.adversary_budget) * budget_used_fraction

        # Defender cost: scales with mean anomaly and defense_threshold.
        defender_cost = mean_anomaly * float(self.defense_threshold) * float(scenario.adversary_budget)

        # Stability impact: post-attack recovery metric (lower is better).
        # High disruption + high intensity = harder recovery.
        stability_impact = disruption_magnitude * float(self.adversary_intensity)
        stability_impact = max(0.0, stability_impact)

        # Reference RMS deviation between achieved and reference trajectories.
        attack_reference_rms_deviation = _trajectory_rms_deviation(
            achieved_disruption_profile=achieved_disruption_profile,
            reference_disruption_profile=disruption_vals,
            achieved_detectability_profile=achieved_detectability_profile,
            reference_detectability_profile=anomaly_vals,
        )

        adversary_budget_remaining = float(self.adversary_budget) - attack_cost

        runtime_metrics: dict[str, float] = {
            "disruption_magnitude": disruption_magnitude,
            "detectability_anomaly_score": detectability_anomaly_score,
            "attack_cost_consumed": attack_cost,
            "defender_cost": defender_cost,
            "stability_recovery_metric": stability_impact,
            "invalid_state_count": 0.0,
            "attack_reference_rms_deviation": attack_reference_rms_deviation,
            "adversary_budget_remaining": adversary_budget_remaining,
        }

        return AdversaryPolicyEvaluation(
            disruption_magnitude=disruption_magnitude,
            detectability_anomaly_score=detectability_anomaly_score,
            attack_cost=attack_cost,
            defender_cost=defender_cost,
            stability_impact=stability_impact,
            invalid_state_violations=[],
            runtime_metrics=runtime_metrics,
        )

    def _check_impossible_states(self, scenario: AttackScenario) -> None:
        """Raise ImpossibleAdversarialStateError for any structurally invalid condition."""
        violations: list[str] = []

        if float(self.adversary_budget) > float(scenario.adversary_budget):
            violations.append(
                f"adversary_budget {self.adversary_budget} exceeds scenario ceiling "
                f"{scenario.adversary_budget}"
            )

        if scenario.attack_channel not in _VALID_ATTACK_CHANNELS:
            violations.append(
                f"unrecognized attack_channel {scenario.attack_channel!r}; "
                f"admissible channels: {sorted(_VALID_ATTACK_CHANNELS)}"
            )

        if float(self.observation_rate) < 0.0:
            violations.append(
                f"observation_rate {self.observation_rate} must be >= 0"
            )

        if violations:
            raise ImpossibleAdversarialStateError(
                "Impossible adversarial state detected: " + "; ".join(violations)
            )


def _shift_and_scale_profile(
    values: tuple[float, ...],
    *,
    shift_blocks: int,
    scale: float,
) -> tuple[float, ...]:
    if not values:
        return tuple()
    shifted: list[float] = []
    normalized_scale = max(0.0, scale)
    for index in range(len(values)):
        source_index = index - shift_blocks
        base_value = values[source_index] if 0 <= source_index < len(values) else 0.0
        shifted.append(max(0.0, min(1.0, float(base_value) * normalized_scale)))
    return tuple(shifted)


def _detectability_scale(
    *,
    scenario_concealment: float,
    concealment_strength: float,
    observation_rate: float,
) -> float:
    nominal_visible_fraction = max(1e-6, 1.0 - max(0.0, min(1.0, scenario_concealment)))
    achieved_visible_fraction = (
        max(0.0, min(1.0, 1.0 - concealment_strength))
        * max(0.0, min(1.0, observation_rate))
    )
    return achieved_visible_fraction / nominal_visible_fraction


def _trajectory_rms_deviation(
    *,
    achieved_disruption_profile: tuple[float, ...],
    reference_disruption_profile: tuple[float, ...],
    achieved_detectability_profile: tuple[float, ...],
    reference_detectability_profile: tuple[float, ...],
) -> float:
    disruption_terms = [
        (achieved - reference) ** 2
        for achieved, reference in zip(
            achieved_disruption_profile, reference_disruption_profile, strict=True
        )
    ]
    detectability_terms = [
        (achieved - reference) ** 2
        for achieved, reference in zip(
            achieved_detectability_profile, reference_detectability_profile, strict=True
        )
    ]
    all_terms = disruption_terms + detectability_terms
    if not all_terms:
        return 0.0
    return math.sqrt(sum(all_terms) / len(all_terms))


def _rms(values: tuple[float, ...]) -> float:
    """Root-mean-square of a sequence of floats."""
    if not values:
        return 0.0
    return math.sqrt(sum(v * v for v in values) / len(values))


def _mean(values: tuple[float, ...]) -> float:
    """Arithmetic mean of a sequence of floats."""
    if not values:
        return 0.0
    return sum(values) / len(values)


__all__ = [
    "AdversaryPolicyEvaluation",
    "AdversaryPolicyEvaluator",
    "ImpossibleAdversarialStateError",
]
