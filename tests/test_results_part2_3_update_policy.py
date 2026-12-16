"""Part 2.3 results: the stored scores are recomputed with the repository evaluator."""

from __future__ import annotations

import json
import os
import statistics
from collections.abc import Callable
from pathlib import Path

import pytest

from spec2twin.llm import LlmResult
from spec2twin.tasks import update_policy
from spec2twin.tasks.update_policy import (
    NON_LLM_POLICIES,
    evaluate_llm_update_policy,
    evaluate_update_policies,
)

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_3_update_policy"


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


RUNS = _json(EXPERIMENT / "results" / "runs.json")
REPORTED = _json(EXPERIMENT / "results" / "reported.json")
SEEDS = REPORTED["seeds"]
LLM_ARM = "llm_gsmp_selective"
HOURS = _json(EXPERIMENT / "data" / "path.json")["horizon_hours"]
DAYS = HOURS / 24


def _seed_config(directory: Path, name: str, seed: int) -> Path:
    """Write configuration `name` for one seed; its inputs are still read here."""

    config = _json(EXPERIMENT / name)
    config["seeds"] = [seed]
    for item in config["scenarios"]:
        item["path"] = os.path.relpath(EXPERIMENT / item["path"], directory)
    config["path_file"] = os.path.relpath(EXPERIMENT / config["path_file"], directory)
    path = directory / f"{seed}_{name}"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def _seed_row(score: dict[str, object]) -> dict[str, object]:
    """An evaluator score of one seed without its one-element per-seed list."""

    row = dict(score)
    assert row.pop("per_seed_J_operational") == [row["J_operational"]]
    return row


def _mean_row(rows: list[dict[str, object]]) -> dict[str, object]:
    """Aggregate per-seed rows over seeds as the evaluator does."""

    mean: dict[str, object] = {}
    for name in rows[0]:
        if name in ("seed", "actions"):
            continue
        values = [row[name] for row in rows]
        if name == "minimum_inclusion_probability":
            mean[name] = min(values)
        elif name == "invalid_replacement_count":
            mean[name] = sum(values)
        else:
            mean[name] = statistics.fmean(values)
    return mean


def _stored_llm(codes: str) -> Callable[..., LlmResult]:
    """Stand-in for the LLM that returns the stored hourly actions in order."""

    actions = iter(RUNS["action_codes"][code] for code in codes)

    def reply(prompt, schema, config, *, executable) -> LlmResult:
        return LlmResult(
            output={"action": next(actions)}, usage=None, error=None, seconds=0.0
        )

    return reply


def test_never_rule_and_always_arms_recompute_on_the_locked_seeds(
    tmp_path: Path,
) -> None:
    arms = REPORTED["arms"]

    for index, seed in enumerate(SEEDS):
        config = _seed_config(tmp_path, REPORTED["configuration"], seed)
        scores = evaluate_update_policies(config).policy_scores
        for arm in NON_LLM_POLICIES:
            row = arms[arm]["per_seed"][index]
            assert row == {"seed": seed, **_seed_row(scores[arm])}
    for arm in NON_LLM_POLICIES:
        assert arms[arm]["mean"] == _mean_row(arms[arm]["per_seed"])


def test_llm_arm_recomputes_by_replaying_the_stored_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llm = REPORTED["arms"][LLM_ARM]

    for row in llm["per_seed"]:
        monkeypatch.setattr(update_policy, "run_claude", _stored_llm(row["actions"]))
        config = _seed_config(tmp_path, REPORTED["configuration"], row["seed"])
        result = evaluate_llm_update_policy(config)
        assert result.status == "completed"
        assert len(result.calls) == len(row["actions"]) == HOURS
        assert row == {
            "seed": row["seed"],
            "actions": row["actions"],
            **_seed_row(result.policy_score),
        }
    assert llm["mean"] == _mean_row(llm["per_seed"])


def test_runs_agree_with_their_stored_actions() -> None:
    budget = _json(EXPERIMENT / "claude.json")["optimizer"][
        "candidate_budget_per_invocation"
    ]
    assert [(run["llm"], run["repeat"]) for run in RUNS["runs"]] == [
        *(("claude", repeat) for repeat in range(1, 6)),
        *(("codex", repeat) for repeat in range(1, 4)),
    ]

    for run in RUNS["runs"]:
        assert _json(EXPERIMENT / run["configuration"])["llm"]["model"] == run["model"]
        assert run["status"] == "completed"
        assert [row["seed"] for row in run["per_seed"]] == SEEDS
        assert run["llm_arm"] == _mean_row(run["per_seed"])
        for row in run["per_seed"]:
            assert len(row["actions"]) == HOURS
            seed_launches = HOURS - row["actions"].count("k")
            assert row["optimizer_launches_per_day"] == seed_launches / DAYS
        actions = "".join(row["actions"] for row in run["per_seed"])
        assert run["action_counts"] == {
            name: actions.count(code) for code, name in RUNS["action_codes"].items()
        }
        totals = run["totals"]
        assert totals["llm_calls"] == totals["proposals"] == len(actions)
        assert totals["failed_calls"] == totals["invalid_proposals"] == 0
        launches = len(actions) - actions.count("k")
        assert totals["lower_level_evaluations"] == budget * launches
        for arm in NON_LLM_POLICIES:
            references = REPORTED["arms"][arm]["per_seed"]
            assert run["seeds_lower_than"][arm] == sum(
                row["J_operational"] < reference["J_operational"]
                for row, reference in zip(run["per_seed"], references, strict=True)
            )


def test_reported_llm_arm_is_the_median_claude_repeat() -> None:
    names = (
        "J_operational",
        "L_reliability",
        "L_fee",
        "L_stability",
        "optimizer_launches_per_day",
        "accepted_updates_per_day",
    )
    for llm, summary in REPORTED["llm_repeats"].items():
        runs = [run for run in RUNS["runs"] if run["llm"] == llm]
        assert summary["per_repeat"] == [
            {
                "repeat": run["repeat"],
                **{name: run["llm_arm"][name] for name in names},
                "seeds_lower_than": run["seeds_lower_than"],
            }
            for run in runs
        ]
        values = [run["llm_arm"]["J_operational"] for run in runs]
        assert summary["J_operational_mean"] == statistics.fmean(values)
        assert summary["J_operational_min"] == min(values)
        assert summary["J_operational_max"] == max(values)
        # The lower median; ties go to the lowest repeat.
        ranked = sorted(zip(values, (run["repeat"] for run in runs), strict=True))
        assert summary["median_repeat"] == ranked[(len(ranked) - 1) // 2][1]

    median = REPORTED["llm_repeats"]["claude"]["median_repeat"]
    run = next(
        run
        for run in RUNS["runs"]
        if run["llm"] == "claude" and run["repeat"] == median
    )
    assert REPORTED["representative"]["repeat"] == median
    assert REPORTED["representative"]["model"] == run["model"]
    assert REPORTED["action_codes"] == RUNS["action_codes"]
    assert REPORTED["arms"][LLM_ARM] == {
        "mean": run["llm_arm"],
        "action_counts": run["action_counts"],
        "seeds_lower_than": run["seeds_lower_than"],
        "per_seed": run["per_seed"],
    }
