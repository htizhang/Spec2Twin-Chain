"""Helpers for collecting worker bundle/context audit artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping


def _audit_root(runtime: Any) -> Path | None:
    runtime_root = getattr(runtime, "runtime_root", None)
    if not runtime_root:
        return None
    path = Path(str(runtime_root)).resolve() / ".dt_worker" / "audits"
    return path if path.exists() else None


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return dict(payload if isinstance(payload, Mapping) else {})


def _iter_audit_records(
    runtimes: Iterable[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bundle_records: list[dict[str, Any]] = []
    context_records: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for runtime in runtimes:
        root = _audit_root(runtime)
        if root is None:
            continue
        for path in sorted(root.glob("*.json")):
            resolved = str(path.resolve())
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            payload = _read_json(path)
            payload.setdefault("source_path", resolved)
            artifact_kind = str(payload.get("artifact_kind", "")).strip().lower()
            if artifact_kind == "worker_bundle_audit":
                bundle_records.append(payload)
            elif artifact_kind == "worker_context_report":
                context_records.append(payload)
    return bundle_records, context_records


def _summary(
    *,
    bundle_records: list[dict[str, Any]],
    context_records: list[dict[str, Any]],
) -> dict[str, Any]:
    included_skills = sorted(
        {
            str(skill)
            for record in bundle_records + context_records
            for skill in record.get("included_skills", []) or []
            if str(skill).strip()
        }
    )
    warnings = sorted(
        {
            str(item)
            for record in bundle_records + context_records
            for item in record.get("warnings", []) or []
            if str(item).strip()
        }
    )
    task_kinds = sorted(
        {
            str(record.get("task_kind", "")).strip()
            for record in bundle_records + context_records
            if str(record.get("task_kind", "")).strip()
        }
    )
    delivery_modes = sorted(
        {
            str(record.get("skill_delivery_mode", "")).strip()
            for record in bundle_records + context_records
            if str(record.get("skill_delivery_mode", "")).strip()
        }
    )
    prompt_delivery_modes = sorted(
        {
            str(record.get("prompt_delivery_mode", "")).strip()
            for record in context_records
            if str(record.get("prompt_delivery_mode", "")).strip()
        }
    )
    benchmark_case_ids = sorted(
        {
            str(record.get("benchmark_case_id", "")).strip()
            for record in bundle_records + context_records
            if str(record.get("benchmark_case_id", "")).strip()
        }
    )
    benchmark_modes = sorted(
        {
            str(record.get("benchmark_mode", "")).strip()
            for record in bundle_records + context_records
            if str(record.get("benchmark_mode", "")).strip()
        }
    )
    pipeline_surfaces = sorted(
        {
            str(record.get("pipeline_surface", "")).strip()
            for record in bundle_records + context_records
            if str(record.get("pipeline_surface", "")).strip()
        }
    )
    skip_reasons = sorted(
        {
            str(record.get("skip_reason", "")).strip()
            for record in bundle_records + context_records
            if str(record.get("skip_reason", "")).strip()
        }
    )
    settings_sources = sorted(
        {
            str(record.get("settings_source", "")).strip()
            for record in context_records
            if str(record.get("settings_source", "")).strip()
        }
    )
    effective_worker_settings = [
        dict(record.get("effective_worker_settings", {}) or {})
        for record in context_records
        if isinstance(record.get("effective_worker_settings", {}), Mapping)
        and dict(record.get("effective_worker_settings", {}) or {})
    ]
    estimated_text_footprint_bytes = sum(
        int(record.get("estimated_text_footprint_bytes", 0) or 0)
        for record in context_records
    )
    return {
        "bundle_record_count": len(bundle_records),
        "context_record_count": len(context_records),
        "task_kinds": task_kinds,
        "skill_delivery_modes": delivery_modes,
        "prompt_delivery_modes": prompt_delivery_modes,
        "benchmark_case_ids": benchmark_case_ids,
        "benchmark_modes": benchmark_modes,
        "pipeline_surfaces": pipeline_surfaces,
        "skip_reasons": skip_reasons,
        "settings_sources": settings_sources,
        "settings_applied_count": sum(
            1
            for record in context_records
            if bool(record.get("settings_applied", False))
        ),
        "effective_worker_settings": effective_worker_settings,
        "included_skills": included_skills,
        "estimated_text_footprint_bytes": estimated_text_footprint_bytes,
        "warnings": warnings,
    }


def write_worker_audit_artifacts(
    *, out_dir: str | Path, runtimes: Iterable[Any]
) -> dict[str, Any]:
    """Collect per-runtime worker audits into command-level aggregate artifacts."""

    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    bundle_records, context_records = _iter_audit_records(runtimes)
    bundle_path = target / "worker_bundle_audit.json"
    context_path = target / "worker_context_report.json"
    bundle_path.write_text(json.dumps(bundle_records, indent=2), encoding="utf-8")
    context_path.write_text(json.dumps(context_records, indent=2), encoding="utf-8")
    summary = _summary(bundle_records=bundle_records, context_records=context_records)
    summary.update(
        {
            "artifact_kind": "worker_audit_summary",
            "worker_bundle_audit_path": str(bundle_path),
            "worker_context_report_path": str(context_path),
        }
    )
    return summary


__all__ = ["write_worker_audit_artifacts"]
