"""Versioned authored and compiled package contracts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, Mapping, Sequence

ARTIFACT_SCHEMA_V1 = "1.0"
PACKAGE_COMPILER_VERSION = "1.0"
_VOLATILE_HASH_FIELDS = {"created_at_utc", "compiled_at_utc", "content_hash"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_content_hash(
    payload: Mapping[str, Any],
    *,
    exclude_fields: Sequence[str] = (),
) -> str:
    excluded = set(_VOLATILE_HASH_FIELDS)
    excluded.update(str(item) for item in exclude_fields)
    filtered = {
        str(key): value
        for key, value in dict(payload).items()
        if str(key) not in excluded
    }
    encoded = json.dumps(
        filtered,
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class AttachmentRecord:
    path: str
    media_type: str
    parser: str
    sha256: str
    status: str = "ok"
    warnings: tuple[str, ...] = field(default_factory=tuple)
    extracted_ref: str | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "AttachmentRecord":
        return cls(
            path=str(payload.get("path", "")),
            media_type=str(payload.get("media_type", "application/octet-stream")),
            parser=str(payload.get("parser", "unknown")),
            sha256=str(payload.get("sha256", "")),
            status=str(payload.get("status", "ok")),
            warnings=tuple(str(item) for item in payload.get("warnings", []) or []),
            extracted_ref=(
                str(payload.get("extracted_ref"))
                if payload.get("extracted_ref") is not None
                else None
            ),
        )


@dataclass(frozen=True)
class VersionedArtifact:
    artifact_kind: str
    schema_version: str = ARTIFACT_SCHEMA_V1
    lineage_id: str = ""
    revision: int = 1
    created_at_utc: str = field(default_factory=utc_now_iso)
    content_hash: str = ""

    def body_dict(self) -> Dict[str, Any]:
        raise NotImplementedError

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "artifact_kind": self.artifact_kind,
            "schema_version": self.schema_version,
            "lineage_id": self.lineage_id,
            "revision": int(self.revision),
            "created_at_utc": self.created_at_utc,
            **self.body_dict(),
        }
        payload["content_hash"] = stable_content_hash(payload)
        return payload


@dataclass(frozen=True)
class CompiledArtifact(VersionedArtifact):
    compiler_version: str = PACKAGE_COMPILER_VERSION
    compiled_from_hash: str = ""
    compiled_at_utc: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "artifact_kind": self.artifact_kind,
            "schema_version": self.schema_version,
            "lineage_id": self.lineage_id,
            "revision": int(self.revision),
            "created_at_utc": self.created_at_utc,
            "compiler_version": self.compiler_version,
            "compiled_from_hash": self.compiled_from_hash,
            "compiled_at_utc": self.compiled_at_utc,
            **self.body_dict(),
        }
        payload["content_hash"] = stable_content_hash(payload)
        return payload


@dataclass(frozen=True)
class RequestEnvelope(VersionedArtifact):
    request_text: str = ""
    input_mode: str = "structured_compat"
    source_manifest: str | None = None
    attachments: tuple[AttachmentRecord, ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "request_text": self.request_text,
            "input_mode": self.input_mode,
            "source_manifest": self.source_manifest,
            "attachments": [item.to_dict() for item in self.attachments],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RequestEnvelope":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "request_envelope")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            request_text=str(payload.get("request_text", "")),
            input_mode=str(payload.get("input_mode", "structured_compat")),
            source_manifest=(
                str(payload.get("source_manifest"))
                if payload.get("source_manifest") is not None
                else None
            ),
            attachments=tuple(
                AttachmentRecord.from_dict(item)
                for item in payload.get("attachments", []) or []
                if isinstance(item, Mapping)
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class EvidencePack(VersionedArtifact):
    extracted_items: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    unresolved_gaps: tuple[str, ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "extracted_items": [dict(item) for item in self.extracted_items],
            "warnings": list(self.warnings),
            "unresolved_gaps": list(self.unresolved_gaps),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EvidencePack":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "evidence_pack")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            extracted_items=tuple(
                dict(item)
                for item in payload.get("extracted_items", []) or []
                if isinstance(item, Mapping)
            ),
            warnings=tuple(str(item) for item in payload.get("warnings", []) or []),
            unresolved_gaps=tuple(
                str(item) for item in payload.get("unresolved_gaps", []) or []
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class ProblemFormulation(VersionedArtifact):
    summary: str = ""
    chain_profile: str = ""
    requested_capabilities: tuple[str, ...] = field(default_factory=tuple)
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    component_overrides: Dict[str, Any] = field(default_factory=dict)
    parameter_bounds: Dict[str, tuple[float, float]] = field(default_factory=dict)
    discrete_choices: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    interaction_template: str | None = None
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    unresolved_gaps: tuple[str, ...] = field(default_factory=tuple)
    evidence_confidence: float = 1.0
    component_intents: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "summary": self.summary,
            "chain_profile": self.chain_profile,
            "requested_capabilities": list(self.requested_capabilities),
            "enabled_modules": list(self.enabled_modules),
            "component_overrides": dict(self.component_overrides),
            "parameter_bounds": {
                str(key): [float(bounds[0]), float(bounds[1])]
                for key, bounds in self.parameter_bounds.items()
                if isinstance(bounds, (list, tuple)) and len(bounds) == 2
            },
            "discrete_choices": [dict(item) for item in self.discrete_choices],
            "interaction_template": self.interaction_template,
            "assumptions": list(self.assumptions),
            "unresolved_gaps": list(self.unresolved_gaps),
            "evidence_confidence": float(self.evidence_confidence),
            "component_intents": [dict(item) for item in self.component_intents],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ProblemFormulation":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "problem_formulation")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            summary=str(payload.get("summary", "")),
            chain_profile=str(payload.get("chain_profile", "")),
            requested_capabilities=tuple(
                str(item) for item in payload.get("requested_capabilities", []) or []
            ),
            enabled_modules=tuple(
                str(item) for item in payload.get("enabled_modules", []) or []
            ),
            component_overrides=dict(payload.get("component_overrides", {}) or {}),
            parameter_bounds={
                str(key): (float(value[0]), float(value[1]))
                for key, value in dict(
                    payload.get("parameter_bounds", {}) or {}
                ).items()
                if isinstance(value, (list, tuple)) and len(value) == 2
            },
            discrete_choices=tuple(
                dict(item)
                for item in payload.get("discrete_choices", []) or []
                if isinstance(item, Mapping)
            ),
            interaction_template=(
                str(payload.get("interaction_template"))
                if payload.get("interaction_template") is not None
                else None
            ),
            assumptions=tuple(
                str(item) for item in payload.get("assumptions", []) or []
            ),
            unresolved_gaps=tuple(
                str(item) for item in payload.get("unresolved_gaps", []) or []
            ),
            evidence_confidence=float(payload.get("evidence_confidence", 1.0) or 0.0),
            component_intents=tuple(
                dict(item)
                for item in payload.get("component_intents", []) or []
                if isinstance(item, Mapping)
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class EvaluationContract(VersionedArtifact):
    objective_ids: tuple[str, ...] = field(default_factory=tuple)
    kpi_references: tuple[str, ...] = field(default_factory=tuple)
    derived_metrics: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    objectives: Dict[str, Any] = field(default_factory=dict)
    constraints: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    acceptance_rules: Dict[str, Any] = field(default_factory=dict)
    redesign_policy: Dict[str, Any] = field(default_factory=dict)
    primary_progress_metric: str = "blocksim_fit_error"
    targets: Dict[str, Any] = field(default_factory=dict)
    parameter_priors: Dict[str, Any] = field(default_factory=dict)
    normalization_warnings: tuple[str, ...] = field(default_factory=tuple)
    normalization_errors: tuple[str, ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        serialized_objectives: Dict[str, Any] = {}
        for key, value in self.objectives.items():
            text = str(key)
            if isinstance(value, Mapping):
                serialized_objectives[text] = dict(value)
            else:
                serialized_objectives[text] = float(value)
        return {
            "objective_ids": list(self.objective_ids),
            "kpi_references": list(self.kpi_references),
            "derived_metrics": [dict(item) for item in self.derived_metrics],
            "objectives": serialized_objectives,
            "constraints": [dict(item) for item in self.constraints],
            "acceptance_rules": dict(self.acceptance_rules),
            "redesign_policy": dict(self.redesign_policy),
            "primary_progress_metric": self.primary_progress_metric,
            "targets": dict(self.targets),
            "parameter_priors": dict(self.parameter_priors),
            "normalization_warnings": list(self.normalization_warnings),
            "normalization_errors": list(self.normalization_errors),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EvaluationContract":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "evaluation_contract")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            objective_ids=tuple(
                str(item) for item in payload.get("objective_ids", []) or []
            ),
            kpi_references=tuple(
                str(item) for item in payload.get("kpi_references", []) or []
            ),
            derived_metrics=tuple(
                dict(item)
                for item in payload.get("derived_metrics", []) or []
                if isinstance(item, Mapping)
            ),
            objectives={
                str(key): (dict(value) if isinstance(value, Mapping) else float(value))
                for key, value in dict(payload.get("objectives", {}) or {}).items()
            },
            constraints=tuple(
                dict(item)
                for item in payload.get("constraints", []) or []
                if isinstance(item, Mapping)
            ),
            acceptance_rules=dict(payload.get("acceptance_rules", {}) or {}),
            redesign_policy=dict(payload.get("redesign_policy", {}) or {}),
            primary_progress_metric=str(
                payload.get("primary_progress_metric", "blocksim_fit_error")
            ),
            targets=dict(payload.get("targets", {}) or {}),
            parameter_priors=dict(payload.get("parameter_priors", {}) or {}),
            normalization_warnings=tuple(
                str(item) for item in payload.get("normalization_warnings", []) or []
            ),
            normalization_errors=tuple(
                str(item) for item in payload.get("normalization_errors", []) or []
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class RevisionGapContract(VersionedArtifact):
    gap_id: str = ""
    gap_kind: str = "component"
    target_name: str = ""
    target_node: str = ""
    reason: str = ""
    component_contract_payload: Dict[str, Any] = field(default_factory=dict)
    allowed_parameter_keys: tuple[str, ...] = field(default_factory=tuple)
    allowed_schema_ids: tuple[str, ...] = field(default_factory=tuple)
    compiler_owned_fields: tuple[str, ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "gap_id": self.gap_id,
            "gap_kind": self.gap_kind,
            "target_name": self.target_name,
            "target_node": self.target_node,
            "reason": self.reason,
            "component_contract_payload": dict(self.component_contract_payload),
            "allowed_parameter_keys": list(self.allowed_parameter_keys),
            "allowed_schema_ids": list(self.allowed_schema_ids),
            "compiler_owned_fields": list(self.compiler_owned_fields),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RevisionGapContract":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "revision_gap_contract")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            gap_id=str(payload.get("gap_id", "")),
            gap_kind=str(payload.get("gap_kind", "component")),
            target_name=str(payload.get("target_name", "")),
            target_node=str(payload.get("target_node", "")),
            reason=str(payload.get("reason", "")),
            component_contract_payload=dict(
                payload.get("component_contract_payload", {}) or {}
            ),
            allowed_parameter_keys=tuple(
                str(item) for item in payload.get("allowed_parameter_keys", []) or []
            ),
            allowed_schema_ids=tuple(
                str(item) for item in payload.get("allowed_schema_ids", []) or []
            ),
            compiler_owned_fields=tuple(
                str(item) for item in payload.get("compiler_owned_fields", []) or []
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class RedesignIntent(VersionedArtifact):
    iteration_index: int = 1
    input_package_hash: str = ""
    input_skeleton_id: str = ""
    output_skeleton_id: str = ""
    redesign_reason: str = ""
    primary_progress_metric: str = "blocksim_fit_error"
    failing_objectives: tuple[str, ...] = field(default_factory=tuple)
    safety_findings: tuple[str, ...] = field(default_factory=tuple)
    allowed_enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    required_enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    allowed_parameter_keys: tuple[str, ...] = field(default_factory=tuple)
    allowed_objective_ids: tuple[str, ...] = field(default_factory=tuple)
    accepted_schema_ids: tuple[str, ...] = field(default_factory=tuple)
    runtime_evidence: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "iteration_index": int(self.iteration_index),
            "input_package_hash": self.input_package_hash,
            "input_skeleton_id": self.input_skeleton_id,
            "output_skeleton_id": self.output_skeleton_id,
            "redesign_reason": self.redesign_reason,
            "primary_progress_metric": self.primary_progress_metric,
            "failing_objectives": list(self.failing_objectives),
            "safety_findings": list(self.safety_findings),
            "allowed_enabled_modules": list(self.allowed_enabled_modules),
            "required_enabled_modules": list(self.required_enabled_modules),
            "allowed_parameter_keys": list(self.allowed_parameter_keys),
            "allowed_objective_ids": list(self.allowed_objective_ids),
            "accepted_schema_ids": list(self.accepted_schema_ids),
            "runtime_evidence": dict(self.runtime_evidence),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RedesignIntent":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "redesign_intent")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            iteration_index=int(payload.get("iteration_index", 1) or 1),
            input_package_hash=str(payload.get("input_package_hash", "")),
            input_skeleton_id=str(payload.get("input_skeleton_id", "")),
            output_skeleton_id=str(payload.get("output_skeleton_id", "")),
            redesign_reason=str(payload.get("redesign_reason", "")),
            primary_progress_metric=str(
                payload.get("primary_progress_metric", "blocksim_fit_error")
            ),
            failing_objectives=tuple(
                str(item) for item in payload.get("failing_objectives", []) or []
            ),
            safety_findings=tuple(
                str(item) for item in payload.get("safety_findings", []) or []
            ),
            allowed_enabled_modules=tuple(
                str(item) for item in payload.get("allowed_enabled_modules", []) or []
            ),
            required_enabled_modules=tuple(
                str(item) for item in payload.get("required_enabled_modules", []) or []
            ),
            allowed_parameter_keys=tuple(
                str(item) for item in payload.get("allowed_parameter_keys", []) or []
            ),
            allowed_objective_ids=tuple(
                str(item) for item in payload.get("allowed_objective_ids", []) or []
            ),
            accepted_schema_ids=tuple(
                str(item) for item in payload.get("accepted_schema_ids", []) or []
            ),
            runtime_evidence=dict(payload.get("runtime_evidence", {}) or {}),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class PackageRevisionContract(VersionedArtifact):
    redesign_intent_hash: str = ""
    frozen_fields: tuple[str, ...] = field(default_factory=tuple)
    allowed_component_actions: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    allowed_parameter_keys: tuple[str, ...] = field(default_factory=tuple)
    allowed_parameter_bounds: Dict[str, tuple[float, float]] = field(
        default_factory=dict
    )
    allowed_scoring_fields: tuple[str, ...] = field(default_factory=tuple)
    accepted_schema_ids: tuple[str, ...] = field(default_factory=tuple)
    revision_gaps: tuple[RevisionGapContract, ...] = field(default_factory=tuple)
    evaluation_gate_warnings: tuple[str, ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "redesign_intent_hash": self.redesign_intent_hash,
            "frozen_fields": list(self.frozen_fields),
            "allowed_component_actions": [
                dict(item) for item in self.allowed_component_actions
            ],
            "allowed_parameter_keys": list(self.allowed_parameter_keys),
            "allowed_parameter_bounds": {
                str(key): [float(bounds[0]), float(bounds[1])]
                for key, bounds in self.allowed_parameter_bounds.items()
                if isinstance(bounds, (list, tuple)) and len(bounds) == 2
            },
            "allowed_scoring_fields": list(self.allowed_scoring_fields),
            "accepted_schema_ids": list(self.accepted_schema_ids),
            "revision_gaps": [item.to_dict() for item in self.revision_gaps],
            "evaluation_gate_warnings": list(self.evaluation_gate_warnings),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PackageRevisionContract":
        return cls(
            artifact_kind=str(
                payload.get("artifact_kind", "package_revision_contract")
            ),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            redesign_intent_hash=str(payload.get("redesign_intent_hash", "")),
            frozen_fields=tuple(
                str(item) for item in payload.get("frozen_fields", []) or []
            ),
            allowed_component_actions=tuple(
                dict(item)
                for item in payload.get("allowed_component_actions", []) or []
                if isinstance(item, Mapping)
            ),
            allowed_parameter_keys=tuple(
                str(item) for item in payload.get("allowed_parameter_keys", []) or []
            ),
            allowed_parameter_bounds={
                str(key): (float(value[0]), float(value[1]))
                for key, value in dict(
                    payload.get("allowed_parameter_bounds", {}) or {}
                ).items()
                if isinstance(value, (list, tuple)) and len(value) == 2
            },
            allowed_scoring_fields=tuple(
                str(item) for item in payload.get("allowed_scoring_fields", []) or []
            ),
            accepted_schema_ids=tuple(
                str(item) for item in payload.get("accepted_schema_ids", []) or []
            ),
            revision_gaps=tuple(
                RevisionGapContract.from_dict(item)
                for item in payload.get("revision_gaps", []) or []
                if isinstance(item, Mapping)
            ),
            evaluation_gate_warnings=tuple(
                str(item) for item in payload.get("evaluation_gate_warnings", []) or []
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class DesignBrief(VersionedArtifact):
    summary: str = ""
    chain_profile: str = ""
    requested_capabilities: tuple[str, ...] = field(default_factory=tuple)
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    component_overrides: Dict[str, Any] = field(default_factory=dict)
    parameter_bounds: Dict[str, tuple[float, float]] = field(default_factory=dict)
    discrete_choices: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    objectives: Dict[str, float] = field(default_factory=dict)
    constraints: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    interaction_template: str | None = None
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    unresolved_gaps: tuple[str, ...] = field(default_factory=tuple)
    evidence_confidence: float = 1.0
    component_intents: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    scoring_intent: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "summary": self.summary,
            "chain_profile": self.chain_profile,
            "requested_capabilities": list(self.requested_capabilities),
            "enabled_modules": list(self.enabled_modules),
            "component_overrides": dict(self.component_overrides),
            "parameter_bounds": {
                str(key): [float(bounds[0]), float(bounds[1])]
                for key, bounds in self.parameter_bounds.items()
                if isinstance(bounds, (list, tuple)) and len(bounds) == 2
            },
            "discrete_choices": [dict(item) for item in self.discrete_choices],
            "objectives": {
                str(key): float(value) for key, value in self.objectives.items()
            },
            "constraints": [dict(item) for item in self.constraints],
            "interaction_template": self.interaction_template,
            "assumptions": list(self.assumptions),
            "unresolved_gaps": list(self.unresolved_gaps),
            "evidence_confidence": float(self.evidence_confidence),
            "component_intents": [dict(item) for item in self.component_intents],
            "scoring_intent": dict(self.scoring_intent),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "DesignBrief":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "design_brief")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            summary=str(payload.get("summary", "")),
            chain_profile=str(payload.get("chain_profile", "")),
            requested_capabilities=tuple(
                str(item) for item in payload.get("requested_capabilities", []) or []
            ),
            enabled_modules=tuple(
                str(item) for item in payload.get("enabled_modules", []) or []
            ),
            component_overrides=dict(payload.get("component_overrides", {}) or {}),
            parameter_bounds={
                str(key): (float(value[0]), float(value[1]))
                for key, value in dict(
                    payload.get("parameter_bounds", {}) or {}
                ).items()
                if isinstance(value, (list, tuple)) and len(value) == 2
            },
            discrete_choices=tuple(
                dict(item)
                for item in payload.get("discrete_choices", []) or []
                if isinstance(item, Mapping)
            ),
            objectives={
                str(key): float(value)
                for key, value in dict(payload.get("objectives", {}) or {}).items()
            },
            constraints=tuple(
                dict(item)
                for item in payload.get("constraints", []) or []
                if isinstance(item, Mapping)
            ),
            interaction_template=(
                str(payload.get("interaction_template"))
                if payload.get("interaction_template") is not None
                else None
            ),
            assumptions=tuple(
                str(item) for item in payload.get("assumptions", []) or []
            ),
            unresolved_gaps=tuple(
                str(item) for item in payload.get("unresolved_gaps", []) or []
            ),
            evidence_confidence=float(payload.get("evidence_confidence", 1.0) or 0.0),
            component_intents=tuple(
                dict(item)
                for item in payload.get("component_intents", []) or []
                if isinstance(item, Mapping)
            ),
            scoring_intent=dict(payload.get("scoring_intent", {}) or {}),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class CustomComponentArtifact(VersionedArtifact):
    name: str = ""
    source_code: str = ""
    component_spec: Dict[str, Any] = field(default_factory=dict)
    validation_report: Dict[str, Any] = field(default_factory=dict)
    verifier_verdict: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "source_code": self.source_code,
            "component_spec": dict(self.component_spec),
            "validation_report": dict(self.validation_report),
            "verifier_verdict": dict(self.verifier_verdict),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "CustomComponentArtifact":
        return cls(
            artifact_kind=str(
                payload.get("artifact_kind", "custom_component_artifact")
            ),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            name=str(payload.get("name", "")),
            source_code=str(payload.get("source_code", "")),
            component_spec=dict(payload.get("component_spec", {}) or {}),
            validation_report=dict(payload.get("validation_report", {}) or {}),
            verifier_verdict=dict(payload.get("verifier_verdict", {}) or {}),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class ScoringSpec(VersionedArtifact):
    derived_metrics: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    objectives: Dict[str, Any] = field(default_factory=dict)
    constraints: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    acceptance_rules: Dict[str, Any] = field(default_factory=dict)
    primary_progress_metric: str = "blocksim_fit_error"
    redesign_policy: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        serialized_objectives: Dict[str, Any] = {}
        for key, value in self.objectives.items():
            text = str(key)
            if isinstance(value, Mapping):
                serialized_objectives[text] = dict(value)
            else:
                serialized_objectives[text] = float(value)
        return {
            "derived_metrics": [dict(item) for item in self.derived_metrics],
            "objectives": serialized_objectives,
            "constraints": [dict(item) for item in self.constraints],
            "acceptance_rules": dict(self.acceptance_rules),
            "primary_progress_metric": self.primary_progress_metric,
            "redesign_policy": dict(self.redesign_policy),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ScoringSpec":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "scoring_spec")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            derived_metrics=tuple(
                dict(item)
                for item in payload.get("derived_metrics", []) or []
                if isinstance(item, Mapping)
            ),
            objectives={
                str(key): (dict(value) if isinstance(value, Mapping) else float(value))
                for key, value in dict(payload.get("objectives", {}) or {}).items()
            },
            constraints=tuple(
                dict(item)
                for item in payload.get("constraints", []) or []
                if isinstance(item, Mapping)
            ),
            acceptance_rules=dict(payload.get("acceptance_rules", {}) or {}),
            primary_progress_metric=str(
                payload.get("primary_progress_metric", "blocksim_fit_error")
            ),
            redesign_policy=dict(payload.get("redesign_policy", {}) or {}),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class SkeletonPackage(VersionedArtifact):
    request_envelope: RequestEnvelope | None = None
    evidence_pack: EvidencePack | None = None
    problem_formulation: ProblemFormulation | None = None
    evaluation_contract: EvaluationContract | None = None
    design_brief: DesignBrief | None = None
    runtime_capability_contract: "RuntimeCapabilityContract | None" = None
    skeleton_contract: Dict[str, Any] = field(default_factory=dict)
    scoring_spec: ScoringSpec | None = None
    custom_components: tuple[CustomComponentArtifact, ...] = field(
        default_factory=tuple
    )
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "request_envelope": (
                self.request_envelope.to_dict() if self.request_envelope else {}
            ),
            "evidence_pack": self.evidence_pack.to_dict() if self.evidence_pack else {},
            "problem_formulation": (
                self.problem_formulation.to_dict() if self.problem_formulation else {}
            ),
            "evaluation_contract": (
                self.evaluation_contract.to_dict() if self.evaluation_contract else {}
            ),
            "design_brief": self.design_brief.to_dict() if self.design_brief else {},
            "runtime_capability_contract": (
                self.runtime_capability_contract.to_dict()
                if self.runtime_capability_contract
                else {}
            ),
            "skeleton_contract": dict(self.skeleton_contract),
            "scoring_spec": self.scoring_spec.to_dict() if self.scoring_spec else {},
            "custom_components": [item.to_dict() for item in self.custom_components],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "SkeletonPackage":
        request_payload = payload.get("request_envelope", {})
        evidence_payload = payload.get("evidence_pack", {})
        problem_payload = payload.get("problem_formulation", {})
        evaluation_payload = payload.get("evaluation_contract", {})
        brief_payload = payload.get("design_brief", {})
        capability_payload = payload.get("runtime_capability_contract", {})
        scoring_payload = payload.get("scoring_spec", {})
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "skeleton_package")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            request_envelope=(
                RequestEnvelope.from_dict(request_payload)
                if isinstance(request_payload, Mapping) and request_payload
                else None
            ),
            evidence_pack=(
                EvidencePack.from_dict(evidence_payload)
                if isinstance(evidence_payload, Mapping) and evidence_payload
                else None
            ),
            problem_formulation=(
                ProblemFormulation.from_dict(problem_payload)
                if isinstance(problem_payload, Mapping) and problem_payload
                else None
            ),
            evaluation_contract=(
                EvaluationContract.from_dict(evaluation_payload)
                if isinstance(evaluation_payload, Mapping) and evaluation_payload
                else None
            ),
            design_brief=(
                DesignBrief.from_dict(brief_payload)
                if isinstance(brief_payload, Mapping) and brief_payload
                else None
            ),
            runtime_capability_contract=(
                RuntimeCapabilityContract.from_dict(capability_payload)
                if isinstance(capability_payload, Mapping) and capability_payload
                else None
            ),
            skeleton_contract=dict(payload.get("skeleton_contract", {}) or {}),
            scoring_spec=(
                ScoringSpec.from_dict(scoring_payload)
                if isinstance(scoring_payload, Mapping) and scoring_payload
                else None
            ),
            custom_components=tuple(
                CustomComponentArtifact.from_dict(item)
                for item in payload.get("custom_components", []) or []
                if isinstance(item, Mapping)
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class CompiledPackage(CompiledArtifact):
    skeleton_contract: Dict[str, Any] = field(default_factory=dict)
    baseline_kpis: Dict[str, Any] = field(default_factory=dict)
    runtime_requirements: Dict[str, Any] = field(default_factory=dict)
    scoring_plan: Dict[str, Any] = field(default_factory=dict)
    custom_components: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "skeleton_contract": dict(self.skeleton_contract),
            "baseline_kpis": dict(self.baseline_kpis),
            "runtime_requirements": dict(self.runtime_requirements),
            "scoring_plan": dict(self.scoring_plan),
            "custom_components": [dict(item) for item in self.custom_components],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "CompiledPackage":
        return cls(
            artifact_kind=str(payload.get("artifact_kind", "compiled_package")),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            compiler_version=str(
                payload.get("compiler_version", PACKAGE_COMPILER_VERSION)
            ),
            compiled_from_hash=str(payload.get("compiled_from_hash", "")),
            compiled_at_utc=str(payload.get("compiled_at_utc", utc_now_iso())),
            skeleton_contract=dict(payload.get("skeleton_contract", {}) or {}),
            baseline_kpis=dict(payload.get("baseline_kpis", {}) or {}),
            runtime_requirements=dict(payload.get("runtime_requirements", {}) or {}),
            scoring_plan=dict(payload.get("scoring_plan", {}) or {}),
            custom_components=tuple(
                dict(item)
                for item in payload.get("custom_components", []) or []
                if isinstance(item, Mapping)
            ),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class RuntimeCapabilityContract(VersionedArtifact):
    runtime_family: str = "heuristic_core"
    runtime_fidelity: str = "coarse_heuristic"
    registered_backends: tuple[str, ...] = field(default_factory=tuple)
    requested_backend: str | None = None
    effective_backend: str = "core"
    backend_resolution: str = "default_core"
    reference_family: str = ""
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    replaceable_nodes: tuple[str, ...] = field(default_factory=tuple)
    kernel_owned_nodes: tuple[str, ...] = field(default_factory=tuple)
    effective_block_schema: str = "core_block_v1"
    supported_kpis: tuple[str, ...] = field(default_factory=tuple)
    partial_kpis: tuple[str, ...] = field(default_factory=tuple)
    unsupported_kpis: tuple[str, ...] = field(default_factory=tuple)
    component_runtime_coverage: tuple[Dict[str, Any], ...] = field(
        default_factory=tuple
    )
    package_scoped_components: tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    fidelity_notes: tuple[str, ...] = field(default_factory=tuple)
    capability_warnings: tuple[str, ...] = field(default_factory=tuple)
    capability_blockers: tuple[str, ...] = field(default_factory=tuple)
    fidelity_gate_status: str = "ok"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def body_dict(self) -> Dict[str, Any]:
        return {
            "runtime_family": self.runtime_family,
            "runtime_fidelity": self.runtime_fidelity,
            "registered_backends": list(self.registered_backends),
            "requested_backend": self.requested_backend,
            "effective_backend": self.effective_backend,
            "backend_resolution": self.backend_resolution,
            "reference_family": self.reference_family,
            "enabled_modules": list(self.enabled_modules),
            "replaceable_nodes": list(self.replaceable_nodes),
            "kernel_owned_nodes": list(self.kernel_owned_nodes),
            "effective_block_schema": self.effective_block_schema,
            "supported_kpis": list(self.supported_kpis),
            "partial_kpis": list(self.partial_kpis),
            "unsupported_kpis": list(self.unsupported_kpis),
            "component_runtime_coverage": [
                dict(item) for item in self.component_runtime_coverage
            ],
            "package_scoped_components": [
                dict(item) for item in self.package_scoped_components
            ],
            "fidelity_notes": list(self.fidelity_notes),
            "capability_warnings": list(self.capability_warnings),
            "capability_blockers": list(self.capability_blockers),
            "fidelity_gate_status": self.fidelity_gate_status,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RuntimeCapabilityContract":
        return cls(
            artifact_kind=str(
                payload.get("artifact_kind", "runtime_capability_contract")
            ),
            schema_version=str(payload.get("schema_version", ARTIFACT_SCHEMA_V1)),
            lineage_id=str(payload.get("lineage_id", "")),
            revision=int(payload.get("revision", 1) or 1),
            created_at_utc=str(payload.get("created_at_utc", utc_now_iso())),
            content_hash=str(payload.get("content_hash", "")),
            runtime_family=str(payload.get("runtime_family", "heuristic_core")),
            runtime_fidelity=str(payload.get("runtime_fidelity", "coarse_heuristic")),
            registered_backends=tuple(
                str(item) for item in payload.get("registered_backends", []) or []
            ),
            requested_backend=(
                str(payload.get("requested_backend"))
                if payload.get("requested_backend") is not None
                else None
            ),
            effective_backend=str(payload.get("effective_backend", "core")),
            backend_resolution=str(payload.get("backend_resolution", "default_core")),
            reference_family=str(payload.get("reference_family", "")),
            enabled_modules=tuple(
                str(item) for item in payload.get("enabled_modules", []) or []
            ),
            replaceable_nodes=tuple(
                str(item) for item in payload.get("replaceable_nodes", []) or []
            ),
            kernel_owned_nodes=tuple(
                str(item) for item in payload.get("kernel_owned_nodes", []) or []
            ),
            effective_block_schema=str(
                payload.get("effective_block_schema", "core_block_v1")
            ),
            supported_kpis=tuple(
                str(item) for item in payload.get("supported_kpis", []) or []
            ),
            partial_kpis=tuple(
                str(item) for item in payload.get("partial_kpis", []) or []
            ),
            unsupported_kpis=tuple(
                str(item) for item in payload.get("unsupported_kpis", []) or []
            ),
            component_runtime_coverage=tuple(
                dict(item)
                for item in payload.get("component_runtime_coverage", []) or []
                if isinstance(item, Mapping)
            ),
            package_scoped_components=tuple(
                dict(item)
                for item in payload.get("package_scoped_components", []) or []
                if isinstance(item, Mapping)
            ),
            fidelity_notes=tuple(
                str(item) for item in payload.get("fidelity_notes", []) or []
            ),
            capability_warnings=tuple(
                str(item) for item in payload.get("capability_warnings", []) or []
            ),
            capability_blockers=tuple(
                str(item) for item in payload.get("capability_blockers", []) or []
            ),
            fidelity_gate_status=str(payload.get("fidelity_gate_status", "ok")),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


__all__ = [
    "ARTIFACT_SCHEMA_V1",
    "PACKAGE_COMPILER_VERSION",
    "AttachmentRecord",
    "CompiledArtifact",
    "CompiledPackage",
    "CustomComponentArtifact",
    "DesignBrief",
    "EvaluationContract",
    "EvidencePack",
    "PackageRevisionContract",
    "ProblemFormulation",
    "RequestEnvelope",
    "RedesignIntent",
    "RevisionGapContract",
    "RuntimeCapabilityContract",
    "ScoringSpec",
    "SkeletonPackage",
    "VersionedArtifact",
    "stable_content_hash",
    "utc_now_iso",
]
