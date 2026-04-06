"""DA/bridges node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.handlers._utils import _runtime_int
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    last_size = _runtime_int(state, "last_block_size_bytes", 0)
    posted = _runtime_int(state, "posted_da_bytes", 0) + last_size
    state.runtime["posted_da_bytes"] = posted
    return state
