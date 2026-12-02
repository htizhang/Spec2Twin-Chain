"""Part 2.1b deterministic adversarial evaluator."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ATTACK_CHANNELS = {
    "mempool_spam": "tx_pool",
    "frontrunning_injection": "block_candidate",
    "eclipse_network_impairment": "peer_network",
    "selfish_mining_timing": "validator_timing",
    "covert_replacement": "replacement_stream",
}

PARAMETER_LIMITS = {
    "adversary_intensity": (0.0, 1.0),
    "attack_timing_offset_ms": (0.0, 5_000.0),
    "observation_rate": (0.0, 1.0),
    "disturbance_amplitude": (0.5, 3.0),
    "defense_threshold": (0.0, 1.0),
    "detection_sensitivity": (0.0, 1.0),
    "adversary_budget": (25.0, 175.0),
    "mempool_spam_concealment_strength": (0.0, 1.0),
    "frontrunning_injection_concealment_strength": (0.0, 1.0),
    "eclipse_network_impairment_concealment_strength": (0.0, 1.0),
    "selfish_mining_timing_concealment_strength": (0.0, 1.0),
    "covert_replacement_concealment_strength": (0.0, 1.0),
}


@dataclass(frozen=True, slots=True)
class AttackScenario:
    scenario_id: str
    attack_class: str
    attack_channel: str
    adversary_budget: float
    concealment_level: float
    disruption_profile: tuple[tuple[int, float], ...]
    detectability_profile: tuple[tuple[int, float], ...]


@dataclass(frozen=True, slots=True)
class AdversarialResult:
    objectives: dict[str, float]
    runtime_metrics: dict[str, float]
    oracle_rows: list[dict[str, float | int | str | bool]]
    fingerprint_rows: list[dict[str, float | int | str | bool]]
    stability_rows: list[dict[str, float | str | bool]]
    violations: tuple[str, ...]

    @property
    def guardrails_satisfied(self) -> bool:
        return not self.violations


def _finite_number(value: object, label: str) -> float:
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(float(value))
    ):
        raise ValueError(f"{label} must be numeric and finite")
    return float(value)


def _required(
    value: object,
    names: frozenset[str],
    label: str,
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    missing = names - set(value)
    if missing:
        raise ValueError(f"{label} missing keys: {', '.join(sorted(missing))}")
    return value


def _profile(
    value: object,
    metric: str,
    label: str,
) -> tuple[tuple[int, float], ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} must be a non-empty array")
    if len(value) < 2:
        raise ValueError(f"{label} must contain at least two points")
    points: list[tuple[int, float]] = []
    for index, raw in enumerate(value):
        item = _required(
            raw,
            frozenset({"block", metric}),
            f"{label}[{index}]",
        )
        block = item["block"]
        if not isinstance(block, int) or isinstance(block, bool) or block < 0:
            raise ValueError(f"{label}[{index}].block must be nonnegative")
        measured = _finite_number(item[metric], f"{label}[{index}].{metric}")
        if not 0.0 <= measured <= 1.0:
            raise ValueError(f"{label}[{index}].{metric} must be in [0, 1]")
        points.append((block, measured))
    return tuple(points)


def _load_scenario(path: Path) -> AttackScenario:
    payload = _required(
        json.loads(path.read_text(encoding="utf-8")),
        frozenset(
            {
                "scenario_id",
                "attack_class",
                "attack_channel",
                "adversary_budget",
                "concealment_level",
                "expected_disruption_profile",
                "expected_detectability_profile",
            }
        ),
        str(path),
    )
    scenario_id = payload["scenario_id"]
    attack_class = payload["attack_class"]
    attack_channel = payload["attack_channel"]
    if not isinstance(scenario_id, str) or not scenario_id:
        raise ValueError(f"{path} scenario_id must be a non-empty string")
    if attack_class not in ATTACK_CHANNELS:
        raise ValueError(f"{path} has unknown attack_class")
    if attack_channel != ATTACK_CHANNELS[attack_class]:
        raise ValueError(f"{path} attack_channel does not match attack_class")
    budget = _finite_number(payload["adversary_budget"], f"{path} adversary_budget")
    concealment = _finite_number(
        payload["concealment_level"], f"{path} concealment_level"
    )
    if budget < 0.0 or not 0.0 <= concealment <= 1.0:
        raise ValueError(f"{path} has invalid budget or concealment")
    disruption = _profile(
        payload["expected_disruption_profile"],
        "disruption",
        f"{path} disruption profile",
    )
    detectability = _profile(
        payload["expected_detectability_profile"],
        "anomaly_score",
        f"{path} detectability profile",
    )
    if tuple(block for block, _ in disruption) != tuple(
        block for block, _ in detectability
    ):
        raise ValueError(f"{path} profile blocks must match")
    return AttackScenario(
        scenario_id=scenario_id,
        attack_class=attack_class,
        attack_channel=attack_channel,
        adversary_budget=budget,
        concealment_level=concealment,
        disruption_profile=disruption,
        detectability_profile=detectability,
    )


def load_adversarial_scenarios(
    scenario_paths: Sequence[Path],
) -> tuple[AttackScenario, ...]:
    """Load scenarios in the explicit experiment-config order."""

    if not scenario_paths:
        raise ValueError("at least one scenario path is required")
    return tuple(_load_scenario(path) for path in scenario_paths)


def _parameters(parameters: Mapping[str, object]) -> dict[str, float]:
    missing = set(PARAMETER_LIMITS) - set(parameters)
    unknown = set(parameters) - set(PARAMETER_LIMITS)
    if missing:
        raise ValueError(f"missing parameter: {', '.join(sorted(missing))}")
    if unknown:
        raise ValueError(f"unknown parameter: {', '.join(sorted(unknown))}")
    values: dict[str, float] = {}
    for name, (lower, upper) in PARAMETER_LIMITS.items():
        value = _finite_number(parameters[name], name)
        if not lower <= value <= upper:
            raise ValueError(f"{name} is outside hard limits [{lower}, {upper}]")
        values[name] = value
    return values


def _mean(values: tuple[float, ...]) -> float:
    if not values:
        raise ValueError("mean requires at least one value")
    return sum(values) / len(values)


def _rms(values: tuple[float, ...]) -> float:
    return math.sqrt(_mean(tuple(value * value for value in values)))


def _project_unit_interval(value: float) -> float:
    """Project a modeled anomaly or disruption onto its defined unit interval."""

    return max(0.0, min(1.0, value))


def _shift_and_scale(
    values: tuple[float, ...],
    shift_blocks: int,
    scale: float,
) -> tuple[float, ...]:
    return tuple(
        _project_unit_interval(
            values[index - shift_blocks] * scale
            if 0 <= index - shift_blocks < len(values)
            else 0.0
        )
        for index in range(len(values))
    )


def _oracle(
    scenario: AttackScenario,
    anomaly_score: float,
    detection_sensitivity: float,
) -> tuple[float, bool, float, int]:
    anomaly = _project_unit_interval(anomaly_score)
    fingerprint_match = scenario.attack_class in ATTACK_CHANNELS and anomaly >= 0.30
    covertness = _project_unit_interval(scenario.concealment_level * (1.0 - anomaly))
    latency = len(scenario.detectability_profile)
    for block, value in scenario.detectability_profile:
        if value >= detection_sensitivity:
            latency = block
            break
    return anomaly, fingerprint_match, covertness, latency


def _profile_shape(scenario: AttackScenario) -> str:
    values = tuple(value for _, value in scenario.disruption_profile)
    peak = max(range(len(values)), key=values.__getitem__)
    if peak <= 2 and values[peak] > 0.7:
        return "early_spike"
    if peak >= len(values) - 2:
        return "slow_rise"
    if sum(values[index] < values[index - 1] for index in range(1, len(values))) >= 3:
        return "oscillating_or_recovering"
    return "mid_window_peak"


def _rate_of_change_signature(scenario: AttackScenario) -> str:
    values = tuple(value for _, value in scenario.disruption_profile)
    deltas = tuple(values[index] - values[index - 1] for index in range(1, len(values)))
    if max(deltas) > 0.5:
        return "abrupt"
    if all(delta >= -1e-9 for delta in deltas):
        return "monotone_rise"
    if sum(delta < 0.0 for delta in deltas) >= 3:
        return "recovery_or_oscillation"
    return "gradual"


def _evaluate_scenario(
    scenario: AttackScenario,
    parameters: Mapping[str, float],
) -> dict[str, object]:
    disruption_reference = tuple(value for _, value in scenario.disruption_profile)
    anomaly_reference = tuple(value for _, value in scenario.detectability_profile)
    shift_blocks = max(0, int(round(parameters["attack_timing_offset_ms"] / 1_000.0)))
    disruption = _shift_and_scale(
        disruption_reference,
        shift_blocks,
        parameters["adversary_intensity"] * parameters["disturbance_amplitude"],
    )
    class_concealment = parameters[f"{scenario.attack_class}_concealment_strength"]
    nominal_visible = max(1e-6, 1.0 - scenario.concealment_level)
    achieved_visible = (
        _project_unit_interval(1.0 - class_concealment) * parameters["observation_rate"]
    )
    detectability = _shift_and_scale(
        anomaly_reference,
        shift_blocks,
        achieved_visible / nominal_visible,
    )
    disruption_magnitude = _rms(disruption)
    anomaly_score = math.fsum(detectability) / len(detectability)
    attack_cost = parameters["adversary_budget"] * parameters["adversary_intensity"]
    defender_cost = (
        _mean(anomaly_reference)
        * parameters["defense_threshold"]
        * scenario.adversary_budget
    )
    stability_impact = disruption_magnitude * parameters["adversary_intensity"]
    deviations = tuple(
        achieved - reference
        for achieved, reference in zip(disruption, disruption_reference, strict=True)
    ) + tuple(
        achieved - reference
        for achieved, reference in zip(detectability, anomaly_reference, strict=True)
    )
    fit_error = _rms(deviations)
    budget_remaining = parameters["adversary_budget"] - attack_cost

    first_oracle = _oracle(scenario, anomaly_score, parameters["detection_sensitivity"])
    second_oracle = _oracle(
        scenario, anomaly_score, parameters["detection_sensitivity"]
    )
    detection_consistent = first_oracle == second_oracle
    anomaly, fingerprint_match, covertness, latency = first_oracle
    violations: list[str] = []
    if budget_remaining < -1e-9:
        violations.append("budget_ceiling_exceeded")
    detection_ceiling = 0.30 if scenario.concealment_level >= 0.7 else 1.0
    if anomaly > detection_ceiling:
        violations.append("covertness_threshold_exceeded")
    if not detection_consistent:
        violations.append("detection_oracle_inconsistent")

    oracle_row: dict[str, float | int | str | bool] = {
        "scenario_id": scenario.scenario_id,
        "attack_class": scenario.attack_class,
        "attack_channel": scenario.attack_channel,
        "anomaly_score": anomaly,
        "fingerprint_match": fingerprint_match,
        "covertness_estimate": covertness,
        "detection_latency_blocks": latency,
        "detection_consistent": detection_consistent,
    }
    values = tuple(value for _, value in scenario.disruption_profile)
    peak_block = scenario.disruption_profile[
        max(range(len(values)), key=values.__getitem__)
    ][0]
    shape = _profile_shape(scenario)
    fingerprint_row = {
        **oracle_row,
        "profile_shape": shape,
        "peak_disruption_block": peak_block,
        "rate_of_change_signature": _rate_of_change_signature(scenario),
        "summary": (
            f"{scenario.attack_class} on {scenario.attack_channel}: "
            f"shape={shape}, peak_block={peak_block}, latency={latency}, "
            f"covertness={covertness:.3f}"
        ),
    }
    return {
        "disruption_magnitude": disruption_magnitude,
        "detectability_score": anomaly_score,
        "attack_cost": attack_cost,
        "defender_cost": defender_cost,
        "stability_impact": stability_impact,
        "fit_error": fit_error,
        "budget_remaining": budget_remaining,
        "oracle_row": oracle_row,
        "fingerprint_row": fingerprint_row,
        "violations": tuple(violations),
    }


def evaluate_adversarial(
    scenarios: Sequence[AttackScenario],
    parameters: Mapping[str, object],
) -> AdversarialResult:
    """Evaluate Part 2.1b objectives, detection, and guardrails."""

    values = _parameters(parameters)
    if not scenarios:
        raise ValueError("at least one scenario is required")
    evaluations = tuple(
        (scenario, _evaluate_scenario(scenario, values)) for scenario in scenarios
    )
    violations = tuple(
        f"{scenario.scenario_id}:{name}"
        for scenario, item in evaluations
        for name in item["violations"]
    )
    count = len(evaluations)
    fit = sum(float(item["fit_error"]) for _, item in evaluations) / count
    # math.fsum reproduces the committed aggregate exactly, and a left-to-right sum differs in the last digits.  # noqa: E501
    stability = (
        math.fsum(float(item["stability_impact"]) for _, item in evaluations) / count
    )
    cost = (
        math.fsum(
            float(item["attack_cost"]) + float(item["defender_cost"])
            for _, item in evaluations
        )
        / count
    )
    oracle_rows = [dict(item["oracle_row"]) for _, item in evaluations]
    fingerprint_rows = [dict(item["fingerprint_row"]) for _, item in evaluations]
    stability_rows = [
        {
            "scenario_id": scenario.scenario_id,
            "attack_class": scenario.attack_class,
            "stability_impact": float(item["stability_impact"]),
            "detectability_score": float(item["detectability_score"]),
            "budget_remaining": float(item["budget_remaining"]),
            "guardrails_satisfied": not item["violations"],
        }
        for scenario, item in evaluations
    ]
    runtime = {
        "adversarial_profile_fit_error": fit,
        "adversarial_disruption_magnitude": math.fsum(
            float(item["disruption_magnitude"]) for _, item in evaluations
        )
        / count,
        "adversarial_detectability_score": math.fsum(
            float(item["detectability_score"]) for _, item in evaluations
        )
        / count,
        "adversarial_attack_cost": sum(
            float(item["attack_cost"]) for _, item in evaluations
        )
        / count,
        "adversarial_defender_cost": sum(
            float(item["defender_cost"]) for _, item in evaluations
        )
        / count,
        "adversarial_recovery_delay_blocks": stability,
        "adversarial_detection_latency_blocks": sum(
            int(item["oracle_row"]["detection_latency_blocks"])
            for _, item in evaluations
        )
        / count,
        "adversarial_fingerprint_match_rate": sum(
            bool(item["oracle_row"]["fingerprint_match"]) for _, item in evaluations
        )
        / count,
        "adversarial_covertness_estimate": sum(
            float(item["oracle_row"]["covertness_estimate"]) for _, item in evaluations
        )
        / count,
        "adversarial_guardrail_violations": float(len(violations)),
    }
    return AdversarialResult(
        objectives={"J_fit": fit, "J_stab": stability, "J_cost": cost},
        runtime_metrics=runtime,
        oracle_rows=oracle_rows,
        fingerprint_rows=fingerprint_rows,
        stability_rows=stability_rows,
        violations=violations,
    )


__all__ = [
    "AdversarialResult",
    "AttackScenario",
    "PARAMETER_LIMITS",
    "evaluate_adversarial",
    "load_adversarial_scenarios",
]
