from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin.tasks.congestion import (
    evaluate_congestion,
    load_congestion_scenarios,
)

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_1a_congestion"


def _json(relative_path: str) -> dict[str, object]:
    return json.loads((EXPERIMENT / relative_path).read_text(encoding="utf-8"))


def _scenarios():
    names = _json("config.json")["task"]["scenarios"]
    return load_congestion_scenarios(tuple(EXPERIMENT / name for name in names))


def test_congestion_selected_configuration_reproduces_committed_results() -> None:
    parameters = _json("results/calibrated_parameters.json")["best_configuration"]
    expected_score = _json("results/score_report.json")
    expected_curves = _json("results/breakdown_curve_table.json")
    expected_paper_row = _json("results/paper_table_congestion.json")["rows"][0]

    result = evaluate_congestion(_scenarios(), parameters)

    assert result.objectives == expected_score["objective_values"]
    assert result.objectives == {
        name: expected_paper_row[name] for name in ("J_fit", "J_stab", "J_cost")
    }
    expected_runtime = dict(expected_score["runtime_metrics"])
    expected_cost = expected_runtime.pop("congestion_cost_ms")
    assert result.runtime_metrics == {
        **expected_runtime,
        "congestion_evaluation_cost_units": expected_cost,
    }
    assert result.curve_rows == expected_curves["rows"]
    assert result.scenario_thresholds == expected_curves["scenario_thresholds"]
    assert (
        result.runtime_metrics["congestion_breakdown_threshold_tps"]
        == expected_paper_row["breakdown_threshold_tps"]
    )
    assert result.guardrails_satisfied is expected_paper_row["guardrails_satisfied"]
    assert list(result.violations) == expected_score["violations"]
    assert result.guardrails_satisfied is expected_score["constraints_satisfied"]


def test_congestion_scenarios_load_in_original_pack_order() -> None:
    scenario_names = _json("config.json")["task"]["scenarios"]
    scenarios = _scenarios()

    assert tuple(scenario_names) == (
        "fixtures/peak_load_tps_spike.json",
        "fixtures/gas_spike_trace.json",
        "fixtures/throughput_collapse.json",
    )
    assert tuple(item.scenario_id for item in scenarios) == tuple(
        Path(name).stem for name in scenario_names
    )


def test_congestion_parameters_are_complete_and_never_clipped() -> None:
    parameters = dict(_json("results/calibrated_parameters.json")["best_configuration"])
    parameters.pop("congestion_queue_threshold")
    with pytest.raises(ValueError, match="missing parameter"):
        evaluate_congestion(_scenarios(), parameters)

    parameters["congestion_queue_threshold"] = 5_001.0
    with pytest.raises(ValueError, match="outside hard limits"):
        evaluate_congestion(_scenarios(), parameters)
    assert parameters["congestion_queue_threshold"] == 5_001.0


def test_congestion_rejects_empty_and_too_short_scenario_inputs(
    tmp_path: Path,
) -> None:
    parameters = _json("results/calibrated_parameters.json")["best_configuration"]
    with pytest.raises(ValueError, match="at least one scenario"):
        evaluate_congestion((), parameters)
    with pytest.raises(ValueError, match="at least one scenario path"):
        load_congestion_scenarios(())

    payload = _json("fixtures/peak_load_tps_spike.json")
    payload["load_profile"] = payload["load_profile"][:2]
    payload["reference_curve"] = payload["reference_curve"][:2]
    path = tmp_path / "short.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="at least three points"):
        load_congestion_scenarios((path,))
