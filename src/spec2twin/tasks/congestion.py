"""Part 2.1a deterministic congestion evaluator."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

PARAMETER_LIMITS = {
    "congestion_traffic_rate_multiplier": (0.5, 2.0),
    "congestion_queue_threshold": (100.0, 5_000.0),
    "congestion_backpressure_coeff": (0.0, 1.0),
    "congestion_elasticity_exponent": (0.5, 3.0),
    "congestion_latency_sensitivity": (0.1, 5.0),
}


@dataclass(frozen=True, slots=True)
class CongestionScenario:
    """One validated scenario and its committed reference curve."""

    scenario_id: str
    mempool_capacity_txs: int
    load_profile: tuple[dict[str, float | int], ...]
    reference_curve: tuple[dict[str, float | int], ...]
    guardrails: dict[str, float | bool]


@dataclass(frozen=True, slots=True)
class CongestionResult:
    """Objectives and measured outputs for the full scenario pack."""

    objectives: dict[str, float]
    runtime_metrics: dict[str, float | int | bool]
    curve_rows: list[dict[str, float | int | str]]
    scenario_thresholds: list[dict[str, float | str]]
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


def _required_keys(
    value: object,
    required: frozenset[str],
    label: str,
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    missing = required - set(value)
    if missing:
        raise ValueError(f"{label} missing keys: {', '.join(sorted(missing))}")
    return value


def _load_scenario(path: Path) -> CongestionScenario:
    payload = _required_keys(
        json.loads(path.read_text(encoding="utf-8")),
        frozenset(
            {
                "schema_version",
                "scenario_id",
                "mempool_capacity_txs",
                "load_profile",
                "reference_curve",
                "guardrails",
            }
        ),
        str(path),
    )
    if payload["schema_version"] != "1.0.0":
        raise ValueError(f"{path} has unsupported schema_version")
    scenario_id = payload["scenario_id"]
    if not isinstance(scenario_id, str) or not scenario_id:
        raise ValueError(f"{path} scenario_id must be a non-empty string")
    capacity = payload["mempool_capacity_txs"]
    if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity <= 0:
        raise ValueError(f"{path} mempool_capacity_txs must be a positive integer")

    raw_profile = payload["load_profile"]
    raw_reference = payload["reference_curve"]
    if not isinstance(raw_profile, list) or not raw_profile:
        raise ValueError(f"{path} load_profile must be a non-empty array")
    if len(raw_profile) < 3:
        raise ValueError(f"{path} load_profile must contain at least three points")
    if not isinstance(raw_reference, list) or len(raw_reference) != len(raw_profile):
        raise ValueError(f"{path} reference_curve must match load_profile")

    profile: list[dict[str, float | int]] = []
    reference: list[dict[str, float | int]] = []
    profile_keys = frozenset(
        {
            "tick",
            "demand_tps",
            "block_capacity_tps",
            "base_latency_ms",
            "gas_multiplier",
        }
    )
    reference_keys = frozenset(
        {
            "tick",
            "throughput_tps",
            "latency_ms",
            "queue_depth_txs",
            "backpressure_signal",
            "eviction_rate",
        }
    )
    for index, raw in enumerate(raw_profile):
        item = _required_keys(raw, profile_keys, f"{path} load_profile[{index}]")
        tick = item["tick"]
        if not isinstance(tick, int) or isinstance(tick, bool) or tick < 0:
            raise ValueError(f"{path} load_profile[{index}].tick must be nonnegative")
        row: dict[str, float | int] = {"tick": tick}
        for name in profile_keys - {"tick"}:
            row[name] = _finite_number(
                item[name], f"{path} load_profile[{index}].{name}"
            )
        if row["block_capacity_tps"] <= 0 or row["gas_multiplier"] <= 0:
            raise ValueError(f"{path} capacity and gas multiplier must be positive")
        profile.append(row)

    for index, raw in enumerate(raw_reference):
        item = _required_keys(raw, reference_keys, f"{path} reference_curve[{index}]")
        tick = item["tick"]
        if tick != profile[index]["tick"]:
            raise ValueError(f"{path} reference ticks must match load profile")
        row = {"tick": int(tick)}
        for name in reference_keys - {"tick"}:
            row[name] = _finite_number(
                item[name], f"{path} reference_curve[{index}].{name}"
            )
        reference.append(row)

    guardrail_keys = frozenset(
        {
            "throughput_floor_tps",
            "max_queue_depth_txs",
            "max_eviction_rate",
            "no_simulation_divergence",
        }
    )
    raw_guardrails = _required_keys(
        payload["guardrails"], guardrail_keys, f"{path} guardrails"
    )
    no_divergence = raw_guardrails["no_simulation_divergence"]
    if not isinstance(no_divergence, bool):
        raise ValueError(f"{path} no_simulation_divergence must be boolean")
    guardrails: dict[str, float | bool] = {
        name: _finite_number(raw_guardrails[name], f"{path} guardrails.{name}")
        for name in guardrail_keys - {"no_simulation_divergence"}
    }
    guardrails["no_simulation_divergence"] = no_divergence
    return CongestionScenario(
        scenario_id=scenario_id,
        mempool_capacity_txs=capacity,
        load_profile=tuple(profile),
        reference_curve=tuple(reference),
        guardrails=guardrails,
    )


def load_congestion_scenarios(
    scenario_paths: Sequence[Path],
) -> tuple[CongestionScenario, ...]:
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


def _evaluate_scenario(
    scenario: CongestionScenario,
    parameters: Mapping[str, float],
) -> dict[str, object]:
    queue_depth = 0.0
    curve: list[dict[str, float | int]] = []
    for point in scenario.load_profile:
        demand = max(
            0.0,
            float(point["demand_tps"])
            * parameters["congestion_traffic_rate_multiplier"],
        )
        gas_adjusted_capacity = float(point["block_capacity_tps"]) / max(
            0.25, float(point["gas_multiplier"])
        )
        overload_ratio = max(
            0.0,
            (queue_depth + demand - gas_adjusted_capacity)
            / max(parameters["congestion_queue_threshold"], 1.0),
        )
        backpressure = min(
            0.9,
            parameters["congestion_backpressure_coeff"] * overload_ratio,
        )
        available = queue_depth + demand * (1.0 - backpressure)
        throughput = min(gas_adjusted_capacity, available)
        queue_depth = max(0.0, available - throughput)
        evicted = max(0.0, queue_depth - scenario.mempool_capacity_txs)
        queue_depth -= evicted
        threshold_ratio = queue_depth / max(
            parameters["congestion_queue_threshold"], 1.0
        )
        latency = (
            float(point["base_latency_ms"])
            * float(point["gas_multiplier"])
            * (
                1.0
                + parameters["congestion_latency_sensitivity"]
                * (
                    threshold_ratio
                    ** max(0.1, parameters["congestion_elasticity_exponent"])
                )
            )
        )
        curve.append(
            {
                "tick": int(point["tick"]),
                "throughput_tps": round(throughput, 6),
                "latency_ms": round(latency, 6),
                "queue_depth_txs": round(queue_depth, 6),
                "backpressure_signal": round(backpressure, 6),
                "eviction_rate": round(evicted, 6),
            }
        )

    errors = tuple(
        float(point["throughput_tps"]) - float(reference["throughput_tps"])
        for point, reference in zip(curve, scenario.reference_curve, strict=True)
    )
    rms_error = math.sqrt(_mean(tuple(value * value for value in errors)))
    deltas = tuple(
        float(curve[index]["latency_ms"]) - float(curve[index - 1]["latency_ms"])
        for index in range(1, len(curve))
    )
    delta_mean = _mean(deltas)
    latency_variance = _mean(tuple((value - delta_mean) ** 2 for value in deltas))
    max_queue = max(float(point["queue_depth_txs"]) for point in curve)
    max_eviction = max(float(point["eviction_rate"]) for point in curve)
    min_throughput = min(float(point["throughput_tps"]) for point in curve)
    max_latency = max(float(point["latency_ms"]) for point in curve)
    max_backpressure = max(float(point["backpressure_signal"]) for point in curve)
    diverged = not all(
        math.isfinite(float(value)) for point in curve for value in point.values()
    )
    breakdown_threshold = max(
        float(point["demand_tps"]) for point in scenario.load_profile
    )
    for load, point in zip(scenario.load_profile, curve, strict=True):
        if (
            float(point["queue_depth_txs"]) >= parameters["congestion_queue_threshold"]
            or float(point["backpressure_signal"]) > 0.0
        ):
            breakdown_threshold = float(load["demand_tps"])
            break

    violations: list[str] = []
    if min_throughput < float(scenario.guardrails["throughput_floor_tps"]):
        violations.append("throughput_min")
    if max_queue > float(scenario.guardrails["max_queue_depth_txs"]):
        violations.append("queue_depth")
    if max_eviction > float(scenario.guardrails["max_eviction_rate"]):
        violations.append("eviction_rate")
    if scenario.guardrails["no_simulation_divergence"] and diverged:
        violations.append("no_simulation_divergence")
    return {
        "curve": curve,
        "rms_error": rms_error,
        "latency_variance": latency_variance,
        "min_throughput": min_throughput,
        "max_latency": max_latency,
        "max_queue": max_queue,
        "max_eviction": max_eviction,
        "max_backpressure": max_backpressure,
        "breakdown_threshold": round(breakdown_threshold, 6),
        "evaluation_cost": round(len(curve) * 4.0 + max_queue / 1000.0, 6),
        "diverged": diverged,
        "violations": tuple(violations),
    }


def evaluate_congestion(
    scenarios: Sequence[CongestionScenario],
    parameters: Mapping[str, object],
) -> CongestionResult:
    """Evaluate Part 2.1a objectives and guardrails."""

    values = _parameters(parameters)
    if not scenarios:
        raise ValueError("at least one scenario is required")
    evaluations = tuple(
        (scenario, _evaluate_scenario(scenario, values)) for scenario in scenarios
    )
    rms_errors = tuple(float(item["rms_error"]) for _, item in evaluations)
    variances = tuple(float(item["latency_variance"]) for _, item in evaluations)
    total_cost = sum(float(item["evaluation_cost"]) for _, item in evaluations)
    violations = tuple(
        f"{scenario.scenario_id}:{name}"
        for scenario, item in evaluations
        for name in item["violations"]
    )
    curve_rows = [
        {"scenario_id": scenario.scenario_id, **point}
        for scenario, item in evaluations
        for point in item["curve"]
    ]
    thresholds = [
        {
            "scenario_id": scenario.scenario_id,
            "breakdown_threshold_tps": float(item["breakdown_threshold"]),
            "min_throughput_tps": float(item["min_throughput"]),
            "max_queue_depth_txs": float(item["max_queue"]),
        }
        for scenario, item in evaluations
    ]
    guardrails_satisfied = not violations
    runtime: dict[str, float | int | bool] = {
        "congestion_scenario_count": len(evaluations),
        "congestion_throughput_tps": min(
            float(item["min_throughput"]) for _, item in evaluations
        ),
        "congestion_latency_ms": max(
            float(item["max_latency"]) for _, item in evaluations
        ),
        "congestion_queue_depth_txs": max(
            float(item["max_queue"]) for _, item in evaluations
        ),
        "congestion_backpressure_signal": max(
            float(item["max_backpressure"]) for _, item in evaluations
        ),
        "congestion_eviction_rate": max(
            float(item["max_eviction"]) for _, item in evaluations
        ),
        "congestion_breakdown_threshold_tps": min(
            float(item["breakdown_threshold"]) for _, item in evaluations
        ),
        "congestion_rms_throughput_error": _mean(rms_errors),
        "congestion_latency_oscillation_variance": _mean(variances),
        "congestion_evaluation_cost_units": total_cost,
        "congestion_diverged": any(bool(item["diverged"]) for _, item in evaluations),
        "congestion_guardrails_satisfied": guardrails_satisfied,
    }
    return CongestionResult(
        objectives={
            "J_fit": _mean(rms_errors),
            "J_stab": _mean(variances),
            "J_cost": total_cost,
        },
        runtime_metrics=runtime,
        curve_rows=curve_rows,
        scenario_thresholds=thresholds,
        violations=violations,
    )


__all__ = [
    "CongestionResult",
    "CongestionScenario",
    "evaluate_congestion",
    "load_congestion_scenarios",
]
