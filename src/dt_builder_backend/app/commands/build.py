"""Build command (Stage-1 + Stage-2)."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from dt_builder_backend.app.commands._command_common import (
    build_output_dir,
    custom_component_summary as _custom_component_summary,
    fit_report_for_package as _fit_report_for_package,
    records_payload as _records_payload,
    request_native_failure as _request_native_failure,
    resolve_agentic_authoring_mode,
    resolved_verifier_worker_name,
    runtime_summary as _runtime_summary,
    stage2_feedback_payload as _stage2_feedback_payload,
    stage2_package_journal as _stage2_package_journal,
    stage2_redesign_payload as _stage2_redesign_payload,
    stage2_skeleton_journal as _stage2_skeleton_journal,
    write_package_revisions as _write_package_revisions,
)
from dt_builder_backend.app.commands._request_inputs import resolve_request_mode_inputs
from dt_builder_backend.app.commands._worker_audit import write_worker_audit_artifacts
from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.builder.stage2 import run_design_loop, summarize_design_loop
from dt_builder_backend.optimization._telemetry import create_telemetry_writer
from dt_builder_backend.orchestration import (
    build_orchestration_metadata,
    normalize_orchestration_metadata,
)
from dt_builder_backend.packages import (
    build_score_report,
    compile_skeleton_package,
    run_preflight,
    write_authored_package,
    write_compiled_package,
)
from dt_builder_backend.packages.pipeline import (
    run_request_native_stage1_pipeline,
    run_stage2_package_pipeline,
)


def _resolved_verifier_worker_name(args: argparse.Namespace) -> str:
    return resolved_verifier_worker_name(
        str(getattr(args, "worker", "codex")),
        getattr(args, "verifier_worker", None),
    )


def _output_dir(raw: str | None) -> Path:
    return build_output_dir(raw, prefix="dt_engine_build")


def build_parser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "build",
        help="Run Stage 1 + Stage 2 pipeline.",
        description="Execute the DT engine request-native pipeline from request text and attachments to best config.",
    )
    parser.add_argument("--input", required=False, help="Path to input manifest JSON.")
    parser.add_argument(
        "--request",
        required=False,
        help="Raw request text for canonical request-native intake.",
    )
    parser.add_argument("--attachment", action="append", default=[])
    parser.add_argument("--agent-mode", choices=("required", "off"), default="required")
    parser.add_argument("--max-iterations", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output-dir", required=False)
    parser.add_argument("--bench-output", nargs="?", const="__AUTO__", default=None)
    parser.add_argument("--worker", default="codex")
    parser.add_argument(
        "--verifier-worker",
        default=None,
        help="Optional challenger/eval worker. Defaults to the primary --worker.",
    )
    custom_runtime_group = parser.add_mutually_exclusive_group()
    custom_runtime_group.add_argument(
        "--enable-custom-runtime",
        dest="enable_custom_runtime",
        action="store_true",
        default=True,
        help="Allow bounded package-scoped custom runtime component synthesis (default).",
    )
    custom_runtime_group.add_argument(
        "--disable-custom-runtime",
        dest="enable_custom_runtime",
        action="store_false",
        help="Disable custom runtime synthesis and preserve the canonical-only rollback path.",
    )
    parser.add_argument(
        "--agentic-authoring",
        choices=("off", "audit", "admit"),
        default=None,
        help=(
            "Phase 6 parameter admission mode for component-owned optimizer surfaces "
            "(default: admit when custom runtime is enabled; off when disabled)."
        ),
    )
    parser.set_defaults(command_fn=run)
    return parser


def _write_common_build_outputs(
    *,
    out_dir: Path,
    canonical_payload: dict[str, Any],
    fit_report: dict[str, Any],
    score_report: dict[str, Any],
    llm_artifacts: dict[str, Any],
    run_manifest: dict[str, Any],
) -> None:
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
    (out_dir / "run_manifest.json").write_text(
        json.dumps(run_manifest, indent=2),
        encoding="utf-8",
    )
    (out_dir / "build_result.json").write_text(
        json.dumps(canonical_payload, indent=2),
        encoding="utf-8",
    )


def _request_native_stage1_payload(
    *,
    intake: Any,
    authored_package: Any,
    skeleton_contract: Any,
    worker_name: str,
    verifier_worker_name: str,
    custom_components: tuple[Any, ...],
    runtime_summary: Mapping[str, Any] | None = None,
    worker_audit: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    component_summary = _custom_component_summary(list(custom_components))
    authoring_contract = dict(
        skeleton_contract.metadata.get("skeleton_authoring_contract", {}) or {}
    )
    resolution_report = dict(
        skeleton_contract.metadata.get("skeleton_resolution_report", {}) or {}
    )
    runtime_capability_contract = (
        authored_package.runtime_capability_contract.to_dict()
        if getattr(authored_package, "runtime_capability_contract", None) is not None
        else dict(
            getattr(authored_package, "metadata", {}).get(
                "runtime_capability_contract", {}
            )
            or {}
        )
        or dict(
            intake.design_brief.metadata.get("runtime_capability_contract", {}) or {}
        )
    )
    return {
        "schema_version": "1.0",
        "mode": "request_native",
        "requirements": {
            "chain_profile": skeleton_contract.chain_profile,
            "request_native": True,
            "agent_mode": "required",
            "agentic_authoring_mode": str(
                getattr(authored_package, "metadata", {}).get(
                    "agentic_authoring_mode",
                    getattr(authored_package, "metadata", {})
                    .get("stage1_requirements", {})
                    .get("agentic_authoring_mode", "off"),
                )
            ),
            "enable_custom_runtime": bool(
                getattr(authored_package, "metadata", {}).get(
                    "enable_custom_runtime",
                    getattr(authored_package, "metadata", {})
                    .get("stage1_requirements", {})
                    .get("enable_custom_runtime", False),
                )
            ),
        },
        "baseline_kpis": dict(
            getattr(authored_package, "metadata", {}).get("baseline_kpis", {}) or {}
        ),
        "duration_ticks": int(skeleton_contract.metadata.get("duration_ticks", 100)),
        "calibration_summary": {},
        "execution_context": {
            "request_native": True,
            "worker": worker_name,
            "verifier_worker": verifier_worker_name,
            "evidence_confidence": float(intake.design_brief.evidence_confidence),
            "component_intents": [
                dict(item) for item in intake.design_brief.component_intents
            ],
            "custom_component_names": component_summary["custom_component_names"],
            "custom_component_count": component_summary["custom_component_count"],
            "replacement_nodes": component_summary["replacement_nodes"],
            "replacement_component_count": component_summary[
                "replacement_component_count"
            ],
            "unresolved_gaps": list(intake.design_brief.unresolved_gaps),
            "reference_family": str(
                authoring_contract.get("reference_family", "")
            ).strip(),
            "resolved_skill_set": list(
                authoring_contract.get("resolved_skill_set", []) or []
            ),
            "skeleton_resolution_mode": str(
                authoring_contract.get("skeleton_resolution_mode", "")
            ).strip(),
            "problem_formulation_hash": intake.problem_formulation.to_dict().get(
                "content_hash", ""
            ),
            "evaluation_contract_hash": intake.evaluation_contract.to_dict().get(
                "content_hash", ""
            ),
            "fidelity_gate_status": str(
                intake.design_brief.metadata.get("fidelity_gate_status", "ok")
            ),
            "capability_warnings": list(
                intake.design_brief.metadata.get("capability_warnings", []) or []
            ),
            "capability_blockers": list(
                intake.design_brief.metadata.get("capability_blockers", []) or []
            ),
            "orchestration_metadata": normalize_orchestration_metadata(
                intake.design_brief.metadata
            ),
            "build_session_id": str(
                intake.design_brief.metadata.get("build_session_id", "")
            ).strip(),
            "agentic_authoring_mode": str(
                getattr(authored_package, "metadata", {}).get(
                    "agentic_authoring_mode",
                    getattr(authored_package, "metadata", {})
                    .get("stage1_requirements", {})
                    .get("agentic_authoring_mode", "off"),
                )
            ),
            "enable_custom_runtime": bool(
                getattr(authored_package, "metadata", {}).get(
                    "enable_custom_runtime",
                    getattr(authored_package, "metadata", {})
                    .get("stage1_requirements", {})
                    .get("enable_custom_runtime", False),
                )
            ),
            **dict(runtime_summary or {}),
            "worker_audit": dict(worker_audit or {}),
        },
        "problem_formulation": intake.problem_formulation.to_dict(),
        "evaluation_contract": intake.evaluation_contract.to_dict(),
        "design_brief": intake.design_brief.to_dict(),
        "runtime_capability_contract": runtime_capability_contract,
        "skeleton_authoring_contract": authoring_contract,
        "skeleton_resolution_report": resolution_report,
        "skeleton_contract": skeleton_contract.to_dict(),
    }


def _run_manifest_request_native(
    *,
    args: argparse.Namespace,
    intake: Any,
    summary: dict[str, Any],
    output_dir: Path,
    custom_components: tuple[Any, ...] | list[Any],
    runtime_summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    component_summary = _custom_component_summary(custom_components)
    return {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "command": "build",
        "mode": "request_native",
        "output_dir": str(output_dir),
        "inputs": {
            "manifest": getattr(args, "input", None),
            "request": getattr(args, "request", None),
            "attachments": list(getattr(args, "attachment", []) or []),
        },
        "settings": {
            "max_iterations": int(getattr(args, "max_iterations", 1)),
            "seed": int(getattr(args, "seed", 0)),
            "agent_mode": str(getattr(args, "agent_mode", "required")),
            "agentic_authoring_mode": resolve_agentic_authoring_mode(args),
            "enable_custom_runtime": bool(
                getattr(args, "enable_custom_runtime", False)
            ),
            "worker": str(getattr(args, "worker", "codex")),
            "verifier_worker": _resolved_verifier_worker_name(args),
        },
        "outputs": {
            "best_iteration_index": summary.get("best_iteration_index"),
            "best_objectives": dict(summary.get("best_objectives") or {}),
            "best_configuration_keys": sorted(
                (summary.get("best_configuration") or {}).keys()
            ),
            "design_brief_hash": intake.design_brief.to_dict().get("content_hash", ""),
            "problem_formulation_hash": intake.problem_formulation.to_dict().get(
                "content_hash", ""
            ),
            "evaluation_contract_hash": intake.evaluation_contract.to_dict().get(
                "content_hash", ""
            ),
            "custom_component_names": component_summary["custom_component_names"],
            "custom_component_count": component_summary["custom_component_count"],
            "replacement_nodes": component_summary["replacement_nodes"],
            "replacement_component_count": component_summary[
                "replacement_component_count"
            ],
        },
        "runtime": dict(runtime_summary or {}),
    }


def _run_request_native(args: argparse.Namespace) -> int:
    request_inputs = resolve_request_mode_inputs(args)
    if not request_inputs.enabled:
        raise RuntimeError("request_native_inputs_not_resolved")
    if str(getattr(args, "agent_mode", "required")) != "required":
        raise ValueError("request_native_mode_requires_agent_mode=required")
    agentic_authoring_mode = resolve_agentic_authoring_mode(args)
    if agentic_authoring_mode != "off" and not bool(
        getattr(args, "enable_custom_runtime", False)
    ):
        raise ValueError(
            "agentic_authoring_requires_enable_custom_runtime_in_cli_request_native_build"
        )
    out_dir = _output_dir(getattr(args, "output_dir", None))
    out_dir.mkdir(parents=True, exist_ok=True)
    telemetry_writer = create_telemetry_writer(
        getattr(args, "bench_output", None),
        default_root=out_dir,
    )
    if telemetry_writer is not None:
        telemetry_writer.emit(
            "build_started",
            command="build",
            output_dir=str(out_dir),
            bench_root=str(telemetry_writer.root),
            seed=int(getattr(args, "seed", 0)),
            max_iterations=int(getattr(args, "max_iterations", 1)),
        )

    verifier_worker_name = _resolved_verifier_worker_name(args)
    preflight = run_preflight(
        worker=str(getattr(args, "worker", "codex")),
        attachments=[str(item) for item in request_inputs.attachments],
        input_paths=[str(item) for item in [request_inputs.manifest_path] if item],
        output_dir=getattr(args, "output_dir", None),
        require_worker=True,
        request_metadata=dict(request_inputs.manifest_payload),
    )
    if not bool(preflight.get("ok", False)):
        raise RuntimeError(
            "build_preflight_failed:"
            + ";".join(str(item) for item in preflight.get("failures", []))
        )
    if verifier_worker_name != str(getattr(args, "worker", "codex")).strip().lower():
        verifier_preflight = run_preflight(
            worker=verifier_worker_name,
            attachments=[str(item) for item in request_inputs.attachments],
            input_paths=[str(item) for item in [request_inputs.manifest_path] if item],
            output_dir=getattr(args, "output_dir", None),
            require_worker=True,
            request_metadata=dict(request_inputs.manifest_payload),
        )
        if not bool(verifier_preflight.get("ok", False)):
            raise RuntimeError(
                "build_verifier_preflight_failed:"
                + ";".join(str(item) for item in verifier_preflight.get("failures", []))
            )

    worker_runtime = create_worker_runtime(str(getattr(args, "worker", "codex")))
    verifier_runtime = (
        worker_runtime
        if verifier_worker_name == worker_runtime.worker_name
        else create_worker_runtime(verifier_worker_name)
    )
    build_orchestration = build_orchestration_metadata(
        stage="request_build",
        worker=worker_runtime.worker_name,
        verifier_worker=verifier_runtime.worker_name,
        pipeline_surface="dt_engine_cli",
    )
    try:
        stage1_pipeline = run_request_native_stage1_pipeline(
            request_text=request_inputs.request_text,
            attachments=[str(item) for item in request_inputs.attachments],
            manifest_path=request_inputs.manifest_path,
            worker_runtime=worker_runtime,
            verifier_runtime=verifier_runtime,
            requirements={
                "request_native": True,
                "agent_mode": "required",
            },
            agentic_authoring_mode=agentic_authoring_mode,
            enable_custom_runtime=bool(getattr(args, "enable_custom_runtime", False)),
            benchmark_metadata=build_orchestration,
        )
    except Exception as exc:
        raise _request_native_failure("build", exc) from exc
    intake = stage1_pipeline.intake
    skeleton_contract = stage1_pipeline.skeleton_contract
    custom_components = stage1_pipeline.custom_components
    authored_package = stage1_pipeline.authored_package
    compiled_package = stage1_pipeline.compiled_artifacts.compiled_package

    stage2_requirements = dict(compiled_package.runtime_requirements)
    stage2_requirements.setdefault(
        "enable_structural_feedback_loop",
        bool(int(getattr(args, "max_iterations", 1)) > 1),
    )
    stage2_requirements["structural_feedback_use_llm"] = bool(
        int(getattr(args, "max_iterations", 1)) > 1
    )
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
    if bool(stage2_requirements.get("structural_feedback_use_llm", False)):
        stage2_requirements.setdefault("structural_feedback_require_real_llm", True)
        stage2_requirements.setdefault("structural_feedback_strict_llm_redesign", True)
    if telemetry_writer is not None:
        stage2_requirements["_telemetry_writer"] = telemetry_writer

    stage2_pipeline = run_stage2_package_pipeline(
        authored_package=authored_package,
        compiled_package=compiled_package,
        baseline_kpis=compiled_package.baseline_kpis,
        extra_requirements=stage2_requirements,
        max_iterations=max(1, int(args.max_iterations)),
        seed=int(getattr(args, "seed", 0)),
        redesign_worker=worker_runtime.client,
        redesign_context={
            "compiled_package_hash": compiled_package.content_hash,
            "request_native": True,
            "design_brief": intake.design_brief.to_dict(),
            "stage2_redesign_worker": worker_runtime.worker_name,
            "stage2_redesign_safety_worker": verifier_runtime.worker_name,
            "stage2_redesign_safety_worker_client": verifier_runtime.client,
            "worker_name": worker_runtime.worker_name,
            "bundle_paths": list(worker_runtime.bundle_paths),
            "bundle_manifest_path": worker_runtime.bundle_manifest_path,
            "worker_cwd": getattr(worker_runtime, "runtime_root", None),
            "verifier_client": verifier_runtime.client,
            "verifier_name": verifier_runtime.worker_name,
            "verifier_bundle_paths": list(verifier_runtime.bundle_paths),
            "verifier_bundle_manifest_path": verifier_runtime.bundle_manifest_path,
            "verifier_cwd": getattr(verifier_runtime, "runtime_root", None),
            "benchmark_metadata": build_orchestration_metadata(
                stage="request_redesign",
                worker=worker_runtime.worker_name,
                verifier_worker=verifier_runtime.worker_name,
                pipeline_surface="dt_engine_cli",
                build_session_id=str(
                    intake.design_brief.metadata.get("build_session_id", "")
                ).strip()
                or str(
                    intake.problem_formulation.metadata.get("worker_session_id", "")
                ).strip(),
            ),
        },
        design_loop_runner=run_design_loop,
        summarize_runner=summarize_design_loop,
        compiler=compile_skeleton_package,
    )
    stage2_records = stage2_pipeline.records
    summary = stage2_pipeline.summary
    best_record = stage2_pipeline.best_record
    best_simulation = stage2_pipeline.best_simulation
    final_package = stage2_pipeline.final_package
    package_revisions = stage2_pipeline.package_revisions
    final_compiled_artifacts = stage2_pipeline.final_compiled_artifacts
    final_compiled_package = stage2_pipeline.final_compiled_package
    runtime_summary = _runtime_summary(
        compiled_package=final_compiled_package,
        runtime_status=str(
            dict(preflight.get("worker", {}) or {}).get("runtime_status", "ready")
        ),
        verification_outcome=str(
            final_package.metadata.get("verification_outcome", "pass")
        ),
    )

    canonical_payload = {
        "stage0": {
            "request_envelope": intake.request_envelope.to_dict(),
            "evidence_pack": intake.evidence_pack.to_dict(),
            "problem_formulation": intake.problem_formulation.to_dict(),
            "evaluation_contract": intake.evaluation_contract.to_dict(),
            "design_brief": intake.design_brief.to_dict(),
            "runtime_capability_contract": dict(
                final_package.metadata.get("runtime_capability_contract", {}) or {}
            ),
        },
        "stage1": _request_native_stage1_payload(
            intake=intake,
            authored_package=authored_package,
            skeleton_contract=skeleton_contract,
            worker_name=worker_runtime.worker_name,
            verifier_worker_name=verifier_runtime.worker_name,
            custom_components=custom_components,
            runtime_summary=runtime_summary,
            worker_audit={},
        ),
        "package": final_package.to_dict(),
        "compiled_package": final_compiled_package.to_dict(),
        "stage2": {
            "iterations": _records_payload(stage2_records),
            "summary": summary,
        },
        "optimization_result": {
            "iterations": _records_payload(stage2_records),
            "summary": summary,
        },
        "best_configuration": dict(summary.get("best_configuration") or {}),
        "dt_kpis": dict(best_simulation.get("dt_kpis") or {}),
        "dt_block_history": list(best_simulation.get("dt_block_history") or []),
    }
    fit_report = _fit_report_for_package(
        compiled_package=final_compiled_package,
        baseline_kpis=dict(final_compiled_package.baseline_kpis),
        dt_kpis=canonical_payload["dt_kpis"],
    )
    score_report = build_score_report(
        compiled_package=final_compiled_package,
        best_record=best_record,
        summary=summary,
    )
    llm_artifacts = {
        "stage0_design_brief_worker": {
            "worker": worker_runtime.worker_name,
            "bundle_paths": list(worker_runtime.bundle_paths),
        },
        "stage0_problem_formulation_worker": {
            "worker": worker_runtime.worker_name,
            "bundle_paths": list(worker_runtime.bundle_paths),
        },
        "stage0_evaluation_verifier": {
            "worker": verifier_runtime.worker_name,
            "bundle_paths": list(verifier_runtime.bundle_paths),
        },
        "stage2_feedback": _stage2_feedback_payload(stage2_records),
        "stage2_structural_redesign": _stage2_redesign_payload(stage2_records),
        "stage2_skeleton_journal": _stage2_skeleton_journal(stage2_records),
        "stage2_package_journal": _stage2_package_journal(stage2_records),
    }

    runtime_capability_report_path = str(
        (out_dir / "runtime_capability_report.json").resolve()
    )
    worker_audit = write_worker_audit_artifacts(
        out_dir=out_dir,
        runtimes=(worker_runtime, verifier_runtime),
    )
    canonical_payload["stage1"]["execution_context"]["worker_audit"] = dict(
        worker_audit
    )
    canonical_payload["stage1"]["execution_context"][
        "runtime_capability_report_path"
    ] = runtime_capability_report_path
    write_authored_package(final_package, out_dir)
    write_compiled_package(final_compiled_artifacts, out_dir)
    _write_package_revisions(revisions=package_revisions, out_dir=out_dir)
    (out_dir / "skeleton_resolution_report.json").write_text(
        json.dumps(
            dict(
                skeleton_contract.metadata.get("skeleton_resolution_report", {}) or {}
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
    run_manifest = _run_manifest_request_native(
        args=args,
        intake=intake,
        summary=summary,
        output_dir=out_dir,
        custom_components=final_compiled_package.custom_components,
        runtime_summary={
            **runtime_summary,
            "runtime_capability_report_path": runtime_capability_report_path,
        },
    )
    run_manifest["worker_audit"] = dict(worker_audit)
    _write_common_build_outputs(
        out_dir=out_dir,
        canonical_payload=canonical_payload,
        fit_report=fit_report,
        score_report=score_report,
        llm_artifacts=llm_artifacts,
        run_manifest=run_manifest,
    )
    if telemetry_writer is not None:
        telemetry_writer.emit(
            "build_completed",
            command="build",
            output_dir=str(out_dir),
            bench_root=str(telemetry_writer.root),
            status="completed",
            total_iterations=len(stage2_records),
        )

    print(f"build artifacts written to {out_dir}")
    return 0


def run(args: argparse.Namespace) -> int:
    request_inputs = resolve_request_mode_inputs(args)
    if not request_inputs.enabled:
        raise ValueError("build_requires_request_native_request_or_attachments")
    return _run_request_native(args)
