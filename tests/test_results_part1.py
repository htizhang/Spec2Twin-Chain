"""The stored Part 1 results are recomputed from their stored members."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin import experiment
from spec2twin.tasks.calibration import evaluate_calibration

PART1 = Path(__file__).parents[1] / "experiments" / "part1_calibration"
RESULTS = PART1 / "results"
REPEATS = {"main": 3, "feedback_recovery": 10, "progressive_feedback": 10}
MEMBER_KEYS = ("architecture", "theta", "objectives", "diagnostics")


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


RUNS = _json(RESULTS / "runs.json")
REPORTED = _json(RESULTS / "reported.json")


def _config(setting: str, llm: str) -> dict:
    return _json(PART1 / RUNS[setting]["configs"][llm])


def _check(config: dict, iteration: int, member: dict) -> None:
    """Re-check the architecture in its iteration's ranges and re-evaluate θ."""

    task = experiment._task(config["task"], PART1)
    current = getattr(task, "at_iteration", lambda _: task)(iteration)
    architecture, violations = current.parse(member["architecture"])
    assert violations == ()
    evaluation = current.evaluate(architecture, member["theta"])
    assert evaluation.objectives == member["objectives"]
    assert evaluation.diagnostics == member["diagnostics"]


@pytest.mark.parametrize("setting", REPEATS)
def test_every_selected_member_reproduces_its_fit(setting: str) -> None:
    for llm in ("claude", "codex"):
        config = _config(setting, llm)
        runs = [run for run in RUNS[setting]["runs"] if run["llm"] == llm]
        assert [run["repeat"] for run in runs] == list(range(1, REPEATS[setting] + 1))
        for run in runs:
            assert run["model"] == config["proposer"]["model"]
            assert run["status"] == "selected"
            selected = run["selected"]
            _check(config, selected["iteration"], selected)
            rows = run["iterations"]
            statuses = [row["status"] for row in rows]
            fits = [row["best_fit_error"] for row in rows]
            iterations = config["bilevel"]["iterations"]
            assert [row["iteration"] for row in rows] == list(range(1, iterations + 1))
            assert [fit is None for fit in fits] == [s != "evaluated" for s in statuses]
            # The archive keeps the first proposal that reaches the lowest fit.
            best = min(fit for fit in fits if fit is not None)
            assert selected["objectives"]["fit_error"] == best
            assert (selected["iteration"], selected["proposal"]) == (
                fits.index(best) + 1,
                1,
            )
            totals = run["totals"]
            assert totals["proposals"] == iterations
            assert totals["invalid"] == statuses.count("invalid")
            assert totals["valid"] == statuses.count("evaluated")


@pytest.mark.parametrize("setting", REPEATS)
def test_summary_counts_the_runs_below_the_threshold(setting: str) -> None:
    for llm, summary in RUNS[setting]["summary"].items():
        fits = [
            run["selected"]["objectives"]["fit_error"]
            for run in RUNS[setting]["runs"]
            if run["llm"] == llm
        ]
        assert summary == {
            "runs": len(fits),
            "below_threshold": sum(fit < RUNS["fit_threshold"] for fit in fits),
            "fit_error_min": min(fits),
            "fit_error_max": max(fits),
        }
    assert REPORTED["fit_threshold"] == RUNS["fit_threshold"]


@pytest.mark.parametrize("setting", REPEATS)
def test_reported_run_is_the_representative_claude_run(setting: str) -> None:
    reported = REPORTED[setting]
    claude = {
        run["repeat"]: run for run in RUNS[setting]["runs"] if run["llm"] == "claude"
    }
    fit = {r: run["selected"]["objectives"]["fit_error"] for r, run in claude.items()}
    # Main: the lower-median fit error, ties to the lowest repeat; ablations: r1.
    median = sorted(fit.values())[(len(fit) - 1) // 2]
    expected = min(r for r, value in fit.items() if value == median)
    assert reported["repeat"] == (expected if setting == "main" else 1)
    run = claude[reported["repeat"]]
    config = _config(setting, "claude")
    assert reported["config"] == RUNS[setting]["configs"]["claude"]
    assert (reported["llm"], reported["model"]) == ("claude", run["model"])
    assert reported["totals"] == run["totals"]
    assert reported.get("guided_from_iteration") == config["task"].get(
        "guided_from_iteration"
    )
    switch = reported.get("guided_from_iteration", 1)
    for item, row in zip(reported["iterations"], run["iterations"], strict=True):
        iteration = item["iteration"]
        assert (iteration, item["status"]) == (row["iteration"], row["status"])
        visibility = config["bilevel"]["feedback_visibility"][iteration - 1]
        assert item["feedback"] == visibility
        assert item["ranges"] == ("static" if iteration < switch else "guided")
        if row["best_fit_error"] is not None:
            _check(config, iteration, item["best"])
            assert item["best"]["objectives"]["fit_error"] == row["best_fit_error"]
    selected = run["selected"]
    assert reported["selected_iteration"] == selected["iteration"]
    best = reported["iterations"][selected["iteration"] - 1]["best"]
    assert best == {key: selected[key] for key in MEMBER_KEYS}
    assert reported["initial_fit_error"] == run["iterations"][0]["best_fit_error"]
    assert reported["best_fit_error"] == selected["objectives"]["fit_error"]


def test_reported_kpi_table_is_recomputed_by_the_twin() -> None:
    main = REPORTED["main"]
    best = main["iterations"][main["selected_iteration"] - 1]["best"]
    task = _config("main", "claude")["task"]
    pack = _json(PART1 / task["evidence"])
    evidence = pack["kpis"]
    assert pack["horizon"]["emitted_blocks"] == task["horizon"]
    architecture, _ = experiment._task(task, PART1).parse(best["architecture"])

    horizon, seed = task["horizon"], task["seed"]
    result = evaluate_calibration(
        architecture, best["theta"], evidence, horizon=horizon, seed=seed
    )

    assert main["kpi_table"] == [
        {
            "kpi": name,
            "evidence": value,
            "twin": result.kpis[name],
            "relative_error": result.fit.relative_errors[name],
        }
        for name, value in evidence.items()
    ]
    assert result.fit.error == main["best_fit_error"]
    # The reported member is the committed calibrated twin used by Part 2.
    twin = _json(RESULTS / "calibrated_twin.json")
    keys = ("bounds", "family", "modules")
    assert best["architecture"] == {key: twin[key] for key in keys}
    assert (best["theta"], twin["fit_error"]) == (twin["theta"], main["best_fit_error"])
    assert twin["kpis"] == {
        row["kpi"]: {"evidence": row["evidence"], "twin": row["twin"]}
        for row in main["kpi_table"]
    }
