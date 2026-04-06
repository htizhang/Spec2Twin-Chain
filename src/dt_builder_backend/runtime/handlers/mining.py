"""Mining node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.handlers._utils import _clamp, _runtime_signal_mean
from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    hash_rate = float(state.config.get("pow_hash_rate", 100.0))
    difficulty = max(1.0, float(state.config.get("pow_difficulty", 1.0)))
    overlay_hash_share = _clamp(
        _runtime_signal_mean(state, ("hash_power_share",), default=0.0),
        0.0,
        1.0,
    )
    overlay_uncle_pressure = _clamp(
        _runtime_signal_mean(state, ("uncle_pressure",), default=0.0),
        0.0,
        1.0,
    )
    overlay_queue_pressure = _clamp(
        _runtime_signal_mean(state, ("queue_pressure",), default=0.0),
        0.0,
        1.0,
    )
    hash_rate *= 1.0 + (0.5 * overlay_hash_share)
    difficulty *= 1.0 + (0.35 * overlay_uncle_pressure) + (0.1 * overlay_queue_pressure)
    state.runtime["pow_hash_rate"] = max(0.0, hash_rate)
    state.runtime["pow_difficulty"] = difficulty

    if bool(state.runtime.get("consensus_allows_block", True)):
        state.runtime["mined_blocks"] = int(state.runtime.get("mined_blocks", 0)) + 1
    return state
