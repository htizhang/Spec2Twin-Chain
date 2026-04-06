"""Production-realistic execution profile."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from dt_builder_backend.catalog.execution_profiles import (
    PRODUCTION_REALISTIC_PROFILE,
)


@dataclass(frozen=True)
class ProductionRealisticProfile:
    """Profile flags for production-like simulation runs."""

    name: str = PRODUCTION_REALISTIC_PROFILE
    enable_llm_nodes: bool = True
    enable_safety_veto: bool = True
    enable_policy_mutation: bool = True
    fixed_seed_required: bool = False
    stochasticity: float = 0.2

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "execution_profile": self.name,
            "enable_llm_nodes": self.enable_llm_nodes,
            "enable_safety_veto": self.enable_safety_veto,
            "enable_policy_mutation": self.enable_policy_mutation,
            "fixed_seed_required": self.fixed_seed_required,
            "stochasticity": self.stochasticity,
        }
