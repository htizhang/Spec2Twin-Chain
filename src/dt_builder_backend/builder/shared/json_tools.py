"""JSON extraction helpers shared by builder workflows."""

from __future__ import annotations

import json
import re
from typing import Any, Dict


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


__all__ = ["extract_json"]
