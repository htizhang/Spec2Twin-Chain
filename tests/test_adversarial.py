from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin.tasks.adversarial import (
    PARAMETER_LIMITS,
    evaluate_adversarial,
    load_adversarial_scenarios,
)

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_1b_adversarial"


def _json(relative_path: str) -> dict[str, object]:
    return json.loads((EXPERIMENT / relative_path).read_text(encoding="utf-8"))


def _selected_parameters() -> dict[str, float]:
    committed = _json("results/calibrated_parameters.json")["best_configuration"]
    return {name: committed[name] for name in PARAMETER_LIMITS}


def _scenarios():
    names = _json("config.json")["task"]["scenarios"]
    return load_adversarial_scenarios(tuple(EXPERIMENT / name for name in names))


def test_adversarial_selected_configuration_reproduces_committed_results() -> None:
    expected_score = _json("results/score_report.json")
    expected_oracle = _json("results/detection_oracle_report.json")
    expected_fingerprints = _json("results/fingerprint_report.json")
    expected_stability = _json("results/stability_impact_table.json")
    expected_paper_row = _json("results/paper_table_adversarial.json")["rows"][0]
    committed_frontier = _json("results/attack_frontier_table.json")

    result = evaluate_adversarial(
        _scenarios(),
        _selected_parameters(),
    )

    assert result.objectives == expected_score["objective_values"]
    assert result.objectives == {
        name: expected_paper_row[name] for name in ("J_fit", "J_stab", "J_cost")
    }
    assert result.runtime_metrics == expected_score["runtime_metrics"]
    assert result.oracle_rows == expected_oracle["rows"]
    assert result.fingerprint_rows == expected_fingerprints["rows"]
    assert result.stability_rows == expected_stability["rows"]
    assert len(result.oracle_rows) == expected_paper_row["attack_classes"]
    assert len(result.fingerprint_rows) == expected_paper_row["fingerprint_classes"]
    assert len(committed_frontier["rows"]) == expected_paper_row["frontier_rows"]
    assert result.guardrails_satisfied is expected_paper_row["guardrails_satisfied"]
    assert list(result.violations) == expected_score["violations"]
    assert result.guardrails_satisfied is expected_score["constraints_satisfied"]


def test_adversarial_scenarios_load_in_original_pack_order() -> None:
    scenario_names = _json("config.json")["task"]["scenarios"]
    scenarios = _scenarios()

    assert tuple(scenario_names) == (
        "fixtures/attack_scenario_mempool_spam.json",
        "fixtures/attack_scenario_frontrunning_injection.json",
        "fixtures/attack_scenario_eclipse_network_impairment.json",
        "fixtures/attack_scenario_selfish_mining_timing.json",
        "fixtures/attack_scenario_covert_replacement.json",
    )
    assert tuple(item.scenario_id for item in scenarios) == (
        "attack_mempool_spam",
        "attack_frontrunning_injection",
        "attack_eclipse_network_impairment",
        "attack_selfish_mining_timing",
        "attack_covert_replacement",
    )


def test_adversarial_removes_global_concealment_and_never_clips() -> None:
    parameters = _selected_parameters()
    parameters["concealment_strength"] = 0.95
    with pytest.raises(ValueError, match="unknown parameter"):
        evaluate_adversarial(_scenarios(), parameters)

    parameters.pop("concealment_strength")
    parameters["adversary_budget"] = 176.0
    with pytest.raises(ValueError, match="outside hard limits"):
        evaluate_adversarial(_scenarios(), parameters)
    assert parameters["adversary_budget"] == 176.0


def test_adversarial_rejects_empty_and_too_short_scenario_inputs(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="at least one scenario"):
        evaluate_adversarial((), _selected_parameters())
    with pytest.raises(ValueError, match="at least one scenario path"):
        load_adversarial_scenarios(())

    payload = _json("fixtures/attack_scenario_mempool_spam.json")
    payload["expected_disruption_profile"] = payload["expected_disruption_profile"][:1]
    payload["expected_detectability_profile"] = payload[
        "expected_detectability_profile"
    ][:1]
    path = tmp_path / "short.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="at least two points"):
        load_adversarial_scenarios((path,))
