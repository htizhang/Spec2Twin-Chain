"""Iteration record models and accessors for Stage-2."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping


@dataclass
class LoopIterationRecord:
    """Single design-loop iteration result."""

    index: int
    best_objectives: Dict[str, float] = field(default_factory=dict)
    best_configuration: Dict[str, Any] = field(default_factory=dict)
    constraints_satisfied: bool = True
    artifacts: Dict[str, Any] = field(default_factory=dict)

    def _artifact_section(self, name: str) -> Dict[str, Any]:
        payload = self.artifacts.get(name, {})
        if isinstance(payload, Mapping):
            return dict(payload)
        return {}

    @property
    def optimization_input(self) -> Dict[str, Any]:
        return self._artifact_section("optimization_input")

    @property
    def optimization_output(self) -> Dict[str, Any]:
        return self._artifact_section("optimization_output")

    @property
    def feedback_payload(self) -> Dict[str, Any]:
        return self._artifact_section("feedback")

    @property
    def redesign_output(self) -> Dict[str, Any]:
        return self._artifact_section("redesign_output")

    @property
    def package_revision_output(self) -> Dict[str, Any]:
        return self._artifact_section("package_revision_output")


@dataclass
class LoopResult:
    """Aggregate Stage-2 design loop result."""

    iterations: List[LoopIterationRecord] = field(default_factory=list)
    best_iteration_index: int | None = None
    best_objectives: Dict[str, float] = field(default_factory=dict)
    best_configuration: Dict[str, Any] = field(default_factory=dict)
    summary: Dict[str, Any] = field(default_factory=dict)
