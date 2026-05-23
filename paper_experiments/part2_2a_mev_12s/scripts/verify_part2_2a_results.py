from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

PUBLIC_FILES: tuple[str, ...] = (
    "acceptance_checklist.json",
    "calibrated_parameters.json",
    "candidate_architecture.json",
    "conflict_resolution_report.json",
    "high_budget_objective_fixed_assessment.json",
    "mev_boost_comparison.json",
    "optimizer_summary.json",
    "paper_table_mev_12s.json",
    "resolution_target.json",
    "score_report.json",
)


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_not_object:{path}")
    return payload


def verify_results(results_dir: str | Path) -> dict[str, Any]:
    root = Path(results_dir)
    failures: list[str] = []
    missing = [name for name in PUBLIC_FILES if not (root / name).is_file()]
    if missing:
        failures.extend(f"missing_public_artifact:{name}" for name in missing)
        return {"status": "fail", "results_dir": str(root), "failures": failures}

    score = _read_json(root / "score_report.json")
    conflict = _read_json(root / "conflict_resolution_report.json")
    table = _read_json(root / "paper_table_mev_12s.json")
    checklist = _read_json(root / "acceptance_checklist.json")
    target = _read_json(root / "resolution_target.json")
    comparison = _read_json(root / "mev_boost_comparison.json")

    objectives = dict(score.get("objective_values", {}) or {})
    metrics = dict(score.get("runtime_metrics", {}) or {})
    if set(objectives) != {"J_fit", "J_stab", "J_cost"}:
        failures.append("missing_objective_values")
    if not bool(score.get("constraints_satisfied", False)):
        failures.append("constraints_not_satisfied")
    if not bool(metrics.get("mev_valid_block", False)):
        failures.append("invalid_block")
    if float(metrics.get("mev_wall_clock_ms", float("inf"))) > float(target.get("wall_clock_ms_max", 12000.0)):
        failures.append("wall_clock_above_target")
    if int(metrics.get("mev_invalid_conflict_count", 1)) > int(target.get("invalid_conflict_count_max", 0)):
        failures.append("invalid_conflicts_present")
    if float(metrics.get("mev_reward_delta", 0.0)) <= float(target.get("reward_delta_eth_min", 0.0)):
        failures.append("reward_delta_below_target")
    if not list(conflict.get("selected_bundle_ids", []) or []):
        failures.append("no_selected_bundles")
    if not bool(conflict.get("valid_block", False)):
        failures.append("conflict_report_invalid_block")
    rows = table.get("rows")
    if not isinstance(rows, list) or not rows:
        failures.append("missing_paper_table_rows")
    if any(isinstance(value, bool) and not value for value in checklist.values()):
        failures.append("acceptance_checklist_failed")
    if float(comparison.get("capture_rate", 0.0)) < float(target.get("mev_capture_rate_min", 0.0)):
        failures.append("capture_rate_below_target")

    report = {
        "status": "pass" if not failures else "fail",
        "results_dir": str(root.resolve()),
        "failures": failures,
        "artifact_count": len(PUBLIC_FILES),
        "objective_values": objectives,
        "runtime_metrics": metrics,
        "selected_bundle_ids": list(conflict.get("selected_bundle_ids", []) or []),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify public Part 2.2a MEV/PBS artifacts.")
    parser.add_argument("--results-dir", required=True)
    args = parser.parse_args()
    report = verify_results(args.results_dir)
    print("part2_2a_mev_12s public-artifact verification " + ("passed" if report["status"] == "pass" else "failed"))
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if report["status"] == "pass" else 1)


if __name__ == "__main__":
    main()
