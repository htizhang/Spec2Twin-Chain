"""State-commit node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.handlers._utils import _runtime_int
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    committed_blocks = _runtime_int(state, "committed_blocks", 0)
    state.runtime["committed_blocks"] = committed_blocks + 1
    state.runtime["state_root"] = (
        f"state_{state.tick:06d}_{state.runtime['committed_blocks']:06d}"
    )
    return state
