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
        "mev_captured_value": state.runtime.get("mev_captured_value"),
        "mev_capture_rate": state.runtime.get("mev_capture_rate"),
        "mev_reward_delta": state.runtime.get("mev_reward_delta"),
        "mev_bundle_conflicts_seen": state.runtime.get("mev_bundle_conflicts_seen"),
        "mev_bundle_conflicts_resolved": state.runtime.get(
            "mev_bundle_conflicts_resolved"
        ),
        "mev_invalid_conflict_count": state.runtime.get("mev_invalid_conflict_count"),
        "mev_risk_cap_breaches": state.runtime.get("mev_risk_cap_breaches"),
        "mev_wall_clock_ms": state.runtime.get("mev_wall_clock_ms"),
        "mev_timeout_used": state.runtime.get("mev_timeout_used"),
        "mev_valid_block": state.runtime.get("mev_valid_block"),
    }
    state.tick_telemetry.append(snapshot)
    return state
