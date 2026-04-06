"""Programs node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    executed = int(state.runtime.get("last_executed_txs", 0))
    ratio = max(0.0, float(state.config.get("program_invocation_ratio", 0.25)))
    invocations = int(round(executed * ratio))
    state.runtime["program_invocations"] = invocations
    state.runtime["program_failures"] = int(
        round(
            invocations
            * max(0.0, min(1.0, float(state.config.get("program_failure_rate", 0.02))))
        )
    )
    return state
