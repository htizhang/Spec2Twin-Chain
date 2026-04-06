"""Canonical synthesis contracts shared by engine and worker layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

_CONFIDENCE_ALIASES = {
    "high": 0.9,
    "medium": 0.6,
    "low": 0.3,
}


@dataclass(frozen=True)
class ComponentSpec:
    """Bounded specification for a synthesized runtime component."""

    name: str
    description: str
    insert_after: str = "execution"
    runtime_prefix: str | None = None
    reads: Sequence[str] = field(default_factory=tuple)
    writes: Sequence[str] = field(default_factory=tuple)
    parameters: Mapping[str, Any] = field(default_factory=dict)
    telemetry: Sequence[str] = field(default_factory=tuple)
    invariants: Sequence[str] = field(default_factory=tuple)
    calibration_targets: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    mode: str = "overlay"
    replaces: str | None = None
    allowed_state_reads: Sequence[str] = field(default_factory=tuple)
    allowed_state_writes: Sequence[str] = field(default_factory=tuple)
    required_runtime_keys: Sequence[str] = field(default_factory=tuple)
    provided_runtime_keys: Sequence[str] = field(default_factory=tuple)
    produced_block_schema: str | None = None


@dataclass(frozen=True)
class ExperimentPack:
    """Structured experiment definition for synthesis and evaluation."""

    experiment_id: str
    title: str
    protocol_target: str
    objectives: Mapping[str, Any] = field(default_factory=dict)
    benchmark_sources: Sequence[str] = field(default_factory=tuple)
    required_components: Sequence[str] = field(default_factory=tuple)
    required_telemetry: Sequence[str] = field(default_factory=tuple)
    invariants: Sequence[str] = field(default_factory=tuple)
    acceptance_criteria: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkerRequest:
    """App-controlled worker invocation request.

    `bundle_paths` are host filesystem bundle roots for out-of-process worker
    delivery. They are not engine-owned API payloads or compiled package
    artifacts.
    """

    worker: str
    prompt: str
    task_id: str
    cwd: str | None = None
    timeout_seconds: int = 900
    session_id: str | None = None
    bundle_manifest_path: str | None = None
    bundle_paths: Sequence[str] = field(default_factory=tuple)
    stream: bool = False
    resume_session: bool = False
    task_kind: str | None = None
    output_schema: Mapping[str, Any] = field(default_factory=dict)
    output_contract_name: str | None = None
    require_session_id_on_success: bool = False
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkerResponse:
    """Structured worker response payload."""

    worker: str
    text: str
    success: bool
    session_id: str | None = None
    raw_stdout: str = ""
    raw_stderr: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VerifierVerdict:
    """Structured verifier verdict for synthesis loops."""

    verdict: str
    confidence: float = 0.0
    required_fixes: Sequence[str] = field(default_factory=tuple)
    citation_issues: Sequence[str] = field(default_factory=tuple)
    unsupported_claims: Sequence[str] = field(default_factory=tuple)
    strengths: Sequence[str] = field(default_factory=tuple)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RunManifest:
    """Audit manifest for worker-assisted synthesis runs."""

    task_id: str
    isolation_mode: str
    skill_delivery_mode: str
    bundle_checksums: Mapping[str, str] = field(default_factory=dict)
    cli_versions: Mapping[str, str] = field(default_factory=dict)
    session_ids: Mapping[str, str] = field(default_factory=dict)
    artifacts: Sequence[str] = field(default_factory=tuple)
    metadata: Mapping[str, Any] = field(default_factory=dict)


class WorkerClient(Protocol):
    """Abstract worker client contract implemented outside `dt_engine`."""

    def invoke(self, request: WorkerRequest) -> WorkerResponse:
        """Run a bounded worker request and return a structured response."""


def _coerce_confidence(value: Any) -> float:
    if isinstance(value, str):
        alias = _CONFIDENCE_ALIASES.get(str(value).strip().lower())
        if alias is not None:
            return alias
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _verdict_item_text(item: Any) -> str:
    if isinstance(item, Mapping):
        identifier = str(item.get("id", "")).strip()
        description = str(
            item.get("description")
            or item.get("message")
            or item.get("fix")
            or item.get("summary")
            or ""
        ).strip()
        location = str(item.get("location", "")).strip()
        text = description or str(dict(item))
        if identifier:
            text = f"{identifier}: {text}"
        if location:
            text = f"{text} [{location}]"
        return text
    return str(item)


def verdict_from_mapping(payload: Mapping[str, Any]) -> VerifierVerdict:
    """Normalize a mapping into a verifier verdict."""
    return VerifierVerdict(
        verdict=str(payload.get("verdict", "FAIL")).upper(),
        confidence=_coerce_confidence(payload.get("confidence", 0.0)),
        required_fixes=tuple(
            _verdict_item_text(item) for item in payload.get("required_fixes", []) or []
        ),
        citation_issues=tuple(
            _verdict_item_text(item)
            for item in payload.get("citation_issues", []) or []
        ),
        unsupported_claims=tuple(
            _verdict_item_text(item)
            for item in payload.get("unsupported_claims", []) or []
        ),
        strengths=tuple(str(item) for item in payload.get("strengths", []) or []),
        metadata=dict(payload.get("metadata", {}) or {}),
    )


__all__ = [
    "ComponentSpec",
    "ExperimentPack",
    "WorkerRequest",
    "WorkerResponse",
    "WorkerClient",
    "VerifierVerdict",
    "RunManifest",
    "verdict_from_mapping",
]
