"""Recompute the stored Part 2.2a and 2.2b results with the task evaluators."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from spec2twin.archive import ArchiveMember, utility_scores
from spec2twin.tasks.inclusion import (
    InclusionTask,
    evaluate_inclusion,
    load_inclusion_scenarios,
)
from spec2twin.tasks.mev import MevTask, evaluate_mev, load_mev_scenarios

EXPERIMENTS = Path(__file__).parents[1] / "experiments"
MEV = EXPERIMENTS / "part2_2a_mev"
INCLUSION = EXPERIMENTS / "part2_2b_inclusion"
# The 2.2b values are Python 3.11 floats; from 3.12 on, sum() of floats is
# compensated and can change their last bit.
PY311_SUMS = pytest.mark.skipif(
    sys.version_info >= (3, 12), reason="the 2.2b values are Python 3.11 float sums"
)


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _scenario_paths(experiment: Path, config: str = "claude.json") -> tuple[Path, ...]:
    names = _json(experiment / config)["task"]["scenarios"]
    return tuple(experiment / name for name in names)


def _task(experiment: Path, config: str) -> MevTask | InclusionTask:
    task = _json(experiment / config)["task"]
    ranges = {name: tuple(pair) for name, pair in task["experiment_ranges"].items()}
    paths = _scenario_paths(experiment, config)
    if task["name"] == "mev":
        return MevTask(load_mev_scenarios(paths), ranges)
    return InclusionTask(load_inclusion_scenarios(paths), ranges)


def _check_member(task: MevTask | InclusionTask, member: dict) -> None:
    architecture, violations = task.parse(member["architecture"])
    assert violations == ()
    for name, (lower, upper) in architecture.bounds.items():
        assert lower <= member["theta"][name] <= upper
    evaluation = task.evaluate(architecture, member["theta"])
    assert evaluation.objectives == member["objectives"]
    assert list(evaluation.violations) == member["violations"]
    assert evaluation.diagnostics == member["diagnostics"]


def _as_json(value: object) -> object:
    return json.loads(json.dumps(value))


@pytest.mark.parametrize(
    "experiment", (MEV, pytest.param(INCLUSION, marks=PY311_SUMS)), ids=("2a", "2b")
)
def test_every_selected_member_is_recomputed_by_its_task(experiment: Path) -> None:
    stored = _json(experiment / "results" / "runs.json")
    runs = stored["runs"]
    assert [(run["llm"], run["repeat"]) for run in runs] == [
        (llm, repeat) for llm in ("claude", "codex") for repeat in range(1, 7)
    ]
    configurations = stored["configurations"]
    assert configurations == {"claude": "claude.json", "codex": "config.json"}
    tasks = {llm: _task(experiment, name) for llm, name in configurations.items()}
    for run in runs:
        settings = _json(experiment / configurations[run["llm"]])
        iterations = settings["bilevel"]["iterations"]
        count = settings["bilevel"]["candidates_per_iteration"]
        assert run["model"] == settings["proposer"]["model"]
        assert run["status"] == "selected"
        _check_member(tasks[run["llm"]], run["selected"])
        totals = run["totals"]
        assert totals["proposals"] == iterations * count
        assert totals["llm_calls"] == iterations
        failed = totals["failed_calls"] * count
        assert totals["valid"] + totals["invalid"] + failed == totals["proposals"]


@pytest.mark.parametrize("experiment", (MEV, INCLUSION), ids=("2a", "2b"))
def test_reported_run_is_the_lower_median_claude_run(experiment: Path) -> None:
    reported = _json(experiment / "results" / "reported.json")
    metric = reported["representative"]["headline_metric"]
    runs = _json(experiment / "results" / "runs.json")["runs"]
    claude = [run for run in runs if run["llm"] == "claude"]

    def headline(run: dict) -> float:
        selected = run["selected"]
        return {**selected["diagnostics"], **selected["objectives"]}[metric]

    values = sorted(headline(run) for run in claude)
    lower_median = values[(len(values) - 1) // 2]
    repeat = min(run["repeat"] for run in claude if headline(run) == lower_median)
    (chosen,) = (run for run in claude if run["repeat"] == repeat)
    assert reported["representative"]["repeat"] == repeat
    assert reported["representative"]["model"] == chosen["model"]
    assert reported["selected"] == chosen["selected"]
    assert reported["totals"] == chosen["totals"]


def test_mev_reported_block_is_recomputed_at_the_stored_theta() -> None:
    reported = _json(MEV / "results" / "reported.json")
    (path,) = _scenario_paths(MEV)

    result = evaluate_mev(load_mev_scenarios((path,)), reported["selected"]["theta"])

    assert _as_json(asdict(result)) == reported["block"]
    fixture = _json(path)
    slot_keys = ("slot_id", "time_budget_ms", "baseline_outcome", "reference_outcome")
    assert reported["slot"] == {key: fixture[key] for key in slot_keys}


@PY311_SUMS
def test_inclusion_reported_rows_and_archive_are_recomputed() -> None:
    reported = _json(INCLUSION / "results" / "reported.json")
    selected = reported["selected"]
    scenarios = load_inclusion_scenarios(_scenario_paths(INCLUSION))

    result = evaluate_inclusion(
        scenarios, selected["architecture"]["family"], selected["theta"]
    )

    evaluation = reported["evaluation"]
    assert _as_json(asdict(result)) == evaluation
    fees = {
        name: metrics["optimized_fee_paid_gwei"]
        for name, metrics in evaluation["baselines"].items()
    }
    fees["optimized"] = evaluation["runtime_metrics"]["optimized_fee_paid_gwei"]
    assert [row["fee_paid_gwei"] for row in evaluation["paper_rows"]] == [
        fees[name] for name in reported["paper_row_policies"]
    ]
    # The run's archive: every member recomputes, and the selection is its max U_R.
    task = _task(INCLUSION, "claude.json")
    archive = reported["archive"]
    for member in archive:
        _check_member(task, member)
    members = [
        ArchiveMember(**{**member, "violations": tuple(member["violations"])})
        for member in archive
    ]
    weights = _json(INCLUSION / "claude.json")["bilevel"]["utility_weights"]
    scores = utility_scores(members, task.objective_names, weights)
    best = max(range(len(scores)), key=scores.__getitem__)
    assert {**archive[best], "utility": scores[best]} == selected


def test_mev_available_value_is_computed_independently_of_capture() -> None:
    theta = dict(_json(MEV / "results" / "reported.json")["selected"]["theta"])
    theta["mev_search_budget_ms"] = 3_000.0

    result = evaluate_mev(load_mev_scenarios(_scenario_paths(MEV)), theta)

    assert result.runtime_metrics["mev_available_value"] == 4.0575
    assert result.runtime_metrics["mev_captured_value"] == 2.4
    assert result.runtime_metrics["mev_capture_rate"] < 1.0


def test_mev_inputs_are_checked_and_never_clipped(tmp_path: Path) -> None:
    paths = _scenario_paths(MEV)
    scenarios = load_mev_scenarios(paths)
    theta = dict(_json(MEV / "results" / "reported.json")["selected"]["theta"])

    assert [scenario.slot_id for scenario in scenarios] == ["slot_2_2a_reference_0001"]
    with pytest.raises(ValueError, match="at least one scenario path"):
        load_mev_scenarios(())
    with pytest.raises(ValueError, match="at least one scenario"):
        evaluate_mev((), theta)
    payload = _json(paths[0])
    payload["candidate_bundles"] = []
    short = tmp_path / "short.json"
    short.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty array"):
        load_mev_scenarios((short,))
    with pytest.raises(ValueError, match="unknown parameter"):
        evaluate_mev(scenarios, {**theta, "mev_exact_subset_max_n": 8.0})
    theta["mev_search_budget_ms"] = 12_001.0
    with pytest.raises(ValueError, match="outside hard limits"):
        evaluate_mev(scenarios, theta)
    assert theta["mev_search_budget_ms"] == 12_001.0


def test_inclusion_inputs_are_checked_and_never_clipped(tmp_path: Path) -> None:
    paths = _scenario_paths(INCLUSION)
    scenarios = load_inclusion_scenarios(paths)
    selected = _json(INCLUSION / "results" / "reported.json")["selected"]
    family, theta = selected["architecture"]["family"], dict(selected["theta"])

    assert [scenario.scenario_class for scenario in scenarios] == [
        "low_congestion",
        "high_congestion",
        "fee_spike",
        "replacement",
        "target_horizon",
    ]
    with pytest.raises(ValueError, match="at least one scenario"):
        evaluate_inclusion((), family, theta)
    with pytest.raises(ValueError, match="at least one scenario path"):
        load_inclusion_scenarios(())
    payload = _json(paths[0])
    payload["time_horizon_blocks"] = 1
    payload["base_fee_gwei_trace"] = payload["base_fee_gwei_trace"][:1]
    payload["mempool_pressure_trace"] = payload["mempool_pressure_trace"][:1]
    short = tmp_path / "short.json"
    short.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="at least two blocks"):
        load_inclusion_scenarios((short,))
    with pytest.raises(ValueError, match="unknown parameter"):
        evaluate_inclusion(scenarios, family, {**theta, "inclusion_fee_cap_eth": 0.1})
    with pytest.raises(ValueError, match="unknown policy family"):
        evaluate_inclusion(scenarios, "unknown", theta)
    theta["inclusion_urgency_gain"] = 1.1
    with pytest.raises(ValueError, match="outside hard limits"):
        evaluate_inclusion(scenarios, family, theta)
    assert theta["inclusion_urgency_gain"] == 1.1
