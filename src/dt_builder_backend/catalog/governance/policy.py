"""Governance policy helpers."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping


def apply_module_policy(
    config: Dict[str, Any],
    *,
    enabled_modules: Iterable[str],
    disabled_modules: Iterable[str],
) -> None:
    """Apply module enable/disable policy to a config payload."""
    modules = config.setdefault("modules", {})
    for module in enabled_modules:
        modules[str(module)] = {"enabled": True}
    for module in disabled_modules:
        modules[str(module)] = {"enabled": False}


def build_profile_metadata(profile: Mapping[str, Any]) -> Dict[str, Any]:
    """Build normalized profile metadata block."""
    enabled = list(profile.get("enabled_modules", []) or [])
    disabled = list(profile.get("disabled_modules", []) or [])
    return {
        "profile_name": profile.get("profile_name"),
        "description": profile.get("description"),
        "compatibility_version": profile.get("compatibility_version"),
        "enabled_modules": enabled,
        "disabled_modules": disabled,
    }
