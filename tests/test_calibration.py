from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from spec2twin import experiment
from spec2twin.llm import LlmResult
from spec2twin.spec import FAMILIES, NumericRange, check_experiment_ranges
from spec2twin.tasks.calibration import evaluate_calibration, fit_kpis
from spec2twin.twin import load_calibrated_twin

PART1 = Path(__file__).parents[1] / "experiments" / "part1_calibration"
TWIN_PATH = PART1 / "results" / "calibrated_twin.json"


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_calibrated_twin_reproduces_its_recorded_fit_and_kpis() -> None:
    twin = load_calibrated_twin(TWIN_PATH)
    evidence = _json(PART1 / "evidence.json")["kpis"]
    task = _json(PART1 / "config.json")["task"]

    result = evaluate_calibration(
        twin.architecture, twin.theta, evidence, horizon=twin.horizon, seed=twin.seed
    )

    assert result.fit.error == twin.fit_error
    assert result.kpis == twin.kpis
    recorded = _json(TWIN_PATH)["kpis"]
    assert {name: pair["evidence"] for name, pair in recorded.items()} == evidence
    assert (twin.horizon, twin.seed) == (task["horizon"], task["seed"])
    ranges = {
        name: NumericRange(*pair) for name, pair in task["experiment_ranges"].items()
    }
    assert check_experiment_ranges(twin.architecture, ranges) == ()


@pytest.mark.parametrize(
    ("edit", "message"),
    (
        (lambda record: record.pop("theta"), "is not a calibrated twin record"),
        (
            lambda record: record["theta"].update(execution_jitter=0.1),
            "value_outside_architecture_range:theta.execution_jitter",
        ),
    ),
)
def test_calibrated_twin_loader_rejects_a_broken_record(
    tmp_path: Path,
    edit: Callable[[dict[str, object]], object],
    message: str,
) -> None:
    record = _json(TWIN_PATH)
    edit(record)
    path = tmp_path / "calibrated_twin.json"
    path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_calibrated_twin(path)


def test_fit_uses_absolute_error_when_the_evidence_value_is_zero() -> None:
    fit = fit_kpis({"zero": 0.0}, {"zero": 0.25})

    assert fit.error == 0.25
    assert fit.relative_errors == {"zero": 0.25}


def test_fit_fails_when_no_kpi_can_be_compared() -> None:
    with pytest.raises(ValueError, match="evidence KPIs must not be empty"):
        fit_kpis({}, {})
    with pytest.raises(ValueError, match="missing twin KPI: blocks"):
        fit_kpis({"blocks": 10}, {})
    with pytest.raises(ValueError, match="evidence KPI blocks must be numeric"):
        fit_kpis({"blocks": None}, {"blocks": 10})


def test_part1_claude_configurations_differ_only_in_the_llm() -> None:
    proposer = _json(PART1 / "claude.json")["proposer"]
    for codex, claude in (
        ("config.json", "claude.json"),
        ("feedback_recovery.json", "feedback_recovery_claude.json"),
        ("progressive_feedback.json", "progressive_feedback_claude.json"),
    ):
        assert _json(PART1 / claude) == {**_json(PART1 / codex), "proposer": proposer}


@pytest.mark.parametrize(
    ("name", "switch"),
    (
        ("config.json", 1),
        ("claude.json", 1),
        ("feedback_recovery.json", 2),
        ("feedback_recovery_claude.json", 2),
        ("progressive_feedback.json", 5),
        ("progressive_feedback_claude.json", 5),
    ),
)
def test_part1_configurations_use_the_guided_ranges_from_their_switch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    switch: int,
) -> None:
    static = _json(PART1 / "feedback_recovery.json")["task"]["experiment_ranges"]
    guided = _json(PART1 / "config.json")["task"]["experiment_ranges"]
    modules = sorted(FAMILIES["evm_pow"].required_modules)
    batch = [
        {"family": "evm_pow", "modules": modules, "bounds": bounds}
        for bounds in (static, guided)
    ]
    spaces: list[dict[str, object]] = []

    def llm(prompt: str, schema: object, **settings: object) -> LlmResult:
        # Proposes both candidates and keeps the space shown in the prompt.
        line = prompt.split("Architecture space:\n")[1].split("\n")[0]
        spaces.append(json.loads(line))
        return LlmResult({"candidates": batch}, None, None, 0.0)

    monkeypatch.setattr(experiment, "run_codex", llm)
    monkeypatch.setattr(experiment, "run_claude", llm)
    config = _json(PART1 / name)
    config["task"]["evidence"] = os.path.relpath(PART1 / "evidence.json", tmp_path)
    config["bilevel"]["candidates_per_iteration"] = 2
    config["bilevel"]["nsga2"].update(
        population_size=2, max_generations=1, max_evaluations=2
    )
    path = tmp_path / name
    path.write_text(json.dumps(config), encoding="utf-8")

    experiment.run_config(path, tmp_path / "run")

    proposals = _json(tmp_path / "run" / "run.json")["proposals"]
    iterations = range(1, config["bilevel"]["iterations"] + 1)
    active = [static if iteration < switch else guided for iteration in iterations]
    assert [space["experiment_ranges"] for space in spaces] == active
    per_proposal = [ranges for ranges in active for _ in batch]
    assert [proposal["status"] for proposal in proposals] == [
        "evaluated" if candidate["bounds"] == ranges else "invalid"
        for ranges in active
        for candidate in batch
    ]
    for proposal, ranges in zip(proposals, per_proposal, strict=True):
        for member in proposal["frontier"]:
            for parameter, value in member["theta"].items():
                assert ranges[parameter][0] <= value <= ranges[parameter][1]
    if "guided_from_iteration" in config["task"]:
        assert [proposal["experiment_ranges"] for proposal in proposals] == (
            per_proposal
        )
    else:  # without the switch the record keeps its earlier rows
        assert all("experiment_ranges" not in proposal for proposal in proposals)


@pytest.mark.parametrize(
    ("edit", "message"),
    (
        (
            lambda task: task.update(guided_from_iteration=0),
            "guided_from_iteration must be a positive integer",
        ),
        (
            lambda task: task.update(guided_from_iteration=1.5),
            "guided_from_iteration must be a positive integer",
        ),
        (
            lambda task: task.update(guided_from_iteration=True),
            "guided_from_iteration must be a positive integer",
        ),
        (
            lambda task: task.pop("guided_from_iteration"),
            "task keys do not match the contract",
        ),
        (
            lambda task: task.pop("guided_experiment_ranges"),
            "task keys do not match the contract",
        ),
        (
            lambda task: task.update(guided_experiment_ranges=[]),
            "guided_experiment_ranges must be a non-empty object",
        ),
        (
            lambda task: task["guided_experiment_ranges"].update(
                network_latency_ms=[0.0, 3000.0]
            ),
            "guided_experiment_ranges: invalid experiment ranges",
        ),
    ),
)
def test_guided_range_switch_rejects_invalid_values(
    tmp_path: Path,
    edit: Callable[[dict[str, object]], object],
    message: str,
) -> None:
    config = _json(PART1 / "feedback_recovery.json")
    config["task"]["evidence"] = os.path.relpath(PART1 / "evidence.json", tmp_path)
    edit(config["task"])
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        experiment.run_config(path, tmp_path / "run")
