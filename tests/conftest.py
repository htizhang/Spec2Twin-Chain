from __future__ import annotations

from pathlib import Path
import sys

def _ensure_path(path: Path) -> None:
    text = str(path.resolve())
    if text not in sys.path:
        sys.path.insert(0, text)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
_ensure_path(PROJECT_ROOT / "src")

from dt_builder_backend.packages.contracts import (  # noqa: E402
    DesignBrief,
    EvaluationContract,
    EvidencePack,
    ProblemFormulation,
    RequestEnvelope,
    RuntimeCapabilityContract,
    ScoringSpec,
    SkeletonPackage,
)


def make_minimal_skeleton_package(
    *,
    lineage_id: str = "test-lineage",
    reference_family: str = "bitcoin",
    effective_execution_schema: str = "btc_block_v1",
    custom_components=tuple(),
) -> SkeletonPackage:
    modules = (
        "network",
        "mempool",
        "consensus",
        "execution",
        "state",
        "telemetry",
    )
    request = RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage_id,
        request_text="Design a blockchain twin",
    )
    evidence = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage_id,
    )
    problem = ProblemFormulation(
        artifact_kind="problem_formulation",
        lineage_id=lineage_id,
        summary="Minimal formulation",
        chain_profile=reference_family,
        enabled_modules=modules,
    )
    evaluation = EvaluationContract(
        artifact_kind="evaluation_contract",
        lineage_id=lineage_id,
        primary_progress_metric="blocksim_fit_error",
        objectives={"blocksim_fit_error": 1.0},
        acceptance_rules={"all_of": [], "any_of": [], "notes": []},
        redesign_policy={"enabled": False, "notes": ""},
    )
    brief = DesignBrief(
        artifact_kind="design_brief",
        lineage_id=lineage_id,
        summary="Minimal design brief",
        chain_profile=reference_family,
        enabled_modules=modules,
        objectives={"blocksim_fit_error": 1.0},
    )
    capability_contract = RuntimeCapabilityContract(
        artifact_kind="runtime_capability_contract",
        lineage_id=lineage_id,
        runtime_family="heuristic_core",
        runtime_fidelity="coarse_heuristic",
        registered_backends=("core",),
        requested_backend="core",
        effective_backend="core",
        backend_resolution="default_core",
        reference_family=reference_family,
        enabled_modules=modules,
        replaceable_nodes=("mempool", "consensus", "execution", "mining"),
        kernel_owned_nodes=("telemetry", "invariants", "decide"),
        effective_block_schema=effective_execution_schema,
        supported_kpis=("blocksim_fit_error",),
        fidelity_gate_status="warning",
    )
    scoring = ScoringSpec(
        artifact_kind="scoring_spec",
        lineage_id=lineage_id,
        objectives={
            "blocksim_fit_error": {
                "direction": "min",
                "weight": 1.0,
                "metric": "blocksim_fit_error",
            }
        },
        acceptance_rules={"all_of": [], "any_of": [], "notes": []},
        primary_progress_metric="blocksim_fit_error",
        redesign_policy={"enabled": False, "notes": ""},
    )
    return SkeletonPackage(
        artifact_kind="skeleton_package",
        lineage_id=lineage_id,
        request_envelope=request,
        evidence_pack=evidence,
        problem_formulation=problem,
        evaluation_contract=evaluation,
        design_brief=brief,
        runtime_capability_contract=capability_contract,
        skeleton_contract={
            "skeleton_id": "skeleton-1",
            "chain_profile": reference_family,
            "enabled_modules": list(modules),
            "parameter_bounds": {},
            "discrete_choices": [],
            "objectives": {"blocksim_fit_error": 1.0},
            "constraints": [],
            "metadata": {"effective_execution_schema": effective_execution_schema},
        },
        scoring_spec=scoring,
        custom_components=tuple(custom_components),
        metadata={
            "request_native": True,
            "effective_execution_schema": effective_execution_schema,
            "reference_family": reference_family,
        },
    )
