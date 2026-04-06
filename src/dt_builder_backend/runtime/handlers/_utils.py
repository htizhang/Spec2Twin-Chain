"""Shared node helpers."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def _runtime_float(state: OrchestratorState, key: str, default: float) -> float:
    value = state.runtime.get(key, default)
    if isinstance(value, (int, float)):
        return float(value)
    return float(default)


def _runtime_int(state: OrchestratorState, key: str, default: int) -> int:
    value = state.runtime.get(key, default)
    if isinstance(value, (int, float)):
        return int(value)
    return int(default)


def _profile_flag(profile: Any, key: str, default: bool = False) -> bool:
    value = getattr(profile, key, default)
    return bool(value)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def _runtime_signal_mean(
    state: OrchestratorState,
    suffixes: tuple[str, ...],
    *,
    default: float = 0.0,
) -> float:
    values: list[float] = []
    for key, raw_value in state.runtime.items():
        if not isinstance(raw_value, (int, float)):
            continue
        lowered = str(key).strip().lower()
        if any(lowered.endswith(suffix.lower()) for suffix in suffixes):
            values.append(float(raw_value))
    if not values:
        return float(default)
    return sum(values) / float(len(values))
