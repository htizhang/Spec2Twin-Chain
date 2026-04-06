"""Calibration bridge for Stage-1 setup."""

from __future__ import annotations

from typing import Any, Dict, Tuple


def _coerce_positive_int(value: float, default: int) -> int:
    if value <= 0:
        return default
    return int(round(value))


def run_calibration(
    baseline_kpis: Dict[str, Any],
    trace_stats: Dict[str, Any],
    skip_calibration: bool,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Return lightweight heuristic calibration overrides and summary."""
    if skip_calibration:
        return {}, {"status": "skipped"}

    overrides: Dict[str, Any] = {"components": {}}
    summary: Dict[str, Any] = {"status": "heuristic"}

    avg_block_time = trace_stats.get("avg_block_time")
    if isinstance(avg_block_time, (int, float)) and avg_block_time > 0:
        slot_duration = _coerce_positive_int(float(avg_block_time), default=12)
        overrides["components"].setdefault("consensus", {})["slot_duration_sec"] = max(
            1, min(60, slot_duration)
        )
        summary["consensus"] = {
            "method": "heuristic",
            "target_avg_block_time": float(avg_block_time),
            "slot_duration_sec": overrides["components"]["consensus"][
                "slot_duration_sec"
            ],
        }

    throughput = baseline_kpis.get("tx_avg_per_block") or baseline_kpis.get("tps")
    if isinstance(throughput, (int, float)) and float(throughput) > 0:
        max_size = _coerce_positive_int(float(throughput) * 2000.0, default=10000)
        overrides["components"].setdefault("mempool", {})["max_size"] = max(
            1000, max_size
        )
        summary["mempool"] = {
            "method": "heuristic",
            "target_throughput": float(throughput),
            "max_size": overrides["components"]["mempool"]["max_size"],
        }

    if not overrides["components"]:
        return {}, {"status": "no_targets"}
    return overrides, summary
