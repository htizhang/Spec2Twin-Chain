"""Tier 3.5 novel/hybrid skeleton composition pilot."""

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
from dt_builder_backend.catalog.reference_skills import get_reference_skill
from dt_builder_backend.packages.authoring_contracts import (
    SkeletonAuthoringContract,
    compile_skeleton_authoring_contract,
    design_spec_from_skeleton_authoring_contract,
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

NOVEL_PILOT_MODES: tuple[str, ...] = (
    "compiler_only_composition",
    "compiler_gap_fill",
    "compiler_gap_fill_scoring_refinement",
)

NOVEL_PILOT_THRESHOLDS = {
    "compiler_resolution_rate_nodes_min": 0.85,
    "compiler_resolution_rate_parameters_min": 0.85,
    "zero_inert_parameters": True,
    "stage1_compile_success": True,
    "stage2_smoke_optimize_success": True,
    "max_unresolved_novel_execution_gaps": 1,
    "worker_structure_limited_to_gap_contracts": True,
}


@dataclass(frozen=True)
class NovelArchetype:
    archetype_name: str
    anchor_family: str
    capability_skills: tuple[str, ...]
    expected_non_native_components: tuple[str, ...]
    expected_schema: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "archetype_name": self.archetype_name,
            "anchor_family": self.anchor_family,
            "capability_skills": list(self.capability_skills),
            "expected_non_native_components": list(self.expected_non_native_components),
            "expected_schema": self.expected_schema,
        }


@dataclass(frozen=True)
class NovelPilotResult:
    archetype_name: str
    mode: str
    output_dir: str
    skill_composition_report: Dict[str, Any]
    skeleton_resolution_report: Dict[str, Any]
    effective_execution_schema: str
    effective_parameter_surface: tuple[str, ...]
    anchor_family: str
    applied_capability_skills: tuple[str, ...]
    novel_gap_contract_count: int
    stage1_package_compile_success: bool
    stage2_smoke_optimize_success: bool
    scoring_completeness: bool
    schema_kpi_compatibility_warnings: tuple[str, ...]
    worker_structure_limited_to_gap_contracts: bool
    stage2_summary: Dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "archetype_name": self.archetype_name,
            "mode": self.mode,
            "output_dir": self.output_dir,
            "skill_composition_report": dict(self.skill_composition_report),
            "skeleton_resolution_report": dict(self.skeleton_resolution_report),
            "effective_execution_schema": self.effective_execution_schema,
            "effective_parameter_surface": list(self.effective_parameter_surface),
            "anchor_family": self.anchor_family,
            "applied_capability_skills": list(self.applied_capability_skills),
            "novel_gap_contract_count": self.novel_gap_contract_count,
            "stage1_package_compile_success": self.stage1_package_compile_success,
            "stage2_smoke_optimize_success": self.stage2_smoke_optimize_success,
            "scoring_completeness": self.scoring_completeness,
            "schema_kpi_compatibility_warnings": list(
                self.schema_kpi_compatibility_warnings
            ),
            "worker_structure_limited_to_gap_contracts": self.worker_structure_limited_to_gap_contracts,
            "stage2_summary": dict(self.stage2_summary),
        }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def novel_pilot_archetypes() -> tuple[NovelArchetype, ...]:
    return (
        NovelArchetype(
            archetype_name="bitcoin_rollup_settlement",
            anchor_family="bitcoin",
            capability_skills=("rollup_l2", "da_bridge"),
            expected_non_native_components=("l2", "bridges"),
            expected_schema="btc_block_v1",
        ),
        NovelArchetype(
            archetype_name="evm_pos_program_chain",
            anchor_family="evm_pos",
            capability_skills=("program_runtime", "governance"),
            expected_non_native_components=("programs", "governance"),
            expected_schema="evm_pos_block_v1",
        ),
        NovelArchetype(
            archetype_name="solana_ibc_mev_chain",
            anchor_family="solana",
            capability_skills=("ibc_messaging", "mev_pbs"),
            expected_non_native_components=("ibc", "mev_pbs"),
            expected_schema="solana_block_v1",
        ),
    )


def _base_scoring_intent(anchor_family: str) -> dict[str, Any]:
    skill = get_reference_skill(anchor_family)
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


def _mode_gap_fill_payload(
    contract: SkeletonAuthoringContract,
    mode: str,
) -> dict[str, Any]:
    if mode == "compiler_only_composition":
        return {}
    allowed_targets = [item.target_name for item in contract.novel_gap_contracts]
    payload: dict[str, Any] = {
        "interaction_template": "default_timeline",
        "architecture_candidates": [
            {
                "candidate_id": f"{contract.anchor_family}_{mode}",
                "summary": f"Novel composition for {contract.anchor_family} using {mode}.",
            }
        ],
    }
    if allowed_targets:
        payload["component_overrides"] = {
            allowed_targets[0]: {
                "gap_fill_mode": mode,
                "enabled_by_gap_fill": True,
            }
        }
    if mode == "compiler_gap_fill_scoring_refinement":
        payload["objectives"] = {"tps": 2.0}
        payload["constraints"] = [
            {"metric": "tps", "op": ">=", "value": 1.0},
        ]
    return payload


def _design_brief_from_contract(
    *,
    archetype: NovelArchetype,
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
        "tier3_5_novel_skeleton_pilot",
        archetype.archetype_name,
        {"archetype": archetype.archetype_name, "mode": mode},
    )
    return DesignBrief(
        artifact_kind="design_brief",
        lineage_id=lineage_id,
        revision=1,
        summary=f"Tier 3.5 novel skeleton pilot for {archetype.archetype_name} using {mode}.",
        chain_profile=contract.profile_name,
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
        scoring_intent=_base_scoring_intent(archetype.anchor_family),
        metadata={
            "reference_family": contract.reference_family,
            "anchor_family": contract.anchor_family,
            "resolved_skill_set": list(contract.resolved_skill_set),
            "applied_capability_skills": list(contract.applied_capability_skills),
            "skeleton_resolution_mode": mode,
            "effective_execution_schema": contract.default_execution_schema,
            "novel_components_required": list(contract.novel_components_required),
            "effective_parameter_surface": list(
                contract.effective_parameter_surface.effective_parameter_keys
            ),
            "skeleton_authoring_contract": contract.to_dict(),
            "skeleton_resolution_report": contract.resolution_report(),
            "skill_composition_report": contract.composition_report(),
        },
    )


def _request_envelope(
    *,
    archetype: NovelArchetype,
    mode: str,
    lineage_id: str,
) -> RequestEnvelope:
    return RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage_id,
        revision=1,
        request_text=(
            f"Compile a novel blockchain DT skeleton for {archetype.archetype_name} "
            f"anchored on {archetype.anchor_family} using {mode}."
        ),
        input_mode="tier3_5_novel_skeleton_pilot",
        attachments=tuple(),
        metadata={
            "anchor_family": archetype.anchor_family,
            "capability_skills": list(archetype.capability_skills),
            "mode": mode,
        },
    )


def _evidence_pack(
    *,
    archetype: NovelArchetype,
    mode: str,
    lineage_id: str,
) -> EvidencePack:
    return EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage_id,
        revision=1,
        extracted_items=(
            {
                "kind": "anchor_family",
                "family": archetype.anchor_family,
                "capability_skills": list(archetype.capability_skills),
                "mode": mode,
            },
        ),
        warnings=tuple(),
        unresolved_gaps=tuple(),
        metadata={
            "anchor_family": archetype.anchor_family,
            "capability_skills": list(archetype.capability_skills),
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


def _build_contract(archetype: NovelArchetype, mode: str) -> SkeletonAuthoringContract:
    skill = get_reference_skill(archetype.anchor_family)
    resolution_mode = {
        "compiler_only_composition": "tier3_5_compiler_only_composition",
        "compiler_gap_fill": "tier3_5_compiler_gap_fill",
        "compiler_gap_fill_scoring_refinement": "tier3_5_compiler_gap_fill_scoring_refinement",
    }[mode]
    return compile_skeleton_authoring_contract(
        chain_profile=skill.profile_name,
        enabled_modules=skill.canonical_components,
        capability_skill_names=archetype.capability_skills,
        parameter_bounds=skill.default_parameter_bounds,
        objectives=skill.default_objectives,
        constraints=skill.default_constraints,
        compatibility_lane=False,
        scoring_intent=_base_scoring_intent(archetype.anchor_family),
        resolution_mode=resolution_mode,
    )


def run_novel_archetype_mode_pilot(
    *,
    archetype: NovelArchetype,
    mode: str,
    output_root: Path | str,
) -> NovelPilotResult:
    if mode not in NOVEL_PILOT_MODES:
        raise ValueError(f"unsupported_novel_pilot_mode:{mode}")
    contract = _build_contract(archetype, mode)
    gap_fill_payload = _mode_gap_fill_payload(contract, mode)
    design_brief = _design_brief_from_contract(
        archetype=archetype,
        contract=contract,
        mode=mode,
        gap_fill_payload=gap_fill_payload,
    )
    skeleton_contract = skeleton_contract_from_design_brief(design_brief)
    lineage_id = design_brief.lineage_id
    request_envelope = _request_envelope(
        archetype=archetype,
        mode=mode,
        lineage_id=lineage_id,
    )
    evidence_pack = _evidence_pack(
        archetype=archetype,
        mode=mode,
        lineage_id=lineage_id,
    )
    authored_package = authored_package_from_request_intake(
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        design_brief=design_brief,
        skeleton_contract=skeleton_contract,
        baseline_kpis=dict(
            get_reference_skill(archetype.anchor_family).profile_kpi_targets
        ),
        requirements={
            "chain_profile": contract.profile_name,
            "request_native": True,
            "agent_mode": "required",
            "package_scoped_runtime": True,
            "execution_profile": "deterministic_opt",
            "anchor_family": contract.anchor_family,
            "applied_capability_skills": list(contract.applied_capability_skills),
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
        config=DesignLoopConfig(max_iterations=1, seed=42),
    )
    stage2_summary = summarize_design_loop(records)

    case_dir = Path(output_root) / archetype.archetype_name / mode
    case_dir.mkdir(parents=True, exist_ok=True)
    write_authored_package(authored_package, case_dir)
    write_compiled_package(compiled_artifacts, case_dir)
    (case_dir / "skill_composition_report.json").write_text(
        json.dumps(contract.composition_report(), indent=2),
        encoding="utf-8",
    )
    (case_dir / "skeleton_resolution_report.json").write_text(
        json.dumps(contract.resolution_report(), indent=2),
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
    allowed_gap_targets = {item.target_name for item in contract.novel_gap_contracts}
    worker_structure_limited = set(
        str(key).strip()
        for key in dict(gap_fill_payload.get("component_overrides", {}) or {}).keys()
        if str(key).strip()
    ).issubset(allowed_gap_targets)

    return NovelPilotResult(
        archetype_name=archetype.archetype_name,
        mode=mode,
        output_dir=str(case_dir),
        skill_composition_report=contract.composition_report(),
        skeleton_resolution_report=contract.resolution_report(),
        effective_execution_schema=str(
            compiled_package.metadata.get(
                "effective_execution_schema", archetype.expected_schema
            )
        ).strip()
        or archetype.expected_schema,
        effective_parameter_surface=tuple(
            compiled_package.metadata.get("effective_parameter_surface", []) or []
        ),
        anchor_family=str(
            compiled_package.metadata.get("anchor_family", contract.anchor_family)
        ).strip(),
        applied_capability_skills=tuple(
            compiled_package.metadata.get("applied_capability_skills", []) or []
        ),
        novel_gap_contract_count=len(contract.novel_gap_contracts),
        stage1_package_compile_success=True,
        stage2_smoke_optimize_success=True,
        scoring_completeness=not any(
            "schema_kpi_unsupported" in warning for warning in scoring_warnings
        ),
        schema_kpi_compatibility_warnings=scoring_warnings,
        worker_structure_limited_to_gap_contracts=worker_structure_limited,
        stage2_summary=stage2_summary,
    )


def _archetype_decision_summary(
    archetype: NovelArchetype,
    results: Sequence[NovelPilotResult],
) -> dict[str, Any]:
    def _thresholds_met(result: NovelPilotResult) -> bool:
        report = dict(result.skeleton_resolution_report)
        unresolved_novel_execution_gaps = sum(
            1
            for item in report.get("unresolved_gaps", []) or []
            if "execution" in str(item)
        )
        return (
            float(report.get("compiler_resolution_rate_nodes", 0.0))
            >= NOVEL_PILOT_THRESHOLDS["compiler_resolution_rate_nodes_min"]
            and float(report.get("compiler_resolution_rate_parameters", 0.0))
            >= NOVEL_PILOT_THRESHOLDS["compiler_resolution_rate_parameters_min"]
            and bool(report.get("zero_inert_parameters", False))
            is NOVEL_PILOT_THRESHOLDS["zero_inert_parameters"]
            and result.stage1_package_compile_success
            is NOVEL_PILOT_THRESHOLDS["stage1_compile_success"]
            and result.stage2_smoke_optimize_success
            is NOVEL_PILOT_THRESHOLDS["stage2_smoke_optimize_success"]
            and unresolved_novel_execution_gaps
            <= NOVEL_PILOT_THRESHOLDS["max_unresolved_novel_execution_gaps"]
            and result.worker_structure_limited_to_gap_contracts
            is NOVEL_PILOT_THRESHOLDS["worker_structure_limited_to_gap_contracts"]
        )

    passing_modes = [item.mode for item in results if _thresholds_met(item)]
    decision_basis = next(
        (item for item in results if _thresholds_met(item)), results[-1]
    )
    return {
        "archetype_name": archetype.archetype_name,
        "anchor_family": archetype.anchor_family,
        "capability_skills": list(archetype.capability_skills),
        "expected_non_native_components": list(
            archetype.expected_non_native_components
        ),
        "expected_schema": archetype.expected_schema,
        "thresholds_met": bool(passing_modes),
        "passing_modes": passing_modes,
        "decision_basis_mode": decision_basis.mode,
        "compiler_resolution_rate_nodes": decision_basis.skeleton_resolution_report.get(
            "compiler_resolution_rate_nodes",
            0.0,
        ),
        "compiler_resolution_rate_parameters": decision_basis.skeleton_resolution_report.get(
            "compiler_resolution_rate_parameters",
            0.0,
        ),
        "worker_structure_limited_to_gap_contracts": decision_basis.worker_structure_limited_to_gap_contracts,
        "modes": [item.to_dict() for item in results],
    }


def run_novel_skeleton_pilot(
    *,
    output_root: Path | str | None = None,
    archetypes: Sequence[str] | None = None,
) -> dict[str, Any]:
    root = (
        Path(output_root)
        if output_root is not None
        else Path("experiments")
        / "reports"
        / f"tier3_5_novel_skeleton_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    root.mkdir(parents=True, exist_ok=True)

    selected_archetypes = tuple(
        item
        for item in novel_pilot_archetypes()
        if not archetypes
        or item.archetype_name in {str(name).strip() for name in archetypes}
    )
    aggregate_results: list[dict[str, Any]] = []
    failing_archetypes: list[str] = []

    for archetype in selected_archetypes:
        archetype_results = [
            run_novel_archetype_mode_pilot(
                archetype=archetype,
                mode=mode,
                output_root=root,
            )
            for mode in NOVEL_PILOT_MODES
        ]
        summary = _archetype_decision_summary(archetype, archetype_results)
        aggregate_results.append(summary)
        if not summary["thresholds_met"]:
            failing_archetypes.append(archetype.archetype_name)

    bitcoin_rollup = next(
        (
            item
            for item in aggregate_results
            if item["archetype_name"] == "bitcoin_rollup_settlement"
        ),
        None,
    )
    escalate_due_to_bitcoin_rollup = bool(
        bitcoin_rollup is not None
        and not bitcoin_rollup["thresholds_met"]
        and not bitcoin_rollup["passing_modes"]
    )
    recommendation = (
        "escalate_to_dt_ir"
        if len(failing_archetypes) >= 2 or escalate_due_to_bitcoin_rollup
        else "continue_package_first"
    )
    report = {
        "artifact_kind": "novel_skeleton_pilot_report",
        "schema_version": "1.0",
        "generated_at_utc": _utc_now_iso(),
        "archetypes_evaluated": [item.archetype_name for item in selected_archetypes],
        "pilot_modes": list(NOVEL_PILOT_MODES),
        "thresholds": dict(NOVEL_PILOT_THRESHOLDS),
        "archetype_results": aggregate_results,
        "failing_archetypes": failing_archetypes,
        "overall_recommendation": recommendation,
        "package_first_boundary_preserved": True,
        "public_cli_changed": False,
        "tier3_ir_implemented": False,
    }
    (root / "novel_skeleton_pilot_report.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    return report


__all__ = [
    "NOVEL_PILOT_MODES",
    "NOVEL_PILOT_THRESHOLDS",
    "NovelArchetype",
    "NovelPilotResult",
    "novel_pilot_archetypes",
    "run_novel_archetype_mode_pilot",
    "run_novel_skeleton_pilot",
]
