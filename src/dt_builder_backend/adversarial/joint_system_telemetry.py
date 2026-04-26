"""Joint-system telemetry aggregating environment-side and adversary-side outputs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .fixture_loader import AttackScenario


@dataclass(frozen=True, slots=True)
class EnvironmentSideSummary:
    """BlockSim-shaped environment-side summary mirroring the Part 1 calibration contract."""

    block_count: int
    mean_base_fee_gwei: float
    peak_disruption: float
    mean_disruption: float
    pressure_trace_length: int


@dataclass(frozen=True, slots=True)
class AdversarySideSummary:
    """Adversary-side summary mirroring the 2.2a policy-twin pattern."""

    attack_class: str
    attack_channel: str
    disruption_magnitude: float
    detectability_anomaly_score: float
    attack_cost: float
    defender_cost: float
    stability_impact: float
    adversary_budget_remaining: float
    invalid_state_count: int


@dataclass(frozen=True, slots=True)
class JointSystemTelemetry:
    """Aggregated joint-system telemetry — environment side + adversary side.

    Owns schema reconciliation between the two sides: field names must not
    silently collide.  Any conflict raises ``ValueError`` at construction time.
    """

    scenario_id: str
    environment: EnvironmentSideSummary
    adversary: AdversarySideSummary

    def __post_init__(self) -> None:
        _check_schema_conflicts(self.environment, self.adversary)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict representation."""
        return {
            "scenario_id": self.scenario_id,
            "environment": {
                "block_count": self.environment.block_count,
                "mean_base_fee_gwei": self.environment.mean_base_fee_gwei,
                "peak_disruption": self.environment.peak_disruption,
                "mean_disruption": self.environment.mean_disruption,
                "pressure_trace_length": self.environment.pressure_trace_length,
            },
            "adversary": {
                "attack_class": self.adversary.attack_class,
                "attack_channel": self.adversary.attack_channel,
                "disruption_magnitude": self.adversary.disruption_magnitude,
                "detectability_anomaly_score": self.adversary.detectability_anomaly_score,
                "attack_cost": self.adversary.attack_cost,
                "defender_cost": self.adversary.defender_cost,
                "stability_impact": self.adversary.stability_impact,
                "adversary_budget_remaining": self.adversary.adversary_budget_remaining,
                "invalid_state_count": self.adversary.invalid_state_count,
            },
        }

    def to_json(self) -> str:
        """Return a compact JSON string. Raises ValueError if not serialisable."""
        return json.dumps(self.to_dict(), sort_keys=True)


def _check_schema_conflicts(
    env: EnvironmentSideSummary, adv: AdversarySideSummary
) -> None:
    """Raise ValueError if any field names conflict between the two sides."""
    env_keys = frozenset(env.__dataclass_fields__.keys())  # type: ignore[attr-defined]
    adv_keys = frozenset(adv.__dataclass_fields__.keys())  # type: ignore[attr-defined]
    conflicts = env_keys & adv_keys
    if conflicts:
        raise ValueError(
            f"JointSystemTelemetry: environment and adversary sides share field "
            f"name(s) {sorted(conflicts)} — silent schema drift detected"
        )


def build_joint_telemetry(
    scenario: AttackScenario,
    evaluator_metrics: dict[str, Any],
) -> JointSystemTelemetry:
    """Construct JointSystemTelemetry from a scenario and evaluator runtime metrics.

    Parameters
    ----------
    scenario:
        The loaded ``AttackScenario``.
    evaluator_metrics:
        The ``runtime_metrics`` dict from ``AdversaryPolicyEvaluation``.
    """
    disruption_vals = tuple(p.disruption for p in scenario.expected_disruption_profile)
    block_count = len(disruption_vals)
    mean_disruption = sum(disruption_vals) / block_count if block_count else 0.0
    peak_disruption = max(disruption_vals) if disruption_vals else 0.0

    env = EnvironmentSideSummary(
        block_count=block_count,
        mean_base_fee_gwei=0.0,  # No base-fee data in adversarial fixtures; environment-side placeholder.
        peak_disruption=peak_disruption,
        mean_disruption=mean_disruption,
        pressure_trace_length=block_count,
    )

    adv = AdversarySideSummary(
        attack_class=scenario.attack_class,
        attack_channel=scenario.attack_channel,
        disruption_magnitude=float(evaluator_metrics.get("disruption_magnitude", 0.0)),
        detectability_anomaly_score=float(evaluator_metrics.get("detectability_anomaly_score", 0.0)),
        attack_cost=float(evaluator_metrics.get("attack_cost_consumed", 0.0)),
        defender_cost=float(evaluator_metrics.get("defender_cost", 0.0)),
        stability_impact=float(evaluator_metrics.get("stability_recovery_metric", 0.0)),
        adversary_budget_remaining=float(evaluator_metrics.get("adversary_budget_remaining", 0.0)),
        invalid_state_count=int(evaluator_metrics.get("invalid_state_count", 0)),
    )

    return JointSystemTelemetry(
        scenario_id=scenario.scenario_id,
        environment=env,
        adversary=adv,
    )


__all__ = [
    "AdversarySideSummary",
    "EnvironmentSideSummary",
    "JointSystemTelemetry",
    "build_joint_telemetry",
]
