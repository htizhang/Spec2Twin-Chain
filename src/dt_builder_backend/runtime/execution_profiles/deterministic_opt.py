"""Deterministic optimization execution profile."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from dt_builder_backend.catalog.execution_profiles import (
    DETERMINISTIC_OPT_PROFILE,
)


@dataclass(frozen=True)
class DeterministicOptProfile:
    """Profile flags for deterministic optimization runs."""

    name: str = DETERMINISTIC_OPT_PROFILE
    enable_llm_nodes: bool = False
    enable_safety_veto: bool = False
    enable_policy_mutation: bool = False
    fixed_seed_required: bool = True
    stochasticity: float = 0.0

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "execution_profile": self.name,
            "enable_llm_nodes": self.enable_llm_nodes,
            "enable_safety_veto": self.enable_safety_veto,
            "enable_policy_mutation": self.enable_policy_mutation,
            "fixed_seed_required": self.fixed_seed_required,
            "stochasticity": self.stochasticity,
        }
