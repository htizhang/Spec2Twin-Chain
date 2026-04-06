"""Shared helper utilities for role agent node execution."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from typing import Any, Dict

_REDACT_KEYS = {"api_key", "token", "secret", "password", "authorization"}


def run_async(awaitable: Any) -> Any:
    """Run awaitable from sync code, supporting nested event-loop contexts."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)

    result_holder: Dict[str, Any] = {}
    error_holder: Dict[str, BaseException] = {}

    def _runner() -> None:
        try:
            result_holder["value"] = asyncio.run(awaitable)
        except BaseException as exc:  # pragma: no cover - defensive
            error_holder["error"] = exc

    import threading

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in error_holder:
        raise error_holder["error"]
    return result_holder.get("value")


def prompt_hash(prompt: str) -> str:
    """Stable short hash for prompt journaling."""
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]


def redact_payload(value: Any) -> Any:
    """Redact sensitive fields recursively for safe journaling."""
    if isinstance(value, dict):
        redacted: Dict[str, Any] = {}
        for key, raw in value.items():
            key_str = str(key).lower()
            if any(marker in key_str for marker in _REDACT_KEYS):
                redacted[str(key)] = "***REDACTED***"
            else:
                redacted[str(key)] = redact_payload(raw)
        return redacted
    if isinstance(value, list):
        return [redact_payload(item) for item in value]
    return value


def append_journal(state: Any, entry: Dict[str, Any]) -> None:
    """Append redacted node journal entry with timestamp to stage state."""
    state.llm_journal.append({"ts": time.time(), **redact_payload(entry)})


def extract_json(content: str) -> Dict[str, Any]:
    """Extract first JSON object from possibly mixed text output."""
    raw = (content or "").strip()
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass

    for pattern in (r"```json\s*(\{[\s\S]*?\})\s*```", r"```\s*(\{[\s\S]*?\})\s*```"):
        for match in re.finditer(pattern, raw, flags=re.IGNORECASE):
            try:
                payload = json.loads(match.group(1))
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload

    start = raw.find("{")
    while start != -1:
        depth = 0
        for idx in range(start, len(raw)):
            ch = raw[idx]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    snippet = raw[start : idx + 1]
                    try:
                        payload = json.loads(snippet)
                    except json.JSONDecodeError:
                        break
                    if isinstance(payload, dict):
                        return payload
                    break
        start = raw.find("{", start + 1)

    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if match:
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}
        if isinstance(payload, dict):
            return payload
    return {}


def first_dict(*values: Any) -> Dict[str, Any]:
    """Return first dict payload from candidates."""
    for value in values:
        if isinstance(value, dict):
            return value
    return {}


def first_list(*values: Any) -> list[Any]:
    """Return first list payload from candidates."""
    for value in values:
        if isinstance(value, list):
            return value
    return []


__all__ = [
    "append_journal",
    "extract_json",
    "first_dict",
    "first_list",
    "prompt_hash",
    "redact_payload",
    "run_async",
]
