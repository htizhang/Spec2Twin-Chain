"""Top-level request-native build and experiment orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence

from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.builder.stage2.loop.iteration import LoopIterationRecord
from dt_builder_backend.orchestration import build_orchestration_metadata
from dt_builder_backend.packages.pipeline import (
    RequestNativeStage1PipelineResult,
    run_request_native_stage1_pipeline,
    run_stage2_package_pipeline,
)


@dataclass(frozen=True)
class RequestBuildInputs:
    """Canonical request-native experiment inputs."""

    request_text: str
    attachments: tuple[str, ...] = ()
    manifest_path: str | None = None
    requirements: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class BuildPipelineResult:
    """Output bundle from full request-native build orchestration."""

    stage1: RequestNativeStage1PipelineResult
    stage2_records: List[LoopIterationRecord]
    stage2_summary: Dict[str, Any]


def _stage2_requirements(
    stage1: RequestNativeStage1PipelineResult,
    *,
    max_iterations: int,
    enable_redesign_worker: bool,
) -> Dict[str, Any]:
    requirements = dict(
        stage1.compiled_artifacts.compiled_package.runtime_requirements or {}
    )
    requirements.setdefault(
        "enable_structural_feedback_loop",
        bool(int(max_iterations) > 1),
    )
    requirements.setdefault(
        "structural_feedback_use_llm",
        bool(int(max_iterations) > 1 and enable_redesign_worker),
    )
    if bool(requirements.get("structural_feedback_use_llm", False)):
        requirements.setdefault("structural_feedback_require_real_llm", True)
        requirements.setdefault("structural_feedback_strict_llm_redesign", True)
    return requirements


def _merged_redesign_context(
    stage1: RequestNativeStage1PipelineResult,
    redesign_context: Mapping[str, Any] | None,
) -> Dict[str, Any]:
    design_brief = stage1.intake.design_brief
    merged: Dict[str, Any] = {
        "request_native": True,
        "design_brief": design_brief.to_dict(),
        "problem_formulation": stage1.intake.problem_formulation.to_dict(),
        "evaluation_contract": stage1.intake.evaluation_contract.to_dict(),
        "compiled_package_hash": stage1.compiled_artifacts.compiled_package.content_hash,
        "stage2_redesign_worker": stage1.orchestrator_worker,
        "stage2_redesign_safety_worker": stage1.verifier_worker,
        "benchmark_metadata": build_orchestration_metadata(
            stage="request_redesign",
            worker=stage1.orchestrator_worker,
            verifier_worker=stage1.verifier_worker,
            pipeline_surface="experiment_runner",
            build_session_id=str(
                design_brief.metadata.get("build_session_id", "")
            ).strip()
            or str(
                stage1.intake.problem_formulation.metadata.get("worker_session_id", "")
            ).strip(),
        ),
    }
    if redesign_context:
        merged.update(dict(redesign_context))
    return merged


def run_build_pipeline(
    request_inputs: RequestBuildInputs,
    *,
    max_iterations: int = 1,
    seed: int = 0,
    redesign_context: Mapping[str, Any] | None = None,
    worker_runtime: Any | None = None,
    verifier_runtime: Any | None = None,
) -> BuildPipelineResult:
    """Run request-native Stage 1 followed by Stage 2 and aggregate the outputs."""
    active_worker_runtime = worker_runtime or create_worker_runtime("codex")
    active_verifier_runtime = verifier_runtime or active_worker_runtime

    stage1_pipeline = run_request_native_stage1_pipeline(
        request_text=str(request_inputs.request_text),
        attachments=tuple(str(item) for item in request_inputs.attachments),
        manifest_path=request_inputs.manifest_path,
        worker_runtime=active_worker_runtime,
        verifier_runtime=active_verifier_runtime,
        requirements={
            "request_native": True,
            "agent_mode": "required",
            **dict(request_inputs.requirements or {}),
        },
        benchmark_metadata=build_orchestration_metadata(
            stage="request_build",
            worker=str(active_worker_runtime.worker_name),
            verifier_worker=str(active_verifier_runtime.worker_name),
            pipeline_surface="experiment_runner",
        ),
    )
    compiled_package = stage1_pipeline.compiled_artifacts.compiled_package
    stage2_pipeline = run_stage2_package_pipeline(
        authored_package=stage1_pipeline.authored_package,
        compiled_package=compiled_package,
        baseline_kpis=dict(compiled_package.baseline_kpis),
        extra_requirements=_stage2_requirements(
            stage1_pipeline,
            max_iterations=max_iterations,
            enable_redesign_worker=active_worker_runtime is not None,
        ),
        max_iterations=max(1, int(max_iterations)),
        seed=int(seed),
        redesign_worker=active_worker_runtime.client,
        redesign_context={
            **_merged_redesign_context(stage1_pipeline, redesign_context),
            "stage2_redesign_safety_worker_client": active_verifier_runtime.client,
        },
    )
    return BuildPipelineResult(
        stage1=stage1_pipeline,
        stage2_records=stage2_pipeline.records,
        stage2_summary=stage2_pipeline.summary,
    )


__all__ = ["BuildPipelineResult", "RequestBuildInputs", "run_build_pipeline"]
