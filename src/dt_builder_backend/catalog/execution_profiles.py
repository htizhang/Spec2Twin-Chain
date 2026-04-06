"""Canonical execution-profile registry defaults and alias mapping."""

from __future__ import annotations

from typing import Final, Mapping

DETERMINISTIC_OPT_PROFILE: Final[str] = "deterministic_opt"
PRODUCTION_REALISTIC_PROFILE: Final[str] = "production_realistic"
DEFAULT_EXECUTION_PROFILE: Final[str] = DETERMINISTIC_OPT_PROFILE
EXECUTION_PROFILE_ALIASES: Final[Mapping[str, str]] = {
    DETERMINISTIC_OPT_PROFILE: DETERMINISTIC_OPT_PROFILE,
    "deterministic": DETERMINISTIC_OPT_PROFILE,
    "opt": DETERMINISTIC_OPT_PROFILE,
    PRODUCTION_REALISTIC_PROFILE: PRODUCTION_REALISTIC_PROFILE,
    "production": PRODUCTION_REALISTIC_PROFILE,
    "realistic": PRODUCTION_REALISTIC_PROFILE,
    "full": PRODUCTION_REALISTIC_PROFILE,
}


def canonical_execution_profile(name: str | None) -> str:
    """Return canonical execution-profile key from alias input."""
    normalized = (name or DEFAULT_EXECUTION_PROFILE).strip().lower()
    return EXECUTION_PROFILE_ALIASES.get(normalized, DEFAULT_EXECUTION_PROFILE)
