"""Deterministic blockchain twin used by Part 1 calibration."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass

from spec2twin.spec import (
    PARAMETERS,
    Architecture,
    Violation,
    parameter_space,
)

Number = int | float
KPIValue = int | float | None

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


@dataclass(slots=True)
class _Runtime:
    pending: int = 0
    oracle_price: float = _ORACLE_INITIAL_PRICE
    last_timestamp: float = 0.0
    tx_total: int = 0
    gas_total: float = 0.0
    uncle_total: int = 0


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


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
        if not _is_number(value):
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


def _execute_tick(
    architecture: Architecture,
    theta: Mapping[str, Number],
    runtime: _Runtime,
    rng: random.Random,
) -> tuple[float, int]:
    base_latency = float(theta["network_latency_ms"])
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
    runtime.pending = min(int(theta["mempool_max_size"]), runtime.pending + demand)

    candidate = 0
    if "mev_pbs" in architecture.modules:
        candidate = max(0, int(round(runtime.pending * _BUILDER_EFFICIENCY)))

    block_interval = float(theta["block_interval_sec"])
    bytes_per_tx = int(theta["bytes_per_tx"])
    gas_per_tx = int(theta["gas_per_tx"])
    capacity_by_size = max(
        1,
        int((int(theta["block_size_bytes"]) - 90_000) / float(bytes_per_tx)),
    )
    capacity_by_gas = max(
        1,
        int(int(theta["block_gas_limit"]) / float(gas_per_tx)),
    )
    capacity = max(1, min(capacity_by_size, capacity_by_gas))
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

    interblock = rng.expovariate(1.0 / block_interval)
    runtime.last_timestamp += interblock
    runtime.pending = max(0, runtime.pending - executed)
    runtime.tx_total += executed
    runtime.gas_total += float(executed) * float(gas_per_tx)
    runtime.uncle_total += uncle_count
    return runtime.last_timestamp, uncle_count


def run_twin(
    architecture: Architecture,
    theta: Mapping[str, Number],
    *,
    horizon: int,
    seed: int,
) -> dict[str, KPIValue]:
    """Run a seeded twin and return the calibration KPI vector."""

    if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon <= 0:
        raise ValueError("horizon must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")

    bounds = parameter_space(architecture)
    violations = _validate_theta(bounds, theta)
    if violations:
        raise InvalidTheta(violations)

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


__all__ = ["InvalidTheta", "run_twin"]
