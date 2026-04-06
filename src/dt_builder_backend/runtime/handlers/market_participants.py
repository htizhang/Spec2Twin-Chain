"""Market participants behavior node."""

from __future__ import annotations

import random
from typing import Any

from dt_builder_backend.runtime.handlers._utils import _profile_flag, _runtime_float
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(
    state: OrchestratorState,
    *,
    rng: random.Random | None = None,
    profile: Any = None,
    **_: Any,
) -> OrchestratorState:
    base_tx = int(state.config.get("base_tx_per_tick", 8))
    oracle_pressure = _runtime_float(state, "oracle_pressure", 1.0)
    policy_multiplier = 1.0
    if rng is not None and _profile_flag(profile, "enable_llm_nodes", False):
        policy_multiplier += rng.uniform(-0.05, 0.15)
    demand = max(1, int(round(base_tx * oracle_pressure * policy_multiplier)))

    state.runtime["tx_demand"] = demand
    state.runtime["agent_count"] = int(state.config.get("agent_count", 100))
    if _profile_flag(profile, "enable_policy_mutation", False):
        state.policy_events.append(
            {
                "tick": state.tick,
                "type": "policy_adjustment",
                "demand": demand,
            }
        )
    return state
