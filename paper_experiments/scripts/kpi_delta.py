from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

try:  # pragma: no cover
    from .part1_matrix import read_json, write_json
except ImportError:  # pragma: no cover
    from part1_matrix import read_json, write_json


def _load_dt_kpis(path: Path) -> dict[str, Any]:
    payload = read_json(path)
    if "dt_kpis" in payload and isinstance(payload["dt_kpis"], Mapping):
        return dict(payload["dt_kpis"])
    return dict(payload)


def compute_kpi_delta(
    dt_kpis_path: str | Path,
    baseline_kpis_path: str | Path,
    output_path: str | Path,
) -> Path:
    dt_kpis = _load_dt_kpis(Path(dt_kpis_path))
    baseline_kpis = read_json(baseline_kpis_path)
    per_kpi: dict[str, Any] = {}
    worst: list[dict[str, Any]] = []
    for key, baseline in sorted(baseline_kpis.items()):
        if not isinstance(baseline, (int, float)):
            continue
        observed = dt_kpis.get(key)
        if not isinstance(observed, (int, float)):
            continue
        absolute_delta = float(observed) - float(baseline)
        relative_delta = (
            absolute_delta / float(baseline)
            if float(baseline) != 0.0
            else None
        )
        payload = {
            "baseline": float(baseline),
            "observed": float(observed),
            "absolute_delta": absolute_delta,
            "relative_delta": relative_delta,
            "direction": (
                "over"
                if absolute_delta > 0
                else "under"
                if absolute_delta < 0
                else "match"
            ),
        }
        per_kpi[key] = payload
        worst.append(
            {
                "metric": key,
                "absolute_relative_delta": abs(relative_delta)
                if relative_delta is not None
                else abs(absolute_delta),
                **payload,
            }
        )
    worst.sort(key=lambda item: (-float(item["absolute_relative_delta"]), item["metric"]))
    summary = {
        "per_kpi": per_kpi,
        "worst_kpis": worst[:5],
        "compared_count": len(per_kpi),
    }
    return write_json(output_path, summary)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compute per-KPI delta feedback for Part 1 v3.")
    parser.add_argument("--dt-kpis", required=True)
    parser.add_argument("--baseline-kpis", required=True)
    parser.add_argument("--output", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    path = compute_kpi_delta(args.dt_kpis, args.baseline_kpis, args.output)
    print(json.dumps({"output": str(Path(path).resolve())}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
