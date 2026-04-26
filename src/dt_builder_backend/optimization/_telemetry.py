"""Shared JSONL telemetry helpers for Phase 1 bench instrumentation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Iterable

AUTO_BENCH_OUTPUT = "__AUTO__"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_bench_output_root(
    bench_output: str | None,
    *,
    default_root: str | Path,
) -> Path | None:
    if bench_output is None:
        return None
    raw = str(bench_output).strip()
    root = (
        Path(default_root).resolve() / "bench"
        if raw in {"", AUTO_BENCH_OUTPUT}
        else Path(raw).resolve()
    )
    root.mkdir(parents=True, exist_ok=True)
    return root


@dataclass(frozen=True)
class TelemetryWriter:
    root: Path
    path: Path

    def emit(self, kind: str, **payload: Any) -> Path:
        event = {
            "kind": str(kind),
            "timestamp_utc": utc_now_iso(),
            **dict(payload),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, sort_keys=True, default=str) + "\n")
        return self.path


def create_telemetry_writer(
    bench_output: str | None,
    *,
    default_root: str | Path,
) -> TelemetryWriter | None:
    root = resolve_bench_output_root(bench_output, default_root=default_root)
    if root is None:
        return None
    return TelemetryWriter(root=root, path=root / "telemetry.jsonl")


def load_telemetry_events(path_or_root: str | Path) -> list[dict[str, Any]]:
    candidate = Path(path_or_root).resolve()
    path = candidate / "telemetry.jsonl" if candidate.is_dir() else candidate
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        payload = json.loads(text)
        if isinstance(payload, dict):
            events.append(payload)
    return events


def summarize_telemetry_events(
    events: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    materialized = list(events)
    counts: dict[str, int] = {}
    compile_cache_events: list[dict[str, Any]] = []
    warm_start_events: list[dict[str, Any]] = []
    for event in materialized:
        payload = dict(event)
        kind = str(payload.get("kind", "")).strip() or "unknown"
        counts[kind] = counts.get(kind, 0) + 1
        if kind == "compile_cache_summary":
            compile_cache_events.append(payload)
        elif kind == "warm_start_summary":
            warm_start_events.append(payload)
    summary = {
        "event_count": len(materialized),
        "kinds": dict(sorted(counts.items())),
    }
    if compile_cache_events:
        summary["compile_cache"] = {
            "events": len(compile_cache_events),
            "hits": sum(1 for item in compile_cache_events if bool(item.get("hit"))),
            "misses": sum(
                1 for item in compile_cache_events if not bool(item.get("hit"))
            ),
            "clears": sum(
                1 for item in compile_cache_events if bool(item.get("cleared"))
            ),
            "scopes": sorted(
                {
                    str(item.get("scope", "")).strip()
                    for item in compile_cache_events
                    if str(item.get("scope", "")).strip()
                }
            ),
        }
    if warm_start_events:
        fractions = [
            float(item.get("fraction"))
            for item in warm_start_events
            if isinstance(item.get("fraction"), (int, float))
        ]
        summary["warm_start"] = {
            "events": len(warm_start_events),
            "max_fraction": max(fractions) if fractions else 0.0,
            "total_requested_seed_count": sum(
                int(item.get("requested_seed_count", 0) or 0)
                for item in warm_start_events
            ),
            "total_applied_seed_count": sum(
                int(item.get("applied_seed_count", 0) or 0)
                for item in warm_start_events
            ),
            "sources": sorted(
                {
                    str(item.get("source", "")).strip()
                    for item in warm_start_events
                    if str(item.get("source", "")).strip()
                }
            ),
        }
    return summary


__all__ = [
    "AUTO_BENCH_OUTPUT",
    "TelemetryWriter",
    "create_telemetry_writer",
    "load_telemetry_events",
    "resolve_bench_output_root",
    "summarize_telemetry_events",
    "utc_now_iso",
]
