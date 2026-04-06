"""Network node."""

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
    base_latency = float(state.config.get("network_latency_ms", 120.0))
    jitter = 0.0
    if rng is not None:
        jitter_scale = (
            1.0 if _profile_flag(profile, "enable_policy_mutation", False) else 0.2
        )
        jitter = rng.uniform(-5.0, 5.0) * jitter_scale
    state.runtime["network_latency_ms"] = max(1.0, base_latency + jitter)

    partition_prob = float(state.config.get("network_partition_prob", 0.0))
    state.runtime["network_partition"] = bool(
        rng is not None and rng.random() < max(0.0, partition_prob)
    )
    state.runtime["network_stability"] = max(
        0.0,
        min(
            1.0,
            1.0 - (_runtime_float(state, "network_latency_ms", 120.0) / 2000.0),
        ),
    )
    return state
