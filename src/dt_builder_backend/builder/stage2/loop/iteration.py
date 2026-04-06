"""Iteration record models for Stage-2."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class LoopIterationRecord:
    """Single design-loop iteration result."""

    index: int
    best_objectives: Dict[str, float] = field(default_factory=dict)
    best_configuration: Dict[str, Any] = field(default_factory=dict)
    constraints_satisfied: bool = True
    artifacts: Dict[str, Any] = field(default_factory=dict)


@dataclass
class LoopResult:
    """Aggregate Stage-2 design loop result."""

    iterations: List[LoopIterationRecord] = field(default_factory=list)
    best_iteration_index: int | None = None
    best_objectives: Dict[str, float] = field(default_factory=dict)
    best_configuration: Dict[str, Any] = field(default_factory=dict)
    summary: Dict[str, Any] = field(default_factory=dict)
