"""Stage-1 skeleton command."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from dt_builder_backend.app.commands._request_inputs import resolve_request_mode_inputs
from dt_builder_backend.app.commands._worker_audit import write_worker_audit_artifacts
from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.orchestration import (
    build_orchestration_metadata,
    normalize_orchestration_metadata,
)
from dt_builder_backend.packages import (
    build_runtime_capability_report,
    run_preflight,
    write_authored_package,
    write_compiled_package,
)
from dt_builder_backend.packages.compiler import compile_skeleton_package
from dt_builder_backend.packages.pipeline import (
    run_request_native_stage1_pipeline,
)


def build_parser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "skeleton",
        help="Run Stage 1 skeleton construction.",
        description="Compile a validated SkeletonContract from request-native inputs.",
    )
    parser.add_argument("--input", required=False, help="Path to input manifest JSON.")
    parser.add_argument(
        "--request",
        required=False,
        help="Raw request text for canonical request-native intake.",
    )
    parser.add_argument("--attachment", action="append", default=[])
    parser.add_argument("--agent-mode", choices=("required", "off"), default="required")
    parser.add_argument("--output-dir", required=False)
    parser.add_argument("--worker", default="codex")
    parser.add_argument(
        "--verifier-worker",
        default=None,
        help="Optional challenger/eval worker. Defaults to the primary --worker.",
    )
    parser.set_defaults(command_fn=run)
    return parser


def _resolved_verifier_worker_name(args: argparse.Namespace) -> str:
    verifier_value = str(getattr(args, "verifier_worker", "") or "").strip().lower()
    if verifier_value:
        return verifier_value
    return str(getattr(args, "worker", "codex") or "codex").strip().lower() or "codex"


def _output_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw)
    return (
        Path("experiments")
        / "reports"
        / f"stage1_skeleton_{time.strftime('%Y%m%d_%H%M%S')}"
    )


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


def _request_native_failure(command: str, exc: Exception) -> RuntimeError:
    detail = str(exc)
    lowered = detail.lower()
    verification_outcome = "not_run"
    if "stage0_verifier_rejected:" in lowered:
        verification_outcome = "rejected"
    elif any(
        token in lowered
        for token in (
            "stage0_verifier_failed:",
            "request_native_requires_verifier_worker",
            "stage0_verifier_invalid_json",
        )
    ):
        verification_outcome = "worker_failed"
    return RuntimeError(
        f"{command}_request_native_failed:verification_outcome={verification_outcome};detail={detail}"
    )


def _request_native_setup_payload(
    *,
    intake: Any,
    authored_package: Any,
    skeleton_contract: Any,
    worker_name: str,
    verifier_worker_name: str,
    custom_components: tuple[Any, ...],
    runtime_summary: dict[str, Any] | None = None,
    worker_audit: dict[str, Any] | None = None,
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
        },
        "baseline_kpis": {},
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
        "skeleton_contract_path": "skeleton_contract.json",
    }


def _run_request_native(args: argparse.Namespace) -> int:
    request_inputs = resolve_request_mode_inputs(args)
    if not request_inputs.enabled:
        raise RuntimeError("request_native_inputs_not_resolved")
    if str(getattr(args, "agent_mode", "required")) != "required":
        raise ValueError("request_native_mode_requires_agent_mode=required")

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
            "skeleton_preflight_failed:"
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
                "skeleton_verifier_preflight_failed:"
                + ";".join(str(item) for item in verifier_preflight.get("failures", []))
            )

    worker_runtime = create_worker_runtime(str(getattr(args, "worker", "codex")))
    verifier_runtime = (
        worker_runtime
        if verifier_worker_name == worker_runtime.worker_name
        else create_worker_runtime(verifier_worker_name)
    )
    build_orchestration = build_orchestration_metadata(
        stage="request_skeleton",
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
            benchmark_metadata=build_orchestration,
        )
    except Exception as exc:
        raise _request_native_failure("skeleton", exc) from exc
    intake = stage1_pipeline.intake
    skeleton_contract = stage1_pipeline.skeleton_contract
    custom_components = stage1_pipeline.custom_components
    authored_package = stage1_pipeline.authored_package
    compiled_artifacts = stage1_pipeline.compiled_artifacts
    runtime_summary = _runtime_summary(
        compiled_package=compiled_artifacts.compiled_package,
        runtime_status=str(
            dict(preflight.get("worker", {}) or {}).get("runtime_status", "ready")
        ),
        verification_outcome=str(
            authored_package.metadata.get("verification_outcome", "pass")
        ),
    )

    out_dir = _output_dir(getattr(args, "output_dir", None))
    out_dir.mkdir(parents=True, exist_ok=True)
    runtime_capability_report_path = str(
        (out_dir / "runtime_capability_report.json").resolve()
    )
    worker_audit = write_worker_audit_artifacts(
        out_dir=out_dir,
        runtimes=(worker_runtime, verifier_runtime),
    )
    write_authored_package(authored_package, out_dir)
    write_compiled_package(compiled_artifacts, out_dir)
    (out_dir / "skeleton_resolution_report.json").write_text(
        json.dumps(
            dict(
                skeleton_contract.metadata.get("skeleton_resolution_report", {}) or {}
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
    (out_dir / "stage1_setup_artifacts.json").write_text(
        json.dumps(
            _request_native_setup_payload(
                intake=intake,
                authored_package=authored_package,
                skeleton_contract=skeleton_contract,
                worker_name=worker_runtime.worker_name,
                verifier_worker_name=verifier_runtime.worker_name,
                custom_components=custom_components,
                runtime_summary={
                    **runtime_summary,
                    "runtime_capability_report_path": runtime_capability_report_path,
                },
                worker_audit=worker_audit,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"skeleton written to {out_dir / 'skeleton_contract.json'}")
    print(f"setup artifacts written to {out_dir / 'stage1_setup_artifacts.json'}")
    return 0


def run(args: argparse.Namespace) -> int:
    request_inputs = resolve_request_mode_inputs(args)
    if not request_inputs.enabled:
        raise ValueError("skeleton_requires_request_native_request_or_attachments")
    return _run_request_native(args)
