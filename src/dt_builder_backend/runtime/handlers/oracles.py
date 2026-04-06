"""Oracle node."""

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
    price = _runtime_float(
        state, "oracle_price", float(state.config.get("initial_oracle_price", 100.0))
    )
    drift = 0.0
    if rng is not None:
        if _profile_flag(profile, "enable_policy_mutation", False):
            drift = rng.uniform(-1.5, 1.5)
        else:
            drift = rng.uniform(-0.2, 0.2)
    price = max(0.1, price + drift)
    state.runtime["oracle_price"] = price
    state.runtime["oracle_pressure"] = max(
        0.5, min(1.5, price / float(state.config.get("initial_oracle_price", 100.0)))
    )
    return state
