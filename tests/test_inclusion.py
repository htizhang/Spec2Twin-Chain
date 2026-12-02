from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin.tasks.inclusion import (
    PARAMETER_LIMITS,
    evaluate_inclusion,
    load_inclusion_scenarios,
)

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_2b_inclusion"


def _json(relative_path: str) -> dict[str, object]:
    return json.loads((EXPERIMENT / relative_path).read_text(encoding="utf-8"))


def _scenarios():
    names = _json("config.json")["task"]["scenarios"]
    return load_inclusion_scenarios(tuple(EXPERIMENT / name for name in names))


def _parameters(configuration: dict[str, object]) -> dict[str, float]:
    return {
        "inclusion_base_fee_multiplier": configuration["inclusion_base_fee_multiplier"],
        "inclusion_urgency_gain": configuration["inclusion_urgency_threshold"],
        "inclusion_replacement_bump_pct": configuration[
            "inclusion_replacement_bump_pct"
        ],
        "inclusion_target_horizon_blocks": configuration[
            "inclusion_target_horizon_blocks"
        ],
    }


def _selected() -> tuple[str, dict[str, float]]:
    configuration = _json("results/calibrated_parameters.json")["best_configuration"]
    return configuration["policy_family"], _parameters(configuration)


def test_inclusion_selected_configuration_reproduces_committed_results() -> None:
    policy_family, parameters = _selected()
    expected_score = _json("results/score_report.json")
    expected_comparison = _json("results/inclusion_comparison_report.json")
    expected_table = _json("results/paper_table_inclusion.json")

    result = evaluate_inclusion(_scenarios(), policy_family, parameters)

    assert result.objectives == expected_score["objective_values"]
    assert result.runtime_metrics == expected_score["runtime_metrics"]
    assert result.optimized_rows == expected_comparison["optimized_scenarios"]
    assert result.baselines["naive_low_fee"] == expected_comparison["naive_low_fee"]
    assert (
        result.baselines["conservative_high_fee"]
        == expected_comparison["conservative_high_fee"]
    )
    expected_numeric_rows = [
        {
            key: row[key]
            for key in (
                "fee_paid_gwei",
                "inclusion_at_N_min",
                "invalid_replacements",
                "overpayment_gwei",
            )
        }
        for row in expected_table["rows"]
    ]
    assert result.paper_rows == expected_numeric_rows
    assert list(result.violations) == expected_score["violations"]
    assert result.guardrails_satisfied is expected_score["constraints_satisfied"]


def test_inclusion_archive_members_recompute_their_committed_objectives() -> None:
    archive = _json("results/inner_optimization_frontier.json")
    scenarios = _scenarios()

    for member in archive["archive_members"]:
        configuration = member["configuration"]
        result = evaluate_inclusion(
            scenarios,
            configuration["policy_family"],
            _parameters(configuration),
        )
        assert result.objectives == member["objective_values"]
        assert result.guardrails_satisfied is member["constraints_satisfied"]


def test_inclusion_scenarios_load_in_original_pack_order() -> None:
    names = _json("config.json")["task"]["scenarios"]
    scenarios = _scenarios()

    assert names == [
        "fixtures/inclusion_scenario_low_congestion.json",
        "fixtures/inclusion_scenario_high_congestion.json",
        "fixtures/inclusion_scenario_fee_spike.json",
        "fixtures/inclusion_scenario_replacement.json",
        "fixtures/inclusion_scenario_target_horizon.json",
    ]
    assert [scenario.scenario_class for scenario in scenarios] == [
        "low_congestion",
        "high_congestion",
        "fee_spike",
        "replacement",
        "target_horizon",
    ]


def test_inclusion_rejects_empty_and_too_short_scenario_inputs(
    tmp_path: Path,
) -> None:
    policy_family, parameters = _selected()
    with pytest.raises(ValueError, match="at least one scenario"):
        evaluate_inclusion((), policy_family, parameters)
    with pytest.raises(ValueError, match="at least one scenario path"):
        load_inclusion_scenarios(())

    payload = _json("fixtures/inclusion_scenario_low_congestion.json")
    payload["time_horizon_blocks"] = 1
    payload["base_fee_gwei_trace"] = payload["base_fee_gwei_trace"][:1]
    payload["mempool_pressure_trace"] = payload["mempool_pressure_trace"][:1]
    path = tmp_path / "short.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="at least two blocks"):
        load_inclusion_scenarios((path,))


def test_inclusion_removes_inert_parameters_and_never_clips() -> None:
    policy_family, parameters = _selected()
    parameters["inclusion_fee_cap_eth"] = 0.1
    with pytest.raises(ValueError, match="unknown parameter"):
        evaluate_inclusion(_scenarios(), policy_family, parameters)

    parameters.pop("inclusion_fee_cap_eth")
    parameters["inclusion_urgency_gain"] = 1.1
    with pytest.raises(ValueError, match="outside hard limits"):
        evaluate_inclusion(_scenarios(), policy_family, parameters)
    assert parameters["inclusion_urgency_gain"] == 1.1


def test_inclusion_rejects_unknown_policy_family_without_fallback() -> None:
    _, parameters = _selected()
    with pytest.raises(ValueError, match="unknown policy family"):
        evaluate_inclusion(_scenarios(), "unknown", parameters)

    assert set(PARAMETER_LIMITS) == {
        "inclusion_base_fee_multiplier",
        "inclusion_urgency_gain",
        "inclusion_replacement_bump_pct",
        "inclusion_target_horizon_blocks",
    }
