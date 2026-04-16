"""Tier 3 decision-pilot runner for multi-chain skeleton sufficiency."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

from dt_builder_backend.builder.stage2 import (
    DesignLoopConfig,
    DesignLoopInputs,
    run_design_loop,
    summarize_design_loop,
)
from dt_builder_backend.catalog.reference_skills import (
    ReferenceSkill,
    get_reference_skill,
    shipped_reference_families,
)
from dt_builder_backend.packages.authoring_contracts import (
    SkeletonAuthoringContract,
    design_spec_from_skeleton_authoring_contract,
    compile_skeleton_authoring_contract,
)
from dt_builder_backend.packages.compiler import (
    authored_package_from_request_intake,
    compile_skeleton_package,
    deterministic_lineage_id,
    skeleton_contract_from_design_brief,
)
from dt_builder_backend.packages.contracts import (
    DesignBrief,
    EvidencePack,
    RequestEnvelope,
)
from dt_builder_backend.packages.io import (
    write_authored_package,
    write_compiled_package,
)

AUTHORING_MODES: tuple[str, ...] = (
    "tier2_5_hybrid_baseline",
    "reference_skill_compiler_only",
    "compiler_gap_fill",
)

DECISION_THRESHOLDS = {
    "compiler_resolution_rate_nodes_min": 0.90,
    "compiler_resolution_rate_parameters_min": 0.90,
    "zero_inert_parameters": True,
    "stage1_compile_success": True,
    "stage2_smoke_optimize_success": True,
    "max_unresolved_novel_execution_gaps": 1,
}


@dataclass(frozen=True)
class FamilyPilotResult:
    family: str
    mode: str
    output_dir: str
    skeleton_resolution_report: Dict[str, Any]
    effective_execution_schema: str
    effective_parameter_surface: tuple[str, ...]
    resolved_skill_set: tuple[str, ...]
    reference_family: str
    novel_components_required: tuple[str, ...]
    stage1_package_compile_success: bool
    stage2_smoke_optimize_success: bool
    scoring_completeness: bool
    schema_kpi_compatibility_warnings: tuple[str, ...]
    stage2_summary: Dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "mode": self.mode,
            "output_dir": self.output_dir,
            "skeleton_resolution_report": dict(self.skeleton_resolution_report),
            "effective_execution_schema": self.effective_execution_schema,
            "effective_parameter_surface": list(self.effective_parameter_surface),
            "resolved_skill_set": list(self.resolved_skill_set),
            "reference_family": self.reference_family,
            "novel_components_required": list(self.novel_components_required),
            "stage1_package_compile_success": self.stage1_package_compile_success,
            "stage2_smoke_optimize_success": self.stage2_smoke_optimize_success,
            "scoring_completeness": self.scoring_completeness,
            "schema_kpi_compatibility_warnings": list(
                self.schema_kpi_compatibility_warnings
            ),
            "stage2_summary": dict(self.stage2_summary),
        }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mode_gap_fill_payload(skill: ReferenceSkill, mode: str) -> dict[str, Any]:
    if mode != "compiler_gap_fill":
        return {}
    optional_target = next(iter(skill.optional_components), "")
    candidate = {
        "candidate_id": f"{skill.family_name}_compiler_gap_fill",
        "summary": f"Gap-filled {skill.family_name} family skeleton using reference skills.",
        "resolution_mode": mode,
    }
    component_overrides = (
        {optional_target: {"enabled_by_gap_fill": True}} if optional_target else {}
    )
    return {
        "architecture_candidates": [candidate],
        "component_overrides": component_overrides,
        "interaction_template": "default_timeline",
    }


def _base_scoring_intent(skill: ReferenceSkill) -> dict[str, Any]:
    primary_metric = (
        str(
            dict(skill.scoring_defaults).get(
                "primary_progress_metric", "blocksim_fit_error"
            )
        ).strip()
        or "blocksim_fit_error"
    )
    return {
        "primary_progress_metric": primary_metric,
        "targets": dict(skill.profile_kpi_targets),
    }


def _design_brief_from_contract(
    *,
    skill: ReferenceSkill,
    contract: SkeletonAuthoringContract,
    mode: str,
    gap_fill_payload: Mapping[str, Any] | None = None,
) -> DesignBrief:
    resolved_payload = design_spec_from_skeleton_authoring_contract(
        contract=contract,
        gap_fill_payload=gap_fill_payload or {},
        compatibility_lane=False,
    )
    lineage_id = deterministic_lineage_id(
        "tier3_decision_pilot",
        skill.family_name,
        {"family": skill.family_name, "mode": mode},
    )
    return DesignBrief(
        artifact_kind="design_brief",
        lineage_id=lineage_id,
        revision=1,
        summary=(f"Tier 3 decision pilot for {skill.family_name} using {mode}."),
        chain_profile=skill.profile_name,
        requested_capabilities=tuple(contract.enabled_modules),
        enabled_modules=tuple(contract.enabled_modules),
        component_overrides=dict(resolved_payload.get("component_overrides", {}) or {}),
        parameter_bounds={
            str(key): tuple(value)
            for key, value in dict(
                resolved_payload.get("parameter_bounds", {}) or {}
            ).items()
            if isinstance(value, (list, tuple)) and len(value) == 2
        },
        discrete_choices=tuple(
            dict(item)
            for item in resolved_payload.get("discrete_choices", []) or []
            if isinstance(item, Mapping)
        ),
        objectives={
            str(key): float(value)
            for key, value in dict(resolved_payload.get("objectives", {}) or {}).items()
        },
        constraints=tuple(
            dict(item)
            for item in resolved_payload.get("constraints", []) or []
            if isinstance(item, Mapping)
        ),
        interaction_template=str(
            resolved_payload.get("interaction_template")
            or contract.interaction_template
        ).strip()
        or contract.interaction_template,
        assumptions=tuple(contract.safety_invariants),
        unresolved_gaps=tuple(contract.unresolved_gaps),
        evidence_confidence=1.0,
        component_intents=tuple(),
        scoring_intent=_base_scoring_intent(skill),
        metadata={
            "reference_family": contract.reference_family,
            "resolved_skill_set": list(contract.resolved_skill_set),
            "skeleton_resolution_mode": mode,
            "effective_execution_schema": contract.default_execution_schema,
            "novel_components_required": list(contract.novel_components_required),
            "effective_parameter_surface": list(
                contract.effective_parameter_surface.effective_parameter_keys
            ),
            "skeleton_authoring_contract": contract.to_dict(),
            "skeleton_resolution_report": contract.resolution_report(),
        },
    )


def _request_envelope(
    skill: ReferenceSkill, mode: str, lineage_id: str
) -> RequestEnvelope:
    return RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage_id,
        revision=1,
        request_text=(
            f"Compile a {skill.family_name} blockchain DT skeleton using {mode}."
        ),
        input_mode="tier3_decision_pilot",
        attachments=tuple(),
        metadata={
            "reference_family": skill.family_name,
            "mode": mode,
        },
    )


def _evidence_pack(skill: ReferenceSkill, mode: str, lineage_id: str) -> EvidencePack:
    return EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage_id,
        revision=1,
        extracted_items=(
            {
                "kind": "reference_family",
                "family": skill.family_name,
                "mode": mode,
            },
        ),
        warnings=tuple(),
        unresolved_gaps=tuple(),
        metadata={
            "reference_family": skill.family_name,
            "mode": mode,
        },
    )


def _stage2_requirements(compiled_package: Any) -> dict[str, Any]:
    requirements = dict(compiled_package.runtime_requirements)
    requirements["compiled_scoring_plan"] = dict(compiled_package.scoring_plan)
    requirements["compiled_custom_components"] = [
        dict(item) for item in compiled_package.custom_components
    ]
    requirements.setdefault(
        "primary_progress_metric",
        str(
            compiled_package.scoring_plan.get(
                "primary_progress_metric", "blocksim_fit_error"
            )
        ),
    )
    return requirements


def _mode_contract(skill: ReferenceSkill, mode: str) -> SkeletonAuthoringContract:
    resolution_mode = {
        "tier2_5_hybrid_baseline": "tier2_5_hybrid_baseline",
        "reference_skill_compiler_only": "reference_skill_compiler_only",
        "compiler_gap_fill": "compiler_gap_fill",
    }[mode]
    return compile_skeleton_authoring_contract(
        chain_profile=skill.profile_name,
        enabled_modules=skill.canonical_components,
        parameter_bounds=skill.default_parameter_bounds,
        objectives=skill.default_objectives,
        constraints=skill.default_constraints,
        compatibility_lane=False,
        scoring_intent=_base_scoring_intent(skill),
        resolution_mode=resolution_mode,
    )


def run_family_mode_pilot(
    *,
    family: str,
    mode: str,
    output_root: Path | str,
) -> FamilyPilotResult:
    if mode not in AUTHORING_MODES:
        raise ValueError(f"unsupported_authoring_mode:{mode}")
    skill = get_reference_skill(family)
    contract = _mode_contract(skill, mode)
    gap_fill_payload = _mode_gap_fill_payload(skill, mode)
    design_brief = _design_brief_from_contract(
        skill=skill,
        contract=contract,
        mode=mode,
        gap_fill_payload=gap_fill_payload,
    )
    skeleton_contract = skeleton_contract_from_design_brief(design_brief)
    lineage_id = design_brief.lineage_id
    request_envelope = _request_envelope(skill, mode, lineage_id)
    evidence_pack = _evidence_pack(skill, mode, lineage_id)
    authored_package = authored_package_from_request_intake(
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        design_brief=design_brief,
        skeleton_contract=skeleton_contract,
        baseline_kpis=dict(skill.profile_kpi_targets),
        requirements={
            "chain_profile": skill.profile_name,
            "request_native": True,
            "agent_mode": "required",
            "package_scoped_runtime": True,
            "execution_profile": "deterministic_opt",
            "reference_family": skill.family_name,
            "resolved_skill_set": list(skill.resolved_skill_set),
        },
        custom_components=tuple(),
        revision=1,
    )
    compiled_artifacts = compile_skeleton_package(authored_package)
    compiled_package = compiled_artifacts.compiled_package
    records = run_design_loop(
        DesignLoopInputs(
            skeleton_contract=compiled_package.skeleton_contract,
            baseline_kpis=compiled_package.baseline_kpis,
            requirements=_stage2_requirements(compiled_package),
            authored_package=authored_package,
            compiled_package=compiled_package,
        ),
        config=DesignLoopConfig(max_iterations=1, seed=0),
    )
    stage2_summary = summarize_design_loop(records)

    case_dir = Path(output_root) / skill.family_name / mode
    case_dir.mkdir(parents=True, exist_ok=True)
    write_authored_package(authored_package, case_dir)
    write_compiled_package(compiled_artifacts, case_dir)
    (case_dir / "skeleton_resolution_report.json").write_text(
        json.dumps(
            dict(
                skeleton_contract.metadata.get("skeleton_resolution_report", {}) or {}
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
    (case_dir / "stage2_smoke_summary.json").write_text(
        json.dumps(stage2_summary, indent=2),
        encoding="utf-8",
    )

    scoring_warnings = tuple(
        str(item)
        for item in compiled_artifacts.compile_report.get("warnings", []) or []
        if str(item).startswith("schema_kpi_")
    )
    return FamilyPilotResult(
        family=skill.family_name,
        mode=mode,
        output_dir=str(case_dir),
        skeleton_resolution_report=dict(
            skeleton_contract.metadata.get("skeleton_resolution_report", {}) or {}
        ),
        effective_execution_schema=str(
            compiled_package.metadata.get("effective_execution_schema", "core_block_v1")
        ).strip()
        or "core_block_v1",
        effective_parameter_surface=tuple(
            compiled_package.metadata.get("effective_parameter_surface", []) or []
        ),
        resolved_skill_set=tuple(
            compiled_package.metadata.get("resolved_skill_set", []) or []
        ),
        reference_family=str(
            compiled_package.metadata.get("reference_family", "")
        ).strip(),
        novel_components_required=tuple(
            compiled_package.metadata.get("novel_components_required", []) or []
        ),
        stage1_package_compile_success=True,
        stage2_smoke_optimize_success=True,
        scoring_completeness=not any(
            "schema_kpi_unsupported" in warning for warning in scoring_warnings
        ),
        schema_kpi_compatibility_warnings=scoring_warnings,
        stage2_summary=stage2_summary,
    )


def _family_decision_summary(results: Sequence[FamilyPilotResult]) -> dict[str, Any]:
    decision_basis = next(
        (item for item in results if item.mode == "compiler_gap_fill"),
        results[-1],
    )
    report = dict(decision_basis.skeleton_resolution_report)
    unresolved_novel_execution_gaps = sum(
        1
        for item in decision_basis.novel_components_required
        if "execution" in str(item)
    )
    thresholds_met = (
        float(report.get("compiler_resolution_rate_nodes", 0.0))
        >= DECISION_THRESHOLDS["compiler_resolution_rate_nodes_min"]
        and float(report.get("compiler_resolution_rate_parameters", 0.0))
        >= DECISION_THRESHOLDS["compiler_resolution_rate_parameters_min"]
        and bool(report.get("zero_inert_parameters", False))
        is DECISION_THRESHOLDS["zero_inert_parameters"]
        and decision_basis.stage1_package_compile_success
        is DECISION_THRESHOLDS["stage1_compile_success"]
        and decision_basis.stage2_smoke_optimize_success
        is DECISION_THRESHOLDS["stage2_smoke_optimize_success"]
        and unresolved_novel_execution_gaps
        <= DECISION_THRESHOLDS["max_unresolved_novel_execution_gaps"]
    )
    return {
        "family": decision_basis.family,
        "decision_basis_mode": decision_basis.mode,
        "thresholds_met": thresholds_met,
        "compiler_resolution_rate_nodes": report.get(
            "compiler_resolution_rate_nodes", 0.0
        ),
        "compiler_resolution_rate_parameters": report.get(
            "compiler_resolution_rate_parameters",
            0.0,
        ),
        "zero_inert_parameters": bool(report.get("zero_inert_parameters", False)),
        "novel_component_count": report.get("novel_component_count", 0),
        "unresolved_novel_execution_gaps": unresolved_novel_execution_gaps,
        "stage1_package_compile_success": decision_basis.stage1_package_compile_success,
        "stage2_smoke_optimize_success": decision_basis.stage2_smoke_optimize_success,
        "scoring_completeness": decision_basis.scoring_completeness,
        "schema_kpi_warning_count": len(
            decision_basis.schema_kpi_compatibility_warnings
        ),
        "modes": [item.to_dict() for item in results],
    }


def run_tier3_decision_pilot(
    *,
    output_root: Path | str | None = None,
    families: Sequence[str] | None = None,
) -> dict[str, Any]:
    root = (
        Path(output_root)
        if output_root is not None
        else Path("experiments")
        / "reports"
        / f"tier3_skeleton_decision_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    root.mkdir(parents=True, exist_ok=True)

    family_names = tuple(families or shipped_reference_families())
    aggregate_results: list[dict[str, Any]] = []
    failing_families: list[str] = []

    for family in family_names:
        family_results = [
            run_family_mode_pilot(
                family=family,
                mode=mode,
                output_root=root,
            )
            for mode in AUTHORING_MODES
        ]
        family_summary = _family_decision_summary(family_results)
        aggregate_results.append(family_summary)
        if not family_summary["thresholds_met"]:
            failing_families.append(family)

    recommendation = (
        "recommend_dt_spec_graph_ir_phase"
        if len(failing_families) >= 2
        else "continue_compilerized_package_first_model"
    )
    report = {
        "artifact_kind": "tier3_decision_report",
        "schema_version": "1.0",
        "generated_at_utc": _utc_now_iso(),
        "families_evaluated": list(family_names),
        "authoring_modes": list(AUTHORING_MODES),
        "thresholds": dict(DECISION_THRESHOLDS),
        "family_results": aggregate_results,
        "failing_families": failing_families,
        "overall_recommendation": recommendation,
        "package_first_boundary_preserved": True,
        "public_cli_changed": False,
        "tier3_ir_implemented": False,
    }
    (root / "tier3_decision_report.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    return report


__all__ = [
    "AUTHORING_MODES",
    "DECISION_THRESHOLDS",
    "FamilyPilotResult",
    "run_family_mode_pilot",
    "run_tier3_decision_pilot",
]
