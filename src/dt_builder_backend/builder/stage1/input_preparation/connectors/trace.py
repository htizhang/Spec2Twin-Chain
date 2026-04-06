"""Trace connectors and lightweight trace analytics."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def _load_trace_records(trace_path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with trace_path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            if isinstance(item, dict):
                records.append(item)
    return records


def _trace_to_block_history(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    block_history: List[Dict[str, Any]] = []
    for idx, record in enumerate(records):
        timestamp = record.get("timestamp")
        if timestamp is None:
            timestamp = record.get("block_timestamp", idx + 1)
        tx_count = (
            record.get("tx_count")
            if record.get("tx_count") is not None
            else record.get("transaction_count", 0)
        )
        block_history.append(
            {
                "tick": idx + 1,
                "block_timestamp": timestamp,
                "tx_count": tx_count,
                "transaction_count": tx_count,
                "size_bytes": record.get("size_bytes"),
                "total_fees": record.get("total_fees", 0.0),
                "total_gas_used": record.get("total_gas_used", 0.0),
            }
        )
    return block_history


def compute_trace_stats(trace_path: Path) -> Dict[str, Any]:
    """Return simple trace statistics for calibration and context."""
    records = _load_trace_records(trace_path)
    stats: Dict[str, Any] = {"block_count": len(records)}
    timestamps: List[float] = []
    for rec in records:
        ts = rec.get("timestamp", rec.get("block_timestamp"))
        if isinstance(ts, (int, float)):
            timestamps.append(float(ts))
    if len(timestamps) >= 2:
        timestamps = sorted(timestamps)
        diffs = [
            timestamps[i + 1] - timestamps[i]
            for i in range(len(timestamps) - 1)
            if timestamps[i + 1] >= timestamps[i]
        ]
        if diffs:
            stats["avg_block_time"] = sum(diffs) / len(diffs)
            diffs_sorted = sorted(diffs)
            p95_idx = max(0, int(round((len(diffs_sorted) - 1) * 0.95)))
            p99_idx = max(0, int(round((len(diffs_sorted) - 1) * 0.99)))
            stats["block_time_p95"] = diffs_sorted[p95_idx]
            stats["block_time_p99"] = diffs_sorted[p99_idx]
    return stats


def count_trace_blocks(trace_path: Path) -> int:
    """Count non-empty JSONL lines."""
    return int(compute_trace_stats(trace_path).get("block_count", 0))
