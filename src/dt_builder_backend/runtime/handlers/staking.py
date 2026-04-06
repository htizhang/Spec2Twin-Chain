"""Staking node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    inflow = float(state.config.get("staking_inflow_per_tick", 1.0))
    outflow = float(state.config.get("staking_outflow_per_tick", 0.2))
    total = float(state.runtime.get("staking_total", 0.0))
    total = max(0.0, total + max(0.0, inflow) - max(0.0, outflow))

    state.runtime["staking_total"] = total
    state.runtime["validator_count"] = int(
        state.config.get("validator_count", state.runtime.get("validator_count", 100))
    )
    return state
