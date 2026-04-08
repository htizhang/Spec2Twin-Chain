"""Internal evaluation-normalization helper utilities."""

from __future__ import annotations

import re
from typing import Any, Mapping

_ACTION_PREFIXES = (
    "design",
    "evaluate",
    "evaluate_the",
    "maximize",
    "minimize",
    "optimize",
    "target",
)

def _slug(text: Any) -> str:
    raw = str(text or "").strip().lower()
    raw = re.sub(r"[^a-z0-9_.\s-]+", "_", raw)
    raw = raw.replace(".", "_").replace("-", "_")
    raw = re.sub(r"\s+", "_", raw)
    raw = re.sub(r"_+", "_", raw).strip("_")
    while True:
        removed = False
        for prefix in _ACTION_PREFIXES:
            token = f"{prefix}_"
            if raw.startswith(token):
                raw = raw[len(token) :].strip("_")
                removed = True
        if not removed:
            break
    return raw
def _normalize_direction(value: Any, *, objective_name: str) -> str:
    text = str(value or "").strip().lower()
    if text in {"min", "minimize", "minimise", "minimization"}:
        return "min"
    if text in {"max", "maximize", "maximise", "maximization"}:
        return "max"
    return (
        "min"
        if objective_name == "blocksim_fit_error" or objective_name.endswith("_error")
        else "max"
    )

def _weight_from_value(value: Any) -> float:
    if isinstance(value, Mapping):
        raw_weight = value.get("weight", 1.0)
    else:
        raw_weight = value
    try:
        return float(raw_weight)
    except (TypeError, ValueError):
        return 1.0
