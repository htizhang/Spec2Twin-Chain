"""Decision node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    if state.simulation_failed:
        state.simulation_completed = True
        return state
    if state.tick >= state.max_ticks:
        state.simulation_completed = True
    return state
