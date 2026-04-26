"""Optimize command (Stage-2 only)."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dt_builder_backend.app.commands._command_common import (
    build_output_dir,
    custom_component_summary as _custom_component_summary,
    fit_report_for_package as _fit_report_for_package,
    records_payload as _records_payload,
    resolved_verifier_worker_name,
    runtime_summary as _runtime_summary,
    stage2_feedback_payload as _stage2_feedback_payload,
    stage2_package_journal as _stage2_package_journal,
    stage2_redesign_payload as _stage2_redesign_payload,
    stage2_skeleton_journal as _stage2_skeleton_journal,
    write_package_revisions as _write_package_revisions,
)
from dt_builder_backend.app.commands._worker_audit import write_worker_audit_artifacts
from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.builder.stage2 import run_design_loop, summarize_design_loop
from dt_builder_backend.optimization._telemetry import create_telemetry_writer
from dt_builder_backend.orchestration import build_orchestration_metadata
from dt_builder_backend.packages import (
    SkeletonPackage,
    authored_package_from_skeleton_contract,
    build_score_report,
    compile_skeleton_package,
    ensure_compiled_package,
    load_authored_package,
    load_compiled_package,
    read_json,
    run_preflight,
    run_stage2_package_pipeline,
    write_authored_package,
    write_compiled_package,
    write_runtime_capability_report,
)


@dataclass(frozen=True)
class _OptimizeInputs:
    out_dir: Path
    input_paths: list[str]
    authored_package: SkeletonPackage
    compiled_package: Any
    baseline_kpis: dict[str, Any]
    requirements: dict[str, Any]
    request_native_package: bool
    worker_required: bool
    verifier_worker_name: str


@dataclass(frozen=True)
class _OptimizeWorkerSetup:
    worker_preflight: dict[str, Any] | None
    worker_runtime: Any | None
    verifier_runtime: Any | None


@dataclass(frozen=True)
class _OptimizeExecution:
    records: list[Any]
    summary: dict[str, Any]
    best_record: Any | None
    best_simulation: dict[str, Any]
    final_package: SkeletonPackage | None
    package_revisions: dict[int, SkeletonPackage]
    final_compiled_artifacts: Any | None
    final_compiled_package: Any


def _output_dir(raw: str | None) -> Path:
    return build_output_dir(raw, prefix="stage2_optimize")


def build_parser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "optimize",
        help="Run Stage 2 optimization only.",
        description="Execute design loop optimization from a package or skeleton contract.",
    )
    parser.add_argument(
        "--skeleton", required=False, help="Path to skeleton contract JSON."
    )
    parser.add_argument(
        "--package",
        required=False,
        help="Path to authored or compiled package directory.",
    )
    parser.add_argument("--baseline-kpis", dest="baseline_kpis", required=False)
    parser.add_argument("--requirements", required=False)
    parser.add_argument("--max-iterations", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output-dir", required=False)
    parser.add_argument("--bench-output", nargs="?", const="__AUTO__", default=None)
    parser.add_argument("--worker", default="codex")
    parser.add_argument("--verifier-worker", required=False)
    parser.set_defaults(command_fn=run)
    return parser


def _load_json(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    return read_json(path)


def _input_paths(args: argparse.Namespace) -> list[str]:
    return [
        str(item)
        for item in (
            getattr(args, "skeleton", None),
            getattr(args, "package", None),
            getattr(args, "baseline_kpis", None),
            getattr(args, "requirements", None),
        )
        if item
    ]


def _raw_worker_name(args: argparse.Namespace) -> str:
    return str(getattr(args, "worker", "codex"))


def _normalized_worker_name(args: argparse.Namespace) -> str:
    return _raw_worker_name(args).strip().lower() or "codex"


def _run_preflight_check(
    *,
    args: argparse.Namespace,
    worker: str,
    input_paths: list[str],
    require_worker: bool,
    explicit_requirements: dict[str, Any],
    compiled_runtime_requirements: dict[str, Any],
    error_prefix: str,
) -> dict[str, Any]:
    preflight = run_preflight(
        worker=worker,
        input_paths=input_paths,
        output_dir=getattr(args, "output_dir", None),
        require_worker=require_worker,
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=compiled_runtime_requirements,
    )
    if bool(preflight.get("ok", False)):
        return preflight
    raise RuntimeError(
        f"{error_prefix}:"
        + ";".join(str(item) for item in preflight.get("failures", []))
    )


def _compiled_runtime_requirements(package_path: str | None) -> dict[str, Any]:
    if not package_path:
        return {}
    path = Path(str(package_path))
    if path.is_dir() and (path / "compiled_package.json").exists():
        return dict(load_compiled_package(path).runtime_requirements)
    if path.is_file() and path.name == "compiled_package.json":
        return dict(load_compiled_package(path).runtime_requirements)
    if not path.exists():
        return {}
    try:
        authored_package = load_authored_package(path)
    except Exception:
        return {}
    return dict(authored_package.metadata.get("stage1_requirements", {}) or {})


def _load_authored_package_if_available(package_path: Path) -> SkeletonPackage | None:
    try:
        if package_path.is_dir() and (package_path / "skeleton_package.json").exists():
            return load_authored_package(package_path)
        if package_path.is_file() and package_path.name == "skeleton_package.json":
            return load_authored_package(package_path)
    except Exception:
        return None
    return None


def _load_or_compile_input_package(
    *,
    args: argparse.Namespace,
    out_dir: Path,
    baseline_overrides: dict[str, Any],
    explicit_requirements: dict[str, Any],
) -> tuple[SkeletonPackage | None, Any]:
    if getattr(args, "package", None):
        package_path = Path(str(args.package))
        return (
            _load_authored_package_if_available(package_path),
            ensure_compiled_package(args.package),
        )
    authored_package = authored_package_from_skeleton_contract(
        skeleton_contract=_load_json(args.skeleton),
        baseline_kpis=baseline_overrides,
        requirements=explicit_requirements,
    )
    compiled_artifacts = compile_skeleton_package(authored_package)
    write_authored_package(authored_package, out_dir)
    write_compiled_package(compiled_artifacts, out_dir)
    return authored_package, compiled_artifacts.compiled_package


def _finalize_input_packages(
    *,
    authored_package: SkeletonPackage | None,
    compiled_package: Any,
    baseline_overrides: dict[str, Any],
    explicit_requirements: dict[str, Any],
    max_iterations: int,
) -> tuple[SkeletonPackage, dict[str, Any], dict[str, Any], bool, bool]:
    baseline_kpis = dict(compiled_package.baseline_kpis)
    baseline_kpis.update(baseline_overrides)
    requirements = dict(compiled_package.runtime_requirements)
    requirements.update(explicit_requirements)
    if authored_package is None:
        authored_package = authored_package_from_skeleton_contract(
            skeleton_contract=dict(compiled_package.skeleton_contract),
            baseline_kpis=baseline_kpis,
            requirements=requirements,
        )
    request_native_package = bool(
        authored_package.metadata.get("request_native", False)
        or compiled_package.metadata.get("request_native", False)
    )
    enable_feedback_loop = bool(int(max_iterations) > 1)
    requirements.setdefault(
        "enable_structural_feedback_loop",
        enable_feedback_loop,
    )
    requirements.setdefault(
        "structural_feedback_use_llm",
        bool(request_native_package and enable_feedback_loop),
    )
    requirements["compiled_scoring_plan"] = dict(compiled_package.scoring_plan)
    requirements.setdefault(
        "primary_progress_metric",
        str(
            compiled_package.scoring_plan.get(
                "primary_progress_metric", "blocksim_fit_error"
            )
        ),
    )
    requirements["compiled_custom_components"] = [
        dict(item) for item in compiled_package.custom_components
    ]
    worker_required = bool(requirements.get("structural_feedback_use_llm", False))
    if worker_required:
        requirements.setdefault("structural_feedback_require_real_llm", True)
        requirements.setdefault("structural_feedback_strict_llm_redesign", True)
    return (
        authored_package,
        baseline_kpis,
        requirements,
        request_native_package,
        worker_required,
    )


def _prepare_inputs(args: argparse.Namespace) -> _OptimizeInputs:
    if not getattr(args, "skeleton", None) and not getattr(args, "package", None):
        raise ValueError("One of --skeleton or --package is required.")
    input_paths = _input_paths(args)
    explicit_requirements = _load_json(getattr(args, "requirements", None))
    _run_preflight_check(
        args=args,
        worker=_raw_worker_name(args),
        input_paths=input_paths,
        require_worker=False,
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=_compiled_runtime_requirements(
            getattr(args, "package", None)
        ),
        error_prefix="optimize_preflight_failed",
    )
    out_dir = _output_dir(getattr(args, "output_dir", None))
    out_dir.mkdir(parents=True, exist_ok=True)
    baseline_overrides = _load_json(getattr(args, "baseline_kpis", None))
    authored_package, compiled_package = _load_or_compile_input_package(
        args=args,
        out_dir=out_dir,
        baseline_overrides=baseline_overrides,
        explicit_requirements=explicit_requirements,
    )
    (
        prepared_package,
        baseline_kpis,
        requirements,
        request_native_package,
        worker_required,
    ) = _finalize_input_packages(
        authored_package=authored_package,
        compiled_package=compiled_package,
        baseline_overrides=baseline_overrides,
        explicit_requirements=explicit_requirements,
        max_iterations=int(getattr(args, "max_iterations", 1)),
    )
    return _OptimizeInputs(
        out_dir=out_dir,
        input_paths=input_paths,
        authored_package=prepared_package,
        compiled_package=compiled_package,
        baseline_kpis=baseline_kpis,
        requirements=requirements,
        request_native_package=request_native_package,
        worker_required=worker_required,
        verifier_worker_name=resolved_verifier_worker_name(
            _raw_worker_name(args),
            getattr(args, "verifier_worker", None),
        ),
    )


def _setup_worker_runtimes(
    args: argparse.Namespace,
    inputs: _OptimizeInputs,
) -> _OptimizeWorkerSetup:
    if not inputs.worker_required:
        return _OptimizeWorkerSetup(
            worker_preflight=None,
            worker_runtime=None,
            verifier_runtime=None,
        )
    compiled_runtime_requirements = dict(inputs.compiled_package.runtime_requirements)
    worker_preflight = _run_preflight_check(
        args=args,
        worker=_raw_worker_name(args),
        input_paths=inputs.input_paths,
        require_worker=True,
        explicit_requirements=inputs.requirements,
        compiled_runtime_requirements=compiled_runtime_requirements,
        error_prefix="optimize_preflight_failed",
    )
    worker_runtime = create_worker_runtime(_raw_worker_name(args))
    verifier_runtime = (
        worker_runtime
        if inputs.verifier_worker_name == worker_runtime.worker_name
        else create_worker_runtime(inputs.verifier_worker_name)
    )
    if verifier_runtime.worker_name != worker_runtime.worker_name:
        _run_preflight_check(
            args=args,
            worker=verifier_runtime.worker_name,
            input_paths=inputs.input_paths,
            require_worker=True,
            explicit_requirements=inputs.requirements,
            compiled_runtime_requirements=compiled_runtime_requirements,
            error_prefix="optimize_verifier_preflight_failed",
        )
    return _OptimizeWorkerSetup(
        worker_preflight=worker_preflight,
        worker_runtime=worker_runtime,
        verifier_runtime=verifier_runtime,
    )


def _redesign_metadata(
    args: argparse.Namespace,
    inputs: _OptimizeInputs,
    worker_setup: _OptimizeWorkerSetup,
) -> dict[str, Any]:
    return build_orchestration_metadata(
        stage="optimize_redesign",
        worker=(
            worker_setup.worker_runtime.worker_name
            if worker_setup.worker_runtime is not None
            else _normalized_worker_name(args)
        ),
        verifier_worker=(
            worker_setup.verifier_runtime.worker_name
            if worker_setup.verifier_runtime is not None
            else inputs.verifier_worker_name
        ),
        pipeline_surface="dt_engine_cli",
        build_session_id=str(
            inputs.authored_package.metadata.get("build_session_id", "")
        ).strip()
        or str(inputs.compiled_package.metadata.get("build_session_id", "")).strip(),
    )


def _redesign_context(
    *,
    inputs: _OptimizeInputs,
    worker_setup: _OptimizeWorkerSetup,
    redesign_metadata: dict[str, Any],
) -> dict[str, Any]:
    worker_runtime = worker_setup.worker_runtime
    verifier_runtime = worker_setup.verifier_runtime
    return {
        "stage2_optimize_command": True,
        "compiled_package_hash": inputs.compiled_package.content_hash,
        "request_native": inputs.request_native_package,
        "design_brief": (
            inputs.authored_package.design_brief.to_dict()
            if inputs.authored_package.design_brief is not None
            else {}
        ),
        "stage2_redesign_worker": (
            worker_runtime.worker_name if worker_runtime is not None else None
        ),
        "stage2_redesign_safety_worker": (
            verifier_runtime.worker_name if verifier_runtime is not None else None
        ),
        "stage2_redesign_safety_worker_client": (
            verifier_runtime.client if verifier_runtime is not None else None
        ),
        "worker_name": (
            worker_runtime.worker_name if worker_runtime is not None else None
        ),
        "bundle_paths": (
            list(worker_runtime.bundle_paths) if worker_runtime is not None else []
        ),
        "bundle_manifest_path": (
            getattr(worker_runtime, "bundle_manifest_path", None)
            if worker_runtime is not None
            else None
        ),
        "worker_cwd": (
            getattr(worker_runtime, "runtime_root", None)
            if worker_runtime is not None
            else None
        ),
        "verifier_client": (
            verifier_runtime.client if verifier_runtime is not None else None
        ),
        "verifier_name": (
            verifier_runtime.worker_name if verifier_runtime is not None else None
        ),
        "verifier_bundle_paths": (
            list(verifier_runtime.bundle_paths) if verifier_runtime is not None else []
        ),
        "verifier_bundle_manifest_path": (
            getattr(verifier_runtime, "bundle_manifest_path", None)
            if verifier_runtime is not None
            else None
        ),
        "verifier_cwd": (
            getattr(verifier_runtime, "runtime_root", None)
            if verifier_runtime is not None
            else None
        ),
        "benchmark_metadata": redesign_metadata,
    }


def _execute_stage2(
    args: argparse.Namespace,
    inputs: _OptimizeInputs,
    worker_setup: _OptimizeWorkerSetup,
) -> _OptimizeExecution:
    redesign_metadata = _redesign_metadata(args, inputs, worker_setup)
    stage2_pipeline = run_stage2_package_pipeline(
        authored_package=inputs.authored_package,
        compiled_package=inputs.compiled_package,
        baseline_kpis=inputs.baseline_kpis,
        extra_requirements=inputs.requirements,
        max_iterations=max(1, int(args.max_iterations)),
        seed=int(getattr(args, "seed", 0)),
        redesign_worker=(
            worker_setup.worker_runtime.client
            if worker_setup.worker_runtime is not None
            else None
        ),
        redesign_context=_redesign_context(
            inputs=inputs,
            worker_setup=worker_setup,
            redesign_metadata=redesign_metadata,
        ),
        design_loop_runner=run_design_loop,
        summarize_runner=summarize_design_loop,
        compiler=compile_skeleton_package,
    )
    return _OptimizeExecution(
        records=stage2_pipeline.records,
        summary=stage2_pipeline.summary,
        best_record=stage2_pipeline.best_record,
        best_simulation=dict(stage2_pipeline.best_simulation or {}),
        final_package=stage2_pipeline.final_package,
        package_revisions=stage2_pipeline.package_revisions,
        final_compiled_artifacts=stage2_pipeline.final_compiled_artifacts,
        final_compiled_package=stage2_pipeline.final_compiled_package,
    )


def _canonical_payload(execution: _OptimizeExecution) -> dict[str, Any]:
    payload = {
        "compiled_package": execution.final_compiled_package.to_dict(),
        "optimization_result": {
            "iterations": _records_payload(execution.records),
            "summary": execution.summary,
        },
        "best_configuration": dict(execution.summary.get("best_configuration") or {}),
        "dt_kpis": dict(execution.best_simulation.get("dt_kpis") or {}),
        "dt_block_history": list(
            execution.best_simulation.get("dt_block_history") or []
        ),
    }
    if execution.final_package is not None:
        payload["package"] = execution.final_package.to_dict()
    return payload


def _llm_artifacts(records: list[Any]) -> dict[str, Any]:
    return {
        "stage2_feedback": _stage2_feedback_payload(records),
        "stage2_structural_redesign": _stage2_redesign_payload(records),
        "stage2_skeleton_journal": _stage2_skeleton_journal(records),
        "stage2_package_journal": _stage2_package_journal(records),
    }


def _manifest_runtime_status(
    inputs: _OptimizeInputs,
    worker_setup: _OptimizeWorkerSetup,
) -> str:
    if not inputs.worker_required:
        return "not_run"
    worker_record = dict((worker_setup.worker_preflight or {}).get("worker", {}) or {})
    return str(worker_record.get("runtime_status", "ready"))


def _build_run_manifest(
    *,
    args: argparse.Namespace,
    inputs: _OptimizeInputs,
    worker_setup: _OptimizeWorkerSetup,
    execution: _OptimizeExecution,
) -> dict[str, Any]:
    component_summary = _custom_component_summary(
        execution.final_compiled_package.custom_components
    )
    runtime_summary = _runtime_summary(
        compiled_package=execution.final_compiled_package,
        runtime_status=_manifest_runtime_status(inputs, worker_setup),
        verification_outcome="not_run",
    )
    return {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "command": "optimize",
        "inputs": {
            "skeleton": getattr(args, "skeleton", None),
            "package": getattr(args, "package", None),
            "baseline_kpis": getattr(args, "baseline_kpis", None),
            "requirements": getattr(args, "requirements", None),
        },
        "settings": {
            "max_iterations": int(getattr(args, "max_iterations", 1)),
            "seed": int(getattr(args, "seed", 0)),
            "worker": _raw_worker_name(args),
            "verifier_worker": (
                worker_setup.verifier_runtime.worker_name
                if worker_setup.verifier_runtime is not None
                else inputs.verifier_worker_name
            ),
        },
        "outputs": {
            "best_iteration_index": execution.summary.get("best_iteration_index"),
            "best_objectives": dict(execution.summary.get("best_objectives") or {}),
            "custom_component_names": component_summary["custom_component_names"],
            "custom_component_count": component_summary["custom_component_count"],
            "replacement_nodes": component_summary["replacement_nodes"],
            "replacement_component_count": component_summary[
                "replacement_component_count"
            ],
        },
        "runtime": {
            **runtime_summary,
            "runtime_capability_report_path": str(
                (inputs.out_dir / "runtime_capability_report.json").resolve()
            ),
        },
    }


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_package_outputs(
    *,
    out_dir: Path,
    execution: _OptimizeExecution,
) -> None:
    if (
        execution.final_package is not None
        and execution.final_compiled_artifacts is not None
    ):
        write_authored_package(execution.final_package, out_dir)
        write_compiled_package(execution.final_compiled_artifacts, out_dir)
        _write_package_revisions(revisions=execution.package_revisions, out_dir=out_dir)
        return
    if (out_dir / "compiled_package.json").exists():
        return
    _write_json(
        out_dir / "compiled_package.json",
        execution.final_compiled_package.to_dict(),
    )
    write_runtime_capability_report(
        compiled_package=execution.final_compiled_package,
        destination=out_dir,
    )


def _write_summary_outputs(
    *,
    out_dir: Path,
    canonical_payload: dict[str, Any],
    llm_artifacts: dict[str, Any],
    fit_report: dict[str, Any],
    score_report: dict[str, Any],
) -> None:
    _write_json(
        out_dir / "optimization_result.json", canonical_payload["optimization_result"]
    )
    _write_json(
        out_dir / "best_configuration.json", canonical_payload["best_configuration"]
    )
    _write_json(out_dir / "dt_kpis.json", canonical_payload["dt_kpis"])
    _write_json(
        out_dir / "dt_block_history.json", canonical_payload["dt_block_history"]
    )
    _write_json(out_dir / "llm_artifacts.json", llm_artifacts)
    _write_json(out_dir / "fit_report.json", fit_report)
    _write_json(out_dir / "score_report.json", score_report)


def _write_artifacts(
    args: argparse.Namespace,
    inputs: _OptimizeInputs,
    worker_setup: _OptimizeWorkerSetup,
    execution: _OptimizeExecution,
) -> dict[str, Any]:
    canonical_payload = _canonical_payload(execution)
    fit_report = _fit_report_for_package(
        compiled_package=execution.final_compiled_package,
        baseline_kpis=inputs.baseline_kpis,
        dt_kpis=canonical_payload["dt_kpis"],
    )
    score_report = build_score_report(
        compiled_package=execution.final_compiled_package,
        best_record=execution.best_record,
        summary=execution.summary,
    )
    llm_artifacts = _llm_artifacts(execution.records)
    _write_package_outputs(out_dir=inputs.out_dir, execution=execution)
    _write_summary_outputs(
        out_dir=inputs.out_dir,
        canonical_payload=canonical_payload,
        llm_artifacts=llm_artifacts,
        fit_report=fit_report,
        score_report=score_report,
    )
    run_manifest = _build_run_manifest(
        args=args,
        inputs=inputs,
        worker_setup=worker_setup,
        execution=execution,
    )
    worker_audit = write_worker_audit_artifacts(
        out_dir=inputs.out_dir,
        runtimes=tuple(
            runtime
            for runtime in (worker_setup.worker_runtime, worker_setup.verifier_runtime)
            if runtime is not None
        ),
    )
    run_manifest["worker_audit"] = dict(worker_audit)
    _write_json(inputs.out_dir / "run_manifest.json", run_manifest)
    return {
        "score_report": score_report,
        "fit_report": fit_report,
        "run_manifest": run_manifest,
    }


def run(args: argparse.Namespace) -> int:
    inputs = _prepare_inputs(args)
    telemetry_writer = create_telemetry_writer(
        getattr(args, "bench_output", None),
        default_root=inputs.out_dir,
    )
    if telemetry_writer is not None:
        telemetry_writer.emit(
            "optimize_started",
            command="optimize",
            output_dir=str(inputs.out_dir),
            bench_root=str(telemetry_writer.root),
            seed=int(getattr(args, "seed", 0)),
            stage2_max_iterations=int(getattr(args, "max_iterations", 1)),
        )
        inputs.requirements["_telemetry_writer"] = telemetry_writer
    worker_setup = _setup_worker_runtimes(args, inputs)
    execution = _execute_stage2(args, inputs, worker_setup)
    artifacts = _write_artifacts(args, inputs, worker_setup, execution)
    if telemetry_writer is not None:
        score_report = dict(artifacts.get("score_report", {}) or {})
        compile_cache_summary = dict(score_report.get("compile_cache", {}) or {})
        if compile_cache_summary:
            telemetry_writer.emit(
                "compile_cache_summary",
                command="optimize",
                **compile_cache_summary,
            )
        warm_start_summary = dict(score_report.get("warm_start", {}) or {})
        if warm_start_summary:
            telemetry_writer.emit(
                "warm_start_summary",
                command="optimize",
                **warm_start_summary,
            )
        telemetry_writer.emit(
            "optimize_completed",
            command="optimize",
            output_dir=str(inputs.out_dir),
            bench_root=str(telemetry_writer.root),
            status="completed",
            total_iterations=len(execution.records),
            compile_cache_hit=compile_cache_summary.get("hit"),
            warm_start_fraction=warm_start_summary.get("fraction"),
            warm_start_applied_seed_count=warm_start_summary.get("applied_seed_count"),
        )
    print(f"optimization artifacts written to {inputs.out_dir}")
    return 0
