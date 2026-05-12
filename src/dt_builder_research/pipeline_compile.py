"""Compile-bridge helpers for the research builder pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from .contracts import RequestPack, SkeletonDraft
from dt_builder_backend.interfaces.contracts import WorkerClient
from dt_builder_backend.packages.compiler import (
    authored_package_from_request_intake,
    build_attachment_record,
    compile_skeleton_package,
    deterministic_lineage_id,
    skeleton_contract_from_design_brief,
)
from dt_builder_backend.packages.components import synthesize_custom_components
from dt_builder_backend.packages.contracts import (
    DesignBrief,
    EvidencePack,
    RequestEnvelope,
)
from dt_builder_backend.packages.evaluation import (
    evaluation_contract_from_design_brief,
    problem_formulation_from_design_brief,
)
from dt_builder_backend.packages.pipeline import load_baseline_kpis_from_attachments


def _lineage_id(request_text: str, attachments: Sequence[str]) -> str:
    return deterministic_lineage_id(
        "dt_builder_research",
        str(request_text),
        [str(Path(item).resolve()) for item in attachments],
    )


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value > 0 and value.is_integer() else None
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _duration_ticks_from_requirements(
    requirements: Mapping[str, Any] | None,
) -> int | None:
    payload = dict(requirements or {})
    for key in ("max_ticks", "duration_ticks", "trace_block_count"):
        duration_ticks = _positive_int(payload.get(key))
        if duration_ticks is not None:
            return duration_ticks
    return None


def _thread_duration_metadata(
    *,
    skeleton_contract: Any,
    request_envelope: Any,
    runtime_requirements: Mapping[str, Any] | None,
) -> None:
    duration_ticks = _duration_ticks_from_requirements(runtime_requirements)
    if duration_ticks is None:
        return
    skeleton_contract.metadata["duration_ticks"] = duration_ticks
    skeleton_contract.metadata["max_ticks"] = duration_ticks
    request_metadata = getattr(request_envelope, "metadata", None)
    if isinstance(request_metadata, dict):
        request_metadata["duration_ticks"] = duration_ticks
        request_metadata["max_ticks"] = duration_ticks


def _request_envelope(
    *,
    lineage_id: str,
    request_text: str,
    attachments: Sequence[str],
) -> RequestEnvelope:
    return RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage_id,
        revision=1,
        request_text=str(request_text),
        input_mode="request_native_research",
        attachments=tuple(
            build_attachment_record(path, parser="path_reference")
            for path in attachments
        ),
        metadata={"builder": "dt_builder_research", "workflow": "app_server_first"},
    )


def _evidence_pack(
    *,
    lineage_id: str,
    request_pack: RequestPack,
) -> EvidencePack:
    items = [
        {
            "kind": item.kind,
            "path": item.path,
            "exists": item.exists,
            "notes": item.notes,
        }
        for item in request_pack.attachment_inventory
    ]
    return EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage_id,
        revision=1,
        extracted_items=tuple(items),
        warnings=tuple(),
        unresolved_gaps=tuple(request_pack.unresolved_gaps),
        metadata={
            "builder": "dt_builder_research",
            "evidence_summary": list(request_pack.evidence_summary),
            "evaluation_signals": list(request_pack.evaluation_signals),
        },
    )


def _design_brief_from_skeleton_draft(
    *,
    draft: SkeletonDraft,
    request_pack: RequestPack,
    lineage_id: str,
    revision: int = 1,
    selected_skills: Sequence[str] = (),
    selected_seeds: Sequence[str] = (),
) -> DesignBrief:
    parameter_bounds = {
        item.parameter_key: item.to_bound_pair() for item in draft.parameter_intents
    }
    objective_weights = {
        spec.name: float(spec.weight) for spec in draft.objective_specs
    } or {"blocksim_fit_error": 1.0}
    scoring_intent = {
        "objectives": {
            spec.name: spec.to_scoring_record() for spec in draft.objective_specs
        },
        "derived_metrics": [dict(item) for item in draft.derived_metrics],
        "constraints": [item.to_dict() for item in draft.constraints],
        "acceptance_rules": dict(draft.acceptance_rules),
        # The outer candidate loop owns structural search in this prototype.
        "redesign_policy": {
            "enabled": False,
            "notes": "disabled_in_dt_builder_research",
        },
        "targets": {
            "requested_outcomes": list(request_pack.requested_outcomes),
            "evaluation_signals": list(request_pack.evaluation_signals),
        },
        "parameter_priors": dict(draft.parameter_priors),
        "primary_progress_metric": str(draft.primary_progress_metric),
    }
    payload = {
        "artifact_kind": "design_brief",
        "lineage_id": lineage_id,
        "revision": revision,
        "summary": draft.summary or request_pack.normalized_problem,
        "chain_profile": draft.chain_profile,
        "requested_capabilities": list(draft.requested_capabilities),
        "enabled_modules": list(draft.enabled_modules),
        "component_overrides": {},
        "parameter_bounds": {
            key: [float(bounds[0]), float(bounds[1])]
            for key, bounds in parameter_bounds.items()
        },
        "discrete_choices": [item.to_dict() for item in draft.discrete_choices],
        "objectives": objective_weights,
        "constraints": [item.to_dict() for item in draft.constraints],
        "interaction_template": None,
        "assumptions": list(
            dict.fromkeys([*request_pack.assumptions, *draft.assumptions])
        ),
        "unresolved_gaps": list(
            dict.fromkeys([*request_pack.unresolved_gaps, *draft.unresolved_gaps])
        ),
        "evidence_confidence": float(draft.evidence_confidence),
        "component_intents": [dict(item) for item in draft.component_intents],
        "scoring_intent": scoring_intent,
        "metadata": {
            **dict(draft.metadata),
            "builder": "dt_builder_research",
            "workflow": "app_server_first",
            "request_pack": request_pack.to_dict(),
            "selected_skills": list(selected_skills),
            "selected_seeds": list(selected_seeds),
            "component_selections": [dict(item) for item in draft.component_selections],
            "skeleton_rationale": draft.rationale,
        },
    }
    return DesignBrief.from_dict(payload)


def _compiled_skeleton_payload(
    *,
    skeleton_contract: Any,
    evaluation_contract: Any,
    compiled_artifacts: Any,
) -> dict[str, Any]:
    compiled_package = compiled_artifacts.compiled_package
    capability_contract = dict(compiled_package.metadata or {}).get(
        "runtime_capability_contract",
        dict(compiled_artifacts.compile_report).get("runtime_capability_contract", {}),
    )
    return {
        "skeleton_id": str(getattr(skeleton_contract, "skeleton_id", "")),
        "chain_profile": str(getattr(skeleton_contract, "chain_profile", "")),
        "enabled_modules": list(
            getattr(skeleton_contract, "enabled_modules", []) or []
        ),
        "parameter_bounds": dict(
            getattr(skeleton_contract, "parameter_bounds", {}) or {}
        ),
        "discrete_choices": list(
            getattr(skeleton_contract, "discrete_choices", []) or []
        ),
        "objectives": dict(getattr(skeleton_contract, "objectives", {}) or {}),
        "constraints": list(getattr(skeleton_contract, "constraints", []) or []),
        "warnings": list(getattr(skeleton_contract, "warnings", []) or []),
        "evaluation_contract": evaluation_contract.to_dict(),
        "runtime_capability_contract": dict(capability_contract or {}),
        "compile_report": dict(compiled_artifacts.compile_report),
        "compiled_package_hash": compiled_package.to_dict().get("content_hash", ""),
    }


def _compile_package_from_skeleton_draft(
    *,
    request_text: str,
    attachments: Sequence[str],
    request_pack: RequestPack,
    skeleton_draft: SkeletonDraft,
    selected_skills: Sequence[str],
    selected_seeds: Sequence[str] = (),
    agentic_authoring_mode: str | None = None,
    enable_custom_runtime: bool = True,
    component_synthesis_workers: int = 1,
    worker_client: WorkerClient | None = None,
    worker_name: str = "codex_app_server",
    verifier_client: WorkerClient | None = None,
    verifier_name: str = "codex_app_server",
    cwd: str | None = None,
    runtime_requirements: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    lineage_id = _lineage_id(request_text, attachments)
    resolved_agentic_authoring_mode = (
        str(agentic_authoring_mode).strip()
        if agentic_authoring_mode is not None and str(agentic_authoring_mode).strip()
        else ("admit" if bool(enable_custom_runtime) else "off")
    )
    baseline_kpis = load_baseline_kpis_from_attachments(attachments)
    request_envelope = _request_envelope(
        lineage_id=lineage_id,
        request_text=request_text,
        attachments=attachments,
    )
    evidence_pack = _evidence_pack(lineage_id=lineage_id, request_pack=request_pack)
    design_brief = _design_brief_from_skeleton_draft(
        draft=skeleton_draft,
        request_pack=request_pack,
        lineage_id=lineage_id,
        selected_skills=selected_skills,
        selected_seeds=selected_seeds,
    )
    problem_formulation = problem_formulation_from_design_brief(
        design_brief,
        metadata={
            "builder": "dt_builder_research",
            "request_pack": request_pack.to_dict(),
            "verification_outcome": "not_run",
        },
    )
    evaluation_contract = evaluation_contract_from_design_brief(
        design_brief,
        compatibility_lane=False,
        metadata={
            "builder": "dt_builder_research",
            "request_pack": request_pack.to_dict(),
        },
    )
    skeleton_contract = skeleton_contract_from_design_brief(design_brief)
    runtime_requirement_payload = dict(runtime_requirements or {})
    _thread_duration_metadata(
        skeleton_contract=skeleton_contract,
        request_envelope=request_envelope,
        runtime_requirements=runtime_requirement_payload,
    )
    package_requirements = {
        "request_native": True,
        "agent_mode": "research_app_server",
        "orchestrator_worker": "codex_app_server",
        "runtime_codegen": (
            "package_scoped" if bool(enable_custom_runtime) else "disabled"
        ),
        "agentic_authoring_mode": resolved_agentic_authoring_mode,
        "enable_custom_runtime": bool(enable_custom_runtime),
        "selected_skills": list(selected_skills),
        **runtime_requirement_payload,
    }
    provisional_package = authored_package_from_request_intake(
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        design_brief=design_brief,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        skeleton_contract=skeleton_contract,
        baseline_kpis=baseline_kpis,
        custom_components=tuple(),
        requirements=package_requirements,
    )
    custom_components = tuple()
    if bool(enable_custom_runtime) and design_brief.component_intents:
        if worker_client is None or verifier_client is None:
            raise RuntimeError("custom_runtime_worker_client_missing")
        resolved_cwd = str(Path(cwd or Path.cwd()).resolve())
        custom_components = synthesize_custom_components(
            design_brief=design_brief,
            worker_client=worker_client,
            worker_name=str(worker_name),
            bundle_paths=tuple(),
            bundle_manifest_path=None,
            verifier_client=verifier_client,
            verifier_name=str(verifier_name),
            verifier_bundle_paths=tuple(),
            verifier_bundle_manifest_path=None,
            worker_cwd=resolved_cwd,
            verifier_cwd=resolved_cwd,
            runtime_capability_contract=provisional_package.runtime_capability_contract,
            benchmark_metadata={
                "builder": "dt_builder_research",
                "enable_custom_runtime": True,
                "selected_skills": list(selected_skills),
                "selected_seeds": list(selected_seeds),
            },
            max_workers=int(component_synthesis_workers),
        )
    authored_package = (
        authored_package_from_request_intake(
            request_envelope=request_envelope,
            evidence_pack=evidence_pack,
            design_brief=design_brief,
            problem_formulation=problem_formulation,
            evaluation_contract=evaluation_contract,
            skeleton_contract=skeleton_contract,
            baseline_kpis=baseline_kpis,
            custom_components=tuple(custom_components),
            requirements=package_requirements,
        )
        if custom_components
        else provisional_package
    )
    compiled_artifacts = compile_skeleton_package(authored_package)
    compiled_skeleton = _compiled_skeleton_payload(
        skeleton_contract=skeleton_contract,
        evaluation_contract=evaluation_contract,
        compiled_artifacts=compiled_artifacts,
    )
    return {
        "lineage_id": lineage_id,
        "request_envelope": request_envelope,
        "evidence_pack": evidence_pack,
        "design_brief": design_brief,
        "problem_formulation": problem_formulation,
        "evaluation_contract": evaluation_contract,
        "skeleton_contract": skeleton_contract,
        "baseline_kpis": dict(baseline_kpis),
        "authored_package": authored_package,
        "custom_components": tuple(custom_components),
        "compiled_artifacts": compiled_artifacts,
        "compiled_skeleton": compiled_skeleton,
    }
