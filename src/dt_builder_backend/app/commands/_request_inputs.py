"""Shared request-native command input helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from dt_builder_backend.builder.stage1.input_parser import load_manifest_payload


@dataclass(frozen=True)
class RequestModeInputs:
    """Resolved command inputs for request-native intake."""

    enabled: bool
    request_text: str = ""
    attachments: tuple[str, ...] = field(default_factory=tuple)
    manifest_path: str | None = None
    manifest_payload: dict[str, Any] = field(default_factory=dict)


def load_command_manifest(path: str | None) -> dict[str, Any]:
    """Load command manifest through the shared manifest loader."""
    payload = load_manifest_payload(path)
    return dict(payload)


def _flatten_manifest_paths(raw_sources: Any, root: Path) -> list[str]:
    if raw_sources is None:
        return []
    if isinstance(raw_sources, Mapping):
        raw_items: Sequence[Any] = [raw_sources]
    elif isinstance(raw_sources, Sequence) and not isinstance(
        raw_sources, (str, bytes)
    ):
        raw_items = list(raw_sources)
    else:
        raw_items = [raw_sources]

    attachments: list[str] = []
    for item in raw_items:
        if isinstance(item, Mapping):
            raw_value = (
                item.get("path")
                or item.get("file")
                or item.get("filepath")
                or item.get("source")
            )
        else:
            raw_value = item
        if not raw_value:
            continue
        candidate = Path(str(raw_value).strip())
        resolved = (
            candidate if candidate.is_absolute() else (root / candidate).resolve()
        )
        attachments.append(str(resolved))
    return attachments


def resolve_request_mode_inputs(args: Any) -> RequestModeInputs:
    """Resolve whether the command should use request-native intake."""
    manifest_path = getattr(args, "input", None)
    manifest = load_command_manifest(manifest_path)
    root = Path(manifest_path).resolve().parent if manifest_path else Path.cwd()

    request_text = (
        str(getattr(args, "request", "") or "").strip()
        or str(manifest.get("request", "") or "").strip()
        or str(manifest.get("prompt", "") or "").strip()
        or str(manifest.get("description", "") or "").strip()
    )

    attachments: list[str] = []
    for raw_item in getattr(args, "attachment", []) or []:
        if raw_item:
            attachments.append(str(Path(str(raw_item)).expanduser()))
    for key in ("attachments", "sources", "source_paths"):
        attachments.extend(_flatten_manifest_paths(manifest.get(key), root))

    deduped: list[str] = []
    seen: set[str] = set()
    for item in attachments:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)

    if request_text:
        return RequestModeInputs(
            enabled=True,
            request_text=request_text,
            attachments=tuple(deduped),
            manifest_path=manifest_path,
            manifest_payload=manifest,
        )
    if deduped:
        return RequestModeInputs(
            enabled=True,
            request_text="",
            attachments=tuple(deduped),
            manifest_path=manifest_path,
            manifest_payload=manifest,
        )
    return RequestModeInputs(
        enabled=False,
        manifest_path=manifest_path,
        manifest_payload=manifest,
    )


__all__ = ["RequestModeInputs", "load_command_manifest", "resolve_request_mode_inputs"]
