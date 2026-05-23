from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

PUBLIC_FILES = (
    "acceptance_checklist.json",
    "breakdown_curve_table.json",
    "calibrated_parameters.json",
    "candidate_architecture.json",
    "high_budget_v2_assessment.json",
    "optimizer_summary.json",
    "paper_table_congestion.json",
    "score_report.json",
)
REQUIRED_PARAMS = {
    "congestion_traffic_rate_multiplier",
    "congestion_queue_threshold",
    "congestion_backpressure_coeff",
    "congestion_elasticity_exponent",
    "congestion_latency_sensitivity",
}
REQUIRED_COMPONENTS = {"load_profile", "queue", "backpressure", "telemetry"}


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return payload


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _checklist_passed(checklist: dict[str, Any]) -> bool:
    if checklist.get("status") == "pass":
        return all(bool(item.get("passed")) for item in checklist.get("items", []))
    return False


def verify_results(results_dir: str | Path) -> dict[str, Any]:
    root = Path(results_dir).resolve()
    _require(root.is_dir(), f"results directory missing: {root}")
    for filename in PUBLIC_FILES:
        _require((root / filename).is_file(), f"missing public artifact: {filename}")

    architecture = _read_json(root / "candidate_architecture.json")
    calibrated = _read_json(root / "calibrated_parameters.json")
    optimizer = _read_json(root / "optimizer_summary.json")
    score = _read_json(root / "score_report.json")
    curve = _read_json(root / "breakdown_curve_table.json")
    table = _read_json(root / "paper_table_congestion.json")
    checklist = _read_json(root / "acceptance_checklist.json")
    assessment = _read_json(root / "high_budget_v2_assessment.json")

    _require(
        REQUIRED_COMPONENTS.issubset(set(dict(architecture.get("components", {})))),
        "architecture missing congestion components",
    )
    _require(
        REQUIRED_PARAMS.issubset(set(dict(calibrated.get("parameter_bounds", {})))),
        "parameter surface missing congestion parameters",
    )
    _require(
        set(dict(score.get("objective_values", {}))) == {"J_fit", "J_stab", "J_cost"},
        "objective vector mismatch",
    )
    _require(score.get("constraints_satisfied") is True, "guardrails not satisfied")
    _require(bool(curve.get("rows")), "breakdown curve rows missing")
    _require(bool(curve.get("scenario_thresholds")), "scenario thresholds missing")
    _require(bool(table.get("rows")), "paper table rows missing")
    _require(_checklist_passed(checklist), "acceptance checklist failed")
    _require(int(optimizer.get("evaluations_used", 0)) > 0, "optimizer evaluations missing")
    _require(bool(assessment.get("decision")), "assessment decision missing")

    return {
        "status": "pass",
        "results_dir": str(root),
        "objective_values": score.get("objective_values", {}),
        "artifact_count": len(PUBLIC_FILES),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify public Part 2.1a congestion artifacts.")
    parser.add_argument("--results-dir", required=True)
    args = parser.parse_args(argv)
    report = verify_results(args.results_dir)
    print("part2_1a_congestion public-artifact verification passed")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
