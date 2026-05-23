from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

PUBLIC_FILES: tuple[str, ...] = (
    "acceptance_checklist.json",
    "calibrated_parameters.json",
    "candidate_architecture.json",
    "inclusion_comparison_report.json",
    "inner_optimization_frontier.json",
    "optimizer_summary.json",
    "paper_table_inclusion.json",
    "paper_table_inclusion.txt",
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
    comparison = _read_json(root / "inclusion_comparison_report.json")
    table = _read_json(root / "paper_table_inclusion.json")
    checklist = _read_json(root / "acceptance_checklist.json")
    target = _read_json(root / "resolution_target.json")
    frontier = _read_json(root / "inner_optimization_frontier.json")
    objectives = dict(score.get("objective_values", {}) or {})
    metrics = dict(score.get("runtime_metrics", {}) or {})

    if set(objectives) != {"J_fit", "J_stab", "J_cost"}:
        failures.append("missing_objective_values")
    if not bool(score.get("constraints_satisfied", False)):
        failures.append("constraints_not_satisfied")
    if float(metrics.get("min_inclusion_prob_at_horizon", 0.0)) < float(target.get("min_inclusion_prob_at_horizon", 0.8)):
        failures.append("min_inclusion_prob_below_target")
    if float(metrics.get("target_horizon_satisfied_rate", 0.0)) < float(target.get("target_horizon_satisfied_rate", 1.0)):
        failures.append("target_horizon_rate_below_target")
    if int(metrics.get("replacement_invalid_count_total", 1)) > int(target.get("replacement_invalid_count_total", 0)):
        failures.append("invalid_replacements_present")
    if float(metrics.get("optimized_fee_paid_gwei", float("inf"))) >= float(
        metrics.get("conservative_baseline_fee_paid_gwei", 0.0)
    ):
        failures.append("optimized_fee_not_below_conservative")
    if float(metrics.get("optimized_overpayment_gwei", float("inf"))) >= float(
        metrics.get("conservative_baseline_overpayment_gwei", 0.0)
    ):
        failures.append("optimized_overpayment_not_below_conservative")
    rows = table.get("rows")
    if not isinstance(rows, list) or len(rows) < 3:
        failures.append("missing_paper_table_rows")
    if not list(comparison.get("optimized_scenarios", []) or []):
        failures.append("missing_scenario_rows")
    if any(isinstance(value, bool) and not value for value in checklist.values()):
        failures.append("acceptance_checklist_failed")
    if int(frontier.get("archive_member_count", 0)) < int(frontier.get("unique_objective_point_count", 0)):
        failures.append("frontier_counts_inconsistent")
    if int(frontier.get("unique_objective_point_count", 0)) <= 0:
        failures.append("frontier_empty")

    report = {
        "status": "pass" if not failures else "fail",
        "results_dir": str(root.resolve()),
        "failures": failures,
        "artifact_count": len(PUBLIC_FILES),
        "objective_values": objectives,
        "runtime_metrics": metrics,
        "scenario_count": len(comparison.get("optimized_scenarios", []) or []),
        "frontier_unique_points": frontier.get("unique_objective_point_count"),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify public Part 2.2b inclusion artifacts.")
    parser.add_argument("--results-dir", required=True)
    args = parser.parse_args()
    report = verify_results(args.results_dir)
    print("part2_2b_inclusion public-artifact verification " + ("passed" if report["status"] == "pass" else "failed"))
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if report["status"] == "pass" else 1)


if __name__ == "__main__":
    main()
