from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

PUBLIC_ARTIFACTS = (
    "acceptance_checklist",
    "attack_frontier_table",
    "calibrated_parameters",
    "candidate_architecture",
    "detection_oracle_report",
    "fingerprint_report",
    "optimizer_summary",
    "paper_table_adversarial",
    "resolution_assessment",
    "resolution_target",
    "score_report",
    "stability_impact_table",
)
REQUIRED_ATTACK_CLASSES = {
    "mempool_spam",
    "frontrunning_injection",
    "eclipse_network_impairment",
    "selfish_mining_timing",
    "covert_replacement",
}


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_not_object:{path}")
    return payload


def _checklist_passed(checklist: dict[str, Any]) -> bool:
    return checklist.get("status") == "pass" and all(
        bool(item.get("passed")) for item in checklist.get("items", [])
    )


def verify_results(results_dir: str | Path) -> dict[str, Any]:
    root = Path(results_dir).resolve()
    failures: list[str] = []
    payloads: dict[str, dict[str, Any]] = {}
    for name in PUBLIC_ARTIFACTS:
        path = root / f"{name}.json"
        if not path.is_file():
            failures.append(f"missing_public_artifact:{name}")
            continue
        payloads[name] = _read_json(path)
    if failures:
        return {"status": "fail", "failures": failures, "results_dir": str(root)}

    score = payloads["score_report"]
    frontier = payloads["attack_frontier_table"]
    fingerprints = payloads["fingerprint_report"]
    oracle = payloads["detection_oracle_report"]
    checklist = payloads["acceptance_checklist"]
    target = payloads["resolution_target"]
    assessment = payloads["resolution_assessment"]

    objective_values = dict(score.get("objective_values", {}) or {})
    runtime_metrics = dict(score.get("runtime_metrics", {}) or {})
    if set(objective_values) != {"J_fit", "J_stab", "J_cost"}:
        failures.append("missing_objective_values")
    if not score.get("constraints_satisfied"):
        failures.append("constraints_not_satisfied")
    if not frontier.get("rows"):
        failures.append("empty_attack_frontier")
    if set(fingerprints.get("attack_classes", [])) != REQUIRED_ATTACK_CLASSES:
        failures.append("missing_attack_fingerprints")
    if not oracle.get("rows") or not oracle.get("all_detection_consistent"):
        failures.append("oracle_not_consistent")
    if not _checklist_passed(checklist):
        failures.append("acceptance_checklist_failed")
    if float(objective_values.get("J_fit", float("inf"))) > float(target.get("J_fit_max", float("inf"))):
        failures.append("resolution_J_fit_above_target")
    if float(runtime_metrics.get("adversarial_fingerprint_match_rate", 0.0)) < float(
        target.get("fingerprint_match_rate_min", 0.0)
    ):
        failures.append("resolution_fingerprint_match_below_target")
    if assessment.get("target_met") is not True:
        failures.append("resolution_assessment_not_met")

    bad_runtime_residue = [
        *root.rglob("auth.json"),
        *root.rglob("cap_sid"),
        *root.rglob("state_*.sqlite*"),
        *root.rglob("logs_*.sqlite*"),
    ]
    if bad_runtime_residue:
        failures.append("sensitive_runtime_residue_present")

    return {
        "status": "pass" if not failures else "fail",
        "failures": failures,
        "results_dir": str(root),
        "artifact_count": len(PUBLIC_ARTIFACTS),
        "objective_values": objective_values,
        "frontier_rows": len(frontier.get("rows", []) or []),
        "attack_classes": sorted(fingerprints.get("attack_classes", []) or []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify public Part 2.1b adversarial artifacts.")
    parser.add_argument("--results-dir", required=True)
    args = parser.parse_args()
    report = verify_results(args.results_dir)
    if report["status"] != "pass":
        print(json.dumps(report, indent=2, sort_keys=True))
        return 1
    print("part2_1b_adversarial public-artifact verification passed")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
