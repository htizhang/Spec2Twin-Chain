"""Deterministic congestion-regime evaluator for fixture packs."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

from .load_profile import FixturePack
from .schema import CongestionFixture


CONGESTION_PARAMETER_BOUNDS: dict[str, tuple[float, float]] = {
    "congestion_traffic_rate_multiplier": (0.5, 2.0),
    "congestion_queue_threshold": (100.0, 5_000.0),
    "congestion_backpressure_coeff": (0.0, 1.0),
    "congestion_elasticity_exponent": (0.5, 3.0),
    "congestion_latency_sensitivity": (0.1, 5.0),
}

_CONGESTION_PARAMETER_FIELDS: dict[str, str] = {
    "congestion_traffic_rate_multiplier": "traffic_rate_multiplier",
    "congestion_queue_threshold": "queue_threshold_txs",
    "congestion_backpressure_coeff": "backpressure_coeff",
    "congestion_elasticity_exponent": "elasticity_exponent",
    "congestion_latency_sensitivity": "latency_sensitivity",
}


@dataclass(frozen=True, slots=True)
class CongestionParameters:
    """Optimizer-visible congestion parameters used by the deterministic oracle."""

    traffic_rate_multiplier: float = 1.0
    queue_threshold_txs: float = 900.0
    backpressure_coeff: float = 0.45
    elasticity_exponent: float = 1.25
    latency_sensitivity: float = 1.0


@dataclass(frozen=True, slots=True)
class CongestionCurvePoint:
    """One evaluated point on a congestion breakdown curve."""

    tick: int
    throughput_tps: float
    latency_ms: float
    queue_depth_txs: float
    backpressure_signal: float
    eviction_rate: float

    def to_dict(self) -> dict[str, float | int]:
        return {
            "tick": int(self.tick),
            "throughput_tps": float(self.throughput_tps),
            "latency_ms": float(self.latency_ms),
            "queue_depth_txs": float(self.queue_depth_txs),
            "backpressure_signal": float(self.backpressure_signal),
            "eviction_rate": float(self.eviction_rate),
        }


@dataclass(frozen=True, slots=True)
class CongestionEvaluation:
    """Evaluation result for one congestion fixture."""

    scenario_id: str
    curve: tuple[CongestionCurvePoint, ...]
    rms_throughput_error: float
    latency_oscillation_variance: float
    min_throughput_tps: float
    max_queue_depth_txs: float
    max_backpressure_signal: float
    max_eviction_rate: float
    breakdown_threshold_tps: float
    cost_ms: float
    diverged: bool
    guardrail_violations: tuple[str, ...]

    @property
    def throughput_curve_tps(self) -> tuple[float, ...]:
        return tuple(point.throughput_tps for point in self.curve)

    @property
    def latency_curve_ms(self) -> tuple[float, ...]:
        return tuple(point.latency_ms for point in self.curve)

    @property
    def guardrails_satisfied(self) -> bool:
        return not self.guardrail_violations

    def to_runtime_metrics(self) -> dict[str, float | int | bool]:
        return {
            "congestion_throughput_tps": float(self.min_throughput_tps),
            "congestion_latency_ms": float(max(self.latency_curve_ms, default=0.0)),
            "congestion_queue_depth_txs": float(self.max_queue_depth_txs),
            "congestion_backpressure_signal": float(self.max_backpressure_signal),
            "congestion_eviction_rate": float(self.max_eviction_rate),
            "congestion_breakdown_threshold_tps": float(
                self.breakdown_threshold_tps
            ),
            "congestion_rms_throughput_error": float(self.rms_throughput_error),
            "congestion_latency_oscillation_variance": float(
                self.latency_oscillation_variance
            ),
            "congestion_cost_ms": float(self.cost_ms),
            "congestion_diverged": bool(self.diverged),
            "congestion_guardrails_satisfied": bool(self.guardrails_satisfied),
        }


@dataclass(frozen=True, slots=True)
class CongestionPackEvaluation:
    """Aggregate evaluation across all fixture-pack scenarios."""

    scenario_results: tuple[CongestionEvaluation, ...]

    @property
    def scenario_count(self) -> int:
        return len(self.scenario_results)

    @property
    def average_rms_throughput_error(self) -> float:
        return _mean(item.rms_throughput_error for item in self.scenario_results)

    @property
    def average_latency_oscillation_variance(self) -> float:
        return _mean(
            item.latency_oscillation_variance for item in self.scenario_results
        )

    @property
    def min_throughput_tps(self) -> float:
        return min((item.min_throughput_tps for item in self.scenario_results), default=0.0)

    @property
    def max_queue_depth_txs(self) -> float:
        return max((item.max_queue_depth_txs for item in self.scenario_results), default=0.0)

    @property
    def max_backpressure_signal(self) -> float:
        return max(
            (item.max_backpressure_signal for item in self.scenario_results),
            default=0.0,
        )

    @property
    def max_eviction_rate(self) -> float:
        return max((item.max_eviction_rate for item in self.scenario_results), default=0.0)

    @property
    def min_breakdown_threshold_tps(self) -> float:
        return min(
            (item.breakdown_threshold_tps for item in self.scenario_results),
            default=0.0,
        )

    @property
    def total_cost_ms(self) -> float:
        return sum(item.cost_ms for item in self.scenario_results)

    @property
    def diverged(self) -> bool:
        return any(item.diverged for item in self.scenario_results)

    @property
    def guardrails_satisfied(self) -> bool:
        return all(item.guardrails_satisfied for item in self.scenario_results)

    @property
    def guardrail_violations(self) -> tuple[str, ...]:
        values: list[str] = []
        for item in self.scenario_results:
            values.extend(f"{item.scenario_id}:{name}" for name in item.guardrail_violations)
        return tuple(values)

    def to_runtime_metrics(self) -> dict[str, float | int | bool]:
        return {
            "congestion_scenario_count": int(self.scenario_count),
            "congestion_throughput_tps": float(self.min_throughput_tps),
            "congestion_latency_ms": float(
                max(
                    (
                        max(item.latency_curve_ms, default=0.0)
                        for item in self.scenario_results
                    ),
                    default=0.0,
                )
            ),
            "congestion_queue_depth_txs": float(self.max_queue_depth_txs),
            "congestion_backpressure_signal": float(self.max_backpressure_signal),
            "congestion_eviction_rate": float(self.max_eviction_rate),
            "congestion_breakdown_threshold_tps": float(
                self.min_breakdown_threshold_tps
            ),
            "congestion_rms_throughput_error": float(
                self.average_rms_throughput_error
            ),
            "congestion_latency_oscillation_variance": float(
                self.average_latency_oscillation_variance
            ),
            "congestion_cost_ms": float(self.total_cost_ms),
            "congestion_diverged": bool(self.diverged),
            "congestion_guardrails_satisfied": bool(self.guardrails_satisfied),
        }

    def to_table_rows(self) -> list[dict[str, float | int | str | bool]]:
        rows: list[dict[str, float | int | str | bool]] = []
        for result in self.scenario_results:
            for point in result.curve:
                rows.append({"scenario_id": result.scenario_id, **point.to_dict()})
        return rows


def evaluate_breakdown_curve(
    fixture: CongestionFixture,
    *,
    parameters: CongestionParameters | None = None,
) -> CongestionEvaluation:
    """Evaluate a deterministic congestion breakdown curve for one fixture."""
    params = parameters or CongestionParameters()
    queue_depth = 0.0
    curve: list[CongestionCurvePoint] = []
    raw_demand_profile: list[float] = []

    for point in fixture.load_profile:
        raw_demand_profile.append(float(point.demand_tps))
        demand = max(0.0, point.demand_tps * params.traffic_rate_multiplier)
        gas_adjusted_capacity = point.block_capacity_tps / max(0.25, point.gas_multiplier)
        overload_ratio = max(
            0.0,
            (queue_depth + demand - gas_adjusted_capacity)
            / max(params.queue_threshold_txs, 1.0),
        )
        backpressure_signal = min(0.9, params.backpressure_coeff * overload_ratio)
        admitted_demand = demand * (1.0 - backpressure_signal)
        available = queue_depth + admitted_demand
        throughput = min(gas_adjusted_capacity, available)
        queue_depth = max(0.0, available - throughput)
        evicted = max(0.0, queue_depth - float(fixture.mempool_capacity_txs))
        if evicted > 0:
            queue_depth -= evicted
        threshold_ratio = queue_depth / max(params.queue_threshold_txs, 1.0)
        latency = point.base_latency_ms * point.gas_multiplier * (
            1.0
            + params.latency_sensitivity
            * (threshold_ratio ** max(0.1, params.elasticity_exponent))
        )
        curve.append(
            CongestionCurvePoint(
                tick=point.tick,
                throughput_tps=round(throughput, 6),
                latency_ms=round(latency, 6),
                queue_depth_txs=round(queue_depth, 6),
                backpressure_signal=round(backpressure_signal, 6),
                eviction_rate=round(evicted, 6),
            )
        )

    throughput_error = _rms(
        point.throughput_tps - reference.throughput_tps
        for point, reference in zip(curve, fixture.reference_curve, strict=True)
    )
    latency_variance = _variance(_deltas(point.latency_ms for point in curve))
    max_queue = max((point.queue_depth_txs for point in curve), default=0.0)
    max_eviction = max((point.eviction_rate for point in curve), default=0.0)
    min_throughput = min((point.throughput_tps for point in curve), default=0.0)
    max_backpressure = max(
        (point.backpressure_signal for point in curve),
        default=0.0,
    )
    breakdown_threshold = _estimate_breakdown_threshold(
        curve,
        raw_demand_profile,
        queue_threshold_txs=params.queue_threshold_txs,
    )
    diverged = not all(_finite_metric(value) for row in curve for value in row.to_dict().values() if not isinstance(value, int))
    cost_ms = round(float(len(curve)) * 4.0 + max_queue / 1000.0, 6)
    guardrail_violations = _guardrail_violations(
        fixture,
        min_throughput_tps=min_throughput,
        max_queue_depth_txs=max_queue,
        max_eviction_rate=max_eviction,
        diverged=diverged,
    )
    return CongestionEvaluation(
        scenario_id=fixture.scenario_id,
        curve=tuple(curve),
        rms_throughput_error=float(throughput_error),
        latency_oscillation_variance=float(latency_variance),
        min_throughput_tps=float(min_throughput),
        max_queue_depth_txs=float(max_queue),
        max_backpressure_signal=float(max_backpressure),
        max_eviction_rate=float(max_eviction),
        breakdown_threshold_tps=float(breakdown_threshold),
        cost_ms=float(cost_ms),
        diverged=bool(diverged),
        guardrail_violations=tuple(guardrail_violations),
    )


def evaluate_fixture_pack(
    pack: FixturePack,
    *,
    parameters: CongestionParameters | None = None,
) -> CongestionPackEvaluation:
    """Evaluate all congestion fixtures in one pack."""
    return CongestionPackEvaluation(
        scenario_results=tuple(
            evaluate_breakdown_curve(fixture, parameters=parameters)
            for fixture in pack.fixtures
        )
    )


def congestion_parameters_from_config(
    config: Mapping[str, Any] | None = None,
) -> CongestionParameters:
    """Build evaluator parameters from canonical congestion config keys."""
    raw = dict(config or {})
    defaults = CongestionParameters()
    values: dict[str, float] = {}
    for config_key, field_name in _CONGESTION_PARAMETER_FIELDS.items():
        raw_value = raw.get(config_key, getattr(defaults, field_name))
        try:
            value = float(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid_congestion_parameter_value:{config_key}") from exc
        lower, upper = CONGESTION_PARAMETER_BOUNDS[config_key]
        if not math.isfinite(value) or not (lower <= value <= upper):
            raise ValueError(f"outside_supported_congestion_range:{config_key}")
        values[field_name] = value
    return CongestionParameters(**values)


def validate_congestion_parameter_bounds(
    parameter_bounds: Mapping[str, Sequence[Any]],
) -> dict[str, tuple[float, float]]:
    """Validate canonical congestion parameter bounds before registry admission."""
    normalized: dict[str, tuple[float, float]] = {}
    for config_key, raw_bounds in dict(parameter_bounds).items():
        text_key = str(config_key).strip()
        if text_key not in CONGESTION_PARAMETER_BOUNDS:
            raise ValueError(f"unsupported_congestion_parameter_key:{text_key}")
        if (
            isinstance(raw_bounds, (str, bytes))
            or not isinstance(raw_bounds, Sequence)
            or len(raw_bounds) != 2
        ):
            raise ValueError(f"invalid_congestion_parameter_bounds:{text_key}")
        try:
            lower = float(raw_bounds[0])
            upper = float(raw_bounds[1])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid_congestion_parameter_bounds:{text_key}") from exc
        if not math.isfinite(lower) or not math.isfinite(upper) or lower >= upper:
            raise ValueError(f"invalid_congestion_parameter_bounds:{text_key}")
        supported_lower, supported_upper = CONGESTION_PARAMETER_BOUNDS[text_key]
        if lower < supported_lower or upper > supported_upper:
            raise ValueError(f"outside_supported_congestion_range:{text_key}")
        normalized[text_key] = (lower, upper)
    return normalized


def _estimate_breakdown_threshold(
    curve: Sequence[CongestionCurvePoint],
    raw_demand_profile: Sequence[float],
    *,
    queue_threshold_txs: float,
) -> float:
    if not curve or not raw_demand_profile:
        return 0.0
    for demand_tps, point in zip(raw_demand_profile, curve, strict=True):
        if point.queue_depth_txs >= queue_threshold_txs or point.backpressure_signal > 0:
            return round(float(demand_tps), 6)
    return round(float(max(raw_demand_profile)), 6)


def _guardrail_violations(
    fixture: CongestionFixture,
    *,
    min_throughput_tps: float,
    max_queue_depth_txs: float,
    max_eviction_rate: float,
    diverged: bool,
) -> list[str]:
    guardrails = fixture.guardrails
    violations: list[str] = []
    if min_throughput_tps < float(guardrails.get("throughput_floor_tps", 0.0)):
        violations.append("throughput_min")
    if max_queue_depth_txs > float(guardrails.get("max_queue_depth_txs", math.inf)):
        violations.append("queue_depth")
    if max_eviction_rate > float(guardrails.get("max_eviction_rate", math.inf)):
        violations.append("eviction_rate")
    if bool(guardrails.get("no_simulation_divergence", True)) and diverged:
        violations.append("no_simulation_divergence")
    return violations


def _deltas(values: Sequence[float] | object) -> tuple[float, ...]:
    items = tuple(float(item) for item in values)
    return tuple(items[index] - items[index - 1] for index in range(1, len(items)))


def _mean(values: object) -> float:
    items = tuple(float(item) for item in values)
    if not items:
        return 0.0
    return sum(items) / float(len(items))


def _rms(values: object) -> float:
    items = tuple(float(item) for item in values)
    if not items:
        return 0.0
    return math.sqrt(sum(item * item for item in items) / float(len(items)))


def _variance(values: Sequence[float] | object) -> float:
    items = tuple(float(item) for item in values)
    if len(items) < 2:
        return 0.0
    mean = _mean(items)
    return sum((item - mean) ** 2 for item in items) / float(len(items))


def _finite_metric(value: object) -> bool:
    if not isinstance(value, float):
        return True
    return math.isfinite(value)


__all__ = [
    "CongestionCurvePoint",
    "CongestionEvaluation",
    "CongestionPackEvaluation",
    "CongestionParameters",
    "evaluate_breakdown_curve",
    "evaluate_fixture_pack",
]
