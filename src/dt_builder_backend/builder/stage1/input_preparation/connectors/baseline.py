"""Baseline KPI connectors built from explicit payloads or traces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.runtime.metrics.block_metrics import (
    compute_block_stats,
    normalize_kpi_keys,
)

from .trace import _load_trace_records, _trace_to_block_history


def _read_baseline_file(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    if path is None or not path.exists():
        return None
    with path.open("r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("Baseline KPI file must contain a JSON object.")
    return payload


def compute_baseline_kpis(inputs: InputBundle) -> Dict[str, Any]:
    """Compute normalized baseline KPIs from explicit file or trace."""
    explicit = _read_baseline_file(
        Path(inputs.baseline_kpis_path) if inputs.baseline_kpis_path else None
    )
    if explicit is not None:
        return normalize_kpi_keys(explicit)

    trace_records = _load_trace_records(Path(inputs.trace_path))
    block_history = _trace_to_block_history(trace_records)
    stats = compute_block_stats(block_history)
    return normalize_kpi_keys(stats)


def infer_duration_ticks(
    inputs: InputBundle,
    trace_block_count: int,
    spec_sim_time: Optional[int],
    requirements: Dict[str, Any],
) -> int:
    """Infer duration ticks from user intent and available inputs."""
    duration = inputs.duration
    if isinstance(duration, int):
        if duration <= 0:
            raise ValueError("duration must be positive.")
        return duration
    if isinstance(duration, str) and duration.strip().lower() != "auto":
        parsed = int(duration)
        if parsed <= 0:
            raise ValueError("duration must be positive.")
        return parsed

    req_ticks = requirements.get("max_ticks")
    if isinstance(req_ticks, int) and req_ticks > 0:
        return req_ticks
    if isinstance(spec_sim_time, int) and spec_sim_time > 0:
        return spec_sim_time
    if trace_block_count > 0:
        return trace_block_count
    return 100
