"""IBC node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    executed = int(state.runtime.get("last_executed_txs", 0))
    ratio = max(0.0, float(state.config.get("ibc_message_ratio", 0.05)))
    messages = int(round(executed * ratio))
    state.runtime["ibc_messages_sent"] = messages
    state.runtime["ibc_failures"] = int(
        round(
            messages
            * max(0.0, min(1.0, float(state.config.get("ibc_failure_rate", 0.01))))
        )
    )
    return state
