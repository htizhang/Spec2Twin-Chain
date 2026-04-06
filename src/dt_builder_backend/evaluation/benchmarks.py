"""Benchmark helpers built on top of evaluation outputs."""

from __future__ import annotations

from typing import Any, Dict, Mapping


def benchmark_record(
    *,
    profile: str,
    objectives: Mapping[str, Any],
    constraints_satisfied: bool,
    metadata: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Create a normalized benchmark record for persistence/reporting."""
    payload: Dict[str, Any] = {
        "profile": str(profile),
        "objectives": dict(objectives),
        "constraints_satisfied": bool(constraints_satisfied),
    }
    if metadata:
        payload["metadata"] = dict(metadata)
    return payload
