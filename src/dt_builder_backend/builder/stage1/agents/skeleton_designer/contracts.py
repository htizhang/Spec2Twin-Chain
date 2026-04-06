"""Typed output contracts for skeleton-designer role."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from dt_builder_backend.catalog.components import (
    known_components,
    normalize_enabled_modules,
)
from dt_builder_backend.catalog.spec.design_spec import DesignSpec


def _as_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _as_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, list) else []


def _to_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass
class DesignOutput:
    """Validated envelope for skeleton-design payload."""

    enabled_modules: List[str] = field(default_factory=list)
    parameter_bounds: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    objectives: Dict[str, float] = field(default_factory=dict)
    constraints: List[Dict[str, Any]] = field(default_factory=list)
    discrete_choices: List[Dict[str, Any]] = field(default_factory=list)
    component_overrides: Dict[str, Any] = field(default_factory=dict)
    interaction_template: Optional[str] = None
    architecture_candidates: List[Dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "DesignOutput":
        bounds: Dict[str, Tuple[float, float]] = {}
        for key, value in _as_dict(payload.get("parameter_bounds")).items():
            if isinstance(value, (list, tuple)) and len(value) == 2:
                low = _to_float(value[0])
                high = _to_float(value[1])
                if low is None or high is None:
                    continue
                bounds[str(key)] = (low, high)

        objectives: Dict[str, float] = {}
        for key, value in _as_dict(payload.get("objectives")).items():
            numeric = _to_float(value)
            if numeric is None:
                continue
            objectives[str(key)] = numeric

        return cls(
            enabled_modules=[
                str(item)
                for item in _as_list(payload.get("enabled_modules"))
                if str(item)
            ],
            parameter_bounds=bounds,
            objectives=objectives,
            constraints=[
                dict(item)
                for item in _as_list(payload.get("constraints"))
                if isinstance(item, Mapping)
            ],
            discrete_choices=[
                dict(item)
                for item in _as_list(payload.get("discrete_choices"))
                if isinstance(item, Mapping)
            ],
            component_overrides=_as_dict(payload.get("component_overrides")),
            interaction_template=(
                str(payload.get("interaction_template"))
                if payload.get("interaction_template") is not None
                else None
            ),
            architecture_candidates=[
                dict(item)
                for item in _as_list(payload.get("architecture_candidates"))
                if isinstance(item, Mapping)
            ],
        )

    def validation_errors(self) -> List[str]:
        errors: List[str] = []
        if not self.enabled_modules:
            errors.append("DesignOutput.enabled_modules must not be empty.")
        else:
            known = set(known_components())
            unknown = set(normalize_enabled_modules(self.enabled_modules)) - known
            if unknown:
                errors.append(
                    f"DesignOutput.enabled_modules has unknown modules: {sorted(unknown)}"
                )

        if not self.objectives:
            errors.append("DesignOutput.objectives must not be empty.")

        for key, bounds in self.parameter_bounds.items():
            if bounds[0] > bounds[1]:
                errors.append(
                    f"DesignOutput.parameter_bounds invalid for {key}: min > max"
                )
        return errors

    def validate(self) -> None:
        errors = self.validation_errors()
        if errors:
            raise ValueError("; ".join(errors))

    def to_design_spec(self) -> DesignSpec:
        return DesignSpec(
            enabled_modules=list(self.enabled_modules),
            parameter_bounds=dict(self.parameter_bounds),
            objectives=dict(self.objectives),
            constraints=list(self.constraints),
            discrete_choices=list(self.discrete_choices),
            component_overrides=dict(self.component_overrides),
            interaction_template=self.interaction_template,
        ).normalize()


__all__ = ["DesignOutput"]
