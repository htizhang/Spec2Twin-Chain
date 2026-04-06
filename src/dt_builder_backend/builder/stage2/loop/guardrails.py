"""Guardrail hooks for Stage-2."""

from __future__ import annotations

from typing import Any, Dict, Mapping


def _clamp(value: Any, low: float, high: float) -> Any:
    if not isinstance(value, (int, float)):
        return value
    return min(max(float(value), low), high)


def apply_design_guardrails(
    config_patch: Dict[str, Any],
    *,
    parameter_bounds: Mapping[str, tuple[float, float]] | None = None,
) -> Dict[str, Any]:
    """Apply simple bounds guardrails to config patch."""
    sanitized = dict(config_patch or {})
    if not parameter_bounds:
        return sanitized

    components = sanitized.get("components")
    if not isinstance(components, dict):
        return sanitized

    for dotted_key, bounds in parameter_bounds.items():
        if not isinstance(bounds, tuple) or len(bounds) != 2:
            continue
        if not dotted_key:
            continue
        segments = dotted_key.split(".")
        cursor: Any = components
        for segment in segments[:-1]:
            if not isinstance(cursor, dict) or segment not in cursor:
                cursor = None
                break
            cursor = cursor.get(segment)
        if not isinstance(cursor, dict):
            continue
        leaf = segments[-1]
        if leaf in cursor:
            cursor[leaf] = _clamp(cursor[leaf], float(bounds[0]), float(bounds[1]))

    return sanitized
