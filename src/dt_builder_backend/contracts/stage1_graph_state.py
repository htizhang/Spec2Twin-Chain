"""Runtime state contract for skeleton-design workflow graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.interfaces import WorkerClient


@dataclass
class Stage1GraphState:
    """Mutable state shared across skeleton-design workflow steps."""

    context: Dict[str, Any]
    worker_client: Optional[WorkerClient] = None
    use_llm: bool = False
    strict_mode: bool = False
    max_retries: int = 1
    perceptions: Dict[str, Any] = field(default_factory=dict)
    design_spec: Optional[DesignSpec] = None
    design_extras: Dict[str, Any] = field(default_factory=dict)
    safety_decision: Dict[str, Any] = field(default_factory=dict)
    design_attempts: int = 0
    safety_attempts: int = 0
    warnings: List[str] = field(default_factory=list)
    llm_journal: List[Dict[str, Any]] = field(default_factory=list)


__all__ = ["Stage1GraphState"]
