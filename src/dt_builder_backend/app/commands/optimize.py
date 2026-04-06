"""Optimize command (Stage-2 only)."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from dt_builder_backend.app.commands._worker_audit import write_worker_audit_artifacts
from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.builder.stage2 import (
    run_design_loop,
    summarize_design_loop,
)
from dt_builder_backend.orchestration import build_orchestration_metadata
from dt_builder_backend.packages import (
    SkeletonPackage,
    authored_package_from_skeleton_payload,
    build_score_report,
    build_runtime_capability_report,
    compile_skeleton_package,
    ensure_compiled_package,
    load_authored_package,
    load_compiled_package,
    read_json,
    run_preflight,
    run_stage2_package_pipeline,
    scoring_plan_requests_fit_metric,
    write_authored_package,
    write_compiled_package,
    write_runtime_capability_report,
)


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
    parser.add_argument("--worker", default="codex")
    parser.add_argument("--verifier-worker", required=False)
    parser.set_defaults(command_fn=run)
    return parser


def _output_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw)
    return (
        Path("experiments")
        / "reports"
        / f"stage2_optimize_{time.strftime('%Y%m%d_%H%M%S')}"
    )


def _load_json(path: str | None) -> Dict[str, Any]:
    if not path:
        return {}
    return read_json(path)


def _runtime_summary(
    *,
    compiled_package: Any,
    runtime_status: str,
    verification_outcome: str,
) -> dict[str, Any]:
    report = build_runtime_capability_report(compiled_package=compiled_package)
    return {
        "requested_backend": str(report.get("requested_backend", "")),
        "effective_backend": str(report.get("effective_backend", "core")),
        "backend_resolution": str(report.get("backend_resolution", "default_core")),
        "runtime_fidelity": str(report.get("runtime_fidelity", "coarse_heuristic")),
        "component_runtime_coverage": list(
            report.get("component_runtime_coverage", [])
        ),
        "runtime_status": str(runtime_status),
        "verification_outcome": str(verification_outcome),
    }


def _records_payload(records: list[Any]) -> list[Dict[str, Any]]:
    payload = []
    for record in records:
        payload.append(
            {
                "index": int(record.index),
                "best_objectives": dict(record.best_objectives),
                "best_configuration": dict(record.best_configuration),
                "constraints_satisfied": bool(record.constraints_satisfied),
                "artifacts": dict(record.artifacts),
            }
        )
    return payload


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _fit_report(
    baseline_kpis: Dict[str, Any], dt_kpis: Dict[str, Any]
) -> Dict[str, Any]:
    metrics = []
    for key in sorted(set(baseline_kpis.keys()) | set(dt_kpis.keys())):
        target = _to_float(baseline_kpis.get(key))
        value = _to_float(dt_kpis.get(key))
        if target is None and value is None:
            continue
        abs_error = None
        rel_error = None
        if target is not None and value is not None:
            abs_error = abs(value - target)
            denom = abs(target) if abs(target) > 1e-9 else 1.0
            rel_error = abs_error / denom
        metrics.append(
            {
                "metric": key,
                "target": target,
                "value": value,
                "abs_error": abs_error,
                "rel_error": rel_error,
            }
        )
    compared = [row for row in metrics if row["rel_error"] is not None]
    mean_rel_error = (
        sum(float(row["rel_error"]) for row in compared) / float(len(compared))
        if compared
        else None
    )
    return {
        "metrics": metrics,
        "metrics_compared": len(compared),
        "mean_relative_error": mean_rel_error,
    }


def _fit_report_for_package(
    *,
    compiled_package: Any,
    baseline_kpis: Dict[str, Any],
    dt_kpis: Dict[str, Any],
) -> Dict[str, Any]:
    if not scoring_plan_requests_fit_metric(
        dict(getattr(compiled_package, "scoring_plan", {}) or {})
    ):
        return {
            "artifact_kind": "fit_report",
            "schema_version": "1.0",
            "status": "not_applicable",
            "reason": "compiled_scoring_plan_does_not_use_blocksim_fit_error",
            "content_hash": "not_applicable",
        }
    return {
        "artifact_kind": "fit_report",
        "schema_version": "1.0",
        "status": "ok",
        **_fit_report(baseline_kpis, dt_kpis),
    }


def _custom_component_summary(
    custom_components: tuple[Any, ...] | list[Any],
) -> dict[str, Any]:
    names: list[str] = []
    replacement_nodes: list[str] = []
    for item in custom_components or ():
        if isinstance(item, dict):
            spec = dict(item.get("component_spec", item) or {})
            name = str(item.get("name") or spec.get("name", "")).strip()
        else:
            spec = dict(getattr(item, "component_spec", {}) or {})
            name = str(getattr(item, "name", "") or spec.get("name", "")).strip()
        if name and name not in names:
            names.append(name)
        mode = str(spec.get("mode", "overlay")).strip().lower()
        replaces = str(spec.get("replaces", "")).strip()
        if mode == "replace" and replaces and replaces not in replacement_nodes:
            replacement_nodes.append(replaces)
    return {
        "custom_component_names": names,
        "custom_component_count": len(names),
        "replacement_nodes": sorted(replacement_nodes),
        "replacement_component_count": len(replacement_nodes),
    }


def _collect_package_revisions(
    *,
    initial_package: SkeletonPackage | None,
    records: list[Any],
) -> tuple[SkeletonPackage | None, dict[int, SkeletonPackage]]:
    revisions: dict[int, SkeletonPackage] = {}
    if initial_package is not None:
        revisions[int(initial_package.revision)] = initial_package
    for record in records:
        payload = dict(record.artifacts.get("output_package") or {})
        if not payload:
            continue
        package = SkeletonPackage.from_dict(payload)
        revisions[int(package.revision)] = package
    if not revisions:
        return None, {}
    final_revision = max(revisions.keys())
    return revisions[final_revision], revisions


def _write_package_revisions(
    *,
    revisions: dict[int, SkeletonPackage],
    out_dir: Path,
) -> None:
    revision_root = out_dir / "package_revisions"
    for revision, package in sorted(revisions.items()):
        revision_dir = revision_root / f"rev_{revision}"
        compiled = compile_skeleton_package(package)
        write_authored_package(package, revision_dir)
        write_compiled_package(compiled, revision_dir)


def run(args: argparse.Namespace) -> int:
    if not getattr(args, "skeleton", None) and not getattr(args, "package", None):
        raise ValueError("One of --skeleton or --package is required.")

    explicit_requirements = _load_json(getattr(args, "requirements", None))
    compiled_runtime_requirements: Dict[str, Any] = {}
    if getattr(args, "package", None):
        package_path = Path(str(args.package))
        if package_path.is_dir() and (package_path / "compiled_package.json").exists():
            compiled_runtime_requirements = dict(
                load_compiled_package(package_path).runtime_requirements
            )
        elif package_path.is_file() and package_path.name == "compiled_package.json":
            compiled_runtime_requirements = dict(
                load_compiled_package(package_path).runtime_requirements
            )
        elif package_path.exists():
            try:
                authored_for_preflight = load_authored_package(package_path)
                compiled_runtime_requirements = dict(
                    authored_for_preflight.metadata.get("stage1_requirements", {}) or {}
                )
            except Exception:
                compiled_runtime_requirements = {}

    preflight = run_preflight(
        worker=str(getattr(args, "worker", "codex")),
        input_paths=[
            str(item)
            for item in (
                getattr(args, "skeleton", None),
                getattr(args, "package", None),
                getattr(args, "baseline_kpis", None),
                getattr(args, "requirements", None),
            )
            if item
        ],
        output_dir=getattr(args, "output_dir", None),
        require_worker=False,
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=compiled_runtime_requirements,
    )
    if not bool(preflight.get("ok", False)):
        raise RuntimeError(
            "optimize_preflight_failed:"
            + ";".join(str(item) for item in preflight.get("failures", []))
        )

    out_dir = _output_dir(getattr(args, "output_dir", None))
    out_dir.mkdir(parents=True, exist_ok=True)

    authored_package: SkeletonPackage | None = None
    if getattr(args, "package", None):
        package_path = Path(str(args.package))
        compiled_package = ensure_compiled_package(args.package)
        try:
            if (
                package_path.is_dir()
                and (package_path / "skeleton_package.json").exists()
            ):
                authored_package = load_authored_package(package_path)
            elif (
                package_path.is_file() and package_path.name == "skeleton_package.json"
            ):
                authored_package = load_authored_package(package_path)
        except Exception:
            authored_package = None
    else:
        authored_package = authored_package_from_skeleton_payload(
            skeleton_payload=_load_json(args.skeleton),
            baseline_kpis=_load_json(getattr(args, "baseline_kpis", None)),
            requirements=_load_json(getattr(args, "requirements", None)),
        )
        compiled_artifacts = compile_skeleton_package(authored_package)
        write_authored_package(authored_package, out_dir)
        write_compiled_package(compiled_artifacts, out_dir)
        compiled_package = compiled_artifacts.compiled_package

    baseline_kpis = dict(compiled_package.baseline_kpis)
    baseline_kpis.update(_load_json(getattr(args, "baseline_kpis", None)))
    requirements = dict(compiled_package.runtime_requirements)
    requirements.update(explicit_requirements)
    if authored_package is None:
        authored_package = authored_package_from_skeleton_payload(
            skeleton_payload=dict(compiled_package.skeleton_contract),
            baseline_kpis=baseline_kpis,
            requirements=requirements,
        )
    request_native_package = bool(
        (
            authored_package is not None
            and authored_package.metadata.get("request_native", False)
        )
        or compiled_package.metadata.get("request_native", False)
    )
    requirements.setdefault(
        "enable_structural_feedback_loop",
        bool(int(getattr(args, "max_iterations", 1)) > 1),
    )
    requirements.setdefault(
        "structural_feedback_use_llm",
        bool(request_native_package and int(getattr(args, "max_iterations", 1)) > 1),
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
    if bool(requirements.get("structural_feedback_use_llm", False)):
        requirements.setdefault("structural_feedback_require_real_llm", True)
        requirements.setdefault("structural_feedback_strict_llm_redesign", True)
    worker_runtime = None
    verifier_runtime = None
    worker_preflight: Dict[str, Any] | None = None
    verifier_worker_name = (
        str(getattr(args, "verifier_worker", None) or getattr(args, "worker", "codex"))
        .strip()
        .lower()
        or str(getattr(args, "worker", "codex")).strip().lower()
    )
    if worker_required:
        worker_preflight = run_preflight(
            worker=str(getattr(args, "worker", "codex")),
            input_paths=[
                str(item)
                for item in (
                    getattr(args, "skeleton", None),
                    getattr(args, "package", None),
                    getattr(args, "baseline_kpis", None),
                    getattr(args, "requirements", None),
                )
                if item
            ],
            output_dir=getattr(args, "output_dir", None),
            require_worker=True,
            explicit_requirements=requirements,
            compiled_runtime_requirements=dict(compiled_package.runtime_requirements),
        )
        if not bool(worker_preflight.get("ok", False)):
            raise RuntimeError(
                "optimize_preflight_failed:"
                + ";".join(str(item) for item in worker_preflight.get("failures", []))
            )
        worker_runtime = create_worker_runtime(str(getattr(args, "worker", "codex")))
        verifier_runtime = (
            worker_runtime
            if verifier_worker_name == worker_runtime.worker_name
            else create_worker_runtime(verifier_worker_name)
        )
        if (
            verifier_runtime is not None
            and verifier_runtime.worker_name != worker_runtime.worker_name
        ):
            verifier_preflight = run_preflight(
                worker=verifier_runtime.worker_name,
                input_paths=[
                    str(item)
                    for item in (
                        getattr(args, "skeleton", None),
                        getattr(args, "package", None),
                        getattr(args, "baseline_kpis", None),
                        getattr(args, "requirements", None),
                    )
                    if item
                ],
                output_dir=getattr(args, "output_dir", None),
                require_worker=True,
                explicit_requirements=requirements,
                compiled_runtime_requirements=dict(
                    compiled_package.runtime_requirements
                ),
            )
            if not bool(verifier_preflight.get("ok", False)):
                raise RuntimeError(
                    "optimize_verifier_preflight_failed:"
                    + ";".join(
                        str(item) for item in verifier_preflight.get("failures", [])
                    )
                )

    redesign_metadata = build_orchestration_metadata(
        stage="optimize_redesign",
        worker=(
            worker_runtime.worker_name
            if worker_runtime is not None
            else str(getattr(args, "worker", "codex")).strip().lower() or "codex"
        ),
        verifier_worker=(
            verifier_runtime.worker_name
            if verifier_runtime is not None
            else verifier_worker_name
        ),
        pipeline_surface="dt_engine_cli",
        build_session_id=str(
            authored_package.metadata.get("build_session_id", "")
        ).strip()
        or str(compiled_package.metadata.get("build_session_id", "")).strip(),
    )
    stage2_pipeline = run_stage2_package_pipeline(
        authored_package=authored_package,
        compiled_package=compiled_package,
        baseline_kpis=baseline_kpis,
        extra_requirements=requirements,
        max_iterations=max(1, int(args.max_iterations)),
        seed=int(getattr(args, "seed", 0)),
        redesign_worker=(worker_runtime.client if worker_runtime is not None else None),
        redesign_context={
            "stage2_optimize_command": True,
            "compiled_package_hash": compiled_package.content_hash,
            "request_native": request_native_package,
            "design_brief": (
                authored_package.design_brief.to_dict()
                if authored_package.design_brief is not None
                else {}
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
                list(verifier_runtime.bundle_paths)
                if verifier_runtime is not None
                else []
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
        },
        design_loop_runner=run_design_loop,
        summarize_runner=summarize_design_loop,
        compiler=compile_skeleton_package,
    )
    records = stage2_pipeline.records
    summary = stage2_pipeline.summary
    best_record = stage2_pipeline.best_record
    best_simulation = dict(stage2_pipeline.best_simulation or {})
    final_package = stage2_pipeline.final_package
    package_revisions = stage2_pipeline.package_revisions
    final_compiled_artifacts = stage2_pipeline.final_compiled_artifacts
    final_compiled_package = stage2_pipeline.final_compiled_package
    canonical_payload = {
        "compiled_package": final_compiled_package.to_dict(),
        "optimization_result": {
            "iterations": _records_payload(records),
            "summary": summary,
        },
        "best_configuration": dict(summary.get("best_configuration") or {}),
        "dt_kpis": dict(best_simulation.get("dt_kpis") or {}),
        "dt_block_history": list(best_simulation.get("dt_block_history") or []),
    }
    if final_package is not None:
        canonical_payload["package"] = final_package.to_dict()
    fit_report = _fit_report_for_package(
        compiled_package=final_compiled_package,
        baseline_kpis=baseline_kpis,
        dt_kpis=canonical_payload["dt_kpis"],
    )
    score_report = build_score_report(
        compiled_package=final_compiled_package,
        best_record=best_record,
        summary=summary,
    )
    llm_artifacts = {
        "stage2_feedback": [
            dict((item.artifacts.get("feedback") or {})) for item in records
        ],
        "stage2_structural_redesign": [
            dict((item.artifacts.get("structural_redesign") or {})) for item in records
        ],
        "stage2_skeleton_journal": [
            {
                "iteration": int(item.index),
                "input_skeleton_id": item.artifacts.get("input_skeleton_id"),
                "output_skeleton_id": item.artifacts.get("output_skeleton_id"),
            }
            for item in records
        ],
        "stage2_package_journal": [
            {
                "iteration": int(item.index),
                "input_package_revision": item.artifacts.get("input_package_revision"),
                "output_package_revision": item.artifacts.get(
                    "output_package_revision"
                ),
                "compiled_package_hash": item.artifacts.get(
                    "active_compiled_package_hash"
                ),
            }
            for item in records
        ],
    }
    component_summary = _custom_component_summary(
        final_compiled_package.custom_components
    )
    runtime_summary = _runtime_summary(
        compiled_package=final_compiled_package,
        runtime_status=(
            str(
                dict(worker_preflight.get("worker", {}) or {}).get(
                    "runtime_status", "ready"
                )
            )
            if worker_required
            else "not_run"
        ),
        verification_outcome="not_run",
    )
    run_manifest = {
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
            "worker": str(getattr(args, "worker", "codex")),
            "verifier_worker": (
                verifier_runtime.worker_name
                if verifier_runtime is not None
                else verifier_worker_name
            ),
        },
        "outputs": {
            "best_iteration_index": summary.get("best_iteration_index"),
            "best_objectives": dict(summary.get("best_objectives") or {}),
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
                (out_dir / "runtime_capability_report.json").resolve()
            ),
        },
    }
    if final_package is not None and final_compiled_artifacts is not None:
        write_authored_package(final_package, out_dir)
        write_compiled_package(final_compiled_artifacts, out_dir)
        _write_package_revisions(revisions=package_revisions, out_dir=out_dir)
    elif not (out_dir / "compiled_package.json").exists():
        (out_dir / "compiled_package.json").write_text(
            json.dumps(final_compiled_package.to_dict(), indent=2),
            encoding="utf-8",
        )
        write_runtime_capability_report(
            compiled_package=final_compiled_package,
            destination=out_dir,
        )
    (out_dir / "optimization_result.json").write_text(
        json.dumps(canonical_payload["optimization_result"], indent=2),
        encoding="utf-8",
    )
    (out_dir / "best_configuration.json").write_text(
        json.dumps(canonical_payload["best_configuration"], indent=2),
        encoding="utf-8",
    )
    (out_dir / "dt_kpis.json").write_text(
        json.dumps(canonical_payload["dt_kpis"], indent=2),
        encoding="utf-8",
    )
    (out_dir / "dt_block_history.json").write_text(
        json.dumps(canonical_payload["dt_block_history"], indent=2),
        encoding="utf-8",
    )
    (out_dir / "llm_artifacts.json").write_text(
        json.dumps(llm_artifacts, indent=2),
        encoding="utf-8",
    )
    (out_dir / "fit_report.json").write_text(
        json.dumps(fit_report, indent=2),
        encoding="utf-8",
    )
    (out_dir / "score_report.json").write_text(
        json.dumps(score_report, indent=2),
        encoding="utf-8",
    )
    worker_audit = write_worker_audit_artifacts(
        out_dir=out_dir,
        runtimes=tuple(
            runtime
            for runtime in (worker_runtime, verifier_runtime)
            if runtime is not None
        ),
    )
    run_manifest["worker_audit"] = dict(worker_audit)
    (out_dir / "run_manifest.json").write_text(
        json.dumps(run_manifest, indent=2), encoding="utf-8"
    )
    print(f"optimization artifacts written to {out_dir}")
    return 0
