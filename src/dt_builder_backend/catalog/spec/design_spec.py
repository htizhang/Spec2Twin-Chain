"""
Design specification for LLM-driven DT construction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from dt_builder_backend.catalog.components import (
    known_components,
    normalize_enabled_modules,
)
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE


@dataclass
class DesignSpec:
    """Structured design spec emitted by the LLM design loop."""

    enabled_modules: List[str] = field(default_factory=list)
    parameter_bounds: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    objectives: Dict[str, float] = field(default_factory=dict)
    constraints: List[Dict[str, Any]] = field(default_factory=list)
    discrete_choices: List[Dict[str, Any]] = field(default_factory=list)
    component_overrides: Dict[str, Any] = field(default_factory=dict)
    interaction_template: Optional[str] = None

    def normalize(self) -> "DesignSpec":
        self.enabled_modules = normalize_enabled_modules(self.enabled_modules)
        self.parameter_bounds = _normalize_parameter_bounds(self.parameter_bounds)
        self.objectives = {str(k): float(v) for k, v in self.objectives.items()}
        self.constraints = list(self.constraints)
        self.discrete_choices = list(self.discrete_choices)
        self.component_overrides = dict(self.component_overrides)
        return self

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled_modules": list(self.enabled_modules),
            "parameter_bounds": {
                key: [bounds[0], bounds[1]]
                for key, bounds in self.parameter_bounds.items()
            },
            "objectives": dict(self.objectives),
            "constraints": list(self.constraints),
            "discrete_choices": list(self.discrete_choices),
            "component_overrides": dict(self.component_overrides),
            "interaction_template": self.interaction_template,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DesignSpec":
        spec = cls(
            enabled_modules=list(data.get("enabled_modules", [])),
            parameter_bounds=_normalize_parameter_bounds(
                data.get("parameter_bounds", {})
            ),
            objectives=dict(data.get("objectives", {})),
            constraints=list(data.get("constraints", [])),
            discrete_choices=list(data.get("discrete_choices", [])),
            component_overrides=dict(data.get("component_overrides", {})),
            interaction_template=data.get("interaction_template"),
        )
        return spec.normalize()

    @staticmethod
    def default_for_model(model: str) -> "DesignSpec":
        model_lower = model.lower()
        if model_lower == "bitcoin":
            enabled = [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "fee_market",
                "agents",
            ]
        elif model_lower == "ethereum":
            enabled = [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "fee_market",
                "mev_pbs",
                "agents",
            ]
        else:
            enabled = [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "fee_market",
                "agents",
            ]

        return DesignSpec(
            enabled_modules=enabled,
            parameter_bounds={},
            objectives={"blocksim_fit_error": 1.0},
            constraints=[],
            discrete_choices=[],
            component_overrides={},
            interaction_template=DEFAULT_INTERACTION_TEMPLATE,
        ).normalize()

    def validate_components(self) -> List[str]:
        """Validate that enabled modules map to known components."""
        errors: List[str] = []
        known = set(known_components())
        for component in self.enabled_modules:
            if component not in known:
                errors.append(f"Unknown component in enabled_modules: {component}")
        return errors


def _normalize_parameter_bounds(
    bounds: Dict[str, Any],
) -> Dict[str, Tuple[float, float]]:
    normalized: Dict[str, Tuple[float, float]] = {}
    for key, value in bounds.items():
        if isinstance(value, (list, tuple)) and len(value) == 2:
            try:
                low = float(value[0])
                high = float(value[1])
                normalized[str(key)] = (low, high)
            except (TypeError, ValueError):
                continue
    return normalized
