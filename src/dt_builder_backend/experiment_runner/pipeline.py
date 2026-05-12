"""Top-level request-native build and experiment orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping

from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.builder.stage2.loop.iteration import LoopIterationRecord
from dt_builder_backend.orchestration import build_orchestration_metadata
from dt_builder_backend.methodology import (
    MethodologyRuntimeConfig,
    MethodologyRuntimeInputs,
    MethodologyRuntimeResult,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    Stage2Request,
    run_methodology_runtime,
)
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


@dataclass(frozen=True)
class RequestNativeMethodologyInputs:
    """Canonical inputs for one request-native methodology iteration.

    Experiment-specific scripts should build these values from their adapter
    artifacts, user request, objectives, and controls. The shared runner owns
    the invariant Stage 1 package authoring -> Stage 2 optimization shell.
    """

    request_text: str
    worker_runtime: Any
    attachments: tuple[str, ...] = ()
    manifest_path: str | None = None
    requirements: Mapping[str, Any] | None = None
    baseline_kpis: Mapping[str, Any] | None = None
    verifier_runtime: Any | None = None
    agentic_authoring_mode: str | None = "off"
    enable_custom_runtime: bool = False
    benchmark_metadata: Mapping[str, Any] | None = None
    stage2_requirements: Mapping[str, Any] | None = None
    max_iterations: int = 1
    seed: int = 0
    redesign_worker: Any | None = None
    redesign_context: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class RequestNativeMethodologyResult:
    """Result of one request-native methodology iteration."""

    stage1: Any
    stage2: Any


def run_request_native_methodology_iteration(
    request_inputs: RequestNativeMethodologyInputs,
    *,
    stage1_runner: Callable[..., Any] = run_request_native_stage1_pipeline,
    stage2_runner: Callable[..., Any] = run_stage2_package_pipeline,
) -> RequestNativeMethodologyResult:
    """Run a compatibility single-iteration adapter through the packaged runtime.

    New methodology experiments should prefer ``run_methodology_runtime`` plus
    ``MethodologyExperimentHarness`` directly. This adapter preserves older
    paper wrappers while routing the Stage 1 -> lower-level Stage 2 choreography
    through the same packaged Algorithm-2 facade.
    """
    active_worker_runtime = request_inputs.worker_runtime
    stage1_pipeline: Any | None = None
    stage2_pipeline: Any | None = None

    def proposal_runner(request: ProposalRequest) -> ProposalResult:
        nonlocal stage1_pipeline
        stage1_kwargs: Dict[str, Any] = {
            "request_text": str(request_inputs.request_text),
            "attachments": tuple(str(item) for item in request_inputs.attachments),
            "manifest_path": request_inputs.manifest_path,
            "worker_runtime": active_worker_runtime,
            "requirements": dict(request_inputs.requirements or {}),
            "baseline_kpis": (
                dict(request_inputs.baseline_kpis)
                if request_inputs.baseline_kpis is not None
                else None
            ),
            "agentic_authoring_mode": request_inputs.agentic_authoring_mode,
            "enable_custom_runtime": bool(request_inputs.enable_custom_runtime),
            "benchmark_metadata": dict(request_inputs.benchmark_metadata or {}),
        }
        if request_inputs.verifier_runtime is not None:
            stage1_kwargs["verifier_runtime"] = request_inputs.verifier_runtime
        stage1_result = stage1_runner(**stage1_kwargs)
        stage1_pipeline = stage1_result
        compiled_package = stage1_result.compiled_artifacts.compiled_package
        return ProposalResult(
            candidates=(
                ProposalCandidate(
                    design=dict(getattr(compiled_package, "skeleton_contract", {}) or {}),
                    authored_package=stage1_result.authored_package,
                    compiled_package=compiled_package,
                    metadata={
                        "compiled_scoring_plan": dict(
                            getattr(compiled_package, "scoring_plan", {}) or {}
                        )
                    },
                ),
            ),
            consumed_prompt_history_hash=request.methodology_prompt_history_hash,
        )

    def lower_level_runner(request: Stage2Request) -> MethodologyStage2Result:
        nonlocal stage2_pipeline
        if stage1_pipeline is None:
            raise RuntimeError("stage1_pipeline_missing_before_stage2")
        compiled_package = stage1_pipeline.compiled_artifacts.compiled_package
        baseline_kpis = (
            dict(request_inputs.baseline_kpis)
            if request_inputs.baseline_kpis is not None
            else dict(getattr(compiled_package, "baseline_kpis", {}) or {})
        )
        stage2_requirements = dict(request_inputs.stage2_requirements or {})
        stage2_requirements["enable_structural_feedback_loop"] = False
        stage2_requirements["structural_feedback_use_llm"] = False
        stage2_pipeline = stage2_runner(
            authored_package=stage1_pipeline.authored_package,
            compiled_package=compiled_package,
            baseline_kpis=baseline_kpis,
            extra_requirements=stage2_requirements,
            max_iterations=max(1, int(request.lower_level_max_iterations)),
            seed=int(request.seed),
            redesign_worker=None,
            redesign_context={
                **dict(request.methodology_feedback_context or {}),
                **dict(request_inputs.redesign_context or {}),
            },
        )
        return MethodologyStage2Result(
            stage2=stage2_pipeline,
            consumed_methodology_feedback_context_hash=(
                request.methodology_feedback_context_hash
            ),
        )

    runtime_result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            algorithm_iterations=1,
            candidate_budget_per_iteration=1,
            lower_level_max_iterations=max(1, int(request_inputs.max_iterations)),
            archive_enabled=False,
            exemplars_enabled=False,
            exemplar_top_k=0,
            seed=int(request_inputs.seed),
        ),
        inputs=MethodologyRuntimeInputs(
            request_text=str(request_inputs.request_text),
            attachments=tuple(str(item) for item in request_inputs.attachments),
            requirements=dict(request_inputs.requirements or {}),
            baseline_kpis=(
                dict(request_inputs.baseline_kpis)
                if request_inputs.baseline_kpis is not None
                else {}
            ),
            metadata=dict(request_inputs.benchmark_metadata or {}),
        ),
        proposal_runner=proposal_runner,
        stage2_runner=lower_level_runner,
    )
    if runtime_result.status == "stage_failed":
        raise RuntimeError(str(runtime_result.diagnostics.get("error", "")))
    if stage1_pipeline is None or stage2_pipeline is None:
        raise RuntimeError("request_native_methodology_adapter_did_not_execute")
    return RequestNativeMethodologyResult(
        stage1=stage1_pipeline,
        stage2=stage2_pipeline,
    )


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


__all__ = [
    "BuildPipelineResult",
    "RequestBuildInputs",
    "RequestNativeMethodologyInputs",
    "MethodologyRuntimeConfig",
    "MethodologyRuntimeInputs",
    "MethodologyRuntimeResult",
    "RequestNativeMethodologyResult",
    "run_build_pipeline",
    "run_methodology_runtime",
    "run_request_native_methodology_iteration",
]
