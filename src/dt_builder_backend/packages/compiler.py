"""Authored package compiler and compatibility adapters."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid
from typing import Any, Dict, Mapping
import warnings

from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.methodology.parameter_surface import (
    normalize_discovery_mode,
    sanitize_parameter_surface_discovery_report,
    stable_discovery_hash,
)

from .authoring_contracts import (
    compile_parameter_surface,
    compile_skeleton_authoring_contract,
)
from .parameter_admission import build_parameter_admission_result
from .contracts import (
    AttachmentRecord,
    CompiledPackage,
    CustomComponentArtifact,
    DesignBrief,
    EvaluationContract,
    EvidencePack,
    PackageRevisionContract,
    ProblemFormulation,
    RequestEnvelope,
    RedesignIntent,
    RuntimeCapabilityContract,
    ScoringSpec,
    SkeletonPackage,
    stable_content_hash,
    utc_now_iso,
)
from .discovery_requirements import (
    DISCOVERY_DIAGNOSTIC_KEYS,
    runtime_safe_requirements,
)
from .evaluation import (
    build_evaluation_gate_report,
    evaluation_contract_from_design_brief,
    evaluation_contract_to_scoring_spec,
    problem_formulation_from_design_brief,
)
from .runtime_capabilities import build_runtime_capability_contract
from .scoring import compile_scoring_spec, scoring_plan_requests_fit_metric

from dt_builder_backend.catalog.node_contracts import is_replaceable

from dt_builder_backend.packages._compiler_helpers import (
    _artifact_with_metadata,
    file_sha256,
)

PACKAGE_NAMESPACE = uuid.UUID("8c24ab20-7582-4e0e-b47e-ecae4e6bb7be")
_OVERLAY_MODE = "overlay"
_REPLACE_MODE = "replace"


@dataclass(frozen=True)
class CompileArtifacts:
    compiled_package: CompiledPackage
    compile_report: Dict[str, Any]
    scoring_plan: Dict[str, Any]
    component_manifests: list[Dict[str, Any]]


@dataclass(frozen=True)
class _CompileCacheOptions:
    enabled: bool
    clear: bool
    cache_root: Path
    scope: str


_COMPILE_CACHE_ENABLE_ENV = "DT_BUILDER_ENABLE_COMPILE_CACHE"
_COMPILE_CACHE_CLEAR_ENV = "DT_BUILDER_CLEAR_COMPILE_CACHE"
_COMPILE_CACHE_DIR_ENV = "DT_BUILDER_COMPILE_CACHE_DIR"
_WARM_START_FRACTION_ENV = "DT_BUILDER_WARM_START_FRACTION"


def _capability_gate_metadata(
    contract: RuntimeCapabilityContract,
) -> dict[str, Any]:
    contract_hash = contract.to_dict().get("content_hash", "")
    return {
        "fidelity_gate_status": str(contract.fidelity_gate_status),
        "capability_warnings": list(contract.capability_warnings),
        "capability_blockers": list(contract.capability_blockers),
        "runtime_capability_contract_hash": contract_hash,
        "runtime_capability_contract": contract.to_dict(),
    }


def _metadata_discovery_mode(metadata: Mapping[str, Any]) -> str:
    explicit = metadata.get("discovery_mode")
    stage1_requirements = metadata.get("stage1_requirements")
    if explicit in (None, "") and isinstance(stage1_requirements, Mapping):
        explicit = stage1_requirements.get("discovery_mode")
    raw_report = metadata.get("parameter_surface_discovery_report")
    if explicit in (None, "") and isinstance(raw_report, Mapping):
        explicit = raw_report.get("discovery_mode")
    return normalize_discovery_mode(str(explicit) if explicit is not None else None)


def _metadata_has_discovery_marker(metadata: Mapping[str, Any]) -> bool:
    if any(key in metadata for key in DISCOVERY_DIAGNOSTIC_KEYS):
        return True
    stage1_requirements = metadata.get("stage1_requirements")
    return isinstance(stage1_requirements, Mapping) and any(
        key in stage1_requirements for key in DISCOVERY_DIAGNOSTIC_KEYS
    )


def _compile_observable_package_payload(package: SkeletonPackage) -> dict[str, Any]:
    """Serialize compile-observable package content.

    Discovery mode ``off`` is semantically identical to no discovery. Strip
    off-mode discovery-only metadata before deriving compile hashes/cache keys so
    callers that explicitly pass ``discovery_mode=off`` do not invalidate the
    compile cache or mutate compile-report snapshots.
    """
    payload = package.to_dict()
    raw_metadata = payload.get("metadata", {})
    if not isinstance(raw_metadata, Mapping):
        return payload
    metadata = dict(raw_metadata)
    if not _metadata_has_discovery_marker(metadata):
        return payload
    if _metadata_discovery_mode(metadata) != "off":
        return payload

    for key in DISCOVERY_DIAGNOSTIC_KEYS:
        metadata.pop(key, None)

    stage1_requirements = metadata.get("stage1_requirements")
    if isinstance(stage1_requirements, Mapping):
        stage1_clean = dict(stage1_requirements)
        for key in DISCOVERY_DIAGNOSTIC_KEYS:
            stage1_clean.pop(key, None)
        if stage1_clean:
            metadata["stage1_requirements"] = stage1_clean
        else:
            metadata.pop("stage1_requirements", None)

    payload["metadata"] = metadata
    payload["content_hash"] = stable_content_hash(payload)
    return payload


def _metadata_discovery_report(metadata: Mapping[str, Any]) -> dict[str, Any] | None:
    raw_report = metadata.get("parameter_surface_discovery_report")
    if not isinstance(raw_report, Mapping):
        return None
    sanitized = sanitize_parameter_surface_discovery_report(
        raw_report,
        discovery_mode=_metadata_discovery_mode(metadata),
    )
    if not sanitized or sanitized.get("discovery_mode") == "off":
        return None
    return sanitized


def _with_discovery_warnings(
    discovery_report: Mapping[str, Any] | None,
    discovery_warnings: list[str],
) -> dict[str, Any] | None:
    if not discovery_report:
        return None
    if not discovery_warnings:
        return dict(discovery_report)
    report = dict(discovery_report)
    warnings_payload = [
        str(item)
        for item in [
            *list(report.get("warnings", []) or []),
            *discovery_warnings,
        ]
        if str(item).strip()
    ]
    report["warnings"] = sorted(dict.fromkeys(warnings_payload))
    report["content_hash"] = stable_discovery_hash(
        {key: value for key, value in report.items() if key != "content_hash"}
    )
    return report


def _parameter_surface_discovery_warnings(
    *,
    discovery_report: Mapping[str, Any] | None,
    effective_parameter_keys: tuple[str, ...],
) -> list[str]:
    if not discovery_report:
        return []
    effective = set(effective_parameter_keys)
    selected = {
        str(key)
        for key in discovery_report.get("selected_keys", []) or []
        if str(key).strip()
    }
    warnings: list[str] = []
    for key in sorted(selected - effective):
        warnings.append(f"discovered_not_admitted:{key}")
    for key in sorted(effective - selected):
        warnings.append(f"admitted_without_discovery:{key}")
    record_by_key = {
        str(record.get("effective_key") or record.get("raw_key")): dict(record)
        for record in discovery_report.get("candidate_records", []) or []
        if isinstance(record, Mapping)
    }
    for key in sorted(effective & set(record_by_key)):
        record = record_by_key[key]
        if not (
            record.get("objective_links")
            or record.get("runtime_metric_links")
            or record.get("guardrail_links")
        ):
            warnings.append(f"admitted_objective_unlinked:{key}")
    return warnings


def _apply_runtime_capability_contract(
    package: SkeletonPackage,
) -> SkeletonPackage:
    contract = build_runtime_capability_contract(authored_package=package)
    gate_metadata = _capability_gate_metadata(contract)
    problem_formulation = _artifact_with_metadata(
        package.problem_formulation,
        gate_metadata,
    )
    evaluation_contract = _artifact_with_metadata(
        package.evaluation_contract,
        gate_metadata,
    )
    design_brief = _artifact_with_metadata(
        package.design_brief,
        gate_metadata,
    )
    scoring_spec = _artifact_with_metadata(
        package.scoring_spec,
        gate_metadata,
    )
    evaluation_gate_report = dict(
        package.metadata.get("evaluation_gate_report", {}) or {}
    )
    if evaluation_gate_report:
        evaluation_gate_report.update(gate_metadata)
    problem_formulation_hash = (
        problem_formulation.to_dict().get("content_hash", "")
        if problem_formulation is not None
        else str(package.metadata.get("problem_formulation_hash", ""))
    )
    evaluation_contract_hash = (
        evaluation_contract.to_dict().get("content_hash", "")
        if evaluation_contract is not None
        else str(package.metadata.get("evaluation_contract_hash", ""))
    )
    evaluation_gate_report_hash = (
        stable_content_hash(
            evaluation_gate_report,
            exclude_fields=("generated_at_utc",),
        )
        if evaluation_gate_report
        else str(package.metadata.get("evaluation_gate_report_hash", ""))
    )
    metadata = {
        **dict(package.metadata),
        **gate_metadata,
        "problem_formulation_hash": problem_formulation_hash,
        "evaluation_contract_hash": evaluation_contract_hash,
        "evaluation_gate_report": evaluation_gate_report,
        "evaluation_gate_report_hash": evaluation_gate_report_hash,
        "runtime_capability_contract": contract.to_dict(),
    }
    updated_package = SkeletonPackage(
        artifact_kind=package.artifact_kind,
        schema_version=package.schema_version,
        lineage_id=package.lineage_id,
        revision=package.revision,
        created_at_utc=package.created_at_utc,
        content_hash=package.content_hash,
        request_envelope=package.request_envelope,
        evidence_pack=package.evidence_pack,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        design_brief=design_brief,
        runtime_capability_contract=contract,
        skeleton_contract=dict(package.skeleton_contract),
        scoring_spec=scoring_spec,
        custom_components=tuple(package.custom_components),
        metadata=metadata,
    )
    if contract.fidelity_gate_status == "blocked":
        raise ValueError(
            "runtime_capability_blocked:" + ";".join(contract.capability_blockers)
        )
    return updated_package


def deterministic_lineage_id(*parts: Any) -> str:
    text = json.dumps(parts, sort_keys=True, ensure_ascii=True, default=str)
    return str(uuid.uuid5(PACKAGE_NAMESPACE, text))


def _is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _coerce_fraction(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _compile_cache_options(package: SkeletonPackage) -> _CompileCacheOptions:
    requirements = dict(package.metadata.get("stage1_requirements", {}) or {})
    enabled = _is_truthy(
        requirements.get("enable_compile_cache")
        or os.environ.get(_COMPILE_CACHE_ENABLE_ENV)
    )
    clear = _is_truthy(
        requirements.get("clear_compile_cache")
        or os.environ.get(_COMPILE_CACHE_CLEAR_ENV)
    )
    explicit_root = str(
        requirements.get("compile_cache_dir")
        or os.environ.get(_COMPILE_CACHE_DIR_ENV)
        or ""
    ).strip()
    if explicit_root:
        cache_root = Path(explicit_root).expanduser().resolve()
        scope = "cross_run"
    else:
        session_scope = str(
            package.metadata.get("build_session_id")
            or package.lineage_id
            or package.metadata.get("problem_formulation_hash", "")
            or "default"
        ).strip()
        token = stable_content_hash({"session_scope": session_scope})[:16]
        cache_root = (
            Path(tempfile.gettempdir()).resolve() / "dt_builder_compile_cache" / token
        )
        scope = "per_run"
    return _CompileCacheOptions(
        enabled=bool(enabled),
        clear=bool(clear),
        cache_root=cache_root,
        scope=scope,
    )


def _compile_cache_key(
    package: SkeletonPackage,
    *,
    package_payload: Mapping[str, Any],
    capability_contract_hash: str,
) -> str:
    component_hashes = [
        str(component.to_dict().get("content_hash", ""))
        for component in package.custom_components
    ]
    payload = {
        "compiled_from_hash": str(package_payload.get("content_hash", "")),
        "compiler_version": "1.0",
        "capability_contract_hash": str(capability_contract_hash),
        "catalog_version": str(package.metadata.get("catalog_version", "")).strip(),
        "custom_component_hashes": component_hashes,
    }
    return stable_content_hash(payload)


def _compile_cache_entry_path(cache_root: Path, cache_key: str) -> Path:
    return cache_root / f"{cache_key}.json"


def _compile_cache_event(
    *,
    options: _CompileCacheOptions,
    cache_key: str,
    hit: bool,
    entry_path: Path,
) -> dict[str, Any]:
    return {
        "enabled": True,
        "hit": bool(hit),
        "cache_key": str(cache_key),
        "scope": str(options.scope),
        "cache_dir": str(options.cache_root),
        "cache_entry_path": str(entry_path),
        "cleared": bool(options.clear),
    }


def _compile_cache_payload(artifacts: CompileArtifacts) -> dict[str, Any]:
    compiled_package = artifacts.compiled_package.to_dict()
    compiled_package_metadata = dict(compiled_package.get("metadata", {}) or {})
    compiled_package_metadata.pop("compile_cache", None)
    compiled_package["metadata"] = compiled_package_metadata

    compile_report = dict(artifacts.compile_report)
    compile_report.pop("compile_cache", None)
    compile_report["content_hash"] = stable_content_hash(compile_report)
    return {
        "compiled_package": compiled_package,
        "compile_report": compile_report,
        "scoring_plan": dict(artifacts.scoring_plan),
        "component_manifests": [dict(item) for item in artifacts.component_manifests],
    }


def _compile_cache_artifacts(payload: Mapping[str, Any]) -> CompileArtifacts:
    return CompileArtifacts(
        compiled_package=CompiledPackage.from_dict(
            dict(payload.get("compiled_package", {}) or {})
        ),
        compile_report=dict(payload.get("compile_report", {}) or {}),
        scoring_plan=dict(payload.get("scoring_plan", {}) or {}),
        component_manifests=[
            dict(item)
            for item in payload.get("component_manifests", []) or []
            if isinstance(item, Mapping)
        ],
    )


def _annotate_compile_cache(
    artifacts: CompileArtifacts,
    *,
    cache_event: Mapping[str, Any],
) -> CompileArtifacts:
    cache_payload = dict(cache_event)
    artifacts.compiled_package.metadata["compile_cache"] = cache_payload
    artifacts.compile_report["compile_cache"] = cache_payload
    artifacts.compile_report["content_hash"] = stable_content_hash(
        artifacts.compile_report
    )
    return artifacts


def _warm_start_fraction(package: SkeletonPackage) -> float:
    requirements = dict(package.metadata.get("stage1_requirements", {}) or {})
    raw_value = requirements.get("warm_start_fraction")
    if raw_value is None:
        raw_value = os.environ.get(_WARM_START_FRACTION_ENV)
    fraction = _coerce_fraction(raw_value)
    if fraction is None:
        return 0.0
    return min(1.0, max(0.0, float(fraction)))


def _warm_start_config(package: SkeletonPackage) -> dict[str, Any] | None:
    fraction = _warm_start_fraction(package)
    if fraction <= 0.0:
        return None
    return {
        "fraction": float(fraction),
        "requested_seed_count": 0,
        "applied_seed_count": 0,
        "source": "previous_frontier",
        "available_seed_count": 0,
    }


def _normalize_component_mode(value: Any) -> str:
    normalized = str(value or _OVERLAY_MODE).strip().lower()
    return _REPLACE_MODE if normalized == _REPLACE_MODE else _OVERLAY_MODE


def _normalize_optional_component_name(value: Any) -> str | None:
    text = str(value or "").strip()
    return text.lower().replace("-", "_") if text else None


def _validate_compiled_component_contract(component: CustomComponentArtifact) -> None:
    component_spec = dict(component.component_spec)
    mode = _normalize_component_mode(component_spec.get("mode"))
    if mode != _REPLACE_MODE:
        return
    name = (
        str(component_spec.get("name") or component.name)
        .strip()
        .lower()
        .replace("-", "_")
    )
    replaces = _normalize_optional_component_name(component_spec.get("replaces"))
    if not is_replaceable(name):
        raise ValueError(f"replacement_mode_not_supported_for_node:{name}")
    if replaces != name:
        raise ValueError(f"replacement_mode_requires_replaces_self:{name}")


def build_attachment_record(path: str | Path, *, parser: str) -> AttachmentRecord:
    target = Path(path).resolve()
    suffix = target.suffix.lower()
    media_type = {
        ".json": "application/json",
        ".jsonl": "application/jsonl",
        ".csv": "text/csv",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }.get(suffix, "application/octet-stream")
    return AttachmentRecord(
        path=str(target),
        media_type=media_type,
        parser=parser,
        sha256=file_sha256(target),
    )


def authored_package_from_stage1(
    *,
    stage1: Any,
    input_bundle: Any,
    manifest_path: str | None = None,
    lineage_id: str | None = None,
    revision: int = 1,
    _emit_deprecation_warning: bool = True,
) -> SkeletonPackage:
    if _emit_deprecation_warning:
        warnings.warn(
            (
                "legacy_structured_stage1_authoring_deprecated:"
                "use_run_stage1_package_pipeline_for_migration_work"
            ),
            DeprecationWarning,
            stacklevel=2,
        )
    skeleton = stage1.skeleton_contract
    if skeleton is None:
        raise RuntimeError("stage1_requires_skeleton_contract_for_packaging")

    attachments = []
    input_paths = {
        "trace": getattr(input_bundle, "trace_path", None),
        "blocksim_spec": getattr(input_bundle, "blocksim_spec_path", None),
        "inputs_config": getattr(input_bundle, "inputs_config_path", None),
        "requirements": getattr(input_bundle, "requirements_path", None),
        "baseline_kpis": getattr(input_bundle, "baseline_kpis_path", None),
    }
    for parser_name, raw_path in input_paths.items():
        if raw_path:
            attachments.append(build_attachment_record(raw_path, parser=parser_name))

    lineage = lineage_id or deterministic_lineage_id(
        "structured_compat",
        str(getattr(input_bundle, "trace_path", "")),
        str(getattr(input_bundle, "blocksim_spec_path", "")),
        str(getattr(input_bundle, "inputs_config_path", "")),
        str(getattr(input_bundle, "requirements_path", "")),
        str(getattr(input_bundle, "baseline_kpis_path", "")),
    )
    request_envelope = RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage,
        revision=revision,
        request_text=(
            "Structured compatibility lane request derived from explicit Stage-1 inputs."
        ),
        input_mode="structured_compat",
        source_manifest=manifest_path,
        attachments=tuple(attachments),
        metadata={
            "compatibility_lane": True,
            "duration": getattr(input_bundle, "duration", "auto"),
            "skip_calibration": bool(getattr(input_bundle, "skip_calibration", False)),
            "use_llm": bool(getattr(input_bundle, "use_llm", False)),
        },
    )
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage,
        revision=revision,
        extracted_items=tuple(
            {
                "kind": key,
                "path": str(value.resolve()) if value is not None else None,
            }
            for key, value in input_paths.items()
            if value is not None
        ),
        warnings=tuple(
            str(item) for item in stage1.execution_context.get("warnings", []) or []
        ),
        unresolved_gaps=tuple(),
        metadata={"compatibility_lane": True},
    )
    design_brief = DesignBrief(
        artifact_kind="design_brief",
        lineage_id=lineage,
        revision=revision,
        summary=(
            "Structured compatibility design brief synthesized from Stage-1 context and "
            "the compiled skeleton contract."
        ),
        chain_profile=str(
            stage1.execution_context.get("chain_profile", skeleton.chain_profile)
        ),
        requested_capabilities=tuple(str(item) for item in skeleton.enabled_modules),
        enabled_modules=tuple(str(item) for item in skeleton.enabled_modules),
        objectives=dict(skeleton.objectives),
        constraints=tuple(dict(item) for item in skeleton.constraints),
        assumptions=tuple(str(item) for item in skeleton.assumptions),
        unresolved_gaps=tuple(),
        evidence_confidence=1.0,
        component_intents=tuple(),
        scoring_intent={
            "origin": "structured_compat",
            "default_primary_metric": (
                "blocksim_fit_error"
                if "blocksim_fit_error" in skeleton.objectives
                else next(iter(skeleton.objectives.keys()), "blocksim_fit_error")
            ),
        },
        metadata={
            "perceptions": dict(stage1.execution_context.get("perceptions", {})),
            "safety_decision": dict(
                stage1.execution_context.get("safety_decision", {})
            ),
        },
    )
    problem_formulation = problem_formulation_from_design_brief(
        design_brief,
        metadata={"compatibility_lane": True, "source": "structured_compat"},
    )
    evaluation_contract = evaluation_contract_from_design_brief(
        design_brief,
        compatibility_lane=True,
        metadata={"compatibility_lane": True, "source": "structured_compat"},
    )
    scoring_spec = evaluation_contract_to_scoring_spec(
        evaluation_contract,
        lineage_id=lineage,
        revision=revision,
        metadata={"compatibility_lane": True, "targets": dict(stage1.baseline_kpis)},
    )
    package = SkeletonPackage(
        artifact_kind="skeleton_package",
        lineage_id=lineage,
        revision=revision,
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        design_brief=design_brief,
        skeleton_contract=skeleton.to_dict(),
        scoring_spec=scoring_spec,
        custom_components=tuple(),
        metadata={
            "compatibility_lane": True,
            "stage1_requirements": runtime_safe_requirements(stage1.requirements),
            "baseline_kpis": dict(stage1.baseline_kpis),
            "duration_ticks": int(stage1.duration_ticks),
            "calibration_overrides": dict(stage1.calibration_overrides),
            "calibration_summary": dict(stage1.calibration_summary),
            "execution_context": dict(stage1.execution_context),
            "reference_family": str(
                stage1.execution_context.get("reference_family", "")
            ).strip(),
            "anchor_family": str(
                stage1.execution_context.get("anchor_family", "")
            ).strip(),
            "resolved_skill_set": list(
                stage1.execution_context.get("resolved_skill_set", []) or []
            ),
            "applied_capability_skills": list(
                stage1.execution_context.get("applied_capability_skills", []) or []
            ),
            "skeleton_resolution_mode": str(
                stage1.execution_context.get("skeleton_resolution_mode", "")
            ).strip(),
            "novel_components_required": list(
                dict(stage1.skeleton_authoring_contract).get(
                    "novel_components_required",
                    [],
                )
                or []
            ),
            "effective_parameter_surface": list(
                dict(stage1.skeleton_resolution_report).get(
                    "effective_parameter_surface",
                    [],
                )
                or []
            ),
            "effective_execution_schema": str(
                dict(stage1.skeleton_authoring_contract).get(
                    "default_execution_schema",
                    "core_block_v1",
                )
            ).strip()
            or "core_block_v1",
            "skeleton_authoring_contract": dict(stage1.skeleton_authoring_contract),
            "skeleton_resolution_report": dict(stage1.skeleton_resolution_report),
        },
    )
    return _apply_runtime_capability_contract(package)


def authored_package_from_skeleton_payload(
    *,
    skeleton_payload: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any] | None = None,
    requirements: Mapping[str, Any] | None = None,
    lineage_id: str | None = None,
    revision: int = 1,
    _emit_deprecation_warning: bool = True,
) -> SkeletonPackage:
    if _emit_deprecation_warning:
        warnings.warn(
            (
                "legacy_optimize_skeleton_authoring_deprecated:"
                "use_run_stage1_package_pipeline_or_request_native_authoring_for_migration_work"
            ),
            DeprecationWarning,
            stacklevel=2,
        )
    skeleton_dict = dict(skeleton_payload)
    lineage = lineage_id or deterministic_lineage_id(
        "optimize_compat",
        skeleton_dict.get("skeleton_id", ""),
        skeleton_dict,
    )
    request_envelope = RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage,
        revision=revision,
        request_text="Optimize compatibility lane request derived from existing skeleton contract.",
        input_mode="optimize_compat",
        attachments=tuple(),
        metadata={
            "compatibility_lane": True,
            "targets": dict(baseline_kpis or {}),
        },
    )
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage,
        revision=revision,
        extracted_items=tuple(),
        warnings=tuple(),
        unresolved_gaps=tuple(),
        metadata={"compatibility_lane": True},
    )
    design_brief = DesignBrief(
        artifact_kind="design_brief",
        lineage_id=lineage,
        revision=revision,
        summary="Compatibility design brief derived from an existing skeleton contract.",
        chain_profile=str(skeleton_dict.get("chain_profile", "")),
        requested_capabilities=tuple(
            str(item) for item in skeleton_dict.get("enabled_modules", []) or []
        ),
        enabled_modules=tuple(
            str(item) for item in skeleton_dict.get("enabled_modules", []) or []
        ),
        objectives={
            str(key): float(value)
            for key, value in dict(skeleton_dict.get("objectives", {}) or {}).items()
        },
        constraints=tuple(
            dict(item)
            for item in skeleton_dict.get("constraints", []) or []
            if isinstance(item, Mapping)
        ),
        assumptions=tuple(
            str(item) for item in skeleton_dict.get("assumptions", []) or []
        ),
        scoring_intent={"origin": "optimize_compat"},
        metadata={"compatibility_lane": True},
    )
    problem_formulation = problem_formulation_from_design_brief(
        design_brief,
        metadata={"compatibility_lane": True, "source": "optimize_compat"},
    )
    evaluation_contract = evaluation_contract_from_design_brief(
        design_brief,
        compatibility_lane=True,
        metadata={"compatibility_lane": True, "source": "optimize_compat"},
    )
    scoring_spec = evaluation_contract_to_scoring_spec(
        evaluation_contract,
        lineage_id=lineage,
        revision=revision,
        metadata={"compatibility_lane": True, "targets": dict(baseline_kpis or {})},
    )
    package = SkeletonPackage(
        artifact_kind="skeleton_package",
        lineage_id=lineage,
        revision=revision,
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        design_brief=design_brief,
        skeleton_contract=skeleton_dict,
        scoring_spec=scoring_spec,
        custom_components=tuple(),
        metadata={
            "compatibility_lane": True,
            "stage1_requirements": runtime_safe_requirements(requirements),
            "baseline_kpis": dict(baseline_kpis or {}),
            "reference_family": str(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "reference_family",
                    "",
                )
            ).strip(),
            "anchor_family": str(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "anchor_family",
                    "",
                )
            ).strip(),
            "resolved_skill_set": list(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "resolved_skill_set",
                    [],
                )
                or []
            ),
            "applied_capability_skills": list(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "applied_capability_skills",
                    [],
                )
                or []
            ),
            "skeleton_resolution_mode": str(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "skeleton_resolution_mode",
                    "",
                )
            ).strip(),
            "novel_components_required": list(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "novel_components_required",
                    [],
                )
                or []
            ),
            "effective_parameter_surface": list(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "effective_parameter_surface",
                    [],
                )
                or []
            ),
            "effective_execution_schema": str(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "effective_execution_schema",
                    "core_block_v1",
                )
            ).strip()
            or "core_block_v1",
            "skeleton_authoring_contract": dict(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "skeleton_authoring_contract",
                    {},
                )
                or {}
            ),
            "skeleton_resolution_report": dict(
                dict(skeleton_dict.get("metadata", {}) or {}).get(
                    "skeleton_resolution_report",
                    {},
                )
                or {}
            ),
        },
    )
    return _apply_runtime_capability_contract(package)


def _design_brief_from_skeleton_contract(
    *,
    skeleton_contract: SkeletonContract,
    lineage_id: str,
    revision: int,
    baseline_kpis: Mapping[str, Any] | None = None,
) -> DesignBrief:
    metadata = dict(skeleton_contract.metadata or {})
    primary_progress_metric = (
        str(
            dict(metadata.get("scoring_intent", {}) or {}).get(
                "primary_progress_metric",
                (
                    "blocksim_fit_error"
                    if "blocksim_fit_error" in skeleton_contract.objectives
                    else next(
                        iter(skeleton_contract.objectives.keys()), "blocksim_fit_error"
                    )
                ),
            )
        ).strip()
        or "blocksim_fit_error"
    )
    scoring_intent = dict(metadata.get("scoring_intent", {}) or {})
    if not scoring_intent:
        scoring_intent = {
            "origin": "skeleton_contract_rehydration",
            "primary_progress_metric": primary_progress_metric,
        }
    if baseline_kpis:
        scoring_intent = {
            **scoring_intent,
            "targets": dict(baseline_kpis),
        }

    return DesignBrief(
        artifact_kind="design_brief",
        lineage_id=lineage_id,
        revision=revision,
        summary=(
            str(metadata.get("summary", "")).strip()
            or "Request-native design brief derived from an existing skeleton contract."
        ),
        chain_profile=str(skeleton_contract.chain_profile),
        requested_capabilities=tuple(
            str(item) for item in skeleton_contract.enabled_modules
        ),
        enabled_modules=tuple(str(item) for item in skeleton_contract.enabled_modules),
        component_overrides=dict(metadata.get("component_overrides", {}) or {}),
        parameter_bounds={
            str(key): tuple(bounds)
            for key, bounds in skeleton_contract.parameter_bounds.items()
        },
        discrete_choices=tuple(
            dict(item) for item in skeleton_contract.discrete_choices or []
        ),
        objectives={
            str(key): float(value)
            for key, value in skeleton_contract.objectives.items()
        },
        constraints=tuple(dict(item) for item in skeleton_contract.constraints or []),
        interaction_template=(
            str(skeleton_contract.interaction_template).strip()
            if str(skeleton_contract.interaction_template or "").strip()
            else None
        ),
        assumptions=tuple(str(item) for item in skeleton_contract.assumptions or []),
        unresolved_gaps=tuple(str(item) for item in skeleton_contract.warnings or []),
        evidence_confidence=float(metadata.get("evidence_confidence", 1.0) or 1.0),
        component_intents=tuple(
            dict(item) for item in metadata.get("component_intents", []) or []
        ),
        scoring_intent=scoring_intent,
        metadata={
            **metadata,
            "request_native": True,
            "rehydrated_from_skeleton_contract": True,
            "skeleton_contract_hash": skeleton_contract.to_dict().get(
                "content_hash", ""
            ),
        },
    )


def authored_package_from_skeleton_contract(
    *,
    skeleton_contract: SkeletonContract | Mapping[str, Any],
    baseline_kpis: Mapping[str, Any] | None = None,
    requirements: Mapping[str, Any] | None = None,
    lineage_id: str | None = None,
    revision: int = 1,
) -> SkeletonPackage:
    """Rehydrate an authored package from an existing skeleton contract.

    This is the canonical replacement for direct optimize/benchmark callers that
    previously reached into the deprecated compatibility-lane helper. When a
    payload is explicitly marked as compatibility-lane, or request-native
    projection proves invalid for an older skeleton shape, the legacy helper is
    still used internally as a fallback so callers can migrate off the retired
    symbol name first.
    """

    skeleton_dict = (
        skeleton_contract.to_dict()
        if isinstance(skeleton_contract, SkeletonContract)
        else dict(skeleton_contract)
    )
    metadata = dict(skeleton_dict.get("metadata", {}) or {})
    if bool(metadata.get("compatibility_lane", False)):
        return authored_package_from_skeleton_payload(
            skeleton_payload=skeleton_dict,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            lineage_id=lineage_id,
            revision=revision,
            _emit_deprecation_warning=False,
        )

    try:
        normalized_contract = SkeletonContract.from_dict(skeleton_dict)
        lineage = lineage_id or deterministic_lineage_id(
            "request_native_skeleton",
            normalized_contract.skeleton_id,
            normalized_contract.to_dict(),
        )
        request_envelope = RequestEnvelope(
            artifact_kind="request_envelope",
            lineage_id=lineage,
            revision=revision,
            request_text=(
                "Request-native package rehydrated from an existing skeleton contract."
            ),
            input_mode="request_native_skeleton",
            attachments=tuple(),
            metadata={
                "request_native": True,
                "rehydrated_from_skeleton_contract": True,
                "targets": dict(baseline_kpis or {}),
            },
        )
        evidence_pack = EvidencePack(
            artifact_kind="evidence_pack",
            lineage_id=lineage,
            revision=revision,
            extracted_items=tuple(),
            warnings=tuple(),
            unresolved_gaps=tuple(
                str(item) for item in normalized_contract.warnings or []
            ),
            metadata={
                "request_native": True,
                "rehydrated_from_skeleton_contract": True,
            },
        )
        design_brief = _design_brief_from_skeleton_contract(
            skeleton_contract=normalized_contract,
            lineage_id=lineage,
            revision=revision,
            baseline_kpis=baseline_kpis,
        )
        problem_formulation = problem_formulation_from_design_brief(
            design_brief,
            metadata={
                "request_native": True,
                "source": "skeleton_contract_rehydration",
                "verification_outcome": "not_run",
            },
        )
        evaluation_contract = evaluation_contract_from_design_brief(
            design_brief,
            compatibility_lane=False,
            metadata={
                "request_native": True,
                "source": "skeleton_contract_rehydration",
            },
        )
        return authored_package_from_request_intake(
            request_envelope=request_envelope,
            evidence_pack=evidence_pack,
            design_brief=design_brief,
            problem_formulation=problem_formulation,
            evaluation_contract=evaluation_contract,
            skeleton_contract=normalized_contract,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            revision=revision,
        )
    except Exception:
        if bool(metadata.get("request_native", False)):
            raise
        return authored_package_from_skeleton_payload(
            skeleton_payload=skeleton_dict,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            lineage_id=lineage_id,
            revision=revision,
            _emit_deprecation_warning=False,
        )


def skeleton_contract_from_design_brief(
    design_brief: DesignBrief,
    *,
    revision: int | None = None,
) -> SkeletonContract:
    """Compile a request-native skeleton contract from a normalized design brief."""
    active_revision = int(revision if revision is not None else design_brief.revision)
    requested_resolution_mode = (
        str(
            dict(design_brief.metadata or {}).get(
                "skeleton_resolution_mode",
                "request_native_compiler_gap_fill",
            )
        ).strip()
        or "request_native_compiler_gap_fill"
    )
    authoring_contract = compile_skeleton_authoring_contract(
        chain_profile=design_brief.chain_profile,
        enabled_modules=design_brief.enabled_modules,
        capability_skill_names=(
            dict(design_brief.metadata or {}).get("applied_capability_skills")
            or dict(design_brief.metadata or {}).get("capability_skill_names")
            or ()
        ),
        parameter_bounds=design_brief.parameter_bounds,
        discrete_choices=design_brief.discrete_choices,
        objectives=design_brief.objectives,
        constraints=design_brief.constraints,
        interaction_template=design_brief.interaction_template,
        compatibility_lane=False,
        scoring_intent=design_brief.scoring_intent,
        resolution_mode=requested_resolution_mode,
    )
    payload = {
        "chain_profile": design_brief.chain_profile,
        "enabled_modules": list(authoring_contract.enabled_modules),
        "component_overrides": dict(design_brief.component_overrides),
        "parameter_bounds": {
            str(key): [float(bounds[0]), float(bounds[1])]
            for key, bounds in authoring_contract.effective_parameter_surface.parameter_bounds.items()
        },
        "objectives": dict(
            authoring_contract.default_scoring_scaffold.get("objectives", {})
        ),
        "constraints": [
            dict(item)
            for item in authoring_contract.default_scoring_scaffold.get(
                "constraints", []
            )
        ],
        "discrete_choices": [
            dict(item)
            for item in authoring_contract.effective_parameter_surface.discrete_choices
        ],
        "interaction_template": authoring_contract.interaction_template
        or DEFAULT_INTERACTION_TEMPLATE,
        "assumptions": list(design_brief.assumptions),
        "summary": design_brief.summary,
        "lineage_id": design_brief.lineage_id,
        "revision": active_revision,
    }
    digest = stable_content_hash(payload)[:16]
    skeleton = SkeletonContract(
        skeleton_id=f"skeleton_{digest}",
        chain_profile=str(design_brief.chain_profile),
        enabled_modules=list(authoring_contract.enabled_modules),
        interaction_template=authoring_contract.interaction_template
        or DEFAULT_INTERACTION_TEMPLATE,
        timeline=[],
        parameter_bounds=dict(
            authoring_contract.effective_parameter_surface.parameter_bounds
        ),
        discrete_choices=[
            dict(item)
            for item in authoring_contract.effective_parameter_surface.discrete_choices
        ],
        objectives=dict(
            authoring_contract.default_scoring_scaffold.get("objectives", {})
        ),
        constraints=[
            dict(item)
            for item in authoring_contract.default_scoring_scaffold.get(
                "constraints", []
            )
        ],
        assumptions=list(design_brief.assumptions),
        warnings=[
            *[str(item) for item in design_brief.unresolved_gaps],
            *list(authoring_contract.unresolved_gaps),
        ],
        metadata={
            "request_native": True,
            "design_brief_hash": design_brief.to_dict().get("content_hash", ""),
            "evidence_confidence": float(design_brief.evidence_confidence),
            "component_intents": [
                dict(item) for item in design_brief.component_intents
            ],
            "component_overrides": dict(design_brief.component_overrides),
            "scoring_intent": dict(design_brief.scoring_intent),
            "duration_ticks": 100,
            "revision": active_revision,
            "reference_family": authoring_contract.reference_family,
            "anchor_family": authoring_contract.anchor_family,
            "resolved_skill_set": list(authoring_contract.resolved_skill_set),
            "applied_capability_skills": list(
                authoring_contract.applied_capability_skills
            ),
            "skeleton_resolution_mode": authoring_contract.skeleton_resolution_mode,
            "effective_execution_schema": authoring_contract.default_execution_schema,
            "novel_components_required": list(
                authoring_contract.novel_components_required
            ),
            "effective_parameter_surface": list(
                authoring_contract.effective_parameter_surface.effective_parameter_keys
            ),
            "skeleton_authoring_contract": authoring_contract.to_dict(),
            "skeleton_resolution_report": authoring_contract.resolution_report(),
        },
    ).normalize()
    skeleton.validate()
    return skeleton


def authored_package_from_request_intake(
    *,
    request_envelope: RequestEnvelope,
    evidence_pack: EvidencePack,
    design_brief: DesignBrief,
    problem_formulation: ProblemFormulation | None = None,
    evaluation_contract: EvaluationContract | None = None,
    skeleton_contract: SkeletonContract,
    baseline_kpis: Mapping[str, Any] | None = None,
    requirements: Mapping[str, Any] | None = None,
    custom_components: tuple[CustomComponentArtifact, ...] = tuple(),
    revision: int | None = None,
) -> SkeletonPackage:
    """Build an authored package from request-native intake outputs."""
    active_revision = int(revision if revision is not None else design_brief.revision)
    compiled_problem_formulation = (
        problem_formulation
        if problem_formulation is not None
        else problem_formulation_from_design_brief(
            design_brief,
            metadata={"request_native": True, "source": "design_brief_projection"},
        )
    )
    compiled_evaluation_contract = (
        evaluation_contract
        if evaluation_contract is not None
        else evaluation_contract_from_design_brief(
            design_brief,
            compatibility_lane=False,
            metadata={"request_native": True, "source": "design_brief_projection"},
        )
    )
    problem_formulation_hash = compiled_problem_formulation.to_dict().get(
        "content_hash", ""
    )
    evaluation_contract_hash = compiled_evaluation_contract.to_dict().get(
        "content_hash", ""
    )
    normalization_warnings = list(compiled_evaluation_contract.normalization_warnings)
    evaluation_gate_report = build_evaluation_gate_report(
        evaluation_contract=compiled_evaluation_contract,
        problem_formulation=compiled_problem_formulation,
    )
    evaluation_gate_report_hash = stable_content_hash(
        evaluation_gate_report,
        exclude_fields=("generated_at_utc",),
    )
    verification_outcome = (
        str(
            dict(compiled_problem_formulation.metadata).get(
                "verification_outcome",
                dict(design_brief.metadata).get("verification_outcome", "not_run"),
            )
        ).strip()
        or "not_run"
    )
    scoring_spec = evaluation_contract_to_scoring_spec(
        compiled_evaluation_contract,
        lineage_id=design_brief.lineage_id,
        revision=active_revision,
        metadata={
            "request_native": True,
            "targets": dict(compiled_evaluation_contract.targets),
            "normalization_warnings": normalization_warnings,
            "problem_formulation_hash": problem_formulation_hash,
            "evaluation_contract_hash": evaluation_contract_hash,
            "evaluation_gate_report_hash": evaluation_gate_report_hash,
        },
    )
    package = SkeletonPackage(
        artifact_kind="skeleton_package",
        lineage_id=design_brief.lineage_id,
        revision=active_revision,
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        problem_formulation=compiled_problem_formulation,
        evaluation_contract=compiled_evaluation_contract,
        design_brief=design_brief,
        skeleton_contract=skeleton_contract.to_dict(),
        scoring_spec=scoring_spec,
        custom_components=tuple(custom_components),
        metadata={
            "compatibility_lane": False,
            "request_native": True,
            "baseline_kpis": dict(baseline_kpis or {}),
            "problem_formulation_hash": problem_formulation_hash,
            "evaluation_contract_hash": evaluation_contract_hash,
            "evaluation_normalization_warnings": normalization_warnings,
            "evaluation_gate_report": evaluation_gate_report,
            "evaluation_gate_report_hash": evaluation_gate_report_hash,
            "evaluation_gate_warnings": list(
                evaluation_gate_report.get("warnings", []) or []
            ),
            "orchestrator_worker": str(
                dict(compiled_problem_formulation.metadata).get("worker", "")
            ).strip(),
            "verifier_worker": str(
                dict(compiled_problem_formulation.metadata).get("verifier_worker", "")
            ).strip(),
            "verification_outcome": verification_outcome,
            "build_session_id": str(
                dict(compiled_problem_formulation.metadata).get("build_session_id", "")
            ).strip(),
            "stage1_requirements": {
                "chain_profile": skeleton_contract.chain_profile,
                "request_native": True,
                "package_scoped_runtime": True,
                **runtime_safe_requirements(requirements),
            },
            "agentic_authoring_mode": str(
                dict(requirements or {}).get("agentic_authoring_mode", "off")
            ),
            "enable_custom_runtime": bool(
                dict(requirements or {}).get("enable_custom_runtime", False)
            ),
            "reference_family": str(
                skeleton_contract.metadata.get("reference_family", "")
            ).strip(),
            "anchor_family": str(
                skeleton_contract.metadata.get("anchor_family", "")
            ).strip(),
            "resolved_skill_set": list(
                skeleton_contract.metadata.get("resolved_skill_set", []) or []
            ),
            "applied_capability_skills": list(
                skeleton_contract.metadata.get("applied_capability_skills", []) or []
            ),
            "skeleton_resolution_mode": str(
                skeleton_contract.metadata.get("skeleton_resolution_mode", "")
            ).strip(),
            "effective_execution_schema": str(
                skeleton_contract.metadata.get(
                    "effective_execution_schema", "core_block_v1"
                )
            ).strip()
            or "core_block_v1",
            "novel_components_required": list(
                skeleton_contract.metadata.get("novel_components_required", []) or []
            ),
            "effective_parameter_surface": list(
                skeleton_contract.metadata.get("effective_parameter_surface", []) or []
            ),
            "skeleton_authoring_contract": dict(
                skeleton_contract.metadata.get("skeleton_authoring_contract", {}) or {}
            ),
            "skeleton_resolution_report": dict(
                skeleton_contract.metadata.get("skeleton_resolution_report", {}) or {}
            ),
        },
    )
    return _apply_runtime_capability_contract(package)


def _compiled_component_manifests(
    components: tuple[CustomComponentArtifact, ...],
) -> list[Dict[str, Any]]:
    manifests: list[Dict[str, Any]] = []
    for component in components:
        _validate_compiled_component_contract(component)
        component_spec = dict(component.component_spec)
        manifests.append(
            {
                "name": component.name,
                "runtime_prefix": str(component_spec.get("runtime_prefix", "")),
                "insert_after": str(component_spec.get("insert_after", "execution")),
                "mode": str(component_spec.get("mode", "overlay")),
                "replaces": component_spec.get("replaces"),
                "allowed_state_reads": list(
                    component_spec.get("allowed_state_reads", []) or []
                ),
                "allowed_state_writes": list(
                    component_spec.get("allowed_state_writes", []) or []
                ),
                "required_runtime_keys": list(
                    component_spec.get("required_runtime_keys", []) or []
                ),
                "provided_runtime_keys": list(
                    component_spec.get("provided_runtime_keys", []) or []
                ),
                "component_spec": component_spec,
                "validation_report": dict(component.validation_report),
                "verifier_verdict": dict(component.verifier_verdict),
                "source_code": component.source_code,
                "metadata": dict(component.metadata),
            }
        )
    return manifests


def _compile_skeleton_package_uncached(package: SkeletonPackage) -> CompileArtifacts:
    capability_contract = (
        package.runtime_capability_contract
        if package.runtime_capability_contract is not None
        else build_runtime_capability_contract(authored_package=package)
    )
    capability_gate_metadata = _capability_gate_metadata(capability_contract)
    package_payload = _compile_observable_package_payload(package)
    skeleton_contract = dict(package_payload.get("skeleton_contract", {}) or {})
    compatibility_lane = bool(package.metadata.get("compatibility_lane", False))
    parameter_surface = compile_parameter_surface(
        parameter_bounds=skeleton_contract.get("parameter_bounds", {}),
        discrete_choices=skeleton_contract.get("discrete_choices", []),
        compatibility_lane=compatibility_lane,
    )
    skeleton_contract["parameter_bounds"] = {
        str(key): [float(bounds[0]), float(bounds[1])]
        for key, bounds in parameter_surface.parameter_bounds.items()
    }
    skeleton_contract["discrete_choices"] = [
        dict(item) for item in parameter_surface.discrete_choices
    ]

    component_manifests = _compiled_component_manifests(package.custom_components)
    agentic_authoring_mode = str(
        package.metadata.get(
            "agentic_authoring_mode",
            dict(package.metadata.get("stage1_requirements", {}) or {}).get(
                "agentic_authoring_mode", "off"
            ),
        )
        or "off"
    ).strip()
    enable_custom_runtime = bool(
        package.metadata.get(
            "enable_custom_runtime",
            dict(package.metadata.get("stage1_requirements", {}) or {}).get(
                "enable_custom_runtime", False
            ),
        )
    )
    parameter_admission = build_parameter_admission_result(
        raw_requested_parameter_bounds=skeleton_contract.get("parameter_bounds", {}),
        canonical_parameter_bounds=parameter_surface.parameter_bounds,
        component_manifests=component_manifests,
        mode=agentic_authoring_mode,
        enable_custom_runtime=enable_custom_runtime,
    )
    effective_parameter_keys = tuple(
        sorted(parameter_admission.parameter_bounds.keys())
    )
    discovery_report = _metadata_discovery_report(package.metadata)
    discovery_warnings = _parameter_surface_discovery_warnings(
        discovery_report=discovery_report,
        effective_parameter_keys=effective_parameter_keys,
    )
    discovery_report = _with_discovery_warnings(
        discovery_report,
        discovery_warnings,
    )
    skeleton_contract["parameter_bounds"] = {
        str(key): [float(bounds[0]), float(bounds[1])]
        for key, bounds in parameter_admission.parameter_bounds.items()
    }
    replacement_nodes = sorted(
        {
            str(manifest.get("replaces", "")).strip()
            for manifest in component_manifests
            if str(manifest.get("mode", "overlay")).strip().lower() == "replace"
            and str(manifest.get("replaces", "")).strip()
        }
    )
    effective_block_schema = (
        str(
            package.metadata.get("effective_execution_schema")
            or dict(skeleton_contract.get("metadata", {}) or {}).get(
                "effective_execution_schema",
                "core_block_v1",
            )
            or "core_block_v1"
        ).strip()
        or "core_block_v1"
    )
    for manifest in component_manifests:
        component_spec = dict(manifest.get("component_spec", {}) or {})
        if (
            str(component_spec.get("mode", "overlay")).strip().lower() == "replace"
            and str(component_spec.get("replaces", "")).strip().lower() == "execution"
        ):
            schema_id = str(component_spec.get("produced_block_schema", "")).strip()
            if schema_id:
                effective_block_schema = schema_id
                break

    scoring_spec = (
        package.scoring_spec
        if package.scoring_spec is not None
        else ScoringSpec(
            artifact_kind="scoring_spec",
            lineage_id=package.lineage_id,
            revision=package.revision,
            objectives=dict(
                skeleton_contract.get("objectives", {}) or {"blocksim_fit_error": 1.0}
            ),
            constraints=tuple(
                dict(item)
                for item in skeleton_contract.get("constraints", []) or []
                if isinstance(item, Mapping)
            ),
        )
    )
    scoring_plan = compile_scoring_spec(
        scoring_spec=scoring_spec,
        baseline_kpis=dict(package.metadata.get("baseline_kpis", {}) or {}),
        package_metadata={
            "compatibility_lane": compatibility_lane,
            "request_native": bool(package.metadata.get("request_native", False)),
            "effective_block_schema": effective_block_schema,
            "effective_tunable_parameters": list(effective_parameter_keys),
        },
    )
    objective_weights = {
        str(key): float(value)
        for key, value in dict(scoring_plan.get("objective_weights", {}) or {}).items()
    } or {"blocksim_fit_error": 1.0}
    primary_metric = str(
        scoring_plan.get("primary_progress_metric")
        or (
            "blocksim_fit_error"
            if "blocksim_fit_error" in objective_weights
            else next(iter(objective_weights.keys()))
        )
    )
    problem_formulation_hash = (
        package.problem_formulation.to_dict().get("content_hash", "")
        if package.problem_formulation is not None
        else str(package.metadata.get("problem_formulation_hash", ""))
    )
    evaluation_contract_hash = (
        package.evaluation_contract.to_dict().get("content_hash", "")
        if package.evaluation_contract is not None
        else str(package.metadata.get("evaluation_contract_hash", ""))
    )
    evaluation_normalization_warnings = list(
        package.metadata.get("evaluation_normalization_warnings", []) or []
    )
    evaluation_gate_report = dict(
        package.metadata.get("evaluation_gate_report", {}) or {}
    )
    evaluation_gate_report_hash = str(
        package.metadata.get("evaluation_gate_report_hash", "")
    ).strip()
    evaluation_gate_warnings = list(
        package.metadata.get("evaluation_gate_warnings", [])
        or evaluation_gate_report.get("warnings", [])
        or []
    )
    redesign_intent_hash = str(package.metadata.get("redesign_intent_hash", "")).strip()
    package_revision_contract_hash = str(
        package.metadata.get("package_revision_contract_hash", "")
    ).strip()
    revision_orchestrator_worker = str(
        package.metadata.get("revision_orchestrator_worker", "")
        or package.metadata.get("orchestrator_worker", "")
    ).strip()
    revision_verifier_worker = str(
        package.metadata.get("revision_verifier_worker", "")
        or package.metadata.get("verifier_worker", "")
    ).strip()
    warm_start_config = _warm_start_config(package)
    compile_report = {
        "artifact_kind": "compile_report",
        "schema_version": "1.0",
        "lineage_id": package.lineage_id,
        "revision": int(package.revision),
        "created_at_utc": utc_now_iso(),
        "compiler_version": "1.0",
        "compiled_from_hash": package_payload.get("content_hash", ""),
        "compiled_at_utc": utc_now_iso(),
        "warnings": [
            *list(parameter_surface.warnings),
            *list(parameter_admission.warnings),
            *discovery_warnings,
            *list(scoring_plan.get("schema_compatibility_warnings", []) or []),
            *list(capability_contract.capability_warnings),
        ],
        "component_count": len(component_manifests),
        "replacement_component_count": len(replacement_nodes),
        "replacement_nodes": replacement_nodes,
        "effective_block_schema": effective_block_schema,
        "effective_tunable_parameters": list(effective_parameter_keys),
        "parameter_admission_report": parameter_admission.to_dict(),
        "agentic_authoring_mode": agentic_authoring_mode,
        "enable_custom_runtime": bool(enable_custom_runtime),
        "reference_family": str(package.metadata.get("reference_family", "")).strip(),
        "anchor_family": str(package.metadata.get("anchor_family", "")).strip(),
        "resolved_skill_set": list(
            package.metadata.get("resolved_skill_set", []) or []
        ),
        "applied_capability_skills": list(
            package.metadata.get("applied_capability_skills", []) or []
        ),
        "skeleton_resolution_mode": str(
            package.metadata.get("skeleton_resolution_mode", "")
        ).strip(),
        "novel_components_required": list(
            package.metadata.get("novel_components_required", []) or []
        ),
        "objective_count": len(objective_weights),
        "primary_progress_metric": primary_metric,
        "compatibility_lane": compatibility_lane,
        "fit_metric_requested": bool(scoring_plan_requests_fit_metric(scoring_plan)),
        "verification_outcome": str(
            package.metadata.get("verification_outcome", "not_run")
        ),
        "problem_formulation_hash": problem_formulation_hash,
        "evaluation_contract_hash": evaluation_contract_hash,
        "evaluation_normalization_warnings": evaluation_normalization_warnings,
        "evaluation_gate_report_hash": evaluation_gate_report_hash,
        "evaluation_gate_warnings": evaluation_gate_warnings,
        "orchestrator_worker": str(
            package.metadata.get("orchestrator_worker", "")
        ).strip(),
        "verifier_worker": str(package.metadata.get("verifier_worker", "")).strip(),
        "redesign_intent_hash": redesign_intent_hash,
        "package_revision_contract_hash": package_revision_contract_hash,
        "revision_orchestrator_worker": revision_orchestrator_worker,
        "revision_verifier_worker": revision_verifier_worker,
        **capability_gate_metadata,
    }
    if discovery_report is not None:
        compile_report["parameter_surface_discovery_report"] = dict(discovery_report)
    if warm_start_config is not None:
        compile_report["warm_start"] = dict(warm_start_config)
    compile_report["content_hash"] = stable_content_hash(compile_report)
    runtime_requirements = {
        "package_scoped_runtime": True,
        **runtime_safe_requirements(package.metadata.get("stage1_requirements", {})),
        "effective_execution_schema": effective_block_schema,
        "effective_tunable_parameters": list(effective_parameter_keys),
        "agentic_authoring_mode": agentic_authoring_mode,
        "enable_custom_runtime": bool(enable_custom_runtime),
        "reference_family": str(package.metadata.get("reference_family", "")).strip(),
        "anchor_family": str(package.metadata.get("anchor_family", "")).strip(),
        "resolved_skill_set": list(
            package.metadata.get("resolved_skill_set", []) or []
        ),
        "applied_capability_skills": list(
            package.metadata.get("applied_capability_skills", []) or []
        ),
        "skeleton_resolution_mode": str(
            package.metadata.get("skeleton_resolution_mode", "")
        ).strip(),
        "problem_formulation_hash": problem_formulation_hash,
        "evaluation_contract_hash": evaluation_contract_hash,
        "evaluation_normalization_warnings": evaluation_normalization_warnings,
        "evaluation_gate_report_hash": evaluation_gate_report_hash,
        "evaluation_gate_warnings": evaluation_gate_warnings,
        "orchestrator_worker": str(
            package.metadata.get("orchestrator_worker", "")
        ).strip(),
        "verifier_worker": str(package.metadata.get("verifier_worker", "")).strip(),
        "verification_outcome": str(
            package.metadata.get("verification_outcome", "not_run")
        ),
        "redesign_intent_hash": redesign_intent_hash,
        "package_revision_contract_hash": package_revision_contract_hash,
        "revision_orchestrator_worker": revision_orchestrator_worker,
        "revision_verifier_worker": revision_verifier_worker,
        **capability_gate_metadata,
    }
    if warm_start_config is not None:
        runtime_requirements["warm_start_fraction"] = float(
            warm_start_config["fraction"]
        )
        runtime_requirements.setdefault(
            "warm_start_state",
            {
                "source": "previous_frontier",
                "frontier": [],
            },
        )
    compiled_metadata = {
        "compile_report_hash": compile_report["content_hash"],
        "scoring_plan_hash": scoring_plan["content_hash"],
        "compatibility_lane": compatibility_lane,
        "effective_block_schema": effective_block_schema,
        "effective_tunable_parameters": list(effective_parameter_keys),
        "parameter_surface_warnings": list(parameter_surface.warnings),
        "parameter_admission_report": parameter_admission.to_dict(),
        "parameter_admission_warnings": list(parameter_admission.warnings),
        "agentic_authoring_mode": agentic_authoring_mode,
        "enable_custom_runtime": bool(enable_custom_runtime),
        "replacement_component_count": len(replacement_nodes),
        "replacement_nodes": replacement_nodes,
        "reference_family": str(package.metadata.get("reference_family", "")).strip(),
        "anchor_family": str(package.metadata.get("anchor_family", "")).strip(),
        "resolved_skill_set": list(
            package.metadata.get("resolved_skill_set", []) or []
        ),
        "applied_capability_skills": list(
            package.metadata.get("applied_capability_skills", []) or []
        ),
        "skeleton_resolution_mode": str(
            package.metadata.get("skeleton_resolution_mode", "")
        ).strip(),
        "novel_components_required": list(
            package.metadata.get("novel_components_required", []) or []
        ),
        "effective_execution_schema": effective_block_schema,
        "problem_formulation_hash": problem_formulation_hash,
        "evaluation_contract_hash": evaluation_contract_hash,
        "evaluation_normalization_warnings": evaluation_normalization_warnings,
        "evaluation_gate_report_hash": evaluation_gate_report_hash,
        "evaluation_gate_warnings": evaluation_gate_warnings,
        "orchestrator_worker": str(
            package.metadata.get("orchestrator_worker", "")
        ).strip(),
        "verifier_worker": str(package.metadata.get("verifier_worker", "")).strip(),
        "verification_outcome": str(
            package.metadata.get("verification_outcome", "not_run")
        ),
        "redesign_intent_hash": redesign_intent_hash,
        "package_revision_contract_hash": package_revision_contract_hash,
        "revision_orchestrator_worker": revision_orchestrator_worker,
        "revision_verifier_worker": revision_verifier_worker,
        "effective_parameter_surface": list(
            package.metadata.get("effective_parameter_surface", []) or []
        )
        or list(effective_parameter_keys),
        **capability_gate_metadata,
        "runtime_capability_contract_hash": capability_contract.to_dict().get(
            "content_hash",
            "",
        ),
    }
    if discovery_report is not None:
        compiled_metadata["parameter_surface_discovery_report"] = dict(discovery_report)
        compiled_metadata["parameter_surface_discovery_warnings"] = list(
            discovery_warnings
        )
    if warm_start_config is not None:
        compiled_metadata["warm_start"] = dict(warm_start_config)
    compiled_package = CompiledPackage(
        artifact_kind="compiled_package",
        lineage_id=package.lineage_id,
        revision=package.revision,
        compiled_from_hash=package_payload.get("content_hash", ""),
        skeleton_contract=skeleton_contract,
        baseline_kpis=dict(package.metadata.get("baseline_kpis", {}) or {}),
        runtime_requirements=runtime_requirements,
        scoring_plan={
            key: value
            for key, value in scoring_plan.items()
            if key
            not in {
                "artifact_kind",
                "schema_version",
                "lineage_id",
                "revision",
                "created_at_utc",
                "compiler_version",
                "compiled_from_hash",
                "compiled_at_utc",
                "content_hash",
            }
        },
        custom_components=tuple(component_manifests),
        metadata=compiled_metadata,
    )
    return CompileArtifacts(
        compiled_package=compiled_package,
        compile_report=compile_report,
        scoring_plan=scoring_plan,
        component_manifests=component_manifests,
    )


def compile_skeleton_package(package: SkeletonPackage) -> CompileArtifacts:
    options = _compile_cache_options(package)
    capability_contract = (
        package.runtime_capability_contract
        if package.runtime_capability_contract is not None
        else build_runtime_capability_contract(authored_package=package)
    )
    package_payload = _compile_observable_package_payload(package)
    cache_key = _compile_cache_key(
        package,
        package_payload=package_payload,
        capability_contract_hash=capability_contract.to_dict().get("content_hash", ""),
    )
    entry_path = _compile_cache_entry_path(options.cache_root, cache_key)

    if options.clear and options.cache_root.exists():
        shutil.rmtree(options.cache_root, ignore_errors=True)
    if options.enabled:
        options.cache_root.mkdir(parents=True, exist_ok=True)
        if entry_path.is_file():
            payload = json.loads(entry_path.read_text(encoding="utf-8"))
            return _annotate_compile_cache(
                _compile_cache_artifacts(payload),
                cache_event=_compile_cache_event(
                    options=options,
                    cache_key=cache_key,
                    hit=True,
                    entry_path=entry_path,
                ),
            )

    artifacts = _compile_skeleton_package_uncached(package)
    if not options.enabled:
        return artifacts

    payload = _compile_cache_payload(artifacts)
    entry_path.parent.mkdir(parents=True, exist_ok=True)
    entry_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
    )
    return _annotate_compile_cache(
        artifacts,
        cache_event=_compile_cache_event(
            options=options,
            cache_key=cache_key,
            hit=False,
            entry_path=entry_path,
        ),
    )


def build_score_report(
    *,
    compiled_package: CompiledPackage,
    best_record: Any | None,
    summary: Mapping[str, Any],
) -> Dict[str, Any]:
    objective_values = {}
    accepted = False
    primary_value = None
    derived_metrics = {}
    acceptance_details: Dict[str, Any] = {}
    constraint_ratio = None
    warm_start_summary: Dict[str, Any] | None = None
    if best_record is not None:
        objective_values = dict(getattr(best_record, "best_objectives", {}) or {})
        accepted = bool(
            dict(getattr(best_record, "artifacts", {}) or {})
            .get("score_evaluation", {})
            .get(
                "acceptance_passed",
                getattr(best_record, "constraints_satisfied", False),
            )
        )
        score_evaluation = dict(
            dict(getattr(best_record, "artifacts", {}) or {}).get(
                "score_evaluation", {}
            )
            or {}
        )
        derived_metrics = dict(score_evaluation.get("derived_metrics", {}) or {})
        acceptance_details = dict(score_evaluation.get("acceptance_details", {}) or {})
        ratio = score_evaluation.get("constraint_ratio")
        if isinstance(ratio, (int, float)):
            constraint_ratio = float(ratio)
        optimization_result = dict(
            dict(getattr(best_record, "artifacts", {}) or {}).get(
                "optimization_output", {}
            )
            or {}
        )
        warm_start_candidate = dict(
            dict(optimization_result.get("optimization_result", {}) or {}).get(
                "summary", {}
            )
            or {}
        ).get("warm_start")
        if isinstance(warm_start_candidate, Mapping) and warm_start_candidate:
            warm_start_summary = dict(warm_start_candidate)
        primary_metric = str(
            compiled_package.scoring_plan.get(
                "primary_progress_metric", "blocksim_fit_error"
            )
        )
        if isinstance(objective_values.get(primary_metric), (int, float)):
            primary_value = float(objective_values[primary_metric])
        elif isinstance(derived_metrics.get(primary_metric), (int, float)):
            primary_value = float(derived_metrics[primary_metric])
    report = {
        "artifact_kind": "score_report",
        "schema_version": "1.0",
        "lineage_id": compiled_package.lineage_id,
        "revision": int(compiled_package.revision),
        "created_at_utc": utc_now_iso(),
        "status": "ok" if best_record is not None else "not_applicable",
        "primary_progress_metric": str(
            compiled_package.scoring_plan.get(
                "primary_progress_metric", "blocksim_fit_error"
            )
        ),
        "primary_progress_value": primary_value,
        "objective_values": objective_values,
        "derived_metrics": derived_metrics,
        "accepted": accepted,
        "acceptance_details": acceptance_details,
        "constraint_ratio": constraint_ratio,
        "best_iteration_index": summary.get("best_iteration_index"),
        "best_configuration": dict(summary.get("best_configuration") or {}),
        "fit_metric_requested": bool(
            compiled_package.scoring_plan.get("fit_metric_requested", False)
        ),
    }
    compile_cache_summary = dict(
        compiled_package.metadata.get("compile_cache", {}) or {}
    )
    if compile_cache_summary:
        report["compile_cache"] = compile_cache_summary
    if warm_start_summary is None:
        configured_warm_start = dict(
            compiled_package.metadata.get("warm_start", {}) or {}
        )
        if configured_warm_start:
            warm_start_summary = configured_warm_start
    if warm_start_summary:
        report["warm_start"] = warm_start_summary
    report["content_hash"] = stable_content_hash(report)
    return report


def revise_skeleton_package(
    package: SkeletonPackage,
    *,
    skeleton_contract: SkeletonContract,
    iteration_index: int,
    redesign_artifact: Mapping[str, Any] | None = None,
    feedback: Mapping[str, Any] | None = None,
    custom_components: tuple[CustomComponentArtifact, ...] | None = None,
    redesign_intent: RedesignIntent | None = None,
    package_revision_contract: PackageRevisionContract | None = None,
) -> SkeletonPackage:
    """Create the next authored package revision after a Stage-2 redesign."""
    next_revision = int(package.revision) + 1
    redesign_meta = dict(redesign_artifact or {})
    feedback_meta = dict(feedback or {})

    request_envelope = (
        RequestEnvelope.from_dict(
            {
                **package.request_envelope.to_dict(),
                "revision": next_revision,
                "created_at_utc": utc_now_iso(),
            }
        )
        if package.request_envelope is not None
        else None
    )
    evidence_pack = (
        EvidencePack.from_dict(
            {
                **package.evidence_pack.to_dict(),
                "revision": next_revision,
                "created_at_utc": utc_now_iso(),
            }
        )
        if package.evidence_pack is not None
        else None
    )
    design_brief = package.design_brief
    if design_brief is not None:
        brief_payload = design_brief.to_dict()
        brief_payload.update(
            {
                "revision": next_revision,
                "created_at_utc": utc_now_iso(),
                "enabled_modules": list(skeleton_contract.enabled_modules),
                "component_overrides": dict(
                    skeleton_contract.metadata.get("component_overrides", {})
                    or brief_payload.get("component_overrides", {})
                    or {}
                ),
                "parameter_bounds": {
                    str(key): [float(bounds[0]), float(bounds[1])]
                    for key, bounds in skeleton_contract.parameter_bounds.items()
                },
                "discrete_choices": [
                    dict(item) for item in skeleton_contract.discrete_choices
                ],
                "objectives": dict(skeleton_contract.objectives),
                "constraints": [dict(item) for item in skeleton_contract.constraints],
                "interaction_template": skeleton_contract.interaction_template,
            }
        )
        assumptions = list(brief_payload.get("assumptions", []) or [])
        assumptions.append(f"package_redesign_iteration:{int(iteration_index)}")
        brief_payload["assumptions"] = list(
            dict.fromkeys(str(item) for item in assumptions)
        )
        design_brief = DesignBrief.from_dict(brief_payload)
    problem_formulation = (
        problem_formulation_from_design_brief(
            design_brief,
            metadata={
                "source": "stage2_redesign_revision",
                "request_native": bool(package.metadata.get("request_native", False)),
                "worker": str(
                    package.metadata.get("revision_orchestrator_worker")
                    or package.metadata.get("orchestrator_worker", "")
                ).strip(),
                "verifier_worker": str(
                    package.metadata.get("revision_verifier_worker")
                    or package.metadata.get("verifier_worker", "")
                ).strip(),
                "build_session_id": str(
                    package.metadata.get("build_session_id", "")
                ).strip(),
                "verification_outcome": str(
                    package.metadata.get("verification_outcome", "not_run")
                ).strip()
                or "not_run",
            },
        )
        if design_brief is not None
        else (
            ProblemFormulation.from_dict(
                {
                    **package.problem_formulation.to_dict(),
                    "revision": next_revision,
                    "created_at_utc": utc_now_iso(),
                }
            )
            if package.problem_formulation is not None
            else None
        )
    )
    evaluation_contract = (
        evaluation_contract_from_design_brief(
            design_brief,
            compatibility_lane=bool(package.metadata.get("compatibility_lane", False)),
            metadata={
                "source": "stage2_redesign_revision",
                "request_native": bool(package.metadata.get("request_native", False)),
            },
        )
        if design_brief is not None
        else (
            EvaluationContract.from_dict(
                {
                    **package.evaluation_contract.to_dict(),
                    "revision": next_revision,
                    "created_at_utc": utc_now_iso(),
                }
            )
            if package.evaluation_contract is not None
            else None
        )
    )

    scoring_spec = (
        evaluation_contract_to_scoring_spec(
            evaluation_contract,
            lineage_id=package.lineage_id,
            revision=next_revision,
            metadata={
                "request_native": bool(package.metadata.get("request_native", False)),
                "targets": (
                    dict(evaluation_contract.targets)
                    if evaluation_contract is not None
                    else {}
                ),
            },
        )
        if evaluation_contract is not None
        else (
            ScoringSpec.from_dict(
                {
                    **package.scoring_spec.to_dict(),
                    "revision": next_revision,
                    "created_at_utc": utc_now_iso(),
                    "objectives": dict(skeleton_contract.objectives),
                    "constraints": [
                        dict(item) for item in skeleton_contract.constraints
                    ],
                    "primary_progress_metric": str(
                        package.scoring_spec.to_dict().get("primary_progress_metric")
                        or (
                            "blocksim_fit_error"
                            if "blocksim_fit_error" in skeleton_contract.objectives
                            else next(
                                iter(skeleton_contract.objectives.keys()),
                                "blocksim_fit_error",
                            )
                        )
                    ),
                }
            )
            if package.scoring_spec is not None
            else None
        )
    )

    problem_formulation_hash = (
        problem_formulation.to_dict().get("content_hash", "")
        if problem_formulation is not None
        else str(package.metadata.get("problem_formulation_hash", ""))
    )
    evaluation_contract_hash = (
        evaluation_contract.to_dict().get("content_hash", "")
        if evaluation_contract is not None
        else str(package.metadata.get("evaluation_contract_hash", ""))
    )
    evaluation_gate_report = (
        build_evaluation_gate_report(
            evaluation_contract=evaluation_contract,
            problem_formulation=problem_formulation,
        )
        if evaluation_contract is not None and problem_formulation is not None
        else dict(package.metadata.get("evaluation_gate_report", {}) or {})
    )
    evaluation_gate_report_hash = (
        stable_content_hash(
            evaluation_gate_report,
            exclude_fields=("generated_at_utc",),
        )
        if evaluation_gate_report
        else str(package.metadata.get("evaluation_gate_report_hash", ""))
    )

    metadata = dict(package.metadata)
    history = list(metadata.get("revision_history", []) or [])
    history.append(
        {
            "revision": next_revision,
            "iteration_index": int(iteration_index),
            "reason": str(redesign_meta.get("reason", "stage2_redesign")),
            "input_skeleton_id": str(redesign_meta.get("input_skeleton_id", "")),
            "output_skeleton_id": str(redesign_meta.get("output_skeleton_id", "")),
            "feedback": feedback_meta,
        }
    )
    metadata.update(
        {
            "parent_package_hash": package.to_dict().get("content_hash", ""),
            "last_redesign_iteration": int(iteration_index),
            "last_redesign_artifact": redesign_meta,
            "problem_formulation_hash": problem_formulation_hash,
            "evaluation_contract_hash": evaluation_contract_hash,
            "evaluation_gate_report": evaluation_gate_report,
            "evaluation_gate_report_hash": evaluation_gate_report_hash,
            "evaluation_gate_warnings": list(
                evaluation_gate_report.get("warnings", []) or []
            ),
            "redesign_intent": (
                redesign_intent.to_dict()
                if redesign_intent is not None
                else dict(metadata.get("redesign_intent", {}) or {})
            ),
            "redesign_intent_hash": (
                redesign_intent.to_dict().get("content_hash", "")
                if redesign_intent is not None
                else str(metadata.get("redesign_intent_hash", ""))
            ),
            "package_revision_contract": (
                package_revision_contract.to_dict()
                if package_revision_contract is not None
                else dict(metadata.get("package_revision_contract", {}) or {})
            ),
            "package_revision_contract_hash": (
                package_revision_contract.to_dict().get("content_hash", "")
                if package_revision_contract is not None
                else str(metadata.get("package_revision_contract_hash", ""))
            ),
            "revision_orchestrator_worker": str(
                metadata.get("revision_orchestrator_worker")
                or metadata.get("orchestrator_worker", "")
            ).strip(),
            "revision_verifier_worker": str(
                metadata.get("revision_verifier_worker")
                or metadata.get("verifier_worker", "")
            ).strip(),
            "revision_history": history,
        }
    )

    package = SkeletonPackage(
        artifact_kind="skeleton_package",
        lineage_id=package.lineage_id,
        revision=next_revision,
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        design_brief=design_brief,
        skeleton_contract=skeleton_contract.to_dict(),
        scoring_spec=scoring_spec,
        custom_components=(
            tuple(custom_components)
            if custom_components is not None
            else tuple(package.custom_components)
        ),
        metadata=metadata,
    )
    return _apply_runtime_capability_contract(package)


__all__ = [
    "CompileArtifacts",
    "authored_package_from_request_intake",
    "authored_package_from_skeleton_contract",
    "authored_package_from_skeleton_payload",
    "authored_package_from_stage1",
    "build_attachment_record",
    "build_score_report",
    "compile_skeleton_package",
    "deterministic_lineage_id",
    "revise_skeleton_package",
    "skeleton_contract_from_design_brief",
]
