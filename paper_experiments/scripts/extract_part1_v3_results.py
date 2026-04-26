from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

try:  # pragma: no cover
    from .analysis_metrics import mean
    from .part1_v3_request_builder import DEFAULT_RESULTS_ROOT
    from .part1_matrix import read_json, resolve_repo_path, write_json
except ImportError:  # pragma: no cover
    from analysis_metrics import mean
    from part1_v3_request_builder import DEFAULT_RESULTS_ROOT
    from part1_matrix import read_json, resolve_repo_path, write_json


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _iter_run_roots(results_root: Path) -> Iterable[Path]:
    for phase in ("exploratory", "confirmatory"):
        phase_root = results_root / phase / "runs"
        if not phase_root.exists():
            continue
        for path in sorted(phase_root.glob("*/*/seed_*")):
            if path.is_dir():
                yield path


def _selected_candidate(run_manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    for candidate in list(run_manifest.get("candidates", []) or []):
        if isinstance(candidate, Mapping) and bool(candidate.get("selected", False)):
            return dict(candidate)
    candidates = list(run_manifest.get("candidates", []) or [])
    if candidates and isinstance(candidates[0], Mapping):
        return dict(candidates[0])
    return {}


def _enriched_row(run_root: Path) -> dict[str, Any] | None:
    record_path = run_root / "run_record.json"
    if not record_path.exists():
        return None
    record = read_json(record_path)
    if str(record.get("status", "")) != "completed":
        return None
    plan = read_json(Path(str(record["request_plan_path"]))) if str(record.get("request_plan_path", "")).strip() else {}
    run_manifest = read_json(Path(str(record["build_run_manifest_path"]))) if str(record.get("build_run_manifest_path", "")).strip() else {}
    selected_candidate = _selected_candidate(run_manifest)
    row = dict(record)
    row["attachment_count"] = len(list(plan.get("attachments", []) or []))
    row["selected_skill_names"] = list(run_manifest.get("selected_skills", []) or row.get("selected_skill_names", []) or [])
    row["selected_seed_names"] = list(selected_candidate.get("seed_names", []) or row.get("selected_seed_names", []) or [])
    row["selected_skill_count"] = len(row["selected_skill_names"])
    row["selected_seed_count"] = len(row["selected_seed_names"])
    row["invalid_run"] = int(int(row.get("fit_error_metrics_compared", 0) or 0) <= 0)
    return row


def _aggregate(rows: list[dict[str, Any]], *, phase: str | None = None) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        row_phase = str(row.get("phase", ""))
        if phase is not None and row_phase != phase:
            continue
        key = (row_phase, str(row["tier"]), str(row["config_id"]))
        buckets.setdefault(key, []).append(row)
    aggregated: list[dict[str, Any]] = []
    for (row_phase, tier, config_id), items in sorted(buckets.items()):
        aggregated.append(
            {
                "phase": row_phase,
                "tier": tier,
                "config_id": config_id,
                "n_runs": len(items),
                "mean_blocksim_fit_error": mean(float(item["blocksim_fit_error"]) for item in items if item.get("blocksim_fit_error") is not None),
                "mean_fit_error_metrics_compared": mean(float(item.get("fit_error_metrics_compared", 0) or 0) for item in items),
                "mean_wall_clock_sec": mean(float(item["wall_clock_sec"]) for item in items if item.get("wall_clock_sec") is not None),
                "invalid_run_count": sum(int(item.get("invalid_run", 0) or 0) for item in items),
            }
        )
    return aggregated


def _prompt_audit_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    audit: list[dict[str, Any]] = []
    for row in rows:
        audit.append(
            {
                "phase": row["phase"],
                "config_id": row["config_id"],
                "tier": row["tier"],
                "seed": row["seed"],
                "attachment_count": row["attachment_count"],
                "selected_skill_names": "|".join(str(item) for item in list(row.get("selected_skill_names", []) or [])),
                "selected_seed_names": "|".join(str(item) for item in list(row.get("selected_seed_names", []) or [])),
                "reasoning_effort": row.get("reasoning_effort"),
                "request_plan_path": row.get("request_plan_path"),
                "build_run_manifest_path": row.get("build_run_manifest_path"),
            }
        )
    return audit


def extract_results(results_root: str | Path = DEFAULT_RESULTS_ROOT) -> dict[str, Any]:
    root = resolve_repo_path(results_root)
    rows = [row for row in (_enriched_row(run_root) for run_root in _iter_run_roots(root)) if row is not None]
    rows.sort(key=lambda item: (str(item["phase"]), str(item["config_id"]), str(item["tier"]), int(item["seed"])))
    write_json(root / "sweep_results.json", {"runs": rows})

    summary_by_tier = _aggregate(rows)
    summary_confirmatory = _aggregate(rows, phase="confirmatory")
    prompt_audit = _prompt_audit_rows(rows)
    _write_csv(
        root / "tables" / "summary_by_tier.csv",
        summary_by_tier,
        [
            "phase",
            "tier",
            "config_id",
            "n_runs",
            "mean_blocksim_fit_error",
            "mean_fit_error_metrics_compared",
            "mean_wall_clock_sec",
            "invalid_run_count",
        ],
    )
    _write_csv(
        root / "tables" / "summary_confirmatory.csv",
        summary_confirmatory,
        [
            "phase",
            "tier",
            "config_id",
            "n_runs",
            "mean_blocksim_fit_error",
            "mean_fit_error_metrics_compared",
            "mean_wall_clock_sec",
            "invalid_run_count",
        ],
    )
    _write_csv(
        root / "tables" / "prompt_audit.csv",
        prompt_audit,
        [
            "phase",
            "config_id",
            "tier",
            "seed",
            "attachment_count",
            "selected_skill_names",
            "selected_seed_names",
            "reasoning_effort",
            "request_plan_path",
            "build_run_manifest_path",
        ],
    )
    return {
        "results_root": str(root.resolve()),
        "run_count": len(rows),
        "summary_row_count": len(summary_by_tier),
        "prompt_audit_row_count": len(prompt_audit),
        "sweep_results_path": str((root / "sweep_results.json").resolve()),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Extract Part 1 v3 sweep results from persisted request-native run artifacts.")
    parser.add_argument("--results-root", default=str(DEFAULT_RESULTS_ROOT))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = extract_results(args.results_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
