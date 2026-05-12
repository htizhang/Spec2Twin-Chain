"""Shared numeric parameter-bound helpers for methodology runtime surfaces."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def numeric_bound_pair(value: Any) -> list[float] | None:
    """Normalize a two-value numeric bound pair, rejecting non-optimizer bounds."""
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return None
    values = list(value)
    if len(values) != 2:
        return None
    if isinstance(values[0], bool) or isinstance(values[1], bool):
        return None
    if not isinstance(values[0], (int, float)) or not isinstance(
        values[1], (int, float)
    ):
        return None
    low = float(values[0])
    high = float(values[1])
    return [low, high] if low <= high else [high, low]


def numeric_parameter_bounds_from_requirements(
    requirements: Mapping[str, Any],
) -> dict[str, Any]:
    """Project optimizer-visible numeric bounds from a requirements mapping."""
    bounds = {
        str(key): pair
        for key, value in sorted(
            dict(requirements.get("parameter_bounds", {}) or {}).items()
        )
        if (pair := numeric_bound_pair(value)) is not None
    }
    return {"parameter_bounds": bounds} if bounds else {}


__all__ = ["numeric_bound_pair", "numeric_parameter_bounds_from_requirements"]
