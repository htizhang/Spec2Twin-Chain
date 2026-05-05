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
import subprocess
import tempfile
import time
from typing import Any, Mapping, Sequence

from jsonschema import Draft202012Validator

from dt_builder_backend._paths import app_bundle_layout, find_repo_root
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


@dataclass(frozen=True)
class _LocalCodexWorkerConfig:
    runtime_root: str
    model: str
    reasoning_effort: str
    sandbox_mode: str
    settings_path: str | None
    settings_source: str
    settings_applied: bool
    effective_worker_settings: Mapping[str, Any]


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


def _resolve_bundle_manifest_entry(name: str, value: Any) -> Path | None:
    text = str(value or "").strip()
    if not text:
        return None
    candidate = Path(text)
    if candidate.is_absolute():
        return candidate.resolve()
    layout = app_bundle_layout(__file__)
    if name in layout:
        return layout[name].resolve()
    return (layout["root"].parent / candidate).resolve()


def _replace_runtime_skill_link(source: Path, destination: Path) -> None:
    """Expose a skill folder under a runtime-local Codex discovery root."""
    if destination.is_symlink() or destination.is_file():
        destination.unlink()
    elif destination.exists():
        shutil.rmtree(destination)
    try:
        destination.symlink_to(source.resolve(), target_is_directory=True)
    except OSError:
        shutil.copytree(source, destination, dirs_exist_ok=True)


def _seed_codex_skill_discovery(
    bundle_manifest: Mapping[str, Any],
    runtime_root: Path,
) -> None:
    """Make app-bundle skills discoverable by the real Codex skill loader.

    The worker audit/bundle manifest tells our code where skills live, but Codex
    itself only discovers local skills from documented `.agents/skills` roots
    (or config/user/admin/system roots). Since local workers execute with
    `codex exec -C <runtime_root>`, materialize symlinks in
    `<runtime_root>/.agents/skills` so `$skill-name` prompt invocations and
    implicit skill matching reach the app-bundle `SKILL.md` files.
    """
    skills_root = _resolve_bundle_manifest_entry("skills", bundle_manifest.get("skills"))
    if skills_root is None or not skills_root.is_dir():
        return
    destination_root = runtime_root / ".agents" / "skills"
    destination_root.mkdir(parents=True, exist_ok=True)
    for source in sorted(skills_root.iterdir()):
        if not source.is_dir() or not (source / "SKILL.md").is_file():
            continue
        _replace_runtime_skill_link(source, destination_root / source.name)


def _codex_discoverable_skill_names(runtime_root: Path) -> list[str]:
    skills_root = runtime_root / ".agents" / "skills"
    if not skills_root.is_dir():
        return []
    return sorted(
        child.name
        for child in skills_root.iterdir()
        if child.is_dir() and (child / "SKILL.md").is_file()
    )


def _seed_codex_runtime_surface(
    bundle_manifest: Mapping[str, Any],
    runtime_root: Path,
    *,
    copy_root_children: bool = True,
) -> None:
    """Seed isolated Codex home/project config from the repo-owned bundle surface."""
    runtime_root.mkdir(parents=True, exist_ok=True)
    source_root = _resolve_bundle_manifest_entry("codex", bundle_manifest.get("codex"))
    if source_root is not None and source_root.exists():
        runtime_project_root = runtime_root / ".codex"
        _copy_tree(source_root, runtime_project_root)
        if copy_root_children and source_root.is_dir():
            for child in source_root.iterdir():
                _copy_tree(child, runtime_root / child.name)
    _seed_codex_skill_discovery(bundle_manifest, runtime_root)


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


def _bundle_manifest_payload() -> dict[str, Any]:
    layout = app_bundle_layout(__file__)
    checked_in_manifest = layout["manifests"] / "bundle_manifest.json"
    if checked_in_manifest.is_file():
        try:
            payload = json.loads(checked_in_manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        if isinstance(payload, Mapping):
            normalized_payload = dict(payload)
            normalized_payload["bundle_paths"] = {
                name: str(path.resolve()) for name, path in sorted(layout.items())
            }
            return normalized_payload
    return {
        "bundle_paths": {
            name: str(path.resolve()) for name, path in sorted(layout.items())
        }
    }


def _write_local_bundle_manifest(destination: Path) -> Path:
    payload = _bundle_manifest_payload()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return destination


def _bundle_paths_from_manifest(bundle_manifest: Mapping[str, Any]) -> tuple[str, ...]:
    bundle_paths = bundle_manifest.get("bundle_paths")
    if isinstance(bundle_paths, Mapping):
        resolved = [
            str(path)
            for name, value in sorted(bundle_paths.items())
            for path in [_resolve_bundle_manifest_entry(str(name), value)]
            if path is not None
        ]
        if resolved:
            return tuple(resolved)
    return tuple(
        str(path.resolve())
        for _, path in sorted(app_bundle_layout(__file__).items())
        if path.exists()
    )


def _skill_names_from_bundle(bundle_paths: Sequence[str]) -> list[str]:
    for raw in bundle_paths:
        path = Path(str(raw))
        if path.name == "skills" and path.exists():
            return sorted(
                child.name for child in path.iterdir() if child.is_dir() and child.name
            )
    skills_root = app_bundle_layout(__file__)["skills"]
    if skills_root.exists():
        return sorted(child.name for child in skills_root.iterdir() if child.is_dir())
    return []


def _write_runtime_audit(
    *,
    runtime_root: Path,
    bundle_paths: Sequence[str],
    task_kind: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    settings_source: str = "defaults",
    settings_applied: bool = False,
    effective_worker_settings: Mapping[str, Any] | None = None,
) -> None:
    audit_root = runtime_root / ".dt_worker" / "audits"
    audit_root.mkdir(parents=True, exist_ok=True)
    skill_names = _skill_names_from_bundle(bundle_paths)
    discoverable_skill_names = _codex_discoverable_skill_names(runtime_root)
    discoverable_skill_root = runtime_root / ".agents" / "skills"
    timestamp = int(time.time() * 1000)
    benchmark_payload = dict(benchmark_metadata or {})
    bundle_record = {
        "artifact_kind": "worker_bundle_audit",
        "skill_delivery_mode": "full_bundle",
        "codex_skill_discovery_mode": "runtime_agents_skills",
        "included_skills": skill_names,
        "discoverable_skills": discoverable_skill_names,
        "discoverable_skill_root": str(discoverable_skill_root),
        "warnings": [],
        "task_kind": str(task_kind or "").strip(),
        "benchmark_case_id": str(benchmark_payload.get("benchmark_case_id", "")).strip(),
        "benchmark_mode": str(benchmark_payload.get("benchmark_mode", "")).strip(),
        "pipeline_surface": str(benchmark_payload.get("pipeline_surface", "")).strip(),
    }
    context_record = {
        "artifact_kind": "worker_context_report",
        "skill_delivery_mode": "full_bundle",
        "codex_skill_discovery_mode": "runtime_agents_skills",
        "prompt_delivery_mode": "inline_prompt",
        "included_skills": skill_names,
        "discoverable_skills": discoverable_skill_names,
        "discoverable_skill_root": str(discoverable_skill_root),
        "warnings": [],
        "task_kind": str(task_kind or "").strip(),
        "benchmark_case_id": str(benchmark_payload.get("benchmark_case_id", "")).strip(),
        "benchmark_mode": str(benchmark_payload.get("benchmark_mode", "")).strip(),
        "pipeline_surface": str(benchmark_payload.get("pipeline_surface", "")).strip(),
        "settings_source": str(settings_source),
        "settings_applied": bool(settings_applied),
        "effective_worker_settings": dict(effective_worker_settings or {}),
        "estimated_text_footprint_bytes": 0,
    }
    (audit_root / f"{timestamp}-bundle.json").write_text(
        json.dumps(bundle_record, indent=2), encoding="utf-8"
    )
    (audit_root / f"{timestamp}-context.json").write_text(
        json.dumps(context_record, indent=2), encoding="utf-8"
    )


def _parse_codex_events(stdout: str, fallback_session_id: str | None) -> str | None:
    session_id = str(fallback_session_id or "").strip() or None
    for line in str(stdout or "").splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(payload.get("type", "")).strip() == "thread.started":
            candidate = str(payload.get("thread_id", "")).strip()
            if candidate:
                session_id = candidate
    return session_id


class _LocalCodexWorker:
    def __init__(self, config: _LocalCodexWorkerConfig) -> None:
        self._config = config

    @classmethod
    def _sanitize_schema(cls, schema: Mapping[str, Any]) -> dict[str, Any]:
        payload = dict(schema)
        schema_type = payload.get("type")
        if schema_type == "object":
            original_required = {
                str(item) for item in list(payload.get("required", []) or [])
            }
            properties = dict(payload.get("properties", {}) or {})
            if properties:
                payload["properties"] = {
                    str(key): cls._sanitize_optional_field(
                        (
                            cls._sanitize_schema(dict(value))
                            if isinstance(value, Mapping)
                            else dict(value) if isinstance(value, dict) else value
                        ),
                        required=str(key) in original_required,
                    )
                    for key, value in properties.items()
                }
                payload["required"] = list(payload["properties"].keys())
                payload["additionalProperties"] = False
            else:
                payload.pop("required", None)
                payload.setdefault("additionalProperties", True)
        elif schema_type == "array":
            if isinstance(payload.get("items"), Mapping):
                payload["items"] = cls._sanitize_schema(dict(payload["items"]))
            else:
                payload["items"] = {}
        elif isinstance(schema_type, list):
            if "object" in schema_type:
                original_required = {
                    str(item) for item in list(payload.get("required", []) or [])
                }
                properties = dict(payload.get("properties", {}) or {})
                if properties:
                    payload["properties"] = {
                        str(key): cls._sanitize_optional_field(
                            (
                                cls._sanitize_schema(dict(value))
                                if isinstance(value, Mapping)
                                else dict(value) if isinstance(value, dict) else value
                            ),
                            required=str(key) in original_required,
                        )
                        for key, value in properties.items()
                    }
                    payload["required"] = list(payload["properties"].keys())
                    payload["additionalProperties"] = False
                else:
                    payload.pop("required", None)
                    payload.setdefault("additionalProperties", True)
            if "array" in schema_type:
                if isinstance(payload.get("items"), Mapping):
                    payload["items"] = cls._sanitize_schema(dict(payload["items"]))
                else:
                    payload["items"] = {}
        return payload

    @classmethod
    def _sanitize_optional_field(cls, schema: Any, *, required: bool) -> Any:
        if required or not isinstance(schema, Mapping):
            return schema
        payload = dict(schema)
        schema_type = payload.get("type")
        if isinstance(schema_type, str):
            payload["type"] = [schema_type, "null"]
        elif isinstance(schema_type, list) and "null" not in schema_type:
            payload["type"] = [*schema_type, "null"]
        return payload

    @classmethod
    def _prompt_with_inline_schema(
        cls, prompt: str, schema: Mapping[str, Any] | None
    ) -> str:
        if not isinstance(schema, Mapping) or not schema:
            return prompt
        return (
            f"{prompt}\n\n"
            "Return JSON only. It must satisfy this schema exactly:\n"
            f"{json.dumps(dict(schema), indent=2)}"
        )

    @classmethod
    def _validate_text_against_schema(
        cls, text: str, schema: Mapping[str, Any] | None
    ) -> tuple[bool, str]:
        if not isinstance(schema, Mapping) or not schema:
            return True, ""
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            return False, f"invalid_json:{exc}"
        errors = sorted(
            Draft202012Validator(dict(schema)).iter_errors(payload),
            key=lambda item: list(item.absolute_path),
        )
        if not errors:
            return True, ""
        joined = "; ".join(error.message for error in errors[:5])
        return False, f"schema_validation_failed:{joined}"

    def invoke(self, request: Any) -> Any:
        request_root = Path(self._config.runtime_root) / ".dt_worker" / "requests"
        request_root.mkdir(parents=True, exist_ok=True)
        task_slug = (
            str(getattr(request, "task_id", "worker-task")).strip().replace("/", "_")
            or "worker-task"
        )
        task_dir = request_root / task_slug
        task_dir.mkdir(parents=True, exist_ok=True)
        output_path = task_dir / "last_message.txt"
        events_path = task_dir / "events.jsonl"
        schema_path = task_dir / "output_schema.json"
        sanitized_schema = (
            self._sanitize_schema(dict(request.output_schema))
            if dict(getattr(request, "output_schema", {}) or {})
            else {}
        )
        if sanitized_schema:
            schema_path.write_text(
                json.dumps(sanitized_schema, indent=2),
                encoding="utf-8",
            )
        elif schema_path.exists():
            schema_path.unlink()

        session_id = str(getattr(request, "session_id", "") or "").strip()
        force_fresh_benchmark_turn = bool(
            str(dict(getattr(request, "metadata", {}) or {}).get("benchmark_mode", "")).strip()
        )
        request_cwd = str(Path(str(getattr(request, "cwd", ".") or ".")).resolve())
        prompt_text = str(getattr(request, "prompt", ""))
        if (
            bool(getattr(request, "resume_session", False))
            and session_id
            and not force_fresh_benchmark_turn
        ):
            command = [
                "codex",
                "exec",
                "resume",
                "--json",
                "--skip-git-repo-check",
                "-o",
                str(output_path),
                session_id,
                self._prompt_with_inline_schema(prompt_text, sanitized_schema),
            ]
        else:
            command = [
                "codex",
                "exec",
                "--json",
                "--skip-git-repo-check",
                "-s",
                str(self._config.sandbox_mode or "read-only"),
                "-m",
                str(self._config.model),
                "-o",
                str(output_path),
            ]
            repo_root = str(find_repo_root(__file__).resolve())
            if request_cwd != repo_root:
                command.extend(["--add-dir", repo_root])
            command.extend(
                [
                    "-C",
                    request_cwd,
                    self._prompt_with_inline_schema(prompt_text, sanitized_schema),
                ]
            )
        (task_dir / "command.json").write_text(
            json.dumps(
                {
                    "command": command,
                    "cwd": request_cwd,
                    "task_id": getattr(request, "task_id", ""),
                    "task_kind": getattr(request, "task_kind", ""),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        env = dict(os.environ)
        env.setdefault("CODEX_HOME", str(Path(self._config.runtime_root).resolve()))
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=max(1, int(getattr(request, "timeout_seconds", 900) or 900)),
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = str(exc.stdout or "")
            stderr = str(exc.stderr or "")
            events_path.write_text(stdout, encoding="utf-8")
            (task_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
            from dt_builder_backend.interfaces import WorkerResponse

            return WorkerResponse(
                worker=str(getattr(request, "worker", "codex")),
                text="",
                success=False,
                session_id=str(getattr(request, "session_id", "") or "") or None,
                raw_stdout=stdout,
                raw_stderr=stderr,
                metadata={
                    "task_kind": getattr(request, "task_kind", None),
                    "bundle_paths": list(
                        str(item) for item in getattr(request, "bundle_paths", ())
                    ),
                    "bundle_manifest_path": getattr(request, "bundle_manifest_path", None),
                    "transport_status": "timeout",
                    "timeout_seconds": int(
                        getattr(request, "timeout_seconds", 900) or 900
                    ),
                },
            )
        events_path.write_text(str(completed.stdout or ""), encoding="utf-8")
        (task_dir / "stderr.txt").write_text(
            str(completed.stderr or ""), encoding="utf-8"
        )
        resolved_session_id = _parse_codex_events(completed.stdout, session_id)
        if force_fresh_benchmark_turn and session_id:
            resolved_session_id = session_id
        _write_runtime_audit(
            runtime_root=Path(self._config.runtime_root),
            bundle_paths=tuple(str(item) for item in getattr(request, "bundle_paths", ())),
            task_kind=str(getattr(request, "task_kind", "") or ""),
            benchmark_metadata=dict(getattr(request, "metadata", {}) or {}),
            settings_source=self._config.settings_source,
            settings_applied=self._config.settings_applied,
            effective_worker_settings=self._config.effective_worker_settings,
        )
        text = (
            output_path.read_text(encoding="utf-8")
            if output_path.is_file()
            else str(completed.stdout or "")
        )
        success = completed.returncode == 0
        validation_ok, validation_detail = self._validate_text_against_schema(
            text, sanitized_schema
        )
        if success and not validation_ok:
            success = False
        if (
            success
            and bool(getattr(request, "require_session_id_on_success", False))
            and not resolved_session_id
        ):
            success = False
        from dt_builder_backend.interfaces import WorkerResponse

        return WorkerResponse(
            worker=str(getattr(request, "worker", "codex")),
            text=text,
            success=success,
            session_id=resolved_session_id,
            raw_stdout=str(completed.stdout or ""),
            raw_stderr=str(completed.stderr or ""),
            metadata={
                "task_kind": getattr(request, "task_kind", None),
                "bundle_paths": list(
                    str(item) for item in getattr(request, "bundle_paths", ())
                ),
                "bundle_manifest_path": getattr(request, "bundle_manifest_path", None),
                "transport_status": "completed" if success else "codex_exec_failed",
                "returncode": int(completed.returncode),
                "effective_worker_settings": dict(
                    self._config.effective_worker_settings or {}
                ),
                "validation_detail": validation_detail,
            },
        )


def _create_local_codex_runtime(
    *,
    runtime_root: str | None,
    model: str | None,
    reasoning_effort: str | None,
) -> WorkerRuntime:
    bundle_manifest = _bundle_manifest_payload()
    bundle_paths = _bundle_paths_from_manifest(bundle_manifest)
    root_path = (
        Path(runtime_root).resolve()
        if runtime_root
        else _default_runtime_root("codex")
    )
    bundle_manifest_path = str(
        _write_local_bundle_manifest(
            root_path / ".dt_worker" / "bundle_manifest.json"
        ).resolve()
    )
    _seed_codex_runtime_surface(
        bundle_manifest.get("bundle_paths", {}),
        root_path,
        copy_root_children=False,
    )
    _seed_worker_auth_artifacts("codex", root_path)
    settings_report = resolve_worker_settings_report("codex", bundle_paths=bundle_paths)
    effective_settings = dict(settings_report.get("effective_worker_settings", {}) or {})
    client = _LocalCodexWorker(
        _LocalCodexWorkerConfig(
            runtime_root=str(root_path),
            model=str(model or default_codex_cli_model()),
            reasoning_effort=str(reasoning_effort or default_codex_cli_effort()),
            sandbox_mode=str(effective_settings.get("sandbox_mode", "read-only")),
            settings_path=str(settings_report.get("settings_path") or "") or None,
            settings_source=str(settings_report.get("settings_source", "defaults")),
            settings_applied=bool(settings_report.get("settings_applied", False)),
            effective_worker_settings=effective_settings,
        )
    )
    _write_runtime_audit(
        runtime_root=root_path,
        bundle_paths=bundle_paths,
        settings_source=str(settings_report.get("settings_source", "defaults")),
        settings_applied=bool(settings_report.get("settings_applied", False)),
        effective_worker_settings=effective_settings,
    )
    return WorkerRuntime(
        worker_name="codex",
        client=client,
        bundle_paths=bundle_paths,
        bundle_manifest_path=bundle_manifest_path,
        runtime_root=str(root_path),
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
    try:
        module = importlib.import_module("dt_workers")
    except ModuleNotFoundError:
        if normalized == "codex":
            return _create_local_codex_runtime(
                runtime_root=runtime_root,
                model=model,
                reasoning_effort=reasoning_effort,
            )
        raise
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
