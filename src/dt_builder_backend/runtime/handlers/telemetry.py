"""Telemetry node."""

from __future__ import annotations

from typing import Any, Dict

from dt_builder_backend.runtime.handlers._utils import _runtime_int
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    snapshot: Dict[str, Any] = {
        "tick": state.tick,
        "pending_txs": _runtime_int(state, "pending_txs", 0),
        "executed_txs": _runtime_int(state, "last_executed_txs", 0),
        "network_latency_ms": state.runtime.get("network_latency_ms"),
        "mempool_utilization": state.runtime.get("mempool_utilization"),
        "builder_efficiency": state.runtime.get("builder_efficiency"),
    }
    state.tick_telemetry.append(snapshot)
    return state
