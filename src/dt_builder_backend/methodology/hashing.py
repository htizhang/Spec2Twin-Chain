"""Stable canonical hashing helpers for methodology runtime payloads."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def stable_hash(payload: Any) -> str:
    """Return the canonical JSON SHA-256 used by methodology runtime signals."""
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


__all__ = ["stable_hash"]
