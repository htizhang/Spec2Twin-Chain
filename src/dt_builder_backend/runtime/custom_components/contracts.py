"""Contracts for synthesized custom orchestrator components."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from dt_builder_backend.catalog.governance.safety import ComponentSafetyPolicy
from dt_builder_backend.interfaces import ComponentSpec, VerifierVerdict

if TYPE_CHECKING:  # pragma: no cover - type-checking only
    from dt_builder_backend.runtime.engine.state import OrchestratorState


NodeHandler = Callable[..., "OrchestratorState"]


@dataclass
class ComponentValidationReport:
    """Validation results for a synthesized handler."""

    component_name: str
    runtime_prefix: str
    valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    static_checks: Dict[str, bool] = field(default_factory=dict)
    dynamic_checks: Dict[str, bool] = field(default_factory=dict)


@dataclass
class ComponentValidationOutcome:
    """Validation report plus compiled handler when valid."""

    report: ComponentValidationReport
    handler: Optional[NodeHandler] = None


@dataclass
class CustomComponentSpec:
    """Runtime registration payload for a validated custom component."""

    name: str
    runtime_prefix: str
    source_code: str
    handler: NodeHandler
    insert_after: str = "execution"
    mode: str = "overlay"
    replaces: str | None = None
    allowed_state_reads: tuple[str, ...] = field(default_factory=tuple)
    allowed_state_writes: tuple[str, ...] = field(default_factory=tuple)
    required_runtime_keys: tuple[str, ...] = field(default_factory=tuple)
    provided_runtime_keys: tuple[str, ...] = field(default_factory=tuple)
    produced_block_schema: str | None = None
    component_spec: Optional[ComponentSpec] = None
    verifier_verdict: Optional[VerifierVerdict] = None
    validation_report: Optional[ComponentValidationReport] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_registry_row(self) -> Dict[str, Any]:
        """Return a serializable registry row for runtime inspection/reporting."""
        return {
            "name": self.name,
            "runtime_prefix": self.runtime_prefix,
            "insert_after": self.insert_after,
            "mode": self.mode,
            "replaces": self.replaces,
            "allowed_state_reads": list(self.allowed_state_reads),
            "allowed_state_writes": list(self.allowed_state_writes),
            "required_runtime_keys": list(self.required_runtime_keys),
            "provided_runtime_keys": list(self.provided_runtime_keys),
            "metadata": dict(self.metadata),
        }
