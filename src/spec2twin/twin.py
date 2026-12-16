"""Deterministic blockchain twin used by Part 1 calibration and Part 2 fixtures."""

from __future__ import annotations

import json
import math
import random
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from spec2twin.spec import (
    PARAMETERS,
    Architecture,
    NumericRange,
    Violation,
    parameter_space,
)
from spec2twin.values import Number, finite_number, is_number

KPIValue = int | float | None
TraceRow = dict[str, int | float]

_ORACLE_INITIAL_PRICE = 100.0
_BUILDER_EFFICIENCY = 0.9
_INITIAL_TX_DEMAND = 8


class InvalidTheta(ValueError):
    """Raised when a parameter point is incomplete or outside Θ(d)."""

    def __init__(self, violations: tuple[Violation, ...]) -> None:
        self.violations = violations
        summary = "; ".join(
            f"{item.code}:{item.path}:{item.detail}" for item in violations
        )
        super().__init__(summary)


@dataclass(frozen=True, slots=True)
class BlockOverride:
    """What-if changes to one block of trace_twin; the defaults change nothing."""

    demand_scale: float = 1.0  # multiplies honest arrivals, rounded to an integer
    gas_per_tx_scale: float = 1.0  # multiplies gas per transaction
    gas_limit_scale: float = 1.0  # multiplies the block gas limit
    added_latency_ms: float = 0.0  # added to network_latency_ms
    interval_scale: float = 1.0  # multiplies the mean of the inter-block time draw
    adversarial_tx: int = 0  # public adversarial arrivals, included fee-blind
    priority_tx: int = 0  # transactions placed first in the block, outside the pool
    priority_private: bool = False  # True: off-pool bundles; False: public replacements
    orphaned_blocks: int = 0  # orphaned blocks added to this block's uncle count

    def __post_init__(self) -> None:
        for name in ("demand_scale", "added_latency_ms"):
            if finite_number(getattr(self, name), name) < 0.0:
                raise ValueError(f"{name} must not be negative")
        for name in ("gas_per_tx_scale", "gas_limit_scale", "interval_scale"):
            if finite_number(getattr(self, name), name) <= 0.0:
                raise ValueError(f"{name} must be positive")
        for name in ("adversarial_tx", "priority_tx", "orphaned_blocks"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if not isinstance(self.priority_private, bool):
            raise ValueError("priority_private must be a boolean")


_NEUTRAL = BlockOverride()


@dataclass(frozen=True, slots=True)
class CalibratedTwin:
    """The calibrated architecture d and parameters θ, with the Part 1 run settings."""

    family: str
    modules: frozenset[str]
    bounds: Mapping[str, NumericRange]
    theta: Mapping[str, Number]
    horizon: int
    seed: int
    fit_error: float
    kpis: Mapping[str, KPIValue]

    @property
    def architecture(self) -> Architecture:
        return Architecture(self.family, self.modules, self.bounds)


@dataclass(slots=True)
class _Runtime:
    pending: int = 0
    adversarial_pending: int = 0
    oracle_price: float = _ORACLE_INITIAL_PRICE
    last_timestamp: float = 0.0
    tx_total: int = 0
    gas_total: float = 0.0
    uncle_total: int = 0


def _validate_theta(
    bounds: Mapping[str, object],
    theta: Mapping[str, Number],
) -> tuple[Violation, ...]:
    violations: list[Violation] = []
    supplied = set(theta)
    violations.extend(
        Violation("missing_value", f"theta.{name}", "parameter value is required")
        for name in PARAMETERS
        if name not in supplied
    )
    violations.extend(
        Violation("unknown_value", f"theta.{name}", "parameter is not consumed")
        for name in sorted(supplied - set(PARAMETERS))
    )
    for name, definition in PARAMETERS.items():
        if name not in theta:
            continue
        value = theta[name]
        if not is_number(value):
            violations.append(
                Violation("value_type", f"theta.{name}", "value must be numeric")
            )
            continue
        if not math.isfinite(float(value)):
            violations.append(
                Violation("value_finite", f"theta.{name}", "value must be finite")
            )
            continue
        if definition.kind == "integer" and not float(value).is_integer():
            violations.append(
                Violation(
                    "value_type",
                    f"theta.{name}",
                    "integer parameter needs an integer value",
                )
            )
            continue
        proposed = bounds[name]
        if float(value) < float(proposed.lower) or float(value) > float(proposed.upper):
            violations.append(
                Violation(
                    "value_outside_architecture_range",
                    f"theta.{name}",
                    f"{value!r} is outside {proposed!r}",
                )
            )
    return tuple(violations)


def _percentile(values: list[float], quantile: float) -> float:
    ordered = sorted(values)
    index = quantile * (len(ordered) - 1)
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    weight = index - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def block_capacity(
    theta: Mapping[str, Number],
    *,
    gas_per_tx_scale: float = 1.0,
    gas_limit_scale: float = 1.0,
) -> int:
    """Transactions per block: the tighter of the size and the gas limit."""

    bytes_per_tx = int(theta["bytes_per_tx"])
    gas_per_tx = int(theta["gas_per_tx"]) * gas_per_tx_scale
    capacity_by_size = max(
        1,
        int((int(theta["block_size_bytes"]) - 90_000) / float(bytes_per_tx)),
    )
    capacity_by_gas = max(
        1,
        int(int(theta["block_gas_limit"]) * gas_limit_scale / float(gas_per_tx)),
    )
    return max(1, min(capacity_by_size, capacity_by_gas))


def _execute_tick(
    architecture: Architecture,
    theta: Mapping[str, Number],
    runtime: _Runtime,
    rng: random.Random,
    override: BlockOverride = _NEUTRAL,
    row: TraceRow | None = None,
) -> tuple[float, int]:
    # Neutral overrides add 0, multiply by 1.0 or skip a branch, and add no draw.
    base_latency = float(theta["network_latency_ms"]) + override.added_latency_ms
    runtime_latency = max(1.0, base_latency + rng.uniform(-5.0, 5.0) * 0.2)
    rng.random()  # The v0.1.0 network partition draw, with probability fixed at zero.
    network_stability = max(0.0, min(1.0, 1.0 - runtime_latency / 2000.0))

    oracle_pressure = 1.0
    if "oracles" in architecture.modules:
        runtime.oracle_price = max(
            0.1,
            runtime.oracle_price + rng.uniform(-0.2, 0.2),
        )
        oracle_pressure = max(
            0.5,
            min(1.5, runtime.oracle_price / _ORACLE_INITIAL_PRICE),
        )

    runtime_demand = _INITIAL_TX_DEMAND
    if "agents" in architecture.modules:
        runtime_demand = max(
            1,
            int(round(int(theta["base_tx_per_tick"]) * oracle_pressure)),
        )
    configured_demand = max(1, int(theta["base_tx_per_tick"]))
    demand = max(runtime_demand, configured_demand)
    if override.demand_scale != 1.0:
        demand = max(0, int(round(demand * override.demand_scale)))
    offered = demand + override.adversarial_tx
    pool_start = runtime.pending
    runtime.pending = min(int(theta["mempool_max_size"]), runtime.pending + offered)
    admitted = runtime.pending - pool_start
    if override.adversarial_tx:  # fee-blind: admitted in proportion to the offer
        runtime.adversarial_pending += int(
            round(admitted * override.adversarial_tx / float(offered))
        )

    candidate = 0
    if "mev_pbs" in architecture.modules:
        candidate = max(0, int(round(runtime.pending * _BUILDER_EFFICIENCY)))

    block_interval = float(theta["block_interval_sec"])
    gas_per_tx = int(theta["gas_per_tx"]) * override.gas_per_tx_scale
    capacity = block_capacity(
        theta,
        gas_per_tx_scale=override.gas_per_tx_scale,
        gas_limit_scale=override.gas_limit_scale,
    )
    demand_hint = max(
        1,
        int(round(float(theta["base_tx_per_tick"]) * max(1.0, block_interval / 12.0))),
    )
    base = candidate if candidate > 0 else min(runtime.pending, demand_hint)
    jitter = 1.0
    jitter_amplitude = float(theta["execution_jitter"])
    if jitter_amplitude > 0.0:
        jitter += rng.uniform(-jitter_amplitude, jitter_amplitude)
    executed = int(
        round(
            base
            * max(0.05, float(theta["execution_tx_multiplier"]))
            * max(0.05, jitter)
        )
    )
    executed = max(0, min(executed, runtime.pending, capacity))
    priority = min(override.priority_tx, executed)
    from_pool = executed - priority
    adversarial = priority
    if runtime.adversarial_pending:  # fee-blind: pool slots in proportion to the pool
        taken = int(round(from_pool * runtime.adversarial_pending / runtime.pending))
        runtime.adversarial_pending -= taken
        adversarial += taken

    network_instability = max(0.0, min(1.0, 1.0 - network_stability))
    orphan_estimate = 1.0 - math.exp(-base_latency / 1000.0 / block_interval)
    uncle_probability = max(
        0.0,
        min(1.0, 0.3 * network_instability + orphan_estimate),
    )
    uncle_count = 0
    if rng.random() < uncle_probability:
        uncle_count = 1
        if rng.random() < uncle_probability * 0.4:
            uncle_count = 2
    uncle_count += override.orphaned_blocks

    interblock = rng.expovariate(1.0 / (block_interval * override.interval_scale))
    runtime.last_timestamp += interblock
    pending_before = runtime.pending
    runtime.pending = max(0, runtime.pending - from_pool)
    runtime.adversarial_pending = min(runtime.adversarial_pending, runtime.pending)
    runtime.tx_total += executed
    runtime.gas_total += float(executed) * float(gas_per_tx)
    runtime.uncle_total += uncle_count
    if row is not None:
        service = int(
            round(
                demand_hint
                * max(0.05, float(theta["execution_tx_multiplier"]))
                * max(0.05, jitter)
            )
        )
        public_priority = 0 if override.priority_private else override.priority_tx
        row.update(
            arrivals=offered + public_priority,
            refused=offered - admitted,
            pending_before=pending_before,
            capacity=capacity,
            service_capacity=(
                capacity
                if "mev_pbs" in architecture.modules
                else min(capacity, service)
            ),
            executed=executed,
            honest_executed=executed - adversarial,
            offpool_executed=priority if override.priority_private else 0,
            pending_after=runtime.pending,
            gas_used=float(executed) * float(gas_per_tx),
            latency_ms=runtime_latency,
            interval_sec=interblock,
            timestamp_sec=runtime.last_timestamp,
            uncles=uncle_count,
        )
    return runtime.last_timestamp, uncle_count


def _check_run(
    architecture: Architecture,
    theta: Mapping[str, Number],
    horizon: object,
    seed: object,
) -> None:
    if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon <= 0:
        raise ValueError("horizon must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")

    bounds = parameter_space(architecture)
    violations = _validate_theta(bounds, theta)
    if violations:
        raise InvalidTheta(violations)


def run_twin(
    architecture: Architecture,
    theta: Mapping[str, Number],
    *,
    horizon: int,
    seed: int,
) -> dict[str, KPIValue]:
    """Run a seeded twin and return the calibration KPI vector."""

    _check_run(architecture, theta, horizon, seed)
    runtime = _Runtime()
    rng = random.Random(seed)
    timestamps: list[float] = []
    for _ in range(horizon):
        timestamp, _ = _execute_tick(architecture, theta, runtime, rng)
        timestamps.append(timestamp)

    differences = [
        timestamps[index + 1] - timestamps[index]
        for index in range(len(timestamps) - 1)
    ]
    span_seconds = max(
        1.0,
        float(horizon) * max(0.1, float(theta["block_interval_sec"])),
    )
    kpis: dict[str, KPIValue] = {
        "blocks": horizon,
        "tx_total": float(runtime.tx_total),
        "tx_avg_per_block": float(runtime.tx_total) / float(horizon),
        "tps": float(runtime.tx_total) / span_seconds,
        "block_time_avg": (
            sum(differences) / float(len(differences)) if differences else None
        ),
        "block_time_p95": _percentile(differences, 0.95) if differences else None,
        "block_time_p99": _percentile(differences, 0.99) if differences else None,
        "total_gas_used": runtime.gas_total,
    }
    if architecture.family == "evm_pow":
        kpis["uncle_count_total"] = float(runtime.uncle_total)
        kpis["uncle_rate"] = float(runtime.uncle_total) / float(horizon)
    return kpis


def trace_twin(
    architecture: Architecture,
    theta: Mapping[str, Number],
    *,
    horizon: int,
    seed: int,
    overrides: Mapping[int, BlockOverride] | None = None,
) -> list[TraceRow]:
    """Run the same seeded twin as run_twin and return one row per block.

    overrides maps a block index to its BlockOverride; other blocks are neutral.
    """

    _check_run(architecture, theta, horizon, seed)
    overrides = {} if overrides is None else overrides
    for block, override in overrides.items():
        if not isinstance(block, int) or isinstance(block, bool):
            raise ValueError(f"override block {block!r} must be an integer")
        if not 0 <= block < horizon:
            raise ValueError(f"override block {block} is outside 0..{horizon - 1}")
        if not isinstance(override, BlockOverride):
            raise ValueError(f"override for block {block} must be a BlockOverride")
    runtime = _Runtime()
    rng = random.Random(seed)
    rows: list[TraceRow] = []
    for block in range(horizon):
        row: TraceRow = {"block": block}
        override = overrides.get(block, _NEUTRAL)
        _execute_tick(architecture, theta, runtime, rng, override, row)
        rows.append(row)
    return rows


def load_calibrated_twin(path: Path) -> CalibratedTwin:
    """Read a calibrated twin record and check that it is a runnable (d, θ)."""

    raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        twin = CalibratedTwin(
            family=raw["family"],
            modules=frozenset(raw["modules"]),
            bounds={name: NumericRange(*pair) for name, pair in raw["bounds"].items()},
            theta=dict(raw["theta"]),
            horizon=raw["horizon"],
            seed=raw["seed"],
            fit_error=finite_number(raw["fit_error"], "fit_error"),
            kpis={name: pair["twin"] for name, pair in raw["kpis"].items()},
        )
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"{path.name} is not a calibrated twin record") from error
    _check_run(twin.architecture, twin.theta, twin.horizon, twin.seed)
    return twin


__all__ = [
    "BlockOverride",
    "CalibratedTwin",
    "InvalidTheta",
    "block_capacity",
    "load_calibrated_twin",
    "run_twin",
    "trace_twin",
]
