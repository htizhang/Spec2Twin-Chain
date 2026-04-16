"""Shared internal pipeline helpers.

These helpers keep commands, experiment adapters, and the canonical
`spec2twin_chain` orchestration layer on the same request-native,
package-first execution path without changing their public APIs.

Legacy structured Stage-1 helpers may still exist in this module for narrow
internal maintenance work, but they are no longer part of any supported
command, benchmark, or public package workflow.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from dt_builder_backend.builder.stage0 import IntakeArtifacts, run_request_intake
from dt_builder_backend.builder.stage1.orchestrator import run_stage1_setup
from dt_builder_backend.builder.stage2 import (
    DesignLoopConfig,
    DesignLoopInputs,
    run_design_loop,
    summarize_design_loop,
)
from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract

from .compiler import (
    CompileArtifacts,
    authored_package_from_request_intake,
    authored_package_from_stage1,
    compile_skeleton_package,
)
from .components import synthesize_custom_components
from .contracts import CompiledPackage, SkeletonPackage


@dataclass(frozen=True)
class RequestNativeStage1PipelineResult:
    intake: IntakeArtifacts
    skeleton_contract: SkeletonContract
    custom_components: tuple[Any, ...]
    authored_package: SkeletonPackage
    compiled_artifacts: CompileArtifacts
    orchestrator_worker: str
    verifier_worker: str


@dataclass(frozen=True)
class StructuredStage1PipelineResult:
    stage1: Any
    authored_package: SkeletonPackage
    compiled_artifacts: CompileArtifacts
    orchestrator_worker: str | None


@dataclass(frozen=True)
class Stage2PackagePipelineResult:
    records: list[Any]
    summary: dict[str, Any]
    best_record: Any | None
    best_simulation: dict[str, Any]
    final_package: SkeletonPackage
    package_revisions: dict[int, SkeletonPackage]
    final_compiled_artifacts: CompileArtifacts
    final_compiled_package: CompiledPackage


def _collect_package_revisions(
    *,
    initial_package: SkeletonPackage,
    records: list[Any],
) -> tuple[SkeletonPackage, dict[int, SkeletonPackage]]:
    revisions: dict[int, SkeletonPackage] = {
        int(initial_package.revision): initial_package
    }
    for record in records:
        payload = dict(record.package_revision_output.get("output_package") or {})
        if not payload:
            continue
        package = SkeletonPackage.from_dict(payload)
        revisions[int(package.revision)] = package
    final_revision = max(revisions.keys())
    return revisions[final_revision], revisions


def _best_simulation_payload(
    records: list[Any],
    summary: Mapping[str, Any],
) -> tuple[Any | None, dict[str, Any]]:
    best_iteration = summary.get("best_iteration_index")
    best_record = next((item for item in records if item.index == best_iteration), None)
    best_simulation = (
        dict(best_record.optimization_output.get("best_simulation_results") or {})
        if best_record is not None
        else {}
    )
    return best_record, best_simulation


def run_request_native_stage1_pipeline(
    *,
    request_text: str,
    attachments: Sequence[str],
    manifest_path: str | None,
    worker_runtime: Any,
    verifier_runtime: Any | None = None,
    requirements: Mapping[str, Any] | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    intake_runner: Callable[..., IntakeArtifacts] = run_request_intake,
    component_synthesizer: Callable[
        ..., tuple[Any, ...]
    ] = synthesize_custom_components,
    package_author: Callable[
        ..., SkeletonPackage
    ] = authored_package_from_request_intake,
    compiler: Callable[[SkeletonPackage], CompileArtifacts] = compile_skeleton_package,
) -> RequestNativeStage1PipelineResult:
    active_verifier_runtime = verifier_runtime or worker_runtime
    intake = intake_runner(
        request_text=request_text,
        attachments=attachments,
        worker_client=worker_runtime.client,
        worker_name=worker_runtime.worker_name,
        bundle_paths=worker_runtime.bundle_paths,
        bundle_manifest_path=getattr(worker_runtime, "bundle_manifest_path", None),
        verifier_client=active_verifier_runtime.client,
        verifier_name=active_verifier_runtime.worker_name,
        verifier_bundle_paths=active_verifier_runtime.bundle_paths,
        verifier_bundle_manifest_path=getattr(
            active_verifier_runtime, "bundle_manifest_path", None
        ),
        strict_verification=True,
        manifest_path=manifest_path,
        worker_cwd=getattr(worker_runtime, "runtime_root", None),
        verifier_cwd=getattr(active_verifier_runtime, "runtime_root", None),
        benchmark_metadata=benchmark_metadata,
    )
    skeleton_payload = dict(
        intake.design_brief.metadata.get("compiled_skeleton_contract", {}) or {}
    )
    if skeleton_payload:
        skeleton_contract = SkeletonContract.from_dict(skeleton_payload)
    else:
        from .compiler import skeleton_contract_from_design_brief

        skeleton_contract = skeleton_contract_from_design_brief(intake.design_brief)
    provisional_package = package_author(
        request_envelope=intake.request_envelope,
        evidence_pack=intake.evidence_pack,
        design_brief=intake.design_brief,
        problem_formulation=intake.problem_formulation,
        evaluation_contract=intake.evaluation_contract,
        skeleton_contract=skeleton_contract,
        custom_components=tuple(),
        requirements={
            "request_native": True,
            "agent_mode": "required",
            "orchestrator_worker": worker_runtime.worker_name,
            "verifier_worker": active_verifier_runtime.worker_name,
            **dict(requirements or {}),
        },
    )
    custom_components = component_synthesizer(
        design_brief=intake.design_brief,
        worker_client=worker_runtime.client,
        worker_name=worker_runtime.worker_name,
        bundle_paths=worker_runtime.bundle_paths,
        bundle_manifest_path=getattr(worker_runtime, "bundle_manifest_path", None),
        verifier_client=active_verifier_runtime.client,
        verifier_name=active_verifier_runtime.worker_name,
        verifier_bundle_paths=active_verifier_runtime.bundle_paths,
        verifier_bundle_manifest_path=getattr(
            active_verifier_runtime, "bundle_manifest_path", None
        ),
        worker_cwd=getattr(worker_runtime, "runtime_root", None),
        verifier_cwd=getattr(active_verifier_runtime, "runtime_root", None),
        runtime_capability_contract=provisional_package.runtime_capability_contract,
        benchmark_metadata=benchmark_metadata,
    )
    authored_package = package_author(
        request_envelope=intake.request_envelope,
        evidence_pack=intake.evidence_pack,
        design_brief=intake.design_brief,
        problem_formulation=intake.problem_formulation,
        evaluation_contract=intake.evaluation_contract,
        skeleton_contract=skeleton_contract,
        custom_components=tuple(custom_components),
        requirements={
            "request_native": True,
            "agent_mode": "required",
            "orchestrator_worker": worker_runtime.worker_name,
            "verifier_worker": active_verifier_runtime.worker_name,
            **dict(requirements or {}),
        },
    )
    synced_intake = IntakeArtifacts(
        request_envelope=authored_package.request_envelope or intake.request_envelope,
        evidence_pack=authored_package.evidence_pack or intake.evidence_pack,
        problem_formulation=(
            authored_package.problem_formulation or intake.problem_formulation
        ),
        evaluation_contract=(
            authored_package.evaluation_contract or intake.evaluation_contract
        ),
        design_brief=authored_package.design_brief or intake.design_brief,
    )
    compiled_artifacts = compiler(authored_package)
    return RequestNativeStage1PipelineResult(
        intake=synced_intake,
        skeleton_contract=skeleton_contract,
        custom_components=tuple(custom_components),
        authored_package=authored_package,
        compiled_artifacts=compiled_artifacts,
        orchestrator_worker=str(worker_runtime.worker_name),
        verifier_worker=str(active_verifier_runtime.worker_name),
    )


def run_structured_stage1_pipeline(
    *,
    bundle: InputBundle,
    manifest_path: str | None = None,
    worker_runtime: Any | None = None,
    stage1_runner: Callable[..., Any] = run_stage1_setup,
    package_author: Callable[..., SkeletonPackage] = authored_package_from_stage1,
    compiler: Callable[[SkeletonPackage], CompileArtifacts] = compile_skeleton_package,
) -> StructuredStage1PipelineResult:
    if worker_runtime is not None:
        stage1 = stage1_runner(bundle, worker_client=worker_runtime.client)
    else:
        stage1 = stage1_runner(bundle)
    authored_package = package_author(
        stage1=stage1,
        input_bundle=bundle,
        manifest_path=manifest_path,
    )
    compiled_artifacts = compiler(authored_package)
    return StructuredStage1PipelineResult(
        stage1=stage1,
        authored_package=authored_package,
        compiled_artifacts=compiled_artifacts,
        orchestrator_worker=(
            str(worker_runtime.worker_name) if worker_runtime is not None else None
        ),
    )


def run_stage2_package_pipeline(
    *,
    authored_package: SkeletonPackage,
    compiled_package: CompiledPackage,
    max_iterations: int,
    seed: int,
    baseline_kpis: Mapping[str, Any] | None = None,
    extra_requirements: Mapping[str, Any] | None = None,
    redesign_worker: Any | None = None,
    redesign_context: Mapping[str, Any] | None = None,
    design_loop_runner: Callable[..., list[Any]] = run_design_loop,
    summarize_runner: Callable[[list[Any]], dict[str, Any]] = summarize_design_loop,
    compiler: Callable[[SkeletonPackage], CompileArtifacts] = compile_skeleton_package,
) -> Stage2PackagePipelineResult:
    stage2_requirements = dict(compiled_package.runtime_requirements)
    stage2_requirements.update(dict(extra_requirements or {}))
    stage2_requirements["compiled_scoring_plan"] = dict(compiled_package.scoring_plan)
    stage2_requirements["compiled_custom_components"] = [
        dict(item) for item in compiled_package.custom_components
    ]
    stage2_requirements.setdefault(
        "primary_progress_metric",
        str(
            compiled_package.scoring_plan.get(
                "primary_progress_metric", "blocksim_fit_error"
            )
        ),
    )
    records = design_loop_runner(
        DesignLoopInputs(
            skeleton_contract=compiled_package.skeleton_contract,
            baseline_kpis=dict(baseline_kpis or compiled_package.baseline_kpis),
            requirements=stage2_requirements,
            authored_package=authored_package,
            compiled_package=compiled_package,
        ),
        config=DesignLoopConfig(
            max_iterations=max(1, int(max_iterations)),
            seed=int(seed),
            redesign_worker=redesign_worker,
            redesign_context=dict(redesign_context or {}),
        ),
    )
    summary = summarize_runner(records)
    best_record, best_simulation = _best_simulation_payload(records, summary)
    final_package, package_revisions = _collect_package_revisions(
        initial_package=authored_package,
        records=records,
    )
    final_compiled_artifacts = compiler(final_package)
    return Stage2PackagePipelineResult(
        records=records,
        summary=summary,
        best_record=best_record,
        best_simulation=best_simulation,
        final_package=final_package,
        package_revisions=package_revisions,
        final_compiled_artifacts=final_compiled_artifacts,
        final_compiled_package=final_compiled_artifacts.compiled_package,
    )


__all__ = [
    "RequestNativeStage1PipelineResult",
    "Stage2PackagePipelineResult",
    "run_request_native_stage1_pipeline",
    "run_stage2_package_pipeline",
]
