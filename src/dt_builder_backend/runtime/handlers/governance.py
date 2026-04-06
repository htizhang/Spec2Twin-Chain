"""Governance node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    cadence = max(1, int(state.config.get("governance_proposal_cadence_ticks", 20)))
    proposals = int(state.runtime.get("governance_proposals", 0))
    if state.tick % cadence == 0:
        proposals += 1

    state.runtime["governance_proposals"] = proposals
    state.runtime["governance_participation"] = float(
        state.config.get("governance_participation_rate", 0.6)
    )
    return state
