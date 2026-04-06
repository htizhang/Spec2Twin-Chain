"""MEV/PBS node."""

from __future__ import annotations

import random
from typing import Any

from dt_builder_backend.runtime.handlers._utils import _profile_flag, _runtime_int
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(
    state: OrchestratorState,
    *,
    rng: random.Random | None = None,
    profile: Any = None,
    **_: Any,
) -> OrchestratorState:
    pending = _runtime_int(state, "pending_txs", 0)
    efficiency = float(state.config.get("builder_efficiency", 0.9))
    if rng is not None and _profile_flag(profile, "enable_policy_mutation", False):
        efficiency += rng.uniform(-0.05, 0.05)
    efficiency = max(0.1, min(1.2, efficiency))
    candidate = max(0, int(round(pending * efficiency)))
    state.runtime["candidate_txs"] = candidate
    state.runtime["builder_efficiency"] = efficiency
    return state
