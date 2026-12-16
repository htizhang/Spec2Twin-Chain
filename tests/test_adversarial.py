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
    committed = _json("results/reported.json")["selected"]["theta"]
    return {name: committed[name] for name in PARAMETER_LIMITS}


def _scenarios():
    names = _json("config.json")["task"]["scenarios"]
    return load_adversarial_scenarios(tuple(EXPERIMENT / name for name in names))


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
