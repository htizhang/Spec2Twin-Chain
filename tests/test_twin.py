from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin.spec import Architecture, NumericRange
from spec2twin.twin import InvalidTheta, run_twin

MIGRATION_PATH = Path(__file__).parent / "data" / "twin_migration.json"
MODULE_BRANCH_CASES = {
    "oracles_and_agents": frozenset({"oracles", "agents"}),
    "agents_alone": frozenset({"agents"}),
    "mev_pbs_alone": frozenset({"mev_pbs"}),
    "all_runtime_modules": frozenset({"oracles", "agents", "mev_pbs"}),
}


def _architecture(case: dict[str, object]) -> Architecture:
    theta = case["theta"]
    assert isinstance(theta, dict)
    return Architecture(
        family=str(case["family"]),
        modules=frozenset(case["modules"]),
        bounds={name: NumericRange(value, value) for name, value in theta.items()},
    )


@pytest.mark.parametrize(
    "case",
    json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"],
    ids=lambda case: case["name"],
)
def test_twin_matches_v0_1_0_migration_kpis(case: dict[str, object]) -> None:
    theta = case["theta"]
    assert isinstance(theta, dict)

    kpis = run_twin(
        _architecture(case),
        theta,
        horizon=case["horizon"],
        seed=case["seed"],
    )

    assert kpis == case["kpis"]


def test_migration_fixture_reaches_every_module_dependent_branch() -> None:
    cases = {
        case["name"]: case
        for case in json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"]
    }

    for name, expected_modules in MODULE_BRANCH_CASES.items():
        case = cases[name]
        optional_modules = frozenset(case["modules"]) & frozenset(
            {"oracles", "agents", "mev_pbs"}
        )
        assert optional_modules == expected_modules
        assert case["theta"]["execution_jitter"] > 0.0


def test_twin_rejects_theta_outside_architecture_without_clipping() -> None:
    case = json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"][0]
    theta = dict(case["theta"])
    theta["network_latency_ms"] = 0.5

    with pytest.raises(InvalidTheta) as error:
        run_twin(
            _architecture(case),
            theta,
            horizon=case["horizon"],
            seed=case["seed"],
        )

    assert [(item.code, item.path) for item in error.value.violations] == [
        ("value_outside_architecture_range", "theta.network_latency_ms")
    ]
    assert theta["network_latency_ms"] == 0.5


def test_twin_requires_every_theta_value_and_valid_run_controls() -> None:
    case = json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"][0]
    theta = dict(case["theta"])
    theta.pop("gas_per_tx")

    with pytest.raises(InvalidTheta, match="missing_value:theta.gas_per_tx"):
        run_twin(_architecture(case), theta, horizon=33, seed=7)
    with pytest.raises(ValueError, match="horizon must be a positive integer"):
        run_twin(_architecture(case), case["theta"], horizon=0, seed=7)
    with pytest.raises(ValueError, match="seed must be an integer"):
        run_twin(_architecture(case), case["theta"], horizon=33, seed=True)
