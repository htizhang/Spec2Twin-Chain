"""Part 2.1a deterministic congestion evaluator."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from spec2twin.tasks.interface import (
    BoundedArchitecture,
    BoundedTask,
    TaskEvaluation,
)
from spec2twin.twin import BlockOverride, CalibratedTwin, trace_twin
from spec2twin.values import (
    check_parameters,
    finite_number,
    mean,
    required_mapping,
)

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


def _load_scenario(path: Path) -> CongestionScenario:
    payload = required_mapping(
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
        item = required_mapping(raw, profile_keys, f"{path} load_profile[{index}]")
        tick = item["tick"]
        if not isinstance(tick, int) or isinstance(tick, bool) or tick < 0:
            raise ValueError(f"{path} load_profile[{index}].tick must be nonnegative")
        row: dict[str, float | int] = {"tick": tick}
        for name in profile_keys - {"tick"}:
            row[name] = finite_number(
                item[name], f"{path} load_profile[{index}].{name}"
            )
        if row["block_capacity_tps"] <= 0 or row["gas_multiplier"] <= 0:
            raise ValueError(f"{path} capacity and gas multiplier must be positive")
        profile.append(row)

    for index, raw in enumerate(raw_reference):
        item = required_mapping(raw, reference_keys, f"{path} reference_curve[{index}]")
        tick = item["tick"]
        if tick != profile[index]["tick"]:
            raise ValueError(f"{path} reference ticks must match load profile")
        row = {"tick": int(tick)}
        for name in reference_keys - {"tick"}:
            row[name] = finite_number(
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
    raw_guardrails = required_mapping(
        payload["guardrails"], guardrail_keys, f"{path} guardrails"
    )
    no_divergence = raw_guardrails["no_simulation_divergence"]
    if not isinstance(no_divergence, bool):
        raise ValueError(f"{path} no_simulation_divergence must be boolean")
    guardrails: dict[str, float | bool] = {
        name: finite_number(raw_guardrails[name], f"{path} guardrails.{name}")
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
    rms_error = math.sqrt(mean(tuple(value * value for value in errors)))
    deltas = tuple(
        float(curve[index]["latency_ms"]) - float(curve[index - 1]["latency_ms"])
        for index in range(1, len(curve))
    )
    delta_mean = mean(deltas)
    latency_variance = mean(tuple((value - delta_mean) ** 2 for value in deltas))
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

    values = check_parameters(parameters, PARAMETER_LIMITS)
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
        "congestion_rms_throughput_error": mean(rms_errors),
        "congestion_latency_oscillation_variance": mean(variances),
        "congestion_evaluation_cost_units": total_cost,
        "congestion_diverged": any(bool(item["diverged"]) for _, item in evaluations),
        "congestion_guardrails_satisfied": guardrails_satisfied,
    }
    return CongestionResult(
        objectives={
            "J_fit": mean(rms_errors),
            "J_stab": mean(variances),
            "J_cost": total_cost,
        },
        runtime_metrics=runtime,
        curve_rows=curve_rows,
        scenario_thresholds=thresholds,
        violations=violations,
    )


class CongestionTask(BoundedTask):
    """Bi-level adapter for the Part 2.1a evaluator."""

    def __init__(
        self,
        scenarios: Sequence[CongestionScenario],
        experiment_ranges: Mapping[str, tuple[float, float]],
    ) -> None:
        super().__init__(
            ("load_queue_backpressure",),
            PARAMETER_LIMITS,
            experiment_ranges,
        )
        self._scenarios = tuple(scenarios)

    def evaluate(
        self,
        architecture: BoundedArchitecture,
        theta: Mapping[str, float | int | str],
    ) -> TaskEvaluation:
        del architecture
        result = evaluate_congestion(self._scenarios, theta)
        return TaskEvaluation(
            objectives=result.objectives,
            violations=result.violations,
            diagnostics=dict(result.runtime_metrics),
        )


# Controlled stress, one value per block, kept from the original scenario shapes:
# honest arrivals as a multiple of the twin's nominal block service, the factor on gas
# per transaction, and the share of the nominal block service the gas limit leaves.
_STRESS = {
    "peak_load_tps_spike": (
        "Peak-load TPS spike: demand rises above the twin's block capacity and "
        "recovers.",
        (48 / 70, 65 / 70, 92 / 72, 115 / 74, 102 / 74, 78 / 75, 60 / 75),
        (1.0,) * 7,
        (1.0,) * 7,
    ),
    "gas_spike_trace": (
        "Gas spike: gas per transaction rises, so the twin's block capacity drops "
        "while demand stays elevated.",
        tuple(demand / 68 for demand in (45, 58, 76, 82, 74, 56, 44)),
        (1.0, 1.1, 1.35, 1.55, 1.3, 1.05, 1.0),
        (1.0,) * 7,
    ),
    "throughput_collapse": (
        "Throughput collapse: sustained overload while the gas limit falls and gas "
        "per transaction rises, then recovery.",
        tuple(demand / 76 for demand in (62, 88, 120, 142, 136, 106, 80)),
        (1.0, 1.05, 1.2, 1.35, 1.3, 1.15, 1.0),
        tuple(capacity / 76 for capacity in (76, 72, 66, 58, 56, 62, 70)),
    ),
}
# Controlled guardrails: throughput at least this fraction of the nominal block
# service, queue at most this fraction of the twin's mempool.
_GUARDRAIL_FRACTION = 0.5


def generate_fixtures(twin: CalibratedTwin, experiment_dir: Path) -> None:
    """Write the scenario fixtures named in config.json by running the twin.

    Each scenario is one seeded twin run from an empty mempool under the controlled
    per-block stress above. One tick is one block; rates are per-block counts divided
    by the block interval, so the evaluator's queue unit is pending transactions per
    block interval. Raises ValueError, and writes nothing, if in some block the twin
    refuses arrivals or executes other than min(service capacity, pool), or if its
    own trace breaks a guardrail.
    """

    theta = twin.theta
    interval = float(theta["block_interval_sec"])
    mempool = int(theta["mempool_max_size"])
    nominal = trace_twin(twin.architecture, theta, horizon=1, seed=twin.seed)[0]
    service = nominal["service_capacity"]
    gas_capacity = max(
        1, int(int(theta["block_gas_limit"]) / float(int(theta["gas_per_tx"])))
    )
    # Scale the gas limit so that it binds at the nominal service (1 if it does).
    headroom = max(1.0, gas_capacity / service)
    floor = _GUARDRAIL_FRACTION * service / interval
    max_queue = _GUARDRAIL_FRACTION * mempool / interval
    config = json.loads((experiment_dir / "config.json").read_text(encoding="utf-8"))
    texts: dict[Path, str] = {}
    for name in config["task"]["scenarios"]:
        scenario_id = Path(name).stem
        description, ratios, gas, shares = _STRESS[scenario_id]
        factors = [
            {
                "demand_scale": ratio * service / nominal["arrivals"],
                "gas_per_tx_scale": gas_scale,
                "gas_limit_scale": share / headroom,
            }
            for ratio, gas_scale, share in zip(ratios, gas, shares, strict=True)
        ]
        rows = trace_twin(
            twin.architecture,
            theta,
            horizon=len(factors),
            seed=twin.seed,
            overrides={
                block: BlockOverride(**values) for block, values in enumerate(factors)
            },
        )
        outside = [
            row["block"]
            for row in rows
            if row["refused"]
            or row["executed"] != min(row["service_capacity"], row["pending_before"])
        ]
        if outside:
            raise ValueError(
                f"{scenario_id}: at blocks {outside} the twin refuses arrivals or "
                "executes other than min(service capacity, pool)"
            )
        reference = [
            {
                "tick": row["block"],
                "throughput_tps": round(row["executed"] / interval, 6),
                "latency_ms": round(row["latency_ms"], 6),
                "queue_depth_txs": round(row["pending_after"] / interval, 6),
                "backpressure_signal": round(
                    row["refused"] / max(1, row["arrivals"]), 6
                ),
                "eviction_rate": 0.0,  # the twin never drops an admitted transaction
            }
            for row in rows
        ]
        if (
            min(point["throughput_tps"] for point in reference) < floor
            or max(point["queue_depth_txs"] for point in reference) > max_queue
        ):
            raise ValueError(f"{scenario_id}: the twin's own trace breaks a guardrail")
        payload = {
            "schema_version": "1.0.0",
            "scenario_id": scenario_id,
            "description": description,
            "mempool_capacity_txs": int(mempool / interval),
            "load_profile": [
                {
                    "tick": row["block"],
                    "demand_tps": row["arrivals"] / interval,
                    # The evaluator divides by gas_multiplier: the twin's service.
                    "block_capacity_tps": values["gas_per_tx_scale"]
                    * row["service_capacity"]
                    / interval,
                    "base_latency_ms": row["latency_ms"],
                    "gas_multiplier": values["gas_per_tx_scale"],
                }
                for row, values in zip(rows, factors, strict=True)
            ],
            "reference_curve": reference,
            "guardrails": {
                "throughput_floor_tps": floor,
                "max_queue_depth_txs": max_queue,
                # Controlled and unchanged: no eviction and no divergence allowed.
                "max_eviction_rate": 0.0,
                "no_simulation_divergence": True,
            },
            "provenance": {
                "generator": "spec2twin.tasks.congestion.generate_fixtures",
                "twin": {
                    "family": twin.family,
                    "modules": sorted(twin.modules),
                    "seed": twin.seed,
                    "theta": dict(sorted(theta.items())),
                },
                "identifies": ["congestion_traffic_rate_multiplier"],
                "note": (
                    "Seeded run of the calibrated twin, one tick per block from an "
                    "empty mempool, under the per-block overrides. demand_tps, "
                    "block_capacity_tps / gas_multiplier, throughput_tps and "
                    "queue_depth_txs are the twin's arrivals, service capacity, "
                    "executed and pending transactions (trace) divided by "
                    "block_interval_sec; latencies are the twin's realised network "
                    "latency; backpressure_signal is the share of arrivals the twin "
                    "refuses. Demand and capacity are controlled stress realised by "
                    "the twin's integer arrivals and gas capacity; the guardrail "
                    "fractions are controlled inputs. The reference is the twin's own "
                    "throughput, so the throughput fit identifies only "
                    "congestion_traffic_rate_multiplier: the other four parameters "
                    "leave the throughput unchanged at the twin's own demand."
                ),
                "nominal": {
                    "arrivals": nominal["arrivals"],
                    "service_capacity": service,
                    "gas_capacity": gas_capacity,
                },
                "overrides": factors,
                "trace": rows,
            },
        }
        texts[experiment_dir / name] = (
            json.dumps(payload, indent=2, allow_nan=False) + "\n"
        )
    for path, text in texts.items():
        path.write_text(text, encoding="utf-8")


__all__ = [
    "CongestionTask",
    "CongestionResult",
    "CongestionScenario",
    "evaluate_congestion",
    "generate_fixtures",
    "load_congestion_scenarios",
]
