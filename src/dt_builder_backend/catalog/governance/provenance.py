"""Provenance helpers for config export metadata."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict


def _sort_jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sort_jsonable(val) for key, val in sorted(value.items())}
    if isinstance(value, list):
        return [_sort_jsonable(item) for item in value]
    return value


def compute_config_hash(config: Dict[str, Any]) -> str:
    """Compute deterministic SHA-256 hash for a config payload."""
    normalized = _sort_jsonable(config)
    payload = json.dumps(normalized, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def compute_payload_hash(payload: Any) -> str:
    """Compute deterministic SHA-256 hash for any JSON-serializable payload."""
    normalized = _sort_jsonable(payload)
    serialized = json.dumps(normalized, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def build_pack_provenance(
    *,
    payload: Dict[str, Any],
    source_path: str,
    artifact_type: str,
    artifact_version: str,
    compatibility_window: Dict[str, str] | None = None,
) -> Dict[str, Any]:
    """Build deterministic provenance block for catalog artifacts."""
    return {
        "artifact_type": str(artifact_type),
        "artifact_version": str(artifact_version),
        "source_path": str(source_path),
        "hash_algorithm": "sha256",
        "payload_hash": compute_payload_hash(payload),
        "canonicalization": "sorted_json_compact",
        "compatibility_window": dict(compatibility_window or {}),
    }


def build_config_metadata(config: Dict[str, Any], spec_version: str) -> Dict[str, Any]:
    """Build export metadata block with hash and timestamp."""
    return {
        "config_hash": compute_config_hash(config),
        "config_hash_algorithm": "sha256",
        "canonicalization": "sorted_json_compact",
        "spec_version": spec_version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
