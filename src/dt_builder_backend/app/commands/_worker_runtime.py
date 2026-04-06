"""Command-time worker runtime factory.

This helper intentionally resolves `dt_workers` at runtime so the engine package
keeps its static import boundary against the worker runtime layer.
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any, Mapping, Sequence

from dt_builder_backend.builder.shared.worker_config import (
    default_claude_cli_effort,
    default_claude_cli_model,
    default_codex_cli_effort,
    default_codex_cli_model,
)
from dt_builder_backend.interfaces import WorkerClient, resolve_worker_settings_report

_AUTH_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "codex": ("auth.json", "cap_sid"),
}


@dataclass(frozen=True)
class WorkerRuntime:
    """Resolved worker client plus bundle delivery metadata."""

    worker_name: str
    client: WorkerClient
    bundle_paths: tuple[str, ...]
    bundle_manifest_path: str
    runtime_root: str


def _copy_tree(source: Path, destination: Path) -> None:
    if not source.exists():
        return
    if source.is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        return
    shutil.copytree(source, destination, dirs_exist_ok=True)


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


def _seed_worker_auth_artifacts(worker_name: str, runtime_root: Path) -> None:
    """Copy the minimum local auth artifacts required for isolated CLI continuity."""
    artifacts = _AUTH_ARTIFACTS.get(str(worker_name).strip().lower(), ())
    if not artifacts:
        return
    source_root = Path.home() / f".{worker_name}"
    if not source_root.exists():
        return
    runtime_root.mkdir(parents=True, exist_ok=True)
    for artifact_name in artifacts:
        source = source_root / artifact_name
        if not _usable_auth_artifact(source):
            continue
        shutil.copy2(source, runtime_root / artifact_name)


def _seed_codex_runtime_surface(
    bundle_manifest: Mapping[str, Any],
    runtime_root: Path,
) -> None:
    """Seed isolated Codex home/project config from the repo-owned bundle surface."""
    raw_root = bundle_manifest.get("codex")
    if raw_root is None:
        return
    source_root = Path(str(raw_root)).resolve()
    if not source_root.exists():
        return
    runtime_root.mkdir(parents=True, exist_ok=True)
    runtime_project_root = runtime_root / ".codex"
    _copy_tree(source_root, runtime_project_root)
    if source_root.is_dir():
        for child in source_root.iterdir():
            _copy_tree(child, runtime_root / child.name)


def _default_runtime_root(worker_name: str) -> Path:
    """Materialize isolated worker state outside the repo cwd."""
    base_root = Path(tempfile.gettempdir()) / "dt_engine_worker_runtime"
    base_root.mkdir(parents=True, exist_ok=True)
    return Path(
        tempfile.mkdtemp(
            prefix=f"{str(worker_name or 'worker').strip().lower() or 'worker'}-",
            dir=str(base_root),
        )
    )


def create_worker_runtime(
    worker_name: str,
    *,
    runtime_root: str | None = None,
    model: str | None = None,
    reasoning_effort: str | None = None,
) -> WorkerRuntime:
    """Resolve a concrete worker runtime without a static dt_workers import."""
    normalized = str(worker_name or "codex").strip().lower() or "codex"
    module = importlib.import_module("dt_workers")
    bundle_manifest = module.default_bundle_paths()
    bundle_paths = tuple(
        str(value)
        for _, value in sorted(bundle_manifest.items())
        if isinstance(value, str)
    )
    root_path = (
        Path(runtime_root).resolve()
        if runtime_root
        else _default_runtime_root(normalized)
    )
    cwd = str(root_path)
    bundle_manifest_path = str(
        module.write_bundle_manifest(Path(cwd) / ".dt_worker" / "bundle_manifest.json")
    )
    if normalized == "codex":
        _seed_codex_runtime_surface(bundle_manifest, root_path)
    _seed_worker_auth_artifacts(normalized, root_path)

    if normalized == "codex":
        settings_report = resolve_worker_settings_report(
            "codex", bundle_paths=bundle_paths
        )
        effective_settings = dict(
            settings_report.get("effective_worker_settings", {}) or {}
        )
        config = module.CodexWorkerConfig(
            runtime_root=cwd,
            model=str(model or default_codex_cli_model()),
            reasoning_effort=str(reasoning_effort or default_codex_cli_effort()),
            approval_mode=str(effective_settings.get("approval_mode", "never")),
            sandbox_mode=str(effective_settings.get("sandbox_mode", "read-only")),
            project_doc_max_bytes=int(
                effective_settings.get("project_doc_max_bytes", 0) or 0
            ),
            settings_path=str(settings_report.get("settings_path") or "") or None,
            settings_source=str(settings_report.get("settings_source", "defaults")),
            settings_applied=bool(settings_report.get("settings_applied", False)),
            effective_worker_settings=effective_settings,
        )
        client = module.CodexWorker(config)
    elif normalized == "claude":
        settings_report = resolve_worker_settings_report(
            "claude", bundle_paths=bundle_paths
        )
        effective_settings = dict(
            settings_report.get("effective_worker_settings", {}) or {}
        )
        config = module.ClaudeWorkerConfig(
            runtime_root=cwd,
            model=str(model or default_claude_cli_model()),
            effort=str(reasoning_effort or default_claude_cli_effort()),
            permission_mode=str(
                effective_settings.get("permission_mode", "acceptEdits")
            ),
            setting_sources=str(effective_settings.get("setting_sources", "local")),
            output_format=str(effective_settings.get("output_format", "json")),
            settings_path=str(settings_report.get("settings_path") or "") or None,
            settings_source=str(settings_report.get("settings_source", "defaults")),
            settings_applied=bool(settings_report.get("settings_applied", False)),
            effective_worker_settings=effective_settings,
        )
        client = module.ClaudeWorker(config)
    else:
        raise ValueError(f"Unsupported worker: {normalized}")

    return WorkerRuntime(
        worker_name=normalized,
        client=client,
        bundle_paths=bundle_paths,
        bundle_manifest_path=bundle_manifest_path,
        runtime_root=str(root_path),
    )


__all__ = ["WorkerRuntime", "create_worker_runtime"]
