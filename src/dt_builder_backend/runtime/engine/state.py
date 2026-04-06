"""State model for unified orchestrator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from dt_builder_backend.catalog.execution_profiles import (
    DEFAULT_EXECUTION_PROFILE,
)


@dataclass
class OrchestratorState:
    """Mutable state shared across orchestrator nodes."""

    tick: int = 0
    max_ticks: int = 100
    seed: int = 0
    profile_name: str = DEFAULT_EXECUTION_PROFILE
    profile_metadata: Dict[str, Any] = field(default_factory=dict)
    config: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    runtime: Dict[str, Any] = field(default_factory=dict)
    block_history: List[Dict[str, Any]] = field(default_factory=list)
    tick_telemetry: List[Dict[str, Any]] = field(default_factory=list)
    policy_events: List[Dict[str, Any]] = field(default_factory=list)
    safety_events: List[Dict[str, Any]] = field(default_factory=list)
    invariant_violations: List[str] = field(default_factory=list)
    backend_name: str = "core"
    backend_metrics: Dict[str, Any] = field(default_factory=dict)
    simulation_completed: bool = False
    simulation_failed: bool = False
    failure_reason: Optional[str] = None

    def mark_failed(self, reason: str) -> None:
        self.simulation_failed = True
        self.failure_reason = reason
        self.simulation_completed = True

    def current_block(self) -> Optional[Dict[str, Any]]:
        if not self.block_history:
            return None
        return self.block_history[-1]
