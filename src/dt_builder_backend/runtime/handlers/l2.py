"""L2 node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    executed = int(state.runtime.get("last_executed_txs", 0))
    batch_size = max(1, int(state.config.get("l2_batch_size", 100)))
    batches = (executed + batch_size - 1) // batch_size
    posted = int(state.runtime.get("posted_da_bytes", 0))

    state.runtime["l2_batches"] = batches
    state.runtime["l2_posted_bytes"] = posted
    state.runtime["l2_backlog"] = max(
        0, int(state.runtime.get("pending_txs", 0)) - executed
    )
    return state
