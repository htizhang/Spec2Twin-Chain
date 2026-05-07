"""Compiler-owned Stage-2 redesign and package-revision helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Sequence

from dt_builder_backend.builder.stage0.intake import _sanitize_fidelity_limitation_text
from dt_builder_backend.builder.shared import extract_json
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.interfaces import WorkerClient, WorkerRequest
from dt_builder_backend.orchestration import (
    build_orchestration_rules as _shared_orchestration_rules,
    normalize_orchestration_metadata as _shared_orchestration_metadata,
)

from .compiler import authored_package_from_request_intake
from .contracts import (
    DesignBrief,
    EvidencePack,
    PackageRevisionContract,
    RedesignIntent,
    RequestEnvelope,
    RevisionGapContract,
    SkeletonPackage,
    RuntimeCapabilityContract,
    utc_now_iso,
)
from .evaluation import canonical_metric_name, evaluation_contract_from_design_brief
from .normalization_assets import normalization_asset_hit, resolve_normalization_asset
from .runtime_capabilities import build_runtime_capability_prompt_context

_ALLOWED_COMPONENT_INTENT_FIELDS = {
    "name",
    "description",
    "insert_after",
    "runtime_prefix",
    "mode",
    "replaces",
    "parameters",
    "metadata",
}
_ALLOWED_SCORING_FIELDS = (
    "derived_metrics",
    "objectives",
    "acceptance_rules",
    "redesign_policy",
    "targets",
    "primary_progress_metric",
    "parameter_priors",
)
_FROZEN_PACKAGE_FIELDS = (
    "chain_profile",
    "enabled_modules",
    "component_overrides",
    "reference_family",
    "anchor_family",
    "resolved_skill_set",
    "applied_capability_skills",
    "skeleton_resolution_mode",
    "effective_execution_schema",
)
_PACKAGE_REDESIGN_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "unresolved_gaps": {"type": "array", "items": {"type": "string"}},
        "revision_gap_updates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "gap_id": {"type": "string"},
                    "component_intents": {"type": "array"},
                    "scoring_updates": {"type": "object"},
                },
                "required": ["gap_id"],
                "additionalProperties": True,
            },
        },
    },
    "required": ["summary", "revision_gap_updates"],
    "additionalProperties": False,
}


def _orchestration_metadata(
    benchmark_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return _shared_orchestration_metadata(benchmark_metadata)


def _orchestration_rules(benchmark_metadata: Mapping[str, Any] | None) -> list[str]:
    return _shared_orchestration_rules(
        benchmark_metadata,
        task_label="package-redesign task",
        final_artifact="JSON object",
    )


def _coerce_objective_weights(payload: Mapping[str, Any]) -> Dict[str, float]:
    objectives: Dict[str, float] = {}
    for key, value in dict(payload or {}).items():
        name = str(key).strip()
        if not name:
            continue
        if isinstance(value, Mapping):
            try:
                objectives[name] = float(value.get("weight", 1.0))
            except (TypeError, ValueError):
                objectives[name] = 1.0
            continue
        try:
            objectives[name] = float(value)
        except (TypeError, ValueError):
            objectives[name] = 1.0
    return objectives


def _clone_request_envelope(
    request_envelope: RequestEnvelope,
    *,
    revision: int,
) -> RequestEnvelope:
    return RequestEnvelope.from_dict(
        {
            **request_envelope.to_dict(),
            "revision": int(revision),
            "created_at_utc": utc_now_iso(),
        }
    )


def _clone_evidence_pack(
    evidence_pack: EvidencePack,
    *,
    revision: int,
) -> EvidencePack:
    return EvidencePack.from_dict(
        {
            **evidence_pack.to_dict(),
            "revision": int(revision),
            "created_at_utc": utc_now_iso(),
        }
    )


def _effective_execution_schema(
    package: SkeletonPackage,
    skeleton_contract: SkeletonContract,
) -> str:
    return (
        str(
            package.metadata.get("effective_execution_schema")
            or skeleton_contract.metadata.get(
                "effective_execution_schema", "core_block_v1"
            )
            or "core_block_v1"
        ).strip()
        or "core_block_v1"
    )


def _effective_parameter_keys(
    package: SkeletonPackage,
    skeleton_contract: SkeletonContract,
) -> tuple[str, ...]:
    from_metadata = [
        str(item).strip()
        for item in package.metadata.get("effective_parameter_surface", []) or []
        if str(item).strip()
    ]
    if from_metadata:
        return tuple(dict.fromkeys(from_metadata))
    if package.problem_formulation is not None:
        keys = list(package.problem_formulation.parameter_bounds.keys())
        keys.extend(
            str(item.get("parameter", "")).strip()
            for item in package.problem_formulation.discrete_choices
            if isinstance(item, Mapping)
        )
        cleaned = [item for item in keys if item]
        if cleaned:
            return tuple(dict.fromkeys(cleaned))
    return tuple(str(key) for key in dict(skeleton_contract.parameter_bounds).keys())


def _current_objective_ids(
    package: SkeletonPackage,
    skeleton_contract: SkeletonContract,
) -> tuple[str, ...]:
    if (
        package.evaluation_contract is not None
        and package.evaluation_contract.objective_ids
    ):
        return tuple(package.evaluation_contract.objective_ids)
    if package.design_brief is not None and package.design_brief.scoring_intent.get(
        "objective_ids"
    ):
        return tuple(
            str(item)
            for item in package.design_brief.scoring_intent.get("objective_ids", [])
            or []
            if str(item).strip()
        )
    scoring_objectives = dict(
        (
            package.design_brief.scoring_intent
            if package.design_brief is not None
            else {}
        ).get(
            "objectives",
            {},
        )
        or {}
    )
    if scoring_objectives:
        return tuple(str(key) for key in scoring_objectives.keys())
    return tuple(str(key) for key in dict(skeleton_contract.objectives).keys())


def _component_action_records(package: SkeletonPackage) -> tuple[Dict[str, Any], ...]:
    existing_intents = [
        str(item.get("name", "")).strip()
        for item in (
            package.design_brief.component_intents
            if package.design_brief is not None
            else ()
        )
        if isinstance(item, Mapping) and str(item.get("name", "")).strip()
    ]
    existing_components = [
        str(item.name).strip()
        for item in package.custom_components
        if str(item.name).strip()
    ]
    records = [
        {"action": "keep", "target": "package_component_intents"},
        {"action": "replace", "target": "package_component_intents"},
        {"action": "clear", "target": "package_component_intents"},
    ]
    if existing_intents:
        records.append(
            {"action": "existing_component_intents", "names": existing_intents}
        )
    if existing_components:
        records.append(
            {"action": "existing_custom_components", "names": existing_components}
        )
    return tuple(records)


def compile_redesign_intent(
    package: SkeletonPackage,
    *,
    skeleton_contract: SkeletonContract,
    feedback: Mapping[str, Any] | None,
    redesign_artifact: Mapping[str, Any] | None,
    iteration_index: int,
) -> RedesignIntent:
    feedback_payload = dict(feedback or {})
    redesign_payload = dict(redesign_artifact or {})
    normalization_asset_hits: list[dict[str, Any]] = []
    evaluation_contract = package.evaluation_contract or (
        evaluation_contract_from_design_brief(
            package.design_brief,
            compatibility_lane=bool(package.metadata.get("compatibility_lane", False)),
            metadata={"source": "redesign_projection"},
        )
        if package.design_brief is not None
        else None
    )
    primary_progress_metric = canonical_metric_name(
        feedback_payload.get("primary_progress_metric")
        or (
            evaluation_contract.primary_progress_metric
            if evaluation_contract is not None
            else package.metadata.get("primary_progress_metric", "blocksim_fit_error")
        )
        or "blocksim_fit_error",
        asset_hits=normalization_asset_hits,
    )
    failing_objectives: list[str] = []
    if not bool(feedback_payload.get("acceptance_passed", False)):
        failing_objectives.append(primary_progress_metric)
    for name in feedback_payload.get("violated_constraints", []) or []:
        candidate = canonical_metric_name(name, asset_hits=normalization_asset_hits)
        if candidate and candidate not in failing_objectives:
            failing_objectives.append(candidate)
    safety_findings: list[str] = []
    failure_reason = str(redesign_payload.get("failure_reason", "")).strip()
    if failure_reason:
        safety_findings.append(failure_reason)
    for warning in redesign_payload.get("warnings", []) or []:
        candidate = str(warning).strip()
        if candidate and candidate not in safety_findings:
            safety_findings.append(candidate)
    required_modules = (
        tuple(package.problem_formulation.enabled_modules)
        if package.problem_formulation is not None
        and package.problem_formulation.enabled_modules
        else tuple(str(item) for item in skeleton_contract.enabled_modules)
    )
    allowed_modules = tuple(str(item) for item in skeleton_contract.enabled_modules)
    objective_ids = _current_objective_ids(package, skeleton_contract)
    parameter_keys = _effective_parameter_keys(package, skeleton_contract)
    accepted_schema_ids = (_effective_execution_schema(package, skeleton_contract),)
    runtime_evidence = {
        "feedback": feedback_payload,
        "redesign_artifact": redesign_payload,
        "evaluation_contract_hash": (
            package.evaluation_contract.to_dict().get("content_hash", "")
            if package.evaluation_contract is not None
            else ""
        ),
    }
    redesign_reason = str(redesign_payload.get("reason", "stage2_redesign")).strip()
    redesign_asset = resolve_normalization_asset(redesign_reason, asset_type="redesign")
    if redesign_asset is not None:
        normalization_asset_hits.append(
            normalization_asset_hit(
                asset=redesign_asset, observed_value=redesign_reason
            )
        )
        redesign_reason = redesign_asset.canonical_value
    return RedesignIntent(
        artifact_kind="redesign_intent",
        lineage_id=package.lineage_id,
        revision=int(package.revision) + 1,
        iteration_index=int(iteration_index),
        input_package_hash=package.to_dict().get("content_hash", ""),
        input_skeleton_id=str(
            redesign_payload.get("input_skeleton_id", skeleton_contract.skeleton_id)
        ),
        output_skeleton_id=str(
            redesign_payload.get("output_skeleton_id", skeleton_contract.skeleton_id)
        ),
        redesign_reason=redesign_reason or "stage2_redesign",
        primary_progress_metric=primary_progress_metric,
        failing_objectives=tuple(dict.fromkeys(failing_objectives)),
        safety_findings=tuple(dict.fromkeys(safety_findings)),
        allowed_enabled_modules=allowed_modules,
        required_enabled_modules=required_modules,
        allowed_parameter_keys=parameter_keys,
        allowed_objective_ids=objective_ids,
        accepted_schema_ids=accepted_schema_ids,
        runtime_evidence=runtime_evidence,
        metadata={
            "request_native": bool(package.metadata.get("request_native", False)),
            "orchestrator_worker": str(
                package.metadata.get("orchestrator_worker", "")
            ).strip(),
            "verifier_worker": str(package.metadata.get("verifier_worker", "")).strip(),
            "normalization_asset_hits": [
                dict(item) for item in normalization_asset_hits
            ],
            "fidelity_gate_status": str(
                package.metadata.get("fidelity_gate_status", "ok")
            ),
            "capability_warnings": list(
                package.metadata.get("capability_warnings", []) or []
            ),
            "capability_blockers": list(
                package.metadata.get("capability_blockers", []) or []
            ),
            "runtime_capability_contract": dict(
                package.metadata.get("runtime_capability_contract", {}) or {}
            ),
        },
    )


def compile_package_revision_contract(
    package: SkeletonPackage,
    *,
    skeleton_contract: SkeletonContract,
    redesign_intent: RedesignIntent,
) -> PackageRevisionContract:
    evaluation_contract = package.evaluation_contract or (
        evaluation_contract_from_design_brief(
            package.design_brief,
            compatibility_lane=bool(package.metadata.get("compatibility_lane", False)),
            metadata={"source": "redesign_projection"},
        )
        if package.design_brief is not None
        else None
    )
    effective_bounds: Dict[str, tuple[float, float]] = {}
    if package.problem_formulation is not None:
        for key, bounds in package.problem_formulation.parameter_bounds.items():
            if str(key) in redesign_intent.allowed_parameter_keys:
                effective_bounds[str(key)] = (float(bounds[0]), float(bounds[1]))
    if not effective_bounds:
        for key, bounds in skeleton_contract.parameter_bounds.items():
            if str(key) in redesign_intent.allowed_parameter_keys:
                effective_bounds[str(key)] = (float(bounds[0]), float(bounds[1]))

    component_gap = RevisionGapContract(
        artifact_kind="revision_gap_contract",
        lineage_id=package.lineage_id,
        revision=int(package.revision) + 1,
        gap_id="package_component_gap",
        gap_kind="component",
        target_name="package_component_intents",
        target_node="package",
        reason="Only package-local component intents may change during redesign revision.",
        component_contract_payload={
            "existing_component_intents": [
                dict(item)
                for item in (
                    package.design_brief.component_intents
                    if package.design_brief is not None
                    else ()
                )
            ],
            "existing_custom_components": [
                {"name": item.name, "metadata": dict(item.metadata)}
                for item in package.custom_components
            ],
        },
        allowed_parameter_keys=tuple(redesign_intent.allowed_parameter_keys),
        allowed_schema_ids=tuple(redesign_intent.accepted_schema_ids),
        compiler_owned_fields=(
            "enabled_modules",
            "component_overrides",
            "reference_family",
            "anchor_family",
            "resolved_skill_set",
            "applied_capability_skills",
            "effective_execution_schema",
        ),
    )
    scoring_gap = RevisionGapContract(
        artifact_kind="revision_gap_contract",
        lineage_id=package.lineage_id,
        revision=int(package.revision) + 1,
        gap_id="evaluation_scoring_gap",
        gap_kind="schema",
        target_name="evaluation_contract",
        target_node="scoring",
        reason="Only bounded scoring/evaluation fields may change during redesign revision.",
        component_contract_payload={
            "allowed_scoring_fields": list(_ALLOWED_SCORING_FIELDS),
            "current_primary_progress_metric": (
                evaluation_contract.primary_progress_metric
                if evaluation_contract is not None
                else "blocksim_fit_error"
            ),
        },
        allowed_parameter_keys=tuple(redesign_intent.allowed_parameter_keys),
        allowed_schema_ids=tuple(redesign_intent.accepted_schema_ids),
        compiler_owned_fields=_FROZEN_PACKAGE_FIELDS,
    )
    return PackageRevisionContract(
        artifact_kind="package_revision_contract",
        lineage_id=package.lineage_id,
        revision=int(package.revision) + 1,
        redesign_intent_hash=redesign_intent.to_dict().get("content_hash", ""),
        frozen_fields=_FROZEN_PACKAGE_FIELDS,
        allowed_component_actions=_component_action_records(package),
        allowed_parameter_keys=tuple(redesign_intent.allowed_parameter_keys),
        allowed_parameter_bounds=effective_bounds,
        allowed_scoring_fields=_ALLOWED_SCORING_FIELDS,
        accepted_schema_ids=tuple(redesign_intent.accepted_schema_ids),
        revision_gaps=(component_gap, scoring_gap),
        evaluation_gate_warnings=tuple(
            evaluation_contract.normalization_warnings
            if evaluation_contract is not None
            else ()
        ),
        metadata={
            "request_native": bool(package.metadata.get("request_native", False)),
            "effective_execution_schema": _effective_execution_schema(
                package, skeleton_contract
            ),
            "fidelity_gate_status": str(
                package.metadata.get("fidelity_gate_status", "ok")
            ),
            "capability_warnings": list(
                package.metadata.get("capability_warnings", []) or []
            ),
            "capability_blockers": list(
                package.metadata.get("capability_blockers", []) or []
            ),
        },
    )


def _package_reauthor_prompt(
    *,
    package: SkeletonPackage,
    skeleton_contract: SkeletonContract,
    redesign_intent: RedesignIntent,
    package_revision_contract: PackageRevisionContract,
    feedback: Mapping[str, Any] | None,
    redesign_artifact: Mapping[str, Any] | None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    methodology_context: Mapping[str, Any] | None = None,
) -> str:
    current_brief = package.design_brief
    current_scoring = package.scoring_spec
    capability_payload = dict(
        package.metadata.get("runtime_capability_contract", {}) or {}
    )
    instructions = {
        "required_keys": [
            "summary",
            "assumptions",
            "unresolved_gaps",
            "revision_gap_updates",
        ],
        "rules": [
            "Return one JSON object only.",
            "Do not use markdown fences or prose outside the JSON.",
            "Do not change enabled_modules, component_overrides, anchor/reference family, or execution schema.",
            "Use revision_gap_updates only; each item must reference a declared gap_id.",
            "Use component_intents only inside the package_component_gap update.",
            "Use scoring_updates only inside the evaluation_scoring_gap update.",
            "Do not invent parameter keys outside allowed_parameter_keys.",
            "Do not invent objective names outside the bounded evaluation surface when an existing canonical alias applies.",
            "Keep the summary concise and specific to the redesigned package revision.",
        ],
        "current_design_brief": (
            current_brief.to_dict() if current_brief is not None else {}
        ),
        "current_scoring_spec": (
            current_scoring.to_dict() if current_scoring is not None else {}
        ),
        "current_custom_components": [
            {"name": item.name, "metadata": dict(item.metadata)}
            for item in package.custom_components
        ],
        "redesigned_skeleton_contract": skeleton_contract.to_dict(),
        "redesign_intent": redesign_intent.to_dict(),
        "package_revision_contract": package_revision_contract.to_dict(),
        "capability_context": build_runtime_capability_prompt_context(
            contract=(
                RuntimeCapabilityContract.from_dict(capability_payload)
                if capability_payload
                else None
            )
        ),
        "latest_feedback": dict(feedback or {}),
        "redesign_artifact": dict(redesign_artifact or {}),
        "methodology_context": dict(methodology_context or {}),
        "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
    }
    return "\n".join(
        [
            "You are revising a DT request-native package after Stage-2 redesign feedback.",
            *_orchestration_rules(benchmark_metadata),
            "Return JSON only.",
            json.dumps(instructions, indent=2, ensure_ascii=True),
        ]
    )


def _canonical_component_intents(items: Iterable[Any]) -> tuple[Dict[str, Any], ...]:
    clean: list[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        record = {
            str(key): value
            for key, value in dict(item).items()
            if str(key) in _ALLOWED_COMPONENT_INTENT_FIELDS
        }
        name = str(record.get("name", "")).strip()
        if not name:
            continue
        record["name"] = name
        insert_after = (
            str(record.get("insert_after", "execution")).strip() or "execution"
        )
        record["insert_after"] = insert_after
        clean.append(record)
    return tuple(clean)


def _coerce_revision_gap_updates(
    response_payload: Mapping[str, Any],
    *,
    package_revision_contract: PackageRevisionContract,
) -> list[Dict[str, Any]]:
    raw_updates = response_payload.get("revision_gap_updates")
    if isinstance(raw_updates, Sequence) and not isinstance(raw_updates, (str, bytes)):
        return [dict(item) for item in raw_updates if isinstance(item, Mapping)]

    gap_lookup = {
        str(item.target_name): item for item in package_revision_contract.revision_gaps
    }
    fallback: list[Dict[str, Any]] = []
    if response_payload.get("component_intents") is not None:
        component_gap = gap_lookup.get("package_component_intents")
        if component_gap is not None:
            fallback.append(
                {
                    "gap_id": component_gap.gap_id,
                    "component_intents": list(
                        response_payload.get("component_intents", []) or []
                    ),
                }
            )
    if response_payload.get("scoring_intent") is not None:
        scoring_gap = gap_lookup.get("evaluation_contract")
        if scoring_gap is not None:
            fallback.append(
                {
                    "gap_id": scoring_gap.gap_id,
                    "scoring_updates": dict(
                        response_payload.get("scoring_intent", {}) or {}
                    ),
                }
            )
    return fallback


def _revised_design_brief(
    *,
    current_brief: DesignBrief,
    skeleton_contract: SkeletonContract,
    redesign_intent: RedesignIntent,
    package_revision_contract: PackageRevisionContract,
    revision: int,
    worker_name: str,
    response_payload: Mapping[str, Any],
    feedback: Mapping[str, Any] | None,
    redesign_session_id: str | None = None,
) -> DesignBrief:
    scoring_intent = dict(current_brief.scoring_intent)
    component_intents = tuple(dict(item) for item in current_brief.component_intents)
    gap_map = {
        str(item.gap_id): item for item in package_revision_contract.revision_gaps
    }
    for update in _coerce_revision_gap_updates(
        response_payload,
        package_revision_contract=package_revision_contract,
    ):
        gap_id = str(update.get("gap_id", "")).strip()
        gap = gap_map.get(gap_id)
        if gap is None:
            continue
        if gap.target_name == "package_component_intents":
            component_intents = _canonical_component_intents(
                update.get("component_intents", []) or []
            )
        elif gap.target_name == "evaluation_contract":
            scoring_updates = dict(update.get("scoring_updates", {}) or {})
            scoring_intent.update(
                {
                    str(key): value
                    for key, value in scoring_updates.items()
                    if str(key) in package_revision_contract.allowed_scoring_fields
                }
            )

    objective_preview = _coerce_objective_weights(
        dict(scoring_intent.get("objectives", {}) or {})
    )
    if not objective_preview:
        objective_preview = dict(skeleton_contract.objectives)

    assumptions = response_payload.get("assumptions")
    if isinstance(assumptions, list):
        normalized_assumptions = tuple(
            _sanitize_fidelity_limitation_text(str(item))
            for item in assumptions
            if str(item).strip()
        )
    else:
        normalized_assumptions = tuple(current_brief.assumptions)

    unresolved_gaps = response_payload.get("unresolved_gaps")
    if isinstance(unresolved_gaps, list):
        normalized_gaps = tuple(
            _sanitize_fidelity_limitation_text(str(item))
            for item in unresolved_gaps
            if str(item).strip()
        )
    else:
        normalized_gaps = tuple(current_brief.unresolved_gaps)

    metadata = dict(current_brief.metadata)
    metadata.update(
        {
            "request_native": True,
            "worker": str(worker_name),
            "stage2_package_reviser_payload": dict(response_payload),
            "stage2_feedback": dict(feedback or {}),
            "redesign_intent": redesign_intent.to_dict(),
            "redesign_intent_hash": redesign_intent.to_dict().get("content_hash", ""),
            "package_revision_contract": package_revision_contract.to_dict(),
            "package_revision_contract_hash": package_revision_contract.to_dict().get(
                "content_hash",
                "",
            ),
            "fidelity_gate_status": str(
                redesign_intent.metadata.get("fidelity_gate_status", "ok")
            ),
            "capability_warnings": list(
                redesign_intent.metadata.get("capability_warnings", []) or []
            ),
            "capability_blockers": list(
                redesign_intent.metadata.get("capability_blockers", []) or []
            ),
            "runtime_capability_contract": dict(
                redesign_intent.metadata.get("runtime_capability_contract", {}) or {}
            ),
            "redesign_session_id": str(redesign_session_id or "").strip(),
        }
    )

    return DesignBrief(
        artifact_kind="design_brief",
        lineage_id=current_brief.lineage_id,
        revision=int(revision),
        summary=_sanitize_fidelity_limitation_text(
            str(response_payload.get("summary", current_brief.summary)).strip()
            or current_brief.summary
        ),
        chain_profile=str(
            current_brief.chain_profile or skeleton_contract.chain_profile
        ),
        requested_capabilities=tuple(current_brief.requested_capabilities),
        enabled_modules=tuple(str(item) for item in skeleton_contract.enabled_modules),
        component_overrides=dict(
            skeleton_contract.metadata.get("component_overrides", {})
            or current_brief.component_overrides
        ),
        parameter_bounds={
            str(key): (float(bounds[0]), float(bounds[1]))
            for key, bounds in skeleton_contract.parameter_bounds.items()
        },
        discrete_choices=tuple(
            dict(item) for item in skeleton_contract.discrete_choices
        ),
        objectives=objective_preview,
        constraints=tuple(dict(item) for item in skeleton_contract.constraints),
        interaction_template=(
            skeleton_contract.interaction_template
            or current_brief.interaction_template
            or DEFAULT_INTERACTION_TEMPLATE
        ),
        assumptions=normalized_assumptions,
        unresolved_gaps=normalized_gaps,
        evidence_confidence=float(current_brief.evidence_confidence),
        component_intents=component_intents,
        scoring_intent=scoring_intent,
        metadata=metadata,
    )


def reauthor_request_native_package(
    package: SkeletonPackage,
    *,
    skeleton_contract: SkeletonContract,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None = None,
    verifier_client: WorkerClient | None = None,
    verifier_name: str | None = None,
    verifier_bundle_paths: Sequence[str] = (),
    verifier_bundle_manifest_path: str | None = None,
    iteration_index: int,
    redesign_artifact: Mapping[str, Any] | None = None,
    feedback: Mapping[str, Any] | None = None,
    redesign_intent: RedesignIntent | None = None,
    package_revision_contract: PackageRevisionContract | None = None,
    worker_cwd: str | None = None,
    verifier_cwd: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    methodology_context: Mapping[str, Any] | None = None,
) -> SkeletonPackage:
    """Re-author a request-native package revision from bounded Stage-2 redesign contracts."""
    if (
        package.request_envelope is None
        or package.evidence_pack is None
        or package.design_brief is None
    ):
        raise RuntimeError(
            "request_native_package_reauthor_requires_request_evidence_and_design_brief"
        )

    next_revision = int(package.revision) + 1
    active_redesign_intent = redesign_intent or compile_redesign_intent(
        package,
        skeleton_contract=skeleton_contract,
        feedback=feedback,
        redesign_artifact=redesign_artifact,
        iteration_index=iteration_index,
    )
    active_revision_contract = (
        package_revision_contract
        or compile_package_revision_contract(
            package,
            skeleton_contract=skeleton_contract,
            redesign_intent=active_redesign_intent,
        )
    )
    request_metadata = dict(benchmark_metadata or {})
    existing_redesign_session_id = str(
        package.metadata.get("redesign_session_id", "")
    ).strip()
    if not existing_redesign_session_id:
        existing_redesign_session_id = str(
            package.metadata.get("revision_session_id", "")
        ).strip()
    if (
        existing_redesign_session_id
        and not str(request_metadata.get("redesign_session_id", "")).strip()
    ):
        request_metadata["redesign_session_id"] = existing_redesign_session_id
    response = worker_client.invoke(
        WorkerRequest(
            worker=str(worker_name),
            prompt=_package_reauthor_prompt(
                package=package,
                skeleton_contract=skeleton_contract,
                redesign_intent=active_redesign_intent,
                package_revision_contract=active_revision_contract,
                feedback=feedback,
                redesign_artifact=redesign_artifact,
                benchmark_metadata=benchmark_metadata,
                methodology_context=methodology_context,
            ),
            task_id=f"stage2-package-reauthor-{package.lineage_id}-it{int(iteration_index)}",
            cwd=str(Path(worker_cwd or ".").resolve()),
            bundle_paths=tuple(str(item) for item in bundle_paths),
            bundle_manifest_path=bundle_manifest_path,
            task_kind="package_redesign_orchestration",
            session_id=existing_redesign_session_id or None,
            resume_session=bool(existing_redesign_session_id),
            output_schema=_PACKAGE_REDESIGN_OUTPUT_SCHEMA,
            output_contract_name="package_redesign_orchestration",
            require_session_id_on_success=True,
            metadata={
                "role": "stage2_package_reviser",
                "lineage_id": package.lineage_id,
                "iteration_index": int(iteration_index),
                **request_metadata,
            },
        )
    )
    if not response.success:
        raise RuntimeError(
            "stage2_package_reauthor_worker_failed:"
            + str(response.metadata.get("transport_status", "unknown"))
        )

    response_payload = extract_json(response.text)
    if not isinstance(response_payload, Mapping):
        raise RuntimeError("stage2_package_reauthor_invalid_json")

    effective_redesign_session_id = (
        str(response.session_id or "").strip()
        or str(request_metadata.get("redesign_session_id", "")).strip()
    )
    revised_benchmark_metadata = {
        **dict(benchmark_metadata or {}),
        "redesign_session_id": effective_redesign_session_id,
    }
    revised_design_brief = _revised_design_brief(
        current_brief=package.design_brief,
        skeleton_contract=skeleton_contract,
        redesign_intent=active_redesign_intent,
        package_revision_contract=active_revision_contract,
        revision=next_revision,
        worker_name=worker_name,
        response_payload=response_payload,
        feedback=feedback,
        redesign_session_id=effective_redesign_session_id,
    )
    from .components import synthesize_custom_components

    revised_components = synthesize_custom_components(
        design_brief=revised_design_brief,
        worker_client=worker_client,
        worker_name=worker_name,
        bundle_paths=tuple(str(item) for item in bundle_paths),
        bundle_manifest_path=bundle_manifest_path,
        verifier_client=verifier_client,
        verifier_name=verifier_name,
        verifier_bundle_paths=tuple(
            str(item) for item in (verifier_bundle_paths or bundle_paths)
        ),
        verifier_bundle_manifest_path=(
            verifier_bundle_manifest_path or bundle_manifest_path
        ),
        revision=next_revision,
        worker_cwd=worker_cwd,
        verifier_cwd=verifier_cwd,
        runtime_capability_contract=(
            package.runtime_capability_contract
            if package.runtime_capability_contract is not None
            else dict(package.metadata.get("runtime_capability_contract", {}) or {})
        ),
        benchmark_metadata=revised_benchmark_metadata,
    )
    revised_package = authored_package_from_request_intake(
        request_envelope=_clone_request_envelope(
            package.request_envelope,
            revision=next_revision,
        ),
        evidence_pack=_clone_evidence_pack(
            package.evidence_pack,
            revision=next_revision,
        ),
        design_brief=revised_design_brief,
        skeleton_contract=skeleton_contract,
        baseline_kpis=dict(package.metadata.get("baseline_kpis", {}) or {}),
        requirements=dict(package.metadata.get("stage1_requirements", {}) or {}),
        custom_components=revised_components,
        revision=next_revision,
    )

    metadata = dict(revised_package.metadata)
    history = list(package.metadata.get("revision_history", []) or [])
    history.append(
        {
            "revision": int(next_revision),
            "iteration_index": int(iteration_index),
            "reason": str(
                dict(redesign_artifact or {}).get("reason", "stage2_redesign")
            ),
            "input_skeleton_id": str(
                dict(redesign_artifact or {}).get("input_skeleton_id", "")
            ),
            "output_skeleton_id": str(
                dict(redesign_artifact or {}).get("output_skeleton_id", "")
            ),
            "feedback": dict(feedback or {}),
            "package_reauthored": True,
            "component_count": len(revised_components),
            "primary_progress_metric": str(
                revised_package.scoring_spec.primary_progress_metric
            ),
            "redesign_intent_hash": active_redesign_intent.to_dict().get(
                "content_hash", ""
            ),
            "package_revision_contract_hash": active_revision_contract.to_dict().get(
                "content_hash",
                "",
            ),
        }
    )
    metadata.update(
        {
            **dict(package.metadata),
            **metadata,
            "compatibility_lane": False,
            "request_native": True,
            "parent_package_hash": package.to_dict().get("content_hash", ""),
            "last_redesign_iteration": int(iteration_index),
            "last_redesign_artifact": dict(redesign_artifact or {}),
            "last_package_reauthor_payload": dict(response_payload),
            "last_reauthored_component_names": [
                str(item.name) for item in revised_components if str(item.name).strip()
            ],
            "revision_orchestrator_worker": str(worker_name),
            "revision_verifier_worker": str(
                package.metadata.get("verifier_worker", worker_name)
            ).strip(),
            "redesign_session_id": effective_redesign_session_id,
            "redesign_intent": active_redesign_intent.to_dict(),
            "redesign_intent_hash": active_redesign_intent.to_dict().get(
                "content_hash", ""
            ),
            "package_revision_contract": active_revision_contract.to_dict(),
            "package_revision_contract_hash": active_revision_contract.to_dict().get(
                "content_hash",
                "",
            ),
            "revision_history": history,
        }
    )

    return SkeletonPackage(
        artifact_kind="skeleton_package",
        lineage_id=revised_package.lineage_id,
        revision=int(revised_package.revision),
        request_envelope=revised_package.request_envelope,
        evidence_pack=revised_package.evidence_pack,
        problem_formulation=revised_package.problem_formulation,
        evaluation_contract=revised_package.evaluation_contract,
        design_brief=revised_package.design_brief,
        skeleton_contract=dict(revised_package.skeleton_contract),
        scoring_spec=revised_package.scoring_spec,
        custom_components=tuple(revised_package.custom_components),
        metadata=metadata,
    )


__all__ = [
    "compile_package_revision_contract",
    "compile_redesign_intent",
    "reauthor_request_native_package",
]
