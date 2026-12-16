"""Parts 2.1a and 2.1b: the kept results recompute exactly from the stored members."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import pytest

from spec2twin.tasks.adversarial import evaluate_adversarial, load_adversarial_scenarios
from spec2twin.tasks.congestion import evaluate_congestion, load_congestion_scenarios

EXPERIMENTS = Path(__file__).parents[1] / "experiments"
TASKS = {
    "part2_1a_congestion": (load_congestion_scenarios, evaluate_congestion),
    "part2_1b_adversarial": (load_adversarial_scenarios, evaluate_adversarial),
}


def _json(part: str, name: str) -> dict:
    return json.loads((EXPERIMENTS / part / name).read_text(encoding="utf-8"))


def _scenarios(part: str):
    names = _json(part, "config.json")["task"]["scenarios"]
    return TASKS[part][0](tuple(EXPERIMENTS / part / name for name in names))


@pytest.mark.parametrize("part", tuple(TASKS))
def test_every_run_recomputes_from_its_selected_member(part: str) -> None:
    scenarios = _scenarios(part)
    stored = _json(part, "results/runs.json")
    assert [(run["llm"], run["repeat"]) for run in stored["runs"]] == [
        (llm, repeat) for llm in ("claude", "codex") for repeat in range(1, 7)
    ]
    for run in stored["runs"]:
        proposer = _json(part, stored["configurations"][run["llm"]])["proposer"]
        member = run["selected"]
        result = TASKS[part][1](scenarios, member["theta"])

        assert (proposer["name"], proposer["model"]) == (run["llm"], run["model"])
        assert run["status"] == "selected"
        assert all(
            low <= member["theta"][name] <= high
            for name, (low, high) in member["architecture"]["bounds"].items()
        )
        assert result.objectives == member["objectives"]
        assert result.runtime_metrics == member["diagnostics"]
        assert list(result.violations) == member["violations"]


@pytest.mark.parametrize("part", tuple(TASKS))
def test_reported_run_is_the_lower_median_claude_run(part: str) -> None:
    runs = _json(part, "results/runs.json")["runs"]
    claude = [run for run in runs if run["llm"] == "claude"]
    fits = [run["selected"]["objectives"]["J_fit"] for run in claude]
    # Runs are in repeat order, so index() gives a tie to the lowest repeat.
    chosen = claude[fits.index(statistics.median_low(fits))]
    reported = _json(part, "results/reported.json")
    keys = ("llm", "model", "repeat", "selected", "totals")
    assert [reported[key] for key in keys] == [chosen[key] for key in keys]


def test_congestion_trajectories_and_thresholds_recompute() -> None:
    part = "part2_1a_congestion"
    reported = _json(part, "results/reported.json")
    result = evaluate_congestion(_scenarios(part), reported["selected"]["theta"])
    trajectories: dict[str, list[dict[str, float | int]]] = {}
    for row in result.curve_rows:
        point = dict(row)
        trajectories.setdefault(point.pop("scenario_id"), []).append(point)

    assert reported["scenarios"] == [
        {
            **row,
            "peak_latency_ms": max(
                point["latency_ms"] for point in trajectories[row["scenario_id"]]
            ),
            "trajectory": trajectories[row["scenario_id"]],
        }
        for row in result.scenario_thresholds
    ]


def test_adversarial_class_profiles_and_fingerprints_recompute() -> None:
    part = "part2_1b_adversarial"
    reported = _json(part, "results/reported.json")
    scenarios = _scenarios(part)
    result = evaluate_adversarial(scenarios, reported["selected"]["theta"])

    assert reported["classes"] == [
        {
            **fingerprint,
            **stability,
            "concealment_level": scenario.concealment_level,
            "disruption_profile": [value for _, value in scenario.disruption_profile],
            "anomaly_profile": [value for _, value in scenario.detectability_profile],
        }
        for scenario, fingerprint, stability in zip(
            scenarios, result.fingerprint_rows, result.stability_rows, strict=True
        )
    ]
