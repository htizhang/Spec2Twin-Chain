from __future__ import annotations

import json
from pathlib import Path
from typing import Any


REQUIRED_FILES = (
    "request_pack.json",
    "fixture_summary.json",
    "parameter_admission_report.json",
    "component_contract_report.json",
    "mev_policy_architecture.json",
    "optimizer_summary.json",
    "score_report.json",
    "completion_metadata.json",
)


def extract_part2_mev_results(run_dir: str | Path) -> dict[str, Any]:
    root = Path(run_dir)
    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        raise FileNotFoundError(f"missing required result files: {', '.join(missing)}")

    optimizer_summary = json.loads((root / "optimizer_summary.json").read_text(encoding="utf-8"))
    score_report = json.loads((root / "score_report.json").read_text(encoding="utf-8"))
    completion_metadata = json.loads((root / "completion_metadata.json").read_text(encoding="utf-8"))
    fixture_summary = json.loads((root / "fixture_summary.json").read_text(encoding="utf-8"))

    return {
        "slot_id": fixture_summary["slot_id"],
        "status": completion_metadata["status"],
        "selected_bundle_ids": optimizer_summary["selected_bundle_ids"],
        "reward_delta_eth": optimizer_summary["reward_delta_eth"],
        "valid_block": optimizer_summary["valid_block"],
        "objective_values": score_report["objective_values"],
        "constraints_satisfied": score_report["constraints_satisfied"],
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Extract deterministic Part 2 MEV/PBS harness results.")
    parser.add_argument("run_dir")
    args = parser.parse_args()
    print(json.dumps(extract_part2_mev_results(args.run_dir), indent=2))
