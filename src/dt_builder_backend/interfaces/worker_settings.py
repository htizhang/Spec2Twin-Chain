"""Worker settings helpers shared across engine and worker layers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Sequence

from dt_builder_backend._paths import app_bundle_layout

DEFAULT_CODEX_CLI_SETTINGS = {
    "approval_mode": "never",
    "sandbox_mode": "read-only",
    "project_doc_max_bytes": 0,
    "model_reasoning_effort": "xhigh",
}
DEFAULT_CLAUDE_CLI_SETTINGS = {
    "permission_mode": "acceptEdits",
    "setting_sources": "local",
    "output_format": "json",
}

_WORKER_SETTING_ENV_OVERRIDES = {
    "codex": {
        "approval_mode": ("DT_ENGINE_CODEX_APPROVAL_MODE",),
        "sandbox_mode": ("DT_ENGINE_CODEX_SANDBOX_MODE",),
        "project_doc_max_bytes": ("DT_ENGINE_CODEX_PROJECT_DOC_MAX_BYTES",),
        "model_reasoning_effort": (
            "DT_ENGINE_CODEX_EFFORT",
            "DT_ENGINE_CODEX_REASONING_EFFORT",
        ),
    },
    "claude": {
        "permission_mode": ("DT_ENGINE_CLAUDE_PERMISSION_MODE",),
        "setting_sources": ("DT_ENGINE_CLAUDE_SETTING_SOURCES",),
        "output_format": ("DT_ENGINE_CLAUDE_OUTPUT_FORMAT",),
    },
}
_WORKER_SETTINGS_PATH_ENV = {
    "claude": ("DT_ENGINE_CLAUDE_SETTINGS_PATH",),
}
_APP_BUNDLE_DIR_NAMES = {"root", "skills", "settings", "policies", "manifests"}


def _infer_bundle_layout(bundle_paths: Sequence[str]) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    root_candidates: list[Path] = []
    for raw_path in bundle_paths:
        text = str(raw_path).strip()
        if not text:
            continue
        path = Path(text).resolve()
        if not path.exists():
            continue
        if all(
            (path / child).exists()
            for child in ("skills", "settings", "policies", "manifests")
        ):
            resolved["root"] = path
            root_candidates.append(path)
            continue
        name = path.name.strip().lower()
        if name in _APP_BUNDLE_DIR_NAMES:
            resolved[name] = path
            root_candidates.append(path.parent if name != "root" else path)
    root = resolved.get("root")
    if root is None and root_candidates:
        for candidate in root_candidates:
            if (candidate / "settings").exists():
                root = candidate
                break
        if root is None:
            root = root_candidates[0]
    if root is not None:
        resolved["root"] = root
        for child in ("skills", "settings", "policies", "manifests"):
            resolved.setdefault(child, root / child)
    return resolved


def bundled_worker_settings_path(
    worker_name: str,
    workspace_root: str | Path | None = None,
    bundle_paths: Sequence[str] | None = None,
) -> Path | None:
    """Return the worker settings file from a delivered bundle or the repo bundle."""
    normalized = str(worker_name or "").strip().lower()
    if not normalized:
        return None
    if bundle_paths:
        settings_root = _infer_bundle_layout(bundle_paths).get("settings")
        if settings_root is not None:
            candidate = settings_root / f"{normalized}.json"
            if candidate.is_file():
                return candidate.resolve()
    candidate = (
        app_bundle_layout(workspace_root or __file__)["settings"] / f"{normalized}.json"
    )
    if candidate.is_file():
        return candidate.resolve()
    return None


def _coerce_worker_setting(value: Any, *, default_value: Any) -> Any:
    if value in (None, ""):
        return default_value
    if isinstance(default_value, bool):
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(default_value, int) and not isinstance(default_value, bool):
        try:
            return int(value)
        except (TypeError, ValueError):
            return int(default_value)
    return str(value)


def _load_worker_settings_payload(settings_path: Path | None) -> dict[str, Any]:
    if settings_path is None or not settings_path.is_file():
        return {}
    try:
        payload = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return dict(payload if isinstance(payload, dict) else {})


def _defaults_for_worker(worker_name: str) -> dict[str, Any]:
    normalized = str(worker_name or "").strip().lower()
    if normalized == "claude":
        return dict(DEFAULT_CLAUDE_CLI_SETTINGS)
    return dict(DEFAULT_CODEX_CLI_SETTINGS)


def resolve_worker_settings_report(
    worker_name: str,
    *,
    settings_path: str | Path | None = None,
    workspace_root: str | Path | None = None,
    bundle_paths: Sequence[str] | None = None,
    explicit_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve effective worker settings with runtime/env/bundle/default precedence."""
    normalized = str(worker_name or "").strip().lower() or "codex"
    defaults = _defaults_for_worker(normalized)
    env_settings_path = next(
        (
            Path(value).resolve()
            for env_name in _WORKER_SETTINGS_PATH_ENV.get(normalized, ())
            if (value := os.getenv(env_name, "").strip())
        ),
        None,
    )
    active_settings_path = (
        Path(settings_path).resolve()
        if settings_path
        else (
            env_settings_path
            if env_settings_path is not None
            else bundled_worker_settings_path(
                normalized,
                workspace_root=workspace_root,
                bundle_paths=bundle_paths,
            )
        )
    )
    bundle_payload = _load_worker_settings_payload(active_settings_path)
    effective = dict(defaults)
    field_sources = {key: "defaults" for key in defaults}
    if bundle_payload:
        for key, default_value in defaults.items():
            if key not in bundle_payload:
                continue
            effective[key] = _coerce_worker_setting(
                bundle_payload[key],
                default_value=default_value,
            )
            field_sources[key] = "bundle"
    for key, env_names in _WORKER_SETTING_ENV_OVERRIDES.get(normalized, {}).items():
        default_value = defaults[key]
        for env_name in env_names:
            value = os.getenv(env_name, "").strip()
            if not value:
                continue
            effective[key] = _coerce_worker_setting(value, default_value=default_value)
            field_sources[key] = f"env:{env_name}"
            break
    for key, value in dict(explicit_overrides or {}).items():
        if key not in defaults or value is None:
            continue
        effective[key] = _coerce_worker_setting(value, default_value=defaults[key])
        field_sources[key] = "runtime"
    if settings_path:
        settings_path_source = "runtime"
    elif env_settings_path is not None:
        settings_path_source = "env"
    elif active_settings_path is not None:
        settings_path_source = "bundle"
    else:
        settings_path_source = "defaults"
    if (
        any(source == "runtime" for source in field_sources.values())
        or settings_path_source == "runtime"
    ):
        settings_source = "runtime"
    elif (
        any(source.startswith("env:") for source in field_sources.values())
        or settings_path_source == "env"
    ):
        settings_source = "env"
    elif (
        any(source == "bundle" for source in field_sources.values())
        or settings_path_source == "bundle"
    ):
        settings_source = "bundle"
    else:
        settings_source = "defaults"
    return {
        "settings_path": str(active_settings_path) if active_settings_path else None,
        "settings_source": settings_source,
        "settings_applied": (
            any(source != "defaults" for source in field_sources.values())
            or settings_path_source != "defaults"
        ),
        "effective_worker_settings": effective,
        "settings_field_sources": field_sources,
    }


__all__ = [
    "DEFAULT_CLAUDE_CLI_SETTINGS",
    "DEFAULT_CODEX_CLI_SETTINGS",
    "bundled_worker_settings_path",
    "resolve_worker_settings_report",
]
