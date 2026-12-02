"""Part 2.2b deterministic sender inclusion evaluator."""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from spec2twin.tasks.interface import (
    BoundedArchitecture,
    BoundedTask,
    TaskEvaluation,
)
from spec2twin.values import (
    check_parameters,
    finite_number,
    mean,
    required_mapping,
)

PARAMETER_LIMITS = {
    "inclusion_base_fee_multiplier": (1.0, 10.0),
    "inclusion_urgency_gain": (0.0, 1.0),
    "inclusion_replacement_bump_pct": (10.0, 100.0),
    "inclusion_target_horizon_blocks": (1.0, 32.0),
}

POLICY_FAMILIES = frozenset(
    {"static_cost_balanced", "adaptive_urgency", "replacement_aware"}
)

BASELINE_PARAMETERS = {
    "naive_low_fee": {
        "inclusion_base_fee_multiplier": 1.0,
        "inclusion_urgency_gain": 0.0,
        "inclusion_replacement_bump_pct": 20.0,
        "inclusion_target_horizon_blocks": 5.0,
    },
    "conservative_high_fee": {
        "inclusion_base_fee_multiplier": 4.0,
        "inclusion_urgency_gain": 0.0,
        "inclusion_replacement_bump_pct": 30.0,
        "inclusion_target_horizon_blocks": 6.0,
    },
}

_MAX_REPLACEMENTS_WITHOUT_SCENARIO_RULE = 3


@dataclass(frozen=True, slots=True)
class FeeCurvePoint:
    fee_gwei: float
    inclusion_probability: float


@dataclass(frozen=True, slots=True)
class ReplacementRule:
    bump_pct: float
    max_retries: int


@dataclass(frozen=True, slots=True)
class InclusionScenario:
    scenario_id: str
    scenario_class: str
    time_horizon_blocks: int
    base_fee_gwei_trace: tuple[float, ...]
    mempool_pressure_trace: tuple[float, ...]
    reference_inclusion_curve: tuple[FeeCurvePoint, ...]
    min_required_inclusion_prob: float
    fee_budget_cap_gwei: float
    replacement_rule: ReplacementRule | None


@dataclass(frozen=True, slots=True)
class InclusionResult:
    objectives: dict[str, float]
    runtime_metrics: dict[str, float | int]
    optimized_rows: list[dict[str, float | int | str | bool]]
    baselines: dict[str, dict[str, object]]
    paper_rows: list[dict[str, float | int]]
    violations: tuple[str, ...]

    @property
    def guardrails_satisfied(self) -> bool:
        return not self.violations


def _numeric_sequence(
    value: object,
    label: str,
    *,
    lower: float,
    upper: float | None,
) -> tuple[float, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    numbers = tuple(
        finite_number(item, f"{label}[{index}]") for index, item in enumerate(value)
    )
    if any(item < lower or (upper is not None and item > upper) for item in numbers):
        raise ValueError(f"{label} values are outside their valid range")
    return numbers


def _load_scenario(path: Path) -> InclusionScenario:
    payload = required_mapping(
        json.loads(path.read_text(encoding="utf-8")),
        frozenset(
            {
                "scenario_id",
                "scenario_class",
                "time_horizon_blocks",
                "base_fee_gwei_trace",
                "mempool_pressure_trace",
                "reference_inclusion_curve",
                "min_required_inclusion_prob",
                "fee_budget_cap_gwei",
            }
        ),
        str(path),
    )
    scenario_id = payload["scenario_id"]
    scenario_class = payload["scenario_class"]
    if not isinstance(scenario_id, str) or not scenario_id:
        raise ValueError(f"{path} scenario_id must be a non-empty string")
    if scenario_class not in {
        "low_congestion",
        "high_congestion",
        "fee_spike",
        "replacement",
        "target_horizon",
    }:
        raise ValueError(f"{path} has unknown scenario_class")
    horizon = payload["time_horizon_blocks"]
    if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 2:
        raise ValueError(f"{path} must contain at least two blocks")
    base_fees = _numeric_sequence(
        payload["base_fee_gwei_trace"],
        f"{path} base_fee_gwei_trace",
        lower=0.0,
        upper=None,
    )
    pressures = _numeric_sequence(
        payload["mempool_pressure_trace"],
        f"{path} mempool_pressure_trace",
        lower=0.0,
        upper=1.0,
    )
    if len(base_fees) != horizon or len(pressures) != horizon:
        raise ValueError(f"{path} traces must contain exactly time_horizon_blocks")

    raw_curve = payload["reference_inclusion_curve"]
    if not isinstance(raw_curve, list) or len(raw_curve) < 2:
        raise ValueError(f"{path} reference curve must contain at least two points")
    curve: list[FeeCurvePoint] = []
    for index, raw in enumerate(raw_curve):
        item = required_mapping(
            raw,
            frozenset({"fee_gwei", "inclusion_probability"}),
            f"{path} reference_inclusion_curve[{index}]",
        )
        fee = finite_number(
            item["fee_gwei"],
            f"{path} reference_inclusion_curve[{index}].fee_gwei",
        )
        probability = finite_number(
            item["inclusion_probability"],
            f"{path} reference_inclusion_curve[{index}].inclusion_probability",
        )
        if fee < 0.0 or not 0.0 <= probability <= 1.0:
            raise ValueError(f"{path} has an invalid reference curve point")
        curve.append(FeeCurvePoint(fee, probability))
    if len({point.fee_gwei for point in curve}) != len(curve):
        raise ValueError(f"{path} reference curve fee values must be unique")

    required_probability = finite_number(
        payload["min_required_inclusion_prob"],
        f"{path} min_required_inclusion_prob",
    )
    cap = finite_number(payload["fee_budget_cap_gwei"], f"{path} fee_budget_cap_gwei")
    if not 0.0 <= required_probability <= 1.0 or cap < 0.0:
        raise ValueError(f"{path} has an invalid probability or fee cap")

    replacement_rule = None
    if "replacement_config" in payload:
        raw_rule = required_mapping(
            payload["replacement_config"],
            frozenset({"bump_pct", "max_retries"}),
            f"{path} replacement_config",
        )
        bump = finite_number(
            raw_rule["bump_pct"], f"{path} replacement_config.bump_pct"
        )
        retries = raw_rule["max_retries"]
        if (
            bump < 0.0
            or not isinstance(retries, int)
            or isinstance(retries, bool)
            or retries < 0
        ):
            raise ValueError(f"{path} has an invalid replacement rule")
        replacement_rule = ReplacementRule(bump_pct=bump, max_retries=retries)
    return InclusionScenario(
        scenario_id=scenario_id,
        scenario_class=scenario_class,
        time_horizon_blocks=horizon,
        base_fee_gwei_trace=base_fees,
        mempool_pressure_trace=pressures,
        reference_inclusion_curve=tuple(curve),
        min_required_inclusion_prob=required_probability,
        fee_budget_cap_gwei=cap,
        replacement_rule=replacement_rule,
    )


def load_inclusion_scenarios(
    scenario_paths: Sequence[Path],
) -> tuple[InclusionScenario, ...]:
    """Load scenarios in the explicit experiment-config order."""

    if not scenario_paths:
        raise ValueError("at least one scenario path is required")
    return tuple(_load_scenario(path) for path in scenario_paths)


def _project_unit_interval(value: float) -> float:
    return max(0.0, min(1.0, value))


def _project_fee_to_scenario_cap(value: float, cap: float) -> float:
    return min(value, cap)


def _project_horizon(value: float, scenario_horizon: int) -> int:
    return max(1, min(int(round(value)), scenario_horizon))


def _interpolate(curve: Sequence[FeeCurvePoint], fee: float) -> float:
    ordered = sorted(curve, key=lambda point: point.fee_gwei)
    if fee <= ordered[0].fee_gwei:
        return ordered[0].inclusion_probability
    if fee >= ordered[-1].fee_gwei:
        return ordered[-1].inclusion_probability
    for left, right in zip(ordered, ordered[1:], strict=True):
        if left.fee_gwei <= fee <= right.fee_gwei:
            fraction = (fee - left.fee_gwei) / (right.fee_gwei - left.fee_gwei)
            return left.inclusion_probability + fraction * (
                right.inclusion_probability - left.inclusion_probability
            )
    raise ValueError("fee is outside the validated interpolation grid")


def _ks_distance(
    initial_fee: float,
    final_probability: float,
    curve: Sequence[FeeCurvePoint],
) -> float:
    fees = sorted({initial_fee, *(point.fee_gwei for point in curve)})
    deviations = tuple(
        abs(final_probability - _interpolate(curve, fee)) for fee in fees
    )
    return max(deviations)


def _minimum_sufficient_fee(
    curve: Sequence[FeeCurvePoint],
    required_probability: float,
) -> float:
    for point in sorted(curve, key=lambda item: item.fee_gwei):
        if point.inclusion_probability >= required_probability:
            return point.fee_gwei
    return max(point.fee_gwei for point in curve)


def _effective_multiplier(
    parameters: Mapping[str, float],
    scenario: InclusionScenario,
    policy_family: str,
) -> float:
    base = parameters["inclusion_base_fee_multiplier"]
    urgency_gain = parameters["inclusion_urgency_gain"]
    if policy_family == "adaptive_urgency":
        pressure = statistics.fmean(scenario.mempool_pressure_trace)
        return base * (1.0 + urgency_gain * max(0.0, pressure - 0.5) * 0.40)
    if policy_family == "replacement_aware" and scenario.scenario_class in {
        "replacement",
        "target_horizon",
    }:
        return base * (1.0 + urgency_gain * 0.12)
    return base


def _inclusion_probabilities(
    scenario: InclusionScenario,
    initial_fee: float,
    replacement_bump_pct: float,
) -> tuple[float, ...]:
    probabilities: list[float] = []
    current_fee = initial_fee
    for index in range(scenario.time_horizon_blocks):
        if index > 0 and current_fee < scenario.base_fee_gwei_trace[index]:
            current_fee = _project_fee_to_scenario_cap(
                current_fee * (1.0 + replacement_bump_pct / 100.0),
                scenario.fee_budget_cap_gwei,
            )
        base_probability = _interpolate(scenario.reference_inclusion_curve, current_fee)
        adjusted = base_probability * (
            1.0 - 0.5 * scenario.mempool_pressure_trace[index]
        )
        if index == 0:
            cumulative = adjusted
        else:
            cumulative = 1.0 - (
                (1.0 - probabilities[-1]) * (1.0 - _project_unit_interval(adjusted))
            )
        probabilities.append(_project_unit_interval(cumulative))
    return tuple(probabilities)


def _replacement_attempts(
    scenario: InclusionScenario,
    initial_fee: float,
    replacement_bump_pct: float,
) -> tuple[tuple[float, bool], ...]:
    if scenario.replacement_rule is None:
        minimum_bump = replacement_bump_pct
        max_retries = _MAX_REPLACEMENTS_WITHOUT_SCENARIO_RULE
    else:
        minimum_bump = scenario.replacement_rule.bump_pct
        max_retries = scenario.replacement_rule.max_retries
    attempts: list[tuple[float, bool]] = []
    current_fee = initial_fee
    for block_fee in scenario.base_fee_gwei_trace[1:]:
        if len(attempts) >= max_retries:
            break
        if current_fee >= block_fee:
            continue
        minimum_fee = current_fee * (1.0 + minimum_bump / 100.0)
        replacement_fee = _project_fee_to_scenario_cap(
            current_fee * (1.0 + replacement_bump_pct / 100.0),
            scenario.fee_budget_cap_gwei,
        )
        valid = (
            replacement_fee >= minimum_fee
            and replacement_fee <= scenario.fee_budget_cap_gwei
        )
        attempts.append((replacement_fee, valid))
        if valid:
            current_fee = replacement_fee
    return tuple(attempts)


def _evaluate_scenario(
    scenario: InclusionScenario,
    parameters: Mapping[str, float],
    policy_family: str,
) -> dict[str, float | int | str | bool]:
    multiplier = _effective_multiplier(parameters, scenario, policy_family)
    initial_fee = _project_fee_to_scenario_cap(
        scenario.base_fee_gwei_trace[0] * multiplier,
        scenario.fee_budget_cap_gwei,
    )
    probabilities = _inclusion_probabilities(
        scenario,
        initial_fee,
        parameters["inclusion_replacement_bump_pct"],
    )
    attempts = _replacement_attempts(
        scenario,
        initial_fee,
        parameters["inclusion_replacement_bump_pct"],
    )
    invalid_count = sum(not valid for _, valid in attempts)
    fee_paid = initial_fee
    for replacement_fee, valid in attempts:
        if valid:
            fee_paid = replacement_fee
    minimum_fee = _minimum_sufficient_fee(
        scenario.reference_inclusion_curve,
        scenario.min_required_inclusion_prob,
    )
    overpayment = max(0.0, fee_paid - minimum_fee)
    target_horizon = _project_horizon(
        parameters["inclusion_target_horizon_blocks"],
        scenario.time_horizon_blocks,
    )
    probability_at_horizon = probabilities[target_horizon - 1]
    final_probability = probabilities[-1]
    required_probability = max(0.8, scenario.min_required_inclusion_prob)
    satisfied = probability_at_horizon >= required_probability
    return {
        "scenario_id": scenario.scenario_id,
        "scenario_class": scenario.scenario_class,
        "target_horizon_blocks": target_horizon,
        "required_inclusion_prob": required_probability,
        "inclusion_prob_at_horizon": probability_at_horizon,
        "inclusion_prob_final": final_probability,
        "fee_paid_gwei": fee_paid,
        "overpayment_gwei": overpayment,
        "replacement_invalid_count": invalid_count,
        "target_horizon_satisfied": satisfied,
        "ks_distance": _ks_distance(
            initial_fee,
            max(probabilities),
            scenario.reference_inclusion_curve,
        ),
        "effective_base_fee_multiplier": multiplier,
    }


def _evaluate_policy(
    scenarios: Sequence[InclusionScenario],
    policy_family: str,
    parameters: Mapping[str, float],
) -> dict[str, object]:
    rows = [
        _evaluate_scenario(scenario, parameters, policy_family)
        for scenario in scenarios
    ]
    count = len(rows)
    probabilities = [float(row["inclusion_prob_at_horizon"]) for row in rows]
    final_probabilities = [float(row["inclusion_prob_final"]) for row in rows]
    return {
        "scenario_rows": rows,
        "min_inclusion_prob_at_horizon": min(probabilities),
        "mean_inclusion_prob_at_horizon": mean(probabilities),
        "target_horizon_satisfied_rate": (
            sum(bool(row["target_horizon_satisfied"]) for row in rows) / count
        ),
        "replacement_invalid_count_total": sum(
            int(row["replacement_invalid_count"]) for row in rows
        ),
        "fee_paid_gwei": sum(float(row["fee_paid_gwei"]) for row in rows),
        "overpayment_gwei": sum(float(row["overpayment_gwei"]) for row in rows),
        "inclusion_reference_ks_distance_mean": (
            math.fsum(float(row["ks_distance"]) for row in rows) / count
        ),
        "stability_gap_mean": mean(
            [
                abs(final - at_horizon)
                for final, at_horizon in zip(
                    final_probabilities, probabilities, strict=True
                )
            ]
        ),
    }


def _public_policy_metrics(metrics: Mapping[str, object]) -> dict[str, object]:
    public = dict(metrics)
    public["optimized_fee_paid_gwei"] = public.pop("fee_paid_gwei")
    public["optimized_overpayment_gwei"] = public.pop("overpayment_gwei")
    return public


def evaluate_inclusion(
    scenarios: Sequence[InclusionScenario],
    policy_family: str,
    parameters: Mapping[str, object],
) -> InclusionResult:
    """Evaluate Part 2.2b objectives, guardrails, and fixed comparisons."""

    values = check_parameters(parameters, PARAMETER_LIMITS)
    if not scenarios:
        raise ValueError("at least one scenario is required")
    if policy_family not in POLICY_FAMILIES:
        raise ValueError(f"unknown policy family: {policy_family}")
    optimized = _evaluate_policy(scenarios, policy_family, values)
    naive = _evaluate_policy(
        scenarios,
        "static_cost_balanced",
        BASELINE_PARAMETERS["naive_low_fee"],
    )
    conservative = _evaluate_policy(
        scenarios,
        "static_cost_balanced",
        BASELINE_PARAMETERS["conservative_high_fee"],
    )

    min_probability = float(optimized["min_inclusion_prob_at_horizon"])
    satisfaction_rate = float(optimized["target_horizon_satisfied_rate"])
    invalid_count = int(optimized["replacement_invalid_count_total"])
    optimized_fee = float(optimized["fee_paid_gwei"])
    optimized_overpayment = float(optimized["overpayment_gwei"])
    conservative_fee = float(conservative["fee_paid_gwei"])
    conservative_overpayment = float(conservative["overpayment_gwei"])
    reliability_deficit = max(0.0, 0.8 - min_probability) + max(
        0.0, 1.0 - satisfaction_rate
    )
    dominance_penalty = 0.0
    if optimized_fee >= conservative_fee:
        dominance_penalty += (optimized_fee - conservative_fee) / 100.0
    if optimized_overpayment >= conservative_overpayment:
        dominance_penalty += (optimized_overpayment - conservative_overpayment) / 100.0
    objectives = {
        "J_fit": reliability_deficit
        + float(optimized["inclusion_reference_ks_distance_mean"]) * 0.01,
        "J_stab": float(optimized["stability_gap_mean"]) + invalid_count * 10.0,
        "J_cost": optimized_fee + optimized_overpayment + dominance_penalty * 1_000.0,
    }
    violations: list[str] = []
    if min_probability < 0.8:
        violations.append("min_inclusion_prob_below_target")
    if satisfaction_rate < 1.0:
        violations.append("target_horizon_not_satisfied_all_scenarios")
    if invalid_count:
        violations.append("invalid_replacements_present")
    if optimized_fee >= conservative_fee:
        violations.append("optimized_fee_not_below_conservative")
    if optimized_overpayment >= conservative_overpayment:
        violations.append("optimized_overpayment_not_below_conservative")

    runtime: dict[str, float | int] = {
        "min_inclusion_prob_at_horizon": min_probability,
        "mean_inclusion_prob_at_horizon": float(
            optimized["mean_inclusion_prob_at_horizon"]
        ),
        "target_horizon_satisfied_rate": satisfaction_rate,
        "replacement_invalid_count_total": invalid_count,
        "optimized_fee_paid_gwei": optimized_fee,
        "optimized_overpayment_gwei": optimized_overpayment,
        "conservative_baseline_fee_paid_gwei": conservative_fee,
        "conservative_baseline_overpayment_gwei": conservative_overpayment,
        "naive_baseline_min_inclusion_prob_at_horizon": float(
            naive["min_inclusion_prob_at_horizon"]
        ),
        "naive_baseline_fee_paid_gwei": float(naive["fee_paid_gwei"]),
        "naive_baseline_overpayment_gwei": float(naive["overpayment_gwei"]),
        "inclusion_reference_ks_distance_mean": float(
            optimized["inclusion_reference_ks_distance_mean"]
        ),
    }
    policy_results = (naive, conservative, optimized)
    paper_rows = [
        {
            "fee_paid_gwei": float(result["fee_paid_gwei"]),
            "inclusion_at_N_min": float(result["min_inclusion_prob_at_horizon"]),
            "invalid_replacements": int(result["replacement_invalid_count_total"]),
            "overpayment_gwei": float(result["overpayment_gwei"]),
        }
        for result in policy_results
    ]
    return InclusionResult(
        objectives=objectives,
        runtime_metrics=runtime,
        optimized_rows=list(optimized["scenario_rows"]),
        baselines={
            "naive_low_fee": _public_policy_metrics(naive),
            "conservative_high_fee": _public_policy_metrics(conservative),
        },
        paper_rows=paper_rows,
        violations=tuple(violations),
    )


class InclusionTask(BoundedTask):
    """Bi-level adapter for the Part 2.2b evaluator."""

    def __init__(
        self,
        scenarios: Sequence[InclusionScenario],
        experiment_ranges: Mapping[str, tuple[float, float]],
    ) -> None:
        super().__init__(
            (
                "static_cost_balanced",
                "adaptive_urgency",
                "replacement_aware",
            ),
            PARAMETER_LIMITS,
            experiment_ranges,
        )
        self._scenarios = tuple(scenarios)

    def evaluate(
        self,
        architecture: BoundedArchitecture,
        theta: Mapping[str, float | int | str],
    ) -> TaskEvaluation:
        result = evaluate_inclusion(
            self._scenarios,
            architecture.family,
            theta,
        )
        return TaskEvaluation(
            objectives=result.objectives,
            violations=result.violations,
            diagnostics=dict(result.runtime_metrics),
        )


__all__ = [
    "InclusionTask",
    "InclusionResult",
    "InclusionScenario",
    "PARAMETER_LIMITS",
    "evaluate_inclusion",
    "load_inclusion_scenarios",
]
