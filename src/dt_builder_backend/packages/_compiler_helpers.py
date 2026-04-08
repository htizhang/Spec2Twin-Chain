"""Internal compiler helper utilities."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping


def _artifact_with_metadata(artifact: Any, metadata_updates: Mapping[str, Any]) -> Any:
    if artifact is None:
        return None
    payload = artifact.to_dict()
    payload["metadata"] = {
        **dict(payload.get("metadata", {}) or {}),
        **dict(metadata_updates or {}),
    }
    return type(artifact).from_dict(payload)


def _coerce_rule_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str):
        candidate = value.strip()
        return {"rules": [candidate]} if candidate else {}
    if isinstance(value, list):
        rules = [str(item).strip() for item in value if str(item).strip()]
        return {"rules": rules} if rules else {}
    return {}


def _coerce_policy_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str):
        candidate = value.strip()
        return {"summary": candidate} if candidate else {}
    if isinstance(value, list):
        steps = [str(item).strip() for item in value if str(item).strip()]
        return {"steps": steps} if steps else {}
    return {}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 64)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()
