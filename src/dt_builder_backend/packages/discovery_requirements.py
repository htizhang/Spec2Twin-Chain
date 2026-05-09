"""Helpers for keeping discovery diagnostics out of runtime requirements."""

from __future__ import annotations

from typing import Any, Mapping

DISCOVERY_DIAGNOSTIC_KEYS = frozenset(
    {
        "parameter_surface_discovery_enabled",
        "discovery_mode",
        "parameter_surface_discovery_report",
        "parameter_surface_discovery_warnings",
        "parameter_surface_discovery_hash",
        "consumed_parameter_surface_discovery_hash",
    }
)
DISCOVERY_RUNTIME_REQUIREMENT_KEYS = DISCOVERY_DIAGNOSTIC_KEYS


def runtime_safe_requirements(
    requirements: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Remove discovery diagnostics before runtime/optimizer handoff."""
    return {
        str(key): value
        for key, value in dict(requirements or {}).items()
        if str(key) not in DISCOVERY_RUNTIME_REQUIREMENT_KEYS
    }


__all__ = [
    "DISCOVERY_DIAGNOSTIC_KEYS",
    "DISCOVERY_RUNTIME_REQUIREMENT_KEYS",
    "runtime_safe_requirements",
]
