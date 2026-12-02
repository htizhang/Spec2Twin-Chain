from __future__ import annotations

import json
from pathlib import Path

from spec2twin.tasks.update_policy import evaluate_update_policies

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_3_update_policy"
CONFIG = EXPERIMENT / "config.json"
NON_LLM_POLICIES = (
    "never_update",
    "rule_based_gsmp_selective",
    "always_update",
)


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_non_llm_update_policies_reproduce_every_committed_score() -> None:
    expected = _json(EXPERIMENT / "results" / "score_report.json")["policy_scores"]

    result = evaluate_update_policies(CONFIG)

    assert result.policy_scores == {
        policy: expected[policy] for policy in NON_LLM_POLICIES
    }


def test_non_llm_update_policies_reproduce_every_committed_table_row() -> None:
    expected_rows = _json(
        EXPERIMENT / "results" / "paper_table_mempool_inclusion_policy_update.json"
    )["rows"]

    result = evaluate_update_policies(CONFIG)

    assert result.paper_rows == [
        row for row in expected_rows if row["policy"] in NON_LLM_POLICIES
    ]


def test_update_policy_inputs_exclude_uncommitted_controller_fields() -> None:
    config = _json(CONFIG)

    assert config["policies"] == list(NON_LLM_POLICIES)
    assert "llm_controller" not in config


def test_codex_arm_has_only_a_partial_committed_golden() -> None:
    report = _json(EXPERIMENT / "results" / "score_report.json")

    # Per-review Codex decisions were not committed, so its scores and actions
    # cannot be recomputed; only the committed aggregate's presence is checked.
    assert "llm_gsmp_selective" in report["policy_scores"]
    assert report["llm_mode"] == "codex"
