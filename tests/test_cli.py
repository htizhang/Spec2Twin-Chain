from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from spec2twin.cli import main
from spec2twin.tasks import congestion, mev
from spec2twin.twin import load_calibrated_twin

ROOT = Path(__file__).parents[1]


def _configuration(tmp_path: Path) -> dict[str, object]:
    fixture = (
        ROOT
        / "experiments"
        / "part2_1a_congestion"
        / "fixtures"
        / "peak_load_tps_spike.json"
    )
    bounds = {
        "congestion_traffic_rate_multiplier": [0.5, 2.0],
        "congestion_queue_threshold": [100.0, 5000.0],
        "congestion_backpressure_coeff": [0.0, 1.0],
        "congestion_elasticity_exponent": [0.5, 3.0],
        "congestion_latency_sensitivity": [0.1, 5.0],
    }
    return {
        "kind": "bilevel",
        "task": {
            "name": "congestion",
            "scenarios": [os.path.relpath(fixture, tmp_path)],
            "experiment_ranges": bounds,
        },
        "proposer": {
            "name": "expert",
            "batches": [
                [
                    {
                        "family": "load_queue_backpressure",
                        "bounds": bounds,
                    }
                ]
            ],
        },
        "bilevel": {
            "request": "small command test",
            "iterations": 1,
            "candidates_per_iteration": 1,
            "feedback_visibility": ["none"],
            "utility_weights": {"J_fit": 1.0, "J_stab": 1.0, "J_cost": 1.0},
            "feedback_top_k": 1,
            "base_seed": 7,
            "nsga2": {
                "population_size": 2,
                "max_generations": 1,
                "max_evaluations": 2,
                "plateau_patience": 1,
                "minimum_improvement": 0.0,
                "crossover_probability": 0.9,
                "mutation_probability": "one_over_dimension",
                "categorical_mutation_probability": "one_over_dimension",
                "crossover_eta": 20.0,
                "mutation_eta": 20.0,
            },
        },
    }


def _write_config(tmp_path: Path, config: dict[str, object]) -> Path:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def test_run_writes_one_record_and_refuses_an_existing_directory(
    tmp_path: Path,
) -> None:
    config = _write_config(tmp_path, _configuration(tmp_path))
    output = tmp_path / "output"

    assert main(["run", str(config), str(output)]) == 0
    record = json.loads((output / "run.json").read_text(encoding="utf-8"))
    assert record["totals"]["proposals"] == 1
    assert record["configuration"]["kind"] == "bilevel"

    with pytest.raises(FileExistsError, match="already exists"):
        main(["run", str(config), str(output)])


def test_run_rejects_an_unknown_configuration_key(tmp_path: Path) -> None:
    values = _configuration(tmp_path)
    values["unknown"] = True
    config = _write_config(tmp_path, values)

    with pytest.raises(ValueError, match="keys do not match"):
        main(["run", str(config), str(tmp_path / "output")])


def test_generate_passes_the_calibrated_twin_to_the_task_generator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, Path]] = []
    monkeypatch.setattr(
        congestion,
        "generate_fixtures",
        lambda twin, experiment: calls.append((twin, experiment)),
        raising=False,
    )
    experiment = ROOT / "experiments" / "part2_1a_congestion"

    assert main(["generate", str(experiment)]) == 0

    twin = load_calibrated_twin(
        ROOT / "experiments" / "part1_calibration" / "results" / "calibrated_twin.json"
    )
    assert calls == [(twin, experiment)]


def test_generate_names_a_missing_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(mev, "generate_fixtures", raising=False)

    with pytest.raises(
        SystemExit, match="spec2twin.tasks.mev does not define generate_fixtures"
    ):
        main(["generate", str(ROOT / "experiments" / "part2_2a_mev")])


def test_generate_refuses_an_experiment_without_twin_fixtures() -> None:
    with pytest.raises(SystemExit, match="no fixture generator for task"):
        main(["generate", str(ROOT / "experiments" / "part1_calibration")])


def test_cli_rejects_an_unknown_command() -> None:
    with pytest.raises(SystemExit, match="usage: spec2twin run CONFIG OUTDIR"):
        main(["generate"])
