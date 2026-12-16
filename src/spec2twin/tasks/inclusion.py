"""Part 2.2b deterministic sender inclusion evaluator."""

from __future__ import annotations

import hashlib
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
from spec2twin.twin import BlockOverride, CalibratedTwin, TraceRow, trace_twin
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


# The calibrated twin gives, block by block, n pending and k included
# transactions. It has no fee model (Part 1 calibrates no fee KPI), so gas prices
# are a controlled fresh-pool model: i.i.d. lognormal prices, and each block takes
# the highest-priced pending transactions, BlockSim's Ethereum inclusion rule.
# Lognormal log-moments of the 315,518 positive gas prices (gwei) in BlockSim's
# Ethereum sample, Models/Ethereum/Distribution/Data_sets.xlsx, sheet Set2.
GAS_PRICE_LOG_MEAN = 1.9336
GAS_PRICE_LOG_SD = 1.0833

# Every controlled input of the fixtures; each fixture records this
# specification's sha256. All other fixture numbers come from the twin's blocks.
FIXTURE_SPEC: dict[str, object] = {
    "gas_price_log_mean": GAS_PRICE_LOG_MEAN,
    "gas_price_log_sd": GAS_PRICE_LOG_SD,
    # Twin blocks run at the warm-up utilization before the scenario blocks.
    "warmup_blocks": 6,
    # The fee grid of every reference curve: these gas-price quantiles, 0.01,
    # 0.05 to 0.95 in steps of 0.05, 0.975 and 0.99.
    "fee_grid_quantiles": [
        0.01,
        *(round(0.05 * step, 2) for step in range(1, 20)),
        0.975,
        0.99,
    ],
    # The sender's fee budget: this gas-price quantile.
    "fee_cap_quantile": 0.99,
    # Unused: the loader ignores it. One evidence mean block time (15.221 s).
    "retry_interval_ms": 15221,
    # Per scenario: the horizon in blocks; utilization, the honest arrivals over
    # the twin's service rate, for the warm-up blocks and for each scenario block
    # (the last value repeats); the sender's inclusion target; the replacement
    # bump the network requires (10 %: geth's default price bump).
    "scenarios": [
        {
            "scenario_id": "inclusion_low_congestion",
            "scenario_class": "low_congestion",
            "time_horizon_blocks": 5,
            "warmup_utilization": 0.6,
            "utilization": [0.6],
            "min_required_inclusion_prob": 0.8,
            "bump_pct": 10.0,
        },
        {
            "scenario_id": "inclusion_high_congestion",
            "scenario_class": "high_congestion",
            "time_horizon_blocks": 5,
            "warmup_utilization": 1.5,
            "utilization": [1.5],
            "min_required_inclusion_prob": 0.8,
            "bump_pct": 10.0,
        },
        {
            "scenario_id": "inclusion_fee_spike",
            "scenario_class": "fee_spike",
            "time_horizon_blocks": 6,
            "warmup_utilization": 1.05,
            "utilization": [1.05, 3.0, 3.0, 0.8],
            "min_required_inclusion_prob": 0.75,
            "bump_pct": 10.0,
        },
        {
            "scenario_id": "inclusion_replacement",
            "scenario_class": "replacement",
            "time_horizon_blocks": 4,
            "warmup_utilization": 1.1,
            "utilization": [1.1, 1.2, 1.3, 1.4],
            "min_required_inclusion_prob": 0.85,
            "bump_pct": 12.5,
        },
        {
            "scenario_id": "inclusion_target_horizon",
            "scenario_class": "target_horizon",
            "time_horizon_blocks": 8,
            "warmup_utilization": 1.2,
            "utilization": [1.2, 1.25, 1.3, 1.35, 1.4, 1.45, 1.5, 1.55],
            "min_required_inclusion_prob": 0.9,
            "bump_pct": 15.0,
        },
    ],
}

# Part 2.3's stable and shock scenarios: the controlled inputs above with these
# two scenarios. Horizon, target and bump are those of the 2.2b scenario of the
# same class; Part 2.3 uses the other three 2.2b fixtures as they are.
UPDATE_POLICY_FIXTURE_SPEC: dict[str, object] = {
    **{name: value for name, value in FIXTURE_SPEC.items() if name != "scenarios"},
    "scenarios": [
        {
            "scenario_id": "update_policy_stable",
            "scenario_class": "low_congestion",
            "time_horizon_blocks": 5,
            # Utilization 1.00: every block full at the calibrated operating point.
            "warmup_utilization": 1.0,
            "utilization": [1.0],
            "min_required_inclusion_prob": 0.8,
            "bump_pct": 10.0,
        },
        {
            "scenario_id": "update_policy_shock",
            "scenario_class": "replacement",
            "time_horizon_blocks": 4,
            # A demand ramp from 1.4 to 2.6 times capacity: from about the 2.2b
            # high-congestion level (1.5) to below the fee-spike peak (3.0).
            "warmup_utilization": 1.4,
            "utilization": [1.4, 1.8, 2.2, 2.6],
            "min_required_inclusion_prob": 0.85,
            "bump_pct": 12.5,
        },
    ],
}

_GAS_PRICE_Z = statistics.NormalDist()


def _gas_price(quantile: float) -> float:
    return math.exp(
        GAS_PRICE_LOG_MEAN + GAS_PRICE_LOG_SD * _GAS_PRICE_Z.inv_cdf(quantile)
    )


def _block_counts(row: TraceRow) -> tuple[int, int]:
    pending, included = int(row["pending_before"]), int(row["executed"])
    if included < 1:
        raise ValueError(f"twin block {row['block']} includes no transaction")
    return pending, included


def _clearing_price(row: TraceRow) -> float:
    """The lowest gas price the block includes: the k-th highest of n prices."""

    pending, included = _block_counts(row)
    return _gas_price((pending - included + 1) / (pending + 1))


def _inclusion_hazard(fee: float, row: TraceRow) -> float:
    """The chance that a bid of fee is among the block's k highest of n prices."""

    pending, included = _block_counts(row)
    trials, successes = pending - 1, included - 1
    if successes >= trials:
        return 1.0
    outbid = 1.0 - _GAS_PRICE_Z.cdf(
        (math.log(fee) - GAS_PRICE_LOG_MEAN) / GAS_PRICE_LOG_SD
    )
    # P(Binomial(trials, outbid) <= successes), summed in log space.
    log_p, log_q = math.log(outbid), math.log1p(-outbid)
    terms = [
        math.lgamma(trials + 1)
        - math.lgamma(j + 1)
        - math.lgamma(trials - j + 1)
        + j * log_p
        + (trials - j) * log_q
        for j in range(successes + 1)
    ]
    top = max(terms)
    return min(1.0, math.exp(top) * math.fsum(math.exp(t - top) for t in terms))


def _fixture(
    twin: CalibratedTwin,
    spec: Mapping[str, object],
    scenario: Mapping[str, object],
    service_ratio: float,
    spec_sha256: str,
) -> dict[str, object]:
    warmup = int(spec["warmup_blocks"])
    horizon = int(scenario["time_horizon_blocks"])
    profile = list(scenario["utilization"])
    utilization = [float(scenario["warmup_utilization"])] * warmup + [
        profile[min(index, len(profile) - 1)] for index in range(horizon)
    ]
    rows = trace_twin(
        twin.architecture,
        twin.theta,
        horizon=warmup + horizon,
        seed=twin.seed,
        overrides={
            block: BlockOverride(demand_scale=value * service_ratio)
            for block, value in enumerate(utilization)
        },
    )
    window = rows[warmup:]
    counts = [_block_counts(row) for row in window]
    pressure = [(pending - included) / pending for pending, included in counts]
    # The evaluator discounts the curve by 1 - 0.5 x pressure in every block, so
    # the curve is the twin's mean inclusion hazard over that mean discount.
    discount = math.fsum(1.0 - 0.5 * value for value in pressure) / horizon
    curve = []
    for quantile in spec["fee_grid_quantiles"]:
        fee = round(_gas_price(quantile), 4)
        hazard = math.fsum(_inclusion_hazard(fee, row) for row in window) / horizon
        curve.append(
            {
                "fee_gwei": fee,
                "inclusion_probability": round(min(1.0, hazard / discount), 4),
            }
        )
    observed = rows[warmup - 1 :]
    return {
        "scenario_id": scenario["scenario_id"],
        "scenario_class": scenario["scenario_class"],
        "time_horizon_blocks": horizon,
        # The prevailing price before each block: the previous block's clearing.
        "base_fee_gwei_trace": [
            round(_clearing_price(row), 4) for row in rows[warmup - 1 : -1]
        ],
        "mempool_pressure_trace": [round(value, 4) for value in pressure],
        "reference_inclusion_curve": curve,
        "min_required_inclusion_prob": scenario["min_required_inclusion_prob"],
        "fee_budget_cap_gwei": round(_gas_price(spec["fee_cap_quantile"]), 4),
        # One retry per block after the first, the bumps the evaluator credits.
        "replacement_config": {
            "bump_pct": scenario["bump_pct"],
            "max_retries": horizon - 1,
            "retry_interval_ms": spec["retry_interval_ms"],
        },
        "provenance": {
            "fixture_spec_sha256": spec_sha256,
            "twin": {
                "family": twin.family,
                "modules": sorted(twin.modules),
                "theta": dict(sorted(twin.theta.items())),
                "horizon": twin.horizon,
                "seed": twin.seed,
            },
            "twin_blocks": {
                "first_block": int(observed[0]["block"]),
                "pending_before": [int(row["pending_before"]) for row in observed],
                "executed": [int(row["executed"]) for row in observed],
            },
            "derivation": {
                "base_fee_gwei_trace": (
                    "lowest gas price the previous twin block includes, the "
                    "(n - k + 1) / (n + 1) gas-price quantile for n pending and "
                    "k included transactions; a prevailing price, not an "
                    "EIP-1559 base fee"
                ),
                "mempool_pressure_trace": "(n - k) / n of each scenario block",
                "reference_inclusion_curve": (
                    "mean chance over the scenario blocks that a bid is among the "
                    "k highest of n gas prices, divided by the mean of 1 - 0.5 x "
                    "pressure and capped at 1"
                ),
                "gas_prices": (
                    "controlled lognormal model; Part 1 calibrates no fee KPI"
                ),
            },
        },
    }


def write_fixtures(
    twin: CalibratedTwin,
    spec: Mapping[str, object],
    files: Mapping[Path, Mapping[str, object]],
) -> None:
    """Write each file's scenario of spec as a what-if run of the calibrated twin.

    Each run repeats the twin's seeded run for the warm-up and scenario blocks;
    only the honest arrivals change, so a demand shock fills the pool while the
    blocks keep the twin's calibrated capacity.
    """

    spec_sha256 = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode("utf-8")
    ).hexdigest()
    neutral = trace_twin(
        twin.architecture, twin.theta, horizon=twin.horizon, seed=twin.seed
    )
    # Utilization 1 offers as many honest transactions as the twin includes.
    service_ratio = math.fsum(row["executed"] for row in neutral) / math.fsum(
        row["arrivals"] for row in neutral
    )
    for path, scenario in files.items():
        fixture = _fixture(twin, spec, scenario, service_ratio, spec_sha256)
        path.write_text(
            json.dumps(fixture, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


def generate_fixtures(twin: CalibratedTwin, experiment_dir: Path) -> None:
    """Write the 2.2b scenarios that the experiment's configuration names."""

    config = json.loads((experiment_dir / "config.json").read_text(encoding="utf-8"))
    specs = {
        f"inclusion_scenario_{scenario['scenario_class']}.json": scenario
        for scenario in FIXTURE_SPEC["scenarios"]
    }
    files = {}
    for name in config["task"]["scenarios"]:
        scenario = specs.get(Path(name).name)
        if scenario is None:
            raise ValueError(f"no fixture specification for {name}")
        files[experiment_dir / name] = scenario
    write_fixtures(twin, FIXTURE_SPEC, files)


__all__ = [
    "InclusionTask",
    "InclusionResult",
    "InclusionScenario",
    "PARAMETER_LIMITS",
    "UPDATE_POLICY_FIXTURE_SPEC",
    "evaluate_inclusion",
    "generate_fixtures",
    "load_inclusion_scenarios",
    "write_fixtures",
]
