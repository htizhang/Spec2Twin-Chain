"""Execution node."""

from __future__ import annotations

import math
import random
from typing import Any

from dt_builder_backend.runtime.handlers._utils import (
    _clamp,
    _profile_flag,
    _runtime_int,
    _runtime_signal_mean,
)
from dt_builder_backend.runtime.engine.state import OrchestratorState


def _to_float(value: Any, default: float) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return float(default)


def _core_execution_block(
    state: OrchestratorState,
    *,
    rng: random.Random | None,
    profile: Any,
    pending_txs: int,
    candidate_txs: int,
) -> dict[str, Any]:
    candidate = max(0, int(candidate_txs))
    pending = max(0, int(pending_txs))
    block_interval = max(
        0.1,
        _to_float(
            state.config.get(
                "block_interval_sec", state.config.get("consensus_interval_sec")
            ),
            12.0,
        ),
    )
    bytes_per_tx = max(1, int(state.config.get("bytes_per_tx", 260)))
    fee_per_tx = _to_float(state.config.get("fee_per_tx"), 10_000.0)
    gas_per_tx = max(1, int(state.config.get("gas_per_tx", 25_000)))
    block_size_bytes_limit = max(
        90_001,
        int(
            state.config.get(
                "block_size_bytes",
                int(_to_float(state.config.get("block_size_mb"), 1.0) * 1024 * 1024),
            )
        ),
    )
    block_gas_limit = max(1, int(state.config.get("block_gas_limit", 30_000_000)))
    capacity_by_size = max(
        1, int((block_size_bytes_limit - 90_000) / float(bytes_per_tx))
    )
    capacity_by_gas = max(1, int(block_gas_limit / float(gas_per_tx)))
    capacity = max(1, min(capacity_by_size, capacity_by_gas))

    demand_hint = max(
        1,
        int(
            round(
                _to_float(state.config.get("base_tx_per_tick"), float(max(pending, 1)))
                * max(1.0, block_interval / 12.0)
            )
        ),
    )
    overlay_queue_pressure = _clamp(
        _runtime_signal_mean(state, ("queue_pressure",), default=0.0),
        0.0,
        1.0,
    )
    overlay_hash_share = _clamp(
        _runtime_signal_mean(state, ("hash_power_share",), default=0.0),
        0.0,
        1.0,
    )
    overlay_gas_utilization = _clamp(
        _runtime_signal_mean(state, ("gas_usage_utilization_proxy",), default=1.0),
        0.25,
        1.5,
    )
    observed_tx_count = max(
        0,
        int(round(_runtime_signal_mean(state, ("transaction_count",), default=0.0))),
    )
    base = candidate if candidate > 0 else min(pending, demand_hint)
    if observed_tx_count > 0:
        base = max(base, observed_tx_count)

    tx_multiplier = _to_float(state.config.get("execution_tx_multiplier"), 1.0)
    tx_multiplier *= 1.0 + (0.6 * overlay_queue_pressure) + (0.25 * overlay_hash_share)
    tx_multiplier *= overlay_gas_utilization
    stochasticity = _to_float(getattr(profile, "stochasticity", 0.0), 0.0)
    jitter_amplitude = max(
        0.0,
        _to_float(state.config.get("execution_jitter"), 0.05) + stochasticity,
    )
    jitter = 1.0
    if rng is not None and jitter_amplitude > 0.0:
        jitter += rng.uniform(-jitter_amplitude, jitter_amplitude)

    executed = int(round(base * max(0.05, tx_multiplier) * max(0.05, jitter)))
    executed = max(0, min(executed, pending, capacity))

    total_fees = float(executed) * fee_per_tx
    total_gas = float(executed) * float(gas_per_tx)
    size_bytes = max(1000, int(executed * bytes_per_tx + 90_000))
    hash_share = _clamp(
        _runtime_signal_mean(state, ("hash_power_share",), default=0.0),
        0.0,
        1.0,
    )
    uncle_pressure = _clamp(
        _runtime_signal_mean(state, ("uncle_pressure",), default=0.0),
        0.0,
        1.0,
    )
    # `or 1.0` would falsy-collapse a real 0.0 stability into 1.0; use explicit
    # None handling so genuine maximum instability contributes to uncle pressure.
    _stability_raw = state.runtime.get("network_stability")
    _stability = float(_stability_raw) if _stability_raw is not None else 1.0
    network_instability = _clamp(1.0 - _stability, 0.0, 1.0)
    # PoW orphan/uncle rate ≈ 1 - exp(-propagation_delay / block_interval). With
    # `network_latency_ms` already in the LLM-authored parameter surface, derive
    # an orphan-rate estimate so realistic latency drives uncle production.
    network_latency_sec = max(
        0.0, _to_float(state.config.get("network_latency_ms"), 0.0) / 1000.0
    )
    orphan_estimate = 1.0 - math.exp(-network_latency_sec / max(0.1, block_interval))
    uncle_probability = _clamp(
        (0.5 * uncle_pressure) + (0.3 * network_instability) + orphan_estimate,
        0.0,
        1.0,
    )
    if rng is not None:
        # Stochastic draw: PoW competing-block races produce 0/1/2 uncles with
        # rapidly diminishing tail; keep the deterministic-replay path identical
        # to the prior round() so existing fixtures stay byte-stable.
        uncle_count = 0
        if rng.random() < uncle_probability:
            uncle_count = 1
            if rng.random() < uncle_probability * 0.4:
                uncle_count = 2
    else:
        uncle_count = int(
            round(min(2.0, (0.75 * uncle_pressure) + (0.5 * network_instability)))
        )
    stale_probability = _clamp(
        (0.08 * float(uncle_count)) + (0.12 * network_instability),
        0.0,
        1.0,
    )
    difficulty = max(
        1.0,
        _to_float(
            state.runtime.get("pow_difficulty", state.config.get("pow_difficulty")),
            1.0,
        ),
    )
    hash_rate = max(
        0.0,
        _to_float(
            state.runtime.get("pow_hash_rate", state.config.get("pow_hash_rate")),
            0.0,
        ),
    )
    block_reward = _to_float(state.config.get("block_reward"), 2.0)
    gas_limit = max(gas_per_tx, block_gas_limit)
    miner = "self" if hash_share >= 0.5 else "external"

    # PoW interblock times follow an exponential distribution with mean
    # block_interval (Poisson block production); accumulate timestamps under rng
    # so downstream percentile metrics see the heavy tail. The deterministic-
    # replay path (rng is None) preserves the prior `tick * block_interval` to
    # keep existing fixtures byte-stable.
    if rng is not None:
        last_timestamp = _to_float(state.runtime.get("last_block_timestamp"), 0.0)
        interblock = rng.expovariate(1.0 / max(0.1, block_interval))
        block_timestamp = last_timestamp + interblock
    else:
        block_timestamp = float(state.tick) * block_interval
    state.runtime["last_block_timestamp"] = block_timestamp

    return {
        "backend": state.backend_name,
        "engine": "core",
        "tick": state.tick,
        "block_timestamp": block_timestamp,
        "executed_transactions": executed,
        "transaction_count": executed,
        "size_bytes": size_bytes,
        "total_fees": total_fees,
        "total_gas_used": total_gas,
        "gas_used": total_gas,
        "gas_limit": gas_limit,
        "rewards": float(block_reward) + total_fees,
        "miner": miner,
        "uncle_count": uncle_count,
        "stale_probability": stale_probability,
        "difficulty": difficulty,
        "hash_rate": hash_rate,
        "uncles": [{"index": idx} for idx in range(uncle_count)],
    }


def run(
    state: OrchestratorState,
    *,
    rng: random.Random | None = None,
    backend: Any = None,
    profile: Any = None,
    **_: Any,
) -> OrchestratorState:
    _ = backend  # Compatibility: orchestrator no longer requires backend adapters.

    pending = _runtime_int(state, "pending_txs", 0)
    candidate = _runtime_int(state, "candidate_txs", 0)

    safety_veto = False
    if _profile_flag(profile, "enable_safety_veto", False) and rng is not None:
        veto_prob = float(state.config.get("safety_veto_prob", 0.04))
        safety_veto = rng.random() < max(0.0, min(1.0, veto_prob))
        if safety_veto:
            state.safety_events.append(
                {
                    "tick": state.tick,
                    "type": "pre_execute_veto",
                    "reason": "risk_threshold",
                }
            )

    can_execute = (
        bool(state.runtime.get("consensus_allows_block", True)) and not safety_veto
    )
    block_hash_rate = max(
        0.0,
        _to_float(
            state.runtime.get("pow_hash_rate", state.config.get("pow_hash_rate")),
            0.0,
        ),
    )
    block_difficulty = max(
        1.0,
        _to_float(
            state.runtime.get("pow_difficulty", state.config.get("pow_difficulty")),
            1.0,
        ),
    )
    if not can_execute:
        block = {
            "backend": state.backend_name,
            "tick": state.tick,
            "block_timestamp": float(state.tick),
            "executed_transactions": 0,
            "transaction_count": 0,
            "size_bytes": 90000,
            "total_fees": 0.0,
            "total_gas_used": 0.0,
            "gas_used": 0.0,
            "gas_limit": int(state.config.get("block_gas_limit", 30_000_000)),
            "rewards": 0.0,
            "miner": "external",
            "uncle_count": 0,
            "stale_probability": 0.0,
            "difficulty": block_difficulty,
            "hash_rate": block_hash_rate,
            "uncles": [],
            "skipped": True,
        }
    else:
        block = _core_execution_block(
            state,
            rng=rng,
            profile=profile,
            pending_txs=pending,
            candidate_txs=candidate,
        )

    executed = int(
        block.get("executed_transactions", block.get("transaction_count", 0))
    )
    state.runtime["pending_txs"] = max(0, pending - executed)
    state.runtime["last_executed_txs"] = executed
    state.runtime["last_block_size_bytes"] = int(block.get("size_bytes", 0))
    state.runtime["core_blocks"] = _runtime_int(state, "core_blocks", 0) + 1
    state.runtime["core_tx_total"] = _runtime_int(state, "core_tx_total", 0) + executed
    state.runtime["core_fees_total"] = float(
        state.runtime.get("core_fees_total", 0.0)
    ) + float(block.get("total_fees", 0.0) or 0.0)
    state.runtime["core_gas_total"] = float(
        state.runtime.get("core_gas_total", 0.0)
    ) + float(block.get("total_gas_used", 0.0) or 0.0)
    state.block_history.append(block)
    return state
