"""Execution profile definitions and resolver."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict

from dt_builder_backend.catalog.execution_profiles import (
    PRODUCTION_REALISTIC_PROFILE,
    canonical_execution_profile,
)

from .deterministic_opt import DeterministicOptProfile
from .production_realistic import ProductionRealisticProfile


def resolve_execution_profile(name: str | None) -> Any:
    """Resolve profile object by name/alias."""
    canonical = canonical_execution_profile(name)
    if canonical == PRODUCTION_REALISTIC_PROFILE:
        return ProductionRealisticProfile()
    return DeterministicOptProfile()


def profile_metadata(name: str | None) -> Dict[str, Any]:
    """Return profile as dictionary metadata."""
    profile = resolve_execution_profile(name)
    return dict(asdict(profile))


__all__ = [
    "DeterministicOptProfile",
    "ProductionRealisticProfile",
    "resolve_execution_profile",
    "profile_metadata",
]
