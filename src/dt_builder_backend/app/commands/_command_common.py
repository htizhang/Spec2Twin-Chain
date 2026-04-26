"""Shared CLI command plumbing helpers."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from dt_builder_backend.packages import (
    build_runtime_capability_report,
    compile_skeleton_package,
    scoring_plan_requests_fit_metric,
    write_authored_package,
    write_compiled_package,
)


DEFAULT_AGENTIC_AUTHORING_MODE = "admit"


def resolve_agentic_authoring_mode(args: Any) -> str:
    requested = getattr(args, "agentic_authoring", None)
    if requested is None:
        return (
            DEFAULT_AGENTIC_AUTHORING_MODE
            if bool(getattr(args, "enable_custom_runtime", True))
            else "off"
        )
    return str(requested)


def resolved_verifier_worker_name(worker: str, verifier_worker: str | None) -> str:
    verifier_value = str(verifier_worker or "").strip().lower()
    if verifier_value:
        return verifier_value
    return str(worker or "codex").strip().lower() or "codex"


def build_output_dir(raw: str | None, *, prefix: str) -> Path:
    if raw:
        return Path(raw)
    return Path("experiments") / "reports" / f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}"


def records_payload(records: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "index": int(record.index),
            "best_objectives": dict(record.best_objectives),
            "best_configuration": dict(record.best_configuration),
            "constraints_satisfied": bool(record.constraints_satisfied),
            "artifacts": dict(record.artifacts),
        }
        for record in records
    ]


def stage2_feedback_payload(records: list[Any]) -> list[dict[str, Any]]:
    return [dict(record.feedback_payload) for record in records]


def stage2_redesign_payload(records: list[Any]) -> list[dict[str, Any]]:
    return [dict(record.redesign_output) for record in records]


def stage2_skeleton_journal(records: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "iteration": int(record.index),
            "input_skeleton_id": record.optimization_input.get("input_skeleton_id"),
            "output_skeleton_id": record.redesign_output.get("output_skeleton_id"),
        }
        for record in records
    ]


def stage2_package_journal(records: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "iteration": int(record.index),
            "input_package_revision": record.optimization_input.get(
                "input_package_revision"
            ),
            "output_package_revision": record.package_revision_output.get(
                "output_package_revision"
            ),
            "compiled_package_hash": record.package_revision_output.get(
                "output_compiled_package_hash"
            ),
        }
        for record in records
    ]


def to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def fit_report(
    baseline_kpis: dict[str, Any],
    dt_kpis: dict[str, Any],
) -> dict[str, Any]:
    metric_rows = []
    for key in sorted(set(baseline_kpis.keys()) | set(dt_kpis.keys())):
        target = to_float(baseline_kpis.get(key))
        value = to_float(dt_kpis.get(key))
        if target is None and value is None:
            continue
        abs_error = None
        rel_error = None
        if target is not None and value is not None:
            abs_error = abs(value - target)
            denom = abs(target) if abs(target) > 1e-9 else 1.0
            rel_error = abs_error / denom
        metric_rows.append(
            {
                "metric": key,
                "target": target,
                "value": value,
                "abs_error": abs_error,
                "rel_error": rel_error,
            }
        )

    compared = [row for row in metric_rows if row["rel_error"] is not None]
    fit_error = (
        sum(float(row["rel_error"]) for row in compared) / float(len(compared))
        if compared
        else None
    )
    return {
        "blocksim_fit_error": fit_error,
        "metrics": metric_rows,
        "compared_metric_count": len(compared),
    }


def fit_report_for_package(
    *,
    compiled_package: Any,
    baseline_kpis: dict[str, Any],
    dt_kpis: dict[str, Any],
) -> dict[str, Any]:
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
        **fit_report(baseline_kpis, dt_kpis),
    }


def runtime_summary(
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


def custom_component_summary(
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


def request_native_failure(command: str, exc: Exception) -> RuntimeError:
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


def write_package_revisions(
    *,
    revisions: dict[int, Any],
    out_dir: Path,
) -> None:
    revision_root = out_dir / "package_revisions"
    for revision, package in sorted(revisions.items()):
        revision_dir = revision_root / f"rev_{revision}"
        compiled = compile_skeleton_package(package)
        write_authored_package(package, revision_dir)
        write_compiled_package(compiled, revision_dir)
