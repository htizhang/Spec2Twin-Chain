from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from spec2twin.tasks.update_policy import (
    evaluate_codex_update_policy,
    evaluate_update_policies,
)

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


def test_codex_arm_uses_the_shared_adapter_without_a_fallback(
    tmp_path: Path,
) -> None:
    config = _json(CONFIG)
    config["seeds"] = [307]
    for scenario in config["scenarios"]:
        scenario["path"] = os.path.relpath(
            EXPERIMENT.parent
            / "part2_2b_inclusion"
            / "fixtures"
            / Path(scenario["path"]).name,
            tmp_path,
        )
    path_data = _json(EXPERIMENT / "data" / "path.json")
    path_data["horizon_hours"] = 1
    path_data["periods"] = [
        {
            "start_hour": 1,
            "end_hour": 1,
            "label": "stable",
            "scenario_cycle": ["low_congestion"],
        }
    ]
    path_file = tmp_path / "path.json"
    path_file.write_text(json.dumps(path_data), encoding="utf-8")
    config["path_file"] = path_file.name
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    executable = tmp_path / "codex"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "import json, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "pathlib.Path(args[args.index('-o') + 1]).write_text"
        '(\'{"action": "keep"}\')\n'
        "print(json.dumps({'type': 'turn.completed',"
        " 'usage': {'input_tokens': 3, 'output_tokens': 1}}))\n",
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)

    result = evaluate_codex_update_policy(
        config_file,
        executable=str(executable),
    )

    assert result.status == "completed"
    assert result.policy_score is not None
    assert len(result.calls) == 1
    assert result.calls[0].usage is not None
