from __future__ import annotations

import json
from pathlib import Path
from typing import Any


REQUIRED_FILES = (
    "request_pack.json",
    "fixture_summary.json",
    "parameter_admission_report.json",
    "component_contract_report.json",
    "congestion_architecture.json",
    "optimizer_summary.json",
    "score_report.json",
    "breakdown_curve_table.json",
    "completion_metadata.json",
)


def extract_part2_congestion_results(run_dir: str | Path) -> dict[str, Any]:
    root = Path(run_dir)
    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        raise FileNotFoundError(f"missing required result files: {', '.join(missing)}")

    fixture_summary = _load(root / "fixture_summary.json")
    optimizer_summary = _load(root / "optimizer_summary.json")
    score_report = _load(root / "score_report.json")
    curve_table = _load(root / "breakdown_curve_table.json")
    completion_metadata = _load(root / "completion_metadata.json")

    return {
        "experiment_id": completion_metadata["experiment_id"],
        "status": completion_metadata["status"],
        "scenario_count": fixture_summary["scenario_count"],
        "scenario_ids": fixture_summary["scenario_ids"],
        "objective_values": score_report["objective_values"],
        "constraints_satisfied": score_report["constraints_satisfied"],
        "guardrails_satisfied": optimizer_summary["guardrails_satisfied"],
        "min_throughput_tps": optimizer_summary["min_throughput_tps"],
        "max_queue_depth_txs": optimizer_summary["max_queue_depth_txs"],
        "breakdown_threshold_tps": optimizer_summary["breakdown_threshold_tps"],
        "scenario_thresholds": curve_table["scenario_thresholds"],
        "table_rows": curve_table["rows"],
    }


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract deterministic Part 2.1a congestion harness results."
    )
    parser.add_argument("run_dir")
    args = parser.parse_args()
    print(json.dumps(extract_part2_congestion_results(args.run_dir), indent=2))
