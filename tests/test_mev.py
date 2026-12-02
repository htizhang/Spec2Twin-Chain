from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin.tasks.mev import (
    PARAMETER_LIMITS,
    evaluate_mev,
    load_mev_scenarios,
)

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_2a_mev"


def _json(relative_path: str) -> dict[str, object]:
    return json.loads((EXPERIMENT / relative_path).read_text(encoding="utf-8"))


def _scenarios():
    names = _json("config.json")["task"]["scenarios"]
    return load_mev_scenarios(tuple(EXPERIMENT / name for name in names))


def _selected_parameters() -> dict[str, float]:
    committed = _json("results/calibrated_parameters.json")["best_configuration"]
    return {name: committed[name] for name in PARAMETER_LIMITS}


def test_mev_selected_configuration_reproduces_committed_results() -> None:
    expected_score = _json("results/score_report.json")
    expected_conflicts = _json("results/conflict_resolution_report.json")
    expected_comparison = _json("results/mev_boost_comparison.json")
    expected_paper_row = _json("results/paper_table_mev_12s.json")["rows"][0]

    result = evaluate_mev(_scenarios(), _selected_parameters())

    assert result.objectives == expected_score["objective_values"]
    assert result.objectives["J_fit"] == expected_paper_row["J_fit"]
    assert result.objectives["J_cost"] == expected_paper_row["wall_clock_ms"]
    assert result.objectives["J_stab"] == (
        expected_paper_row["invalid_conflict_count"] * 1_000.0
        + (not expected_paper_row["valid_block"]) * 1_000.0
    )
    expected_runtime = dict(expected_score["runtime_metrics"])
    expected_latency = expected_runtime.pop("mev_wall_clock_ms")
    expected_selected_conflicts = expected_runtime.pop("mev_bundle_conflicts_seen")
    assert expected_runtime.pop("mev_bundle_conflicts_resolved") == 0
    expected_runtime.pop("mev_external_block_submission_count")
    expected_runtime.pop("mev_risk_cap_breaches")
    assert result.runtime_metrics == {
        **expected_runtime,
        "mev_selected_bundle_latency_ms": expected_latency,
        "mev_selected_bundle_conflict_count": expected_selected_conflicts,
    }
    expected_conflict_report = dict(expected_conflicts)
    expected_selected_conflicts = expected_conflict_report.pop("conflicts_seen")
    assert expected_conflict_report.pop("conflicts_resolved") == 0
    assert result.conflict_report == {
        **expected_conflict_report,
        "selected_bundle_conflict_count": expected_selected_conflicts,
    }
    assert (
        result.conflict_report["selected_bundle_ids"]
        == expected_paper_row["selected_bundles"]
    )
    assert (
        result.runtime_metrics["mev_capture_rate"] == expected_paper_row["capture_rate"]
    )
    assert (
        result.runtime_metrics["mev_invalid_conflict_count"]
        == expected_paper_row["invalid_conflict_count"]
    )
    assert (
        result.runtime_metrics["mev_valid_block"] is expected_paper_row["valid_block"]
    )
    assert result.guardrails_satisfied is expected_paper_row["constraints_satisfied"]
    assert result.comparison == {
        key: expected_comparison[key]
        for key in (
            "baseline_value_eth",
            "captured_value_eth",
            "reward_delta_eth",
            "capture_rate",
        )
    }
    assert list(result.violations) == expected_score["violations"]
    assert result.guardrails_satisfied is expected_score["constraints_satisfied"]


def test_mev_available_value_is_computed_independently_of_capture() -> None:
    parameters = _selected_parameters()
    parameters["mev_search_budget_ms"] = 3_000.0

    result = evaluate_mev(_scenarios(), parameters)

    assert result.runtime_metrics["mev_available_value"] == 4.0575
    assert result.runtime_metrics["mev_captured_value"] == 2.4
    assert result.runtime_metrics["mev_capture_rate"] < 1.0


def test_mev_scenarios_load_in_config_order_and_reject_empty_inputs(
    tmp_path: Path,
) -> None:
    names = _json("config.json")["task"]["scenarios"]
    scenarios = _scenarios()

    assert names == ["fixtures/slot_2_2a_reference_0001.json"]
    assert [scenario.slot_id for scenario in scenarios] == ["slot_2_2a_reference_0001"]
    with pytest.raises(ValueError, match="at least one scenario path"):
        load_mev_scenarios(())
    with pytest.raises(ValueError, match="at least one scenario"):
        evaluate_mev((), _selected_parameters())

    payload = _json("fixtures/slot_2_2a_reference_0001.json")
    payload["candidate_bundles"] = []
    path = tmp_path / "short.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty array"):
        load_mev_scenarios((path,))


def test_mev_parameters_remove_inert_knobs_and_are_never_clipped() -> None:
    parameters = _selected_parameters()
    parameters["mev_exact_subset_max_n"] = 8.0
    with pytest.raises(ValueError, match="unknown parameter"):
        evaluate_mev(_scenarios(), parameters)

    parameters.pop("mev_exact_subset_max_n")
    parameters["mev_search_budget_ms"] = 12_001.0
    with pytest.raises(ValueError, match="outside hard limits"):
        evaluate_mev(_scenarios(), parameters)
    assert parameters["mev_search_budget_ms"] == 12_001.0
