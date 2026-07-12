"""Verify the compact or full Part 2.3 result bundle."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

COMPACT_ARTIFACTS = (
    "score_report.json",
    "paper_table_mempool_inclusion_policy_update.json",
)
RAW_ARTIFACTS = (
    "run_manifest.json",
    "paired_comparisons.json",
    "acceptance_checklist.json",
    "review_log.jsonl",
    "seed_policy_results.jsonl",
)
EXPECTED_POLICIES = {
    "never_update",
    "rule_based_gsmp_selective",
    "always_update",
    "llm_gsmp_selective",
}
EXPECTED_COMPARATORS = EXPECTED_POLICIES - {"llm_gsmp_selective"}
EXPECTED_LOCKED_SEEDS = [307, 311, 313, 317, 331, 337, 347, 349]
EXPECTED_LLM_ACTION_COUNTS = {
    "keep": 367,
    "fast_update": 16,
    "full_update": 1,
}


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected object in {path}")
    return payload


def _check_compact_bundle(
    score: dict[str, Any],
    table: dict[str, Any],
    failures: list[str],
) -> None:
    policy_scores = score.get("policy_scores", {})
    if not isinstance(policy_scores, dict) or set(policy_scores) != EXPECTED_POLICIES:
        failures.append("policy_set_mismatch")
        return

    if score.get("llm_mode") != "codex":
        failures.append("reported_run_not_codex")
    claim_boundary = str(score.get("claim_boundary", ""))
    if "no universal GSMP optimality" not in claim_boundary:
        failures.append("claim_boundary_missing")

    protocol = score.get("protocol_evidence", {})
    if not isinstance(protocol, dict):
        failures.append("protocol_evidence_missing")
        protocol = {}
    if protocol.get("locked_test_seeds") != EXPECTED_LOCKED_SEEDS:
        failures.append("locked_test_seed_mismatch")
    if protocol.get("reviews_per_seed") != 48:
        failures.append("reviews_per_seed_mismatch")
    if protocol.get("llm_review_count") != 384:
        failures.append("llm_review_count_mismatch")
    for key in (
        "common_random_numbers_verified",
        "daily_review_supersedes_hourly",
        "real_worker_invoked_at_every_llm_review",
        "worker_sessions_unique",
    ):
        if protocol.get(key) is not True:
            failures.append(f"protocol_true_boundary_missing:{key}")
    for key in (
        "hidden_period_labels_exposed_to_controllers",
        "future_path_exposed_to_optimizer",
        "objective_includes_update_cost",
    ):
        if protocol.get(key) is not False:
            failures.append(f"protocol_false_boundary_missing:{key}")

    action_counts = score.get("llm_action_counts")
    if action_counts != EXPECTED_LLM_ACTION_COUNTS:
        failures.append("llm_action_count_mismatch")

    paired = score.get("paired_comparisons", {})
    if not isinstance(paired, dict) or set(paired) != EXPECTED_COMPARATORS:
        failures.append("paired_comparator_set_mismatch")
    else:
        for comparator, comparison in paired.items():
            if not isinstance(comparison, dict):
                failures.append(f"invalid_paired_comparison:{comparator}")
                continue
            ci95 = comparison.get("ci95", [])
            if (
                comparison.get("llm_directionally_better") is not True
                or comparison.get("ci95_excludes_zero_in_llm_direction") is not True
                or not isinstance(ci95, list)
                or len(ci95) != 2
                or not all(isinstance(value, (int, float)) for value in ci95)
                or ci95[0] <= 0
            ):
                failures.append(f"paired_comparison_not_supported:{comparator}")

    llm_loss = policy_scores["llm_gsmp_selective"].get("J_operational")
    comparator_losses = [
        policy_scores[name].get("J_operational") for name in EXPECTED_COMPARATORS
    ]
    if not isinstance(llm_loss, (int, float)) or any(
        not isinstance(value, (int, float)) for value in comparator_losses
    ):
        failures.append("operational_loss_missing")
    elif not all(llm_loss < value for value in comparator_losses):
        failures.append("reported_llm_ordering_mismatch")

    rows = table.get("rows", [])
    if not isinstance(rows, list):
        failures.append("paper_table_rows_missing")
        return
    table_by_policy = {
        str(row.get("policy")): row for row in rows if isinstance(row, dict)
    }
    if set(table_by_policy) != EXPECTED_POLICIES:
        failures.append("paper_table_policy_set_mismatch")
        return
    for policy, policy_score in policy_scores.items():
        table_row = table_by_policy[policy]
        for field in (
            "J_operational",
            "mean_inclusion_probability",
            "mean_fee_paid_gwei",
            "accepted_updates_per_day",
            "optimizer_launches_per_day",
        ):
            if table_row.get(field) != policy_score.get(field):
                failures.append(f"paper_table_score_mismatch:{policy}:{field}")


def _check_raw_bundle(root: Path, score: dict[str, Any], failures: list[str]) -> None:
    try:
        manifest = _read_json(root / "run_manifest.json")
        checklist = _read_json(root / "acceptance_checklist.json")
        paired = _read_json(root / "paired_comparisons.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        failures.append(f"invalid_raw_json:{exc}")
        return

    protocol = score.get("protocol_evidence", {})
    if manifest.get("seeds") != EXPECTED_LOCKED_SEEDS:
        failures.append("raw_locked_test_seed_mismatch")
    if manifest.get("objective_includes_update_cost") is not False:
        failures.append("objective_update_cost_boundary_missing")
    if manifest.get("hidden_period_labels_exposed_to_controllers") is not False:
        failures.append("hidden_period_label_boundary_missing")
    if manifest.get("future_path_exposed_to_optimizer") is not False:
        failures.append("future_path_boundary_missing")
    if manifest.get("superseded_liquidity_part2_3_results_used") is not False:
        failures.append("superseded_liquidity_result_boundary_missing")
    if not checklist.get("common_random_numbers_verified", False):
        failures.append("common_random_numbers_not_verified")
    if not checklist.get("daily_review_supersedes_hourly", False):
        failures.append("review_clock_precedence_not_verified")
    if not checklist.get("reported_policy_and_bounds_verified", False):
        failures.append("reported_policy_or_bounds_not_verified")

    raw_paired = paired.get("paired_comparisons", paired)
    if raw_paired != score.get("paired_comparisons"):
        failures.append("paired_comparison_artifact_mismatch")

    review_log_text = (root / "review_log.jsonl").read_text(encoding="utf-8")
    if any(
        token in review_log_text
        for token in ("/Users/", "/private/var/folders/", "/var/folders/")
    ):
        failures.append("publication_metadata_contains_local_path")
    try:
        review_rows = [
            json.loads(line) for line in review_log_text.splitlines() if line.strip()
        ]
    except json.JSONDecodeError as exc:
        failures.append(f"invalid_review_log_json:{exc}")
        return
    if len(review_rows) != manifest.get("expected_review_rows"):
        failures.append("review_row_count_mismatch")

    llm_rows = [row for row in review_rows if row.get("policy") == "llm_gsmp_selective"]
    action_counts = Counter(str(row.get("action")) for row in llm_rows)
    if dict(action_counts) != EXPECTED_LLM_ACTION_COUNTS:
        failures.append("raw_llm_action_count_mismatch")
    if protocol and protocol.get("llm_review_count") != len(llm_rows):
        failures.append("compact_raw_llm_review_count_mismatch")

    session_ids = [str(value) for value in manifest.get("worker_session_ids", [])]
    if manifest.get("llm_mode") == "codex":
        if manifest.get("real_worker_review_evidence_count") != len(llm_rows):
            failures.append("codex_worker_review_evidence_count_mismatch")
        if len(session_ids) != len(llm_rows):
            failures.append("codex_worker_session_count_mismatch")
        if len(set(session_ids)) != len(session_ids):
            failures.append("codex_worker_sessions_not_unique")
        if not checklist.get("real_worker_invoked_at_every_llm_review", False):
            failures.append("codex_worker_invocation_check_missing")
        if not checklist.get("all_worker_sessions_unique", False):
            failures.append("codex_worker_session_uniqueness_check_missing")


def verify_results(
    result_dir: str | Path,
    *,
    require_raw: bool = False,
) -> dict[str, Any]:
    root = Path(result_dir)
    failures = [
        f"missing_artifact:{name}"
        for name in COMPACT_ARTIFACTS
        if not (root / name).is_file()
    ]
    if failures:
        return {"status": "fail", "failures": failures, "result_dir": str(root)}

    try:
        score = _read_json(root / "score_report.json")
        table = _read_json(root / "paper_table_mempool_inclusion_policy_update.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "status": "fail",
            "failures": [f"invalid_json:{exc}"],
            "result_dir": str(root),
        }

    _check_compact_bundle(score, table, failures)

    present_raw = {name for name in RAW_ARTIFACTS if (root / name).is_file()}
    if require_raw and len(present_raw) != len(RAW_ARTIFACTS):
        failures.extend(
            f"missing_raw_artifact:{name}"
            for name in RAW_ARTIFACTS
            if name not in present_raw
        )
    elif present_raw and len(present_raw) != len(RAW_ARTIFACTS):
        failures.append("incomplete_raw_artifact_set")
    if len(present_raw) == len(RAW_ARTIFACTS):
        _check_raw_bundle(root, score, failures)

    return {
        "status": "pass" if not failures else "fail",
        "failures": failures,
        "mode": "full" if len(present_raw) == len(RAW_ARTIFACTS) else "compact",
        "result_dir": str(root),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_dir", type=Path)
    parser.add_argument(
        "--require-raw",
        action="store_true",
        help="require and cross-check the non-public raw result artifacts",
    )
    args = parser.parse_args(argv)
    report = verify_results(args.result_dir, require_raw=args.require_raw)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
