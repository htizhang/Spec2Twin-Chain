"""Shared internal pipeline helpers.

These helpers keep commands, experiment adapters, and the canonical
`spec2twin_chain` orchestration layer on the same request-native,
package-first execution path without changing their public APIs.

Legacy structured Stage-1 helpers may still exist in this module for narrow
internal maintenance work, but they are no longer part of any supported
command, benchmark, or public package workflow.
"""

from __future__ import annotations

import json
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Sequence

from dt_builder_backend.builder.stage0 import IntakeArtifacts, run_request_intake
from dt_builder_backend.builder.stage1.input_preparation.connectors.baseline import (
    _read_baseline_file,
)
from dt_builder_backend.builder.stage1.orchestrator import run_stage1_setup
from dt_builder_backend.builder.stage2 import (
    DesignLoopConfig,
    DesignLoopInputs,
    run_design_loop,
    summarize_design_loop,
)
from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.runtime.metrics.block_metrics import normalize_kpi_keys

from .compiler import (
    CompileArtifacts,
    authored_package_from_request_intake,
    authored_package_from_stage1,
    compile_skeleton_package,
)
from .components import synthesize_custom_components
from .contracts import CompiledPackage, DesignBrief, EvaluationContract, SkeletonPackage
from .discovery_requirements import (
    DISCOVERY_DIAGNOSTIC_KEYS,
    runtime_safe_requirements,
)


def load_baseline_kpis_from_attachments(
    attachments: Sequence[str],
) -> Dict[str, Any]:
    """Detect a baseline-KPI JSON attachment and return normalized KPI dict.

    Mirrors the heuristic used by the structured lane's input_parser agent so
    the request-native path populates CompiledPackage.baseline_kpis rather than
    shipping an empty dict to the Stage-2 scorer.
    """
    for item in attachments:
        text = str(item).strip()
        if not text:
            continue
        path = Path(text)
        name = path.name.lower()
        suffix = path.suffix.lower()
        if not ("baseline" in name or ("kpi" in name and suffix == ".json")):
            continue
        try:
            payload = _read_baseline_file(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if payload is None:
            continue
        return dict(normalize_kpi_keys(payload))
    return {}


_DISCOVERY_STAGE0_METADATA_KEYS = frozenset(
    {
        *DISCOVERY_DIAGNOSTIC_KEYS,
        "enabled_modules",
        "enabled_capabilities",
        "requested_capabilities",
        "objectives",
        "constraints",
        "guardrails",
        "evidence_summary_keys",
        "scoring_intent",
        "raw_requested_parameter_bounds",
        "component_manifests",
    }
)


def _stage0_benchmark_metadata(
    *,
    benchmark_metadata: Mapping[str, Any] | None,
    requirements: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    metadata: dict[str, Any] = dict(benchmark_metadata or {})
    for key, value in dict(requirements or {}).items():
        if key not in _DISCOVERY_STAGE0_METADATA_KEYS or key in metadata:
            continue
        metadata[key] = value
    return metadata or None


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _requested_duration_ticks(requirements: Mapping[str, Any] | None) -> int | None:
    if not requirements:
        return None
    for key in ("max_ticks", "duration_ticks"):
        parsed = _positive_int(dict(requirements).get(key))
        if parsed is not None:
            return parsed
    return None


def _thread_duration_metadata(
    *,
    intake: IntakeArtifacts,
    skeleton_contract: SkeletonContract,
    requirements: Mapping[str, Any] | None,
) -> None:
    duration_ticks = _requested_duration_ticks(requirements)
    if duration_ticks is None:
        return
    skeleton_contract.metadata["duration_ticks"] = duration_ticks
    skeleton_contract.metadata["max_ticks"] = duration_ticks
    request_metadata = getattr(intake.request_envelope, "metadata", None)
    if isinstance(request_metadata, dict):
        request_metadata["duration_ticks"] = duration_ticks
        request_metadata["max_ticks"] = duration_ticks


def _telemetry_baseline_targets(design_brief: DesignBrief) -> dict[str, Any]:
    telemetry_override = dict(
        dict(design_brief.component_overrides or {}).get("telemetry", {}) or {}
    )
    fixed_context = dict(telemetry_override.get("fixed_context", {}) or {})
    baseline = fixed_context.get("baseline_kpis")
    return dict(baseline) if isinstance(baseline, Mapping) else {}


def _evaluation_targets(
    *,
    requirements: Mapping[str, Any] | None,
    baseline_kpis: Mapping[str, Any],
    design_brief: DesignBrief,
) -> dict[str, Any]:
    req = dict(requirements or {})
    evaluation_targets = dict(req.get("evaluation_targets", {}) or {})
    kpi_values = evaluation_targets.get("kpi_values")
    if isinstance(kpi_values, Mapping) and kpi_values:
        return dict(kpi_values)
    target_kpis = req.get("target_kpis")
    if isinstance(target_kpis, Mapping) and target_kpis:
        return dict(target_kpis)
    telemetry_targets = _telemetry_baseline_targets(design_brief)
    if telemetry_targets:
        return telemetry_targets
    return dict(baseline_kpis)


def _hydrate_intake_evaluation_targets(
    *,
    intake: IntakeArtifacts,
    requirements: Mapping[str, Any] | None,
    baseline_kpis: Mapping[str, Any],
) -> IntakeArtifacts:
    if not isinstance(intake.evaluation_contract, EvaluationContract) or not isinstance(
        intake.design_brief, DesignBrief
    ):
        return intake
    if intake.evaluation_contract.targets:
        return intake
    targets = _evaluation_targets(
        requirements=requirements,
        baseline_kpis=baseline_kpis,
        design_brief=intake.design_brief,
    )
    if not targets:
        return intake

    scoring_intent = dict(intake.design_brief.scoring_intent)
    if not isinstance(scoring_intent.get("targets"), Mapping) or not scoring_intent.get(
        "targets"
    ):
        scoring_intent["targets"] = dict(targets)
    hydrated_design_brief = DesignBrief.from_dict(
        {
            **intake.design_brief.to_dict(),
            "scoring_intent": scoring_intent,
        }
    )
    hydrated_evaluation_contract = EvaluationContract.from_dict(
        {
            **intake.evaluation_contract.to_dict(),
            "targets": dict(targets),
            "metadata": {
                **dict(intake.evaluation_contract.metadata),
                "targets_hydrated_from": "request_native_requirements_or_baseline",
            },
        }
    )
    return IntakeArtifacts(
        request_envelope=intake.request_envelope,
        evidence_pack=intake.evidence_pack,
        problem_formulation=intake.problem_formulation,
        evaluation_contract=hydrated_evaluation_contract,
        design_brief=hydrated_design_brief,
    )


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
    baseline_kpis: Mapping[str, Any] | None = None,
    agentic_authoring_mode: str | None = None,
    enable_custom_runtime: bool = True,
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
    resolved_agentic_authoring_mode = (
        str(agentic_authoring_mode).strip()
        if agentic_authoring_mode is not None and str(agentic_authoring_mode).strip()
        else ("admit" if bool(enable_custom_runtime) else "off")
    )
    active_verifier_runtime = verifier_runtime or worker_runtime
    resolved_baseline_kpis: Dict[str, Any] = (
        dict(baseline_kpis)
        if baseline_kpis is not None
        else load_baseline_kpis_from_attachments(attachments)
    )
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
        benchmark_metadata=_stage0_benchmark_metadata(
            benchmark_metadata=benchmark_metadata,
            requirements=requirements,
        ),
    )
    intake = _hydrate_intake_evaluation_targets(
        intake=intake,
        requirements=requirements,
        baseline_kpis=resolved_baseline_kpis,
    )
    skeleton_payload = dict(
        intake.design_brief.metadata.get("compiled_skeleton_contract", {}) or {}
    )
    if skeleton_payload:
        skeleton_contract = SkeletonContract.from_dict(skeleton_payload)
    else:
        from .compiler import skeleton_contract_from_design_brief

        skeleton_contract = skeleton_contract_from_design_brief(intake.design_brief)
    _thread_duration_metadata(
        intake=intake,
        skeleton_contract=skeleton_contract,
        requirements=requirements,
    )
    provisional_package = package_author(
        request_envelope=intake.request_envelope,
        evidence_pack=intake.evidence_pack,
        design_brief=intake.design_brief,
        problem_formulation=intake.problem_formulation,
        evaluation_contract=intake.evaluation_contract,
        skeleton_contract=skeleton_contract,
        baseline_kpis=resolved_baseline_kpis,
        custom_components=tuple(),
        requirements={
            "request_native": True,
            "agent_mode": "required",
            "agentic_authoring_mode": resolved_agentic_authoring_mode,
            "enable_custom_runtime": bool(enable_custom_runtime),
            "orchestrator_worker": worker_runtime.worker_name,
            "verifier_worker": active_verifier_runtime.worker_name,
            **runtime_safe_requirements(requirements),
        },
    )
    custom_components = (
        component_synthesizer(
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
        if bool(enable_custom_runtime)
        else tuple()
    )
    authored_package = package_author(
        request_envelope=intake.request_envelope,
        evidence_pack=intake.evidence_pack,
        design_brief=intake.design_brief,
        problem_formulation=intake.problem_formulation,
        evaluation_contract=intake.evaluation_contract,
        skeleton_contract=skeleton_contract,
        baseline_kpis=resolved_baseline_kpis,
        custom_components=tuple(custom_components),
        requirements={
            "request_native": True,
            "agent_mode": "required",
            "agentic_authoring_mode": resolved_agentic_authoring_mode,
            "enable_custom_runtime": bool(enable_custom_runtime),
            "orchestrator_worker": worker_runtime.worker_name,
            "verifier_worker": active_verifier_runtime.worker_name,
            **runtime_safe_requirements(requirements),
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
    _emit_deprecation_warning: bool = True,
) -> StructuredStage1PipelineResult:
    if _emit_deprecation_warning:
        warnings.warn(
            (
                "legacy_structured_stage1_pipeline_deprecated:"
                "use_run_stage1_package_pipeline_for_migration_work"
            ),
            DeprecationWarning,
            stacklevel=2,
        )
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


def run_stage1_package_pipeline(
    *,
    bundle: InputBundle | None = None,
    request_text: str | None = None,
    attachments: Sequence[str] | None = None,
    manifest_path: str | None = None,
    worker_runtime: Any | None = None,
    verifier_runtime: Any | None = None,
    requirements: Mapping[str, Any] | None = None,
    baseline_kpis: Mapping[str, Any] | None = None,
    agentic_authoring_mode: str | None = None,
    enable_custom_runtime: bool = True,
    benchmark_metadata: Mapping[str, Any] | None = None,
    stage1_runner: Callable[..., Any] = run_stage1_setup,
    package_author: Callable[..., SkeletonPackage] = authored_package_from_stage1,
    compiler: Callable[[SkeletonPackage], CompileArtifacts] = compile_skeleton_package,
    intake_runner: Callable[..., IntakeArtifacts] = run_request_intake,
    component_synthesizer: Callable[
        ..., tuple[Any, ...]
    ] = synthesize_custom_components,
    request_native_package_author: Callable[
        ..., SkeletonPackage
    ] = authored_package_from_request_intake,
) -> RequestNativeStage1PipelineResult | StructuredStage1PipelineResult:
    """Canonical Stage-1 migration facade.

    The request-native path is canonical. Structured bundle inputs remain
    available here only as a compatibility lane so callers can migrate behind
    one stable boundary without depending on the legacy helper names directly.
    """
    if bundle is not None:
        structured_package_author = package_author
        if package_author is authored_package_from_stage1:

            def structured_package_author(**kwargs):
                return authored_package_from_stage1(
                    _emit_deprecation_warning=False, **kwargs
                )

        return run_structured_stage1_pipeline(
            bundle=bundle,
            manifest_path=manifest_path,
            worker_runtime=worker_runtime,
            stage1_runner=stage1_runner,
            package_author=structured_package_author,
            compiler=compiler,
            _emit_deprecation_warning=False,
        )

    if request_text is None or attachments is None or worker_runtime is None:
        raise TypeError(
            "run_stage1_package_pipeline requires either bundle=... or request_text + attachments + worker_runtime"
        )

    return run_request_native_stage1_pipeline(
        request_text=request_text,
        attachments=attachments,
        manifest_path=manifest_path,
        worker_runtime=worker_runtime,
        verifier_runtime=verifier_runtime,
        requirements=requirements,
        baseline_kpis=baseline_kpis,
        agentic_authoring_mode=agentic_authoring_mode,
        enable_custom_runtime=enable_custom_runtime,
        benchmark_metadata=benchmark_metadata,
        intake_runner=intake_runner,
        component_synthesizer=component_synthesizer,
        package_author=request_native_package_author,
        compiler=compiler,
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
    stage2_requirements = runtime_safe_requirements(
        compiled_package.runtime_requirements
    )
    stage2_requirements.update(runtime_safe_requirements(extra_requirements))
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
    "run_stage1_package_pipeline",
    "run_stage2_package_pipeline",
]
