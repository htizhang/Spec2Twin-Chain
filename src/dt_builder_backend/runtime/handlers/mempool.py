"""Mempool node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.handlers._utils import (
    _clamp,
    _runtime_int,
    _runtime_signal_mean,
)
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    pending = _runtime_int(state, "pending_txs", 0)
    demand = _runtime_int(state, "tx_demand", 1)
    max_size = int(state.config.get("mempool_max_size", 10000))
    overlay_queue_pressure = _clamp(
        _runtime_signal_mean(state, ("queue_pressure",), default=0.0),
        0.0,
        1.0,
    )
    observed_tx_count = max(
        0,
        int(round(_runtime_signal_mean(state, ("transaction_count",), default=0.0))),
    )
    if observed_tx_count > 0:
        demand = max(demand, observed_tx_count)
    demand = max(1, int(round(float(demand) * (1.0 + 0.5 * overlay_queue_pressure))))

    pending = min(max_size, pending + demand)
    state.runtime["pending_txs"] = pending
    state.runtime["mempool_utilization"] = min(1.0, float(pending) / float(max_size))
    return state
