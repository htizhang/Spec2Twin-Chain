"""Invariant checks node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.handlers._utils import _runtime_int
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    pending = _runtime_int(state, "pending_txs", 0)
    if pending < 0:
        state.invariant_violations.append("pending_txs_negative")
        state.mark_failed("pending_txs_negative")
        return state

    block = state.current_block()
    if block is not None:
        executed = int(
            block.get("executed_transactions", block.get("transaction_count", 0))
        )
        if executed < 0:
            state.invariant_violations.append("executed_transactions_negative")
            state.mark_failed("executed_transactions_negative")
            return state
    return state
