"""CLI preflight helpers for package- and request-based execution."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
from typing import Any, Iterable, Mapping

from dt_builder_backend._paths import (
    app_bundle_layout,
    app_bundle_roots,
    compare_bundle_roots,
)
from dt_builder_backend.interfaces import resolve_worker_settings_report
from dt_builder_backend.packages.runtime_capabilities import (
    build_runtime_capability_summary,
)
from dt_builder_backend.runtime.backend_registry import (
    resolve_backend_request,
    unsupported_backend_failure,
)

_ATTACHMENT_DEPENDENCIES = {
    ".txt": (),
    ".md": (),
    ".json": (),
    ".jsonl": (),
    ".csv": (),
    ".pdf": ("pypdf",),
    ".docx": ("docx",),
    ".xlsx": ("openpyxl",),
}

_WORKER_AUTH_ENV: dict[str, tuple[str, ...]] = {
    "codex": (
        "CODEX_API_KEY",
        "DT_ENGINE_CODEX_API_KEY",
    ),
    "claude": (
        "ANTHROPIC_API_KEY",
        "DT_ENGINE_ANTHROPIC_API_KEY",
        "DT_ANTHROPIC_API_KEY",
    ),
}

_WORKER_AUTH_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "codex": ("auth.json", "cap_sid"),
}

_CODEX_ENV_NAMES = {"CODEX_API_KEY", "DT_ENGINE_CODEX_API_KEY"}
_CODEX_COMPAT_ENV_NAMES = {
    "OPENAI_API_KEY",
    "DT_ENGINE_OPENAI_API_KEY",
    "DT_OPENAI_API_KEY",
}


def _append_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _usable_auth_artifact(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        if path.stat().st_size <= 0:
            return False
    except OSError:
        return False
    if path.suffix.lower() != ".json":
        return True
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool(payload)


def _worker_executable(worker: str) -> str:
    normalized = str(worker or "codex").strip().lower() or "codex"
    if normalized in {"codex", "claude"}:
        return normalized
    return normalized


def _collect_paths(values: Iterable[str | None]) -> list[Path]:
    return [Path(item).expanduser() for item in values if item]


def _expand_attachment_paths(values: Iterable[str | None]) -> list[Path]:
    expanded: list[Path] = []
    for raw_path in _collect_paths(values):
        if raw_path.is_dir():
            expanded.extend(
                sorted(path for path in raw_path.rglob("*") if path.is_file())
            )
        else:
            expanded.append(raw_path)
    return expanded


def _detect_worker_auth(worker: str) -> tuple[str, list[str]]:
    normalized = str(worker or "").strip().lower()
    sources: list[str] = []
    stale_sources: list[str] = []
    for env_name in _WORKER_AUTH_ENV.get(normalized, ()):
        if not os.getenv(env_name):
            continue
        sources.append(f"env:{env_name}")
    artifact_root = Path.home() / f".{normalized}"
    for artifact_name in _WORKER_AUTH_ARTIFACTS.get(normalized, ()):
        artifact_path = artifact_root / artifact_name
        if _usable_auth_artifact(artifact_path):
            sources.append(f"artifact:{artifact_name}")
        elif artifact_path.exists():
            stale_sources.append(f"stale_artifact:{artifact_name}")
    if sources:
        return "available", sources
    if stale_sources:
        return "stale", stale_sources
    return "missing", []


def _ignored_compat_auth_sources(worker: str) -> list[str]:
    normalized = str(worker or "").strip().lower()
    if normalized != "codex":
        return []
    if any(os.getenv(candidate) for candidate in _CODEX_ENV_NAMES):
        return []
    ignored: list[str] = []
    for env_name in sorted(_CODEX_COMPAT_ENV_NAMES):
        if os.getenv(env_name):
            ignored.append(f"ignored_compat_env:{env_name}")
    return ignored


def run_preflight(
    *,
    worker: str = "codex",
    attachments: Iterable[str] = (),
    input_paths: Iterable[str] = (),
    output_dir: str | None = None,
    require_worker: bool = False,
    explicit_requirements: Mapping[str, Any] | None = None,
    compiled_runtime_requirements: Mapping[str, Any] | None = None,
    request_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    failures: list[str] = []
    warnings: list[str] = []
    worker_name = _worker_executable(worker)
    bundle_layout = app_bundle_layout()
    bundle_roots = app_bundle_roots()
    bundle_paths = tuple(
        str(path) for _, path in sorted(bundle_layout.items()) if path.exists()
    )
    worker_path = shutil.which(worker_name)
    auth_status, auth_sources = _detect_worker_auth(worker_name)
    ignored_compat_sources = _ignored_compat_auth_sources(worker_name)
    settings_report = resolve_worker_settings_report(
        worker_name,
        bundle_paths=bundle_paths,
    )
    runtime_status = (
        "missing_binary"
        if worker_path is None
        else ("missing_auth" if auth_status != "available" else "ready")
    )
    transport_status = (
        "exec_missing"
        if worker_path is None
        else ("auth_missing" if auth_status != "available" else "ok")
    )
    worker_status = {
        "worker": worker_name,
        "executable_found": worker_path is not None,
        "executable_path": worker_path,
        "auth_status": auth_status,
        "auth_sources": auth_sources,
        "runtime_status": runtime_status,
        "transport_status": transport_status,
        "required": bool(require_worker),
        "settings_source": str(settings_report.get("settings_source", "defaults")),
        "settings_applied": bool(settings_report.get("settings_applied", False)),
        "effective_worker_settings": dict(
            settings_report.get("effective_worker_settings", {}) or {}
        ),
    }
    if require_worker and worker_path is None:
        failures.append(f"worker_executable_not_found:{worker_name}")
    if require_worker and worker_path is not None and auth_status != "available":
        failures.append(f"worker_auth_not_available:{worker_name}")
        if auth_status == "stale":
            warnings.append(f"worker_auth_stale:{worker_name}")
    warnings.extend(ignored_compat_sources)

    parser_checks = []
    for raw_path in _expand_attachment_paths(attachments):
        suffix = raw_path.suffix.lower()
        needed = tuple(_ATTACHMENT_DEPENDENCIES.get(suffix, ()))
        missing = [name for name in needed if importlib.util.find_spec(name) is None]
        parser_checks.append(
            {
                "path": str(raw_path),
                "suffix": suffix,
                "required_modules": list(needed),
                "missing_modules": missing,
            }
        )
        if missing:
            failures.append(f"missing_parser_dependency:{suffix}:{','.join(missing)}")

    missing_bundle_entries = [
        name for name, path in bundle_layout.items() if not path.exists()
    ]
    bundle_status = {
        "root": str(bundle_layout["root"]),
        "canonical_root": (
            str(bundle_roots["canonical"]) if bundle_roots["canonical"] else None
        ),
        "repo_root": str(bundle_roots["repo"]) if bundle_roots["repo"] else None,
        "bundled_root": (
            str(bundle_roots["bundled"]) if bundle_roots["bundled"] else None
        ),
        "missing_entries": missing_bundle_entries,
        "comparison_performed": False,
        "in_sync": None,
        "missing_in_bundled": [],
        "extra_in_bundled": [],
        "different_files": [],
    }
    if missing_bundle_entries:
        _append_unique(failures, "bundle_integrity_failed")
    repo_bundle_root = bundle_roots["repo"]
    bundled_bundle_root = bundle_roots["bundled"]
    if repo_bundle_root is not None and bundled_bundle_root is not None:
        drift_report = compare_bundle_roots(repo_bundle_root, bundled_bundle_root)
        bundle_status.update(drift_report)
        bundle_status["comparison_performed"] = True
        if not bool(drift_report.get("in_sync", False)):
            _append_unique(failures, "bundle_integrity_failed")

    input_checks = []
    for raw_path in _collect_paths((*attachments, *input_paths)):
        exists = raw_path.exists()
        readable = exists and os.access(raw_path, os.R_OK)
        input_checks.append(
            {"path": str(raw_path), "exists": exists, "readable": readable}
        )
        if not exists:
            failures.append(f"missing_input:{raw_path}")
        elif not readable:
            failures.append(f"unreadable_input:{raw_path}")

    output_path = Path(output_dir) if output_dir else None
    target_parent = (
        output_path
        if output_path and output_path.exists() and output_path.is_dir()
        else (output_path.parent if output_path else Path.cwd())
    )
    writable = os.access(target_parent, os.W_OK)
    output_status = {
        "output_dir": str(output_path) if output_path else None,
        "target_parent": str(target_parent),
        "writable": writable,
    }
    if output_path and not writable:
        failures.append(f"output_not_writable:{target_parent}")

    capability_summary = build_runtime_capability_summary(
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=compiled_runtime_requirements,
        request_metadata=request_metadata,
    )
    backend_resolution = resolve_backend_request(
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=compiled_runtime_requirements,
        request_metadata=request_metadata,
    )
    backend_failure = unsupported_backend_failure(backend_resolution)
    if backend_failure is not None:
        failures.append(backend_failure)

    return {
        "ok": not failures,
        "worker": worker_status,
        "requested_backend": str(capability_summary.get("requested_backend", "")),
        "effective_backend": str(capability_summary.get("effective_backend", "core")),
        "backend_resolution": str(
            capability_summary.get("backend_resolution", "default_core")
        ),
        "runtime_fidelity": str(
            capability_summary.get("runtime_fidelity", "coarse_heuristic")
        ),
        "component_runtime_coverage": list(
            capability_summary.get("component_runtime_coverage", [])
        ),
        "runtime_capability": capability_summary,
        "verification_outcome": "not_run",
        "transport_status": transport_status,
        "parsers": parser_checks,
        "bundle": bundle_status,
        "inputs": input_checks,
        "output": output_status,
        "failures": failures,
        "warnings": warnings,
    }


__all__ = ["run_preflight"]
