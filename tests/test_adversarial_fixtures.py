from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import pytest

from spec2twin.tasks.adversarial import (
    AdversarialTask,
    evaluate_adversarial,
    generate_fixtures,
    load_adversarial_scenarios,
)
from spec2twin.twin import load_calibrated_twin

ROOT = Path(__file__).parents[1]
EXPERIMENT = ROOT / "experiments" / "part2_1b_adversarial"
TWIN = ROOT / "experiments" / "part1_calibration" / "results" / "calibrated_twin.json"
KEYS = [
    "scenario_id",
    "attack_class",
    "attack_channel",
    "adversary_budget",
    "concealment_level",
    "expected_disruption_profile",
    "expected_detectability_profile",
    "mempool_baseline_snapshot_ref",
    "perturbation_fields",
    "provenance",
]


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _names() -> list[str]:
    return _json(EXPERIMENT / "config.json")["task"]["scenarios"]


def _scenarios():
    return load_adversarial_scenarios(tuple(EXPERIMENT / name for name in _names()))


def test_generator_rewrites_the_committed_fixtures_byte_for_byte(
    tmp_path: Path,
) -> None:
    (tmp_path / "config.json").write_bytes((EXPERIMENT / "config.json").read_bytes())

    generate_fixtures(load_calibrated_twin(TWIN), tmp_path)

    for name in _names():
        assert (tmp_path / name).read_bytes() == (EXPERIMENT / name).read_bytes()


def test_generator_rejects_unknown_scenarios_and_short_twins(tmp_path: Path) -> None:
    twin = load_calibrated_twin(TWIN)
    config = _json(EXPERIMENT / "config.json")
    config["task"]["scenarios"] = ["fixtures/attack_scenario_unknown.json"]
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(ValueError, match="does not name an attack class"):
        generate_fixtures(twin, tmp_path)
    with pytest.raises(ValueError, match="must exceed 10 blocks"):
        generate_fixtures(dataclasses.replace(twin, horizon=10), tmp_path)
    assert not (tmp_path / "fixtures").exists()


def test_fixtures_keep_the_schema_and_derive_their_numbers() -> None:
    concealment = {}
    for name, scenario in zip(_names(), _scenarios(), strict=True):
        payload = _json(EXPERIMENT / name)
        disruption = [value for _, value in scenario.disruption_profile]
        anomaly = [value for _, value in scenario.detectability_profile]

        assert list(payload) == KEYS
        assert [block for block, _ in scenario.detectability_profile] == list(range(10))
        # Block 0 is never attacked and shares its seeds with the unattacked runs.
        assert disruption[0] == anomaly[0] == 0.0
        assert all(round(value, 2) == value for value in disruption + anomaly)
        assert payload["adversary_budget"] == round(100.0 * math.fsum(disruption), 2)
        provenance = payload["provenance"]
        assert payload["concealment_level"] == round(1.0 - max(anomaly), 2)
        assert provenance["seeds"] == 20_000
        assert (ROOT / payload["mempool_baseline_snapshot_ref"]).is_file()
        concealment[scenario.attack_class] = scenario.concealment_level

    # Measured on the twin: spam, frontrunning and covert replacement are visible,
    # eclipse and selfish-mining timing stay hidden.
    assert concealment == {
        "mempool_spam": 0.01,
        "frontrunning_injection": 0.01,
        "eclipse_network_impairment": 0.98,
        "selfish_mining_timing": 0.75,
        "covert_replacement": 0.01,
    }


def test_loader_ignores_the_provenance_object(tmp_path: Path) -> None:
    for name in _names():
        payload = _json(EXPERIMENT / name)
        del payload["provenance"]
        path = tmp_path / Path(name).name
        path.write_text(json.dumps(payload), encoding="utf-8")

        assert load_adversarial_scenarios((path,)) == load_adversarial_scenarios(
            (EXPERIMENT / name,)
        )


def test_hand_point_replays_every_generated_profile_exactly() -> None:
    scenarios = _scenarios()
    ranges = {
        name: tuple(bounds)
        for name, bounds in _json(EXPERIMENT / "config.json")["task"][
            "experiment_ranges"
        ].items()
    }
    # The reported setting fixes the intensity at 1 and keeps the amplitude in [1, 3].
    ranges |= {"adversary_intensity": (1.0, 1.0), "disturbance_amplitude": (1.0, 3.0)}
    task = AdversarialTask(scenarios, ranges)
    architecture, violations = task.parse(task.finite_space()[0])
    theta = {
        "adversary_intensity": 1.0,
        "disturbance_amplitude": 1.0,
        "attack_timing_offset_ms": 0.0,
        "observation_rate": 1.0,
        "adversary_budget": 25.0,
        "defense_threshold": 0.0,
        "detection_sensitivity": 0.5,
        **{
            f"{scenario.attack_class}_concealment_strength": scenario.concealment_level
            for scenario in scenarios
        },
    }
    assert violations == ()
    assert all(
        lower <= theta[name] <= upper
        for name, (lower, upper) in architecture.bounds.items()
    )

    result = task.evaluate(architecture, theta)
    oracle_rows = evaluate_adversarial(scenarios, theta).oracle_rows

    assert result.objectives["J_fit"] == 0.0
    assert [row["attack_class"] for row in oracle_rows if row["fingerprint_match"]] == [
        "mempool_spam",
        "frontrunning_injection",
        "covert_replacement",
    ]
    # The twin fills every block to capacity, so the transactions covert replacement
    # displaces stay pending and the pool monitor sees them from block 1.
    assert result.violations == ()
