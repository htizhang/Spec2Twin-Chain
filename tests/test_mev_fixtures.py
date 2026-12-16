from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from spec2twin.tasks.mev import evaluate_mev, generate_fixtures, load_mev_scenarios
from spec2twin.twin import load_calibrated_twin, trace_twin

ROOT = Path(__file__).parents[1]
EXPERIMENT = ROOT / "experiments" / "part2_2a_mev"
FIXTURE = EXPERIMENT / "fixtures" / "slot_2_2a_reference_0001.json"
TWIN = load_calibrated_twin(
    ROOT / "experiments" / "part1_calibration" / "results" / "calibrated_twin.json"
)
OUTCOME_KEYS = {
    "policy",
    "selected_bundle_ids",
    "total_value_eth",
    "total_gas_used",
    "total_latency_ms",
}


def _payload() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _evaluate(search: float, reserve: float):
    return evaluate_mev(
        load_mev_scenarios((FIXTURE,)),
        {"mev_search_budget_ms": search, "mev_timeout_reserve_ms": reserve},
    )


def test_generation_is_deterministic_and_reproduces_the_committed_fixture(
    tmp_path: Path,
) -> None:
    for run in ("first", "second"):
        directory = tmp_path / run
        (directory / "fixtures").mkdir(parents=True)
        shutil.copy(EXPERIMENT / "config.json", directory / "config.json")
        generate_fixtures(TWIN, directory)
        written = directory / "fixtures" / FIXTURE.name
        assert written.read_bytes() == FIXTURE.read_bytes()


def test_fixture_keeps_its_schema_and_the_loader_ignores_provenance(
    tmp_path: Path,
) -> None:
    payload = _payload()

    assert set(payload) == {
        "schema_version",
        "slot_id",
        "parent_block_id",
        "time_budget_ms",
        "mempool_summary",
        "candidate_bundles",
        "baseline_outcome",
        "reference_outcome",
        "perturbations",
        "provenance",
    }
    assert {key: type(value) for key, value in payload["mempool_summary"].items()} == {
        "pending_tx_count": int,
        "private_tx_count": int,
        "total_gas_estimate": int,
        "total_expected_value_eth": float,
        "top_of_block_value_eth": float,
    }
    for bundle in payload["candidate_bundles"]:
        assert set(bundle) == {
            "bundle_id",
            "builder_id",
            "tx_count",
            "gas_used",
            "gross_value_eth",
            "latency_ms",
            "conflict_keys",
        }
    assert set(payload["baseline_outcome"]) == OUTCOME_KEYS
    assert set(payload["reference_outcome"]) == OUTCOME_KEYS
    assert set(payload["perturbations"]) == {
        "latency_ms_by_bundle",
        "additional_conflict_keys_by_bundle",
        "risk_discount_bps_by_bundle",
    }

    del payload["provenance"]
    stripped = tmp_path / FIXTURE.name
    stripped.write_text(json.dumps(payload), encoding="utf-8")
    assert load_mev_scenarios((stripped,)) == load_mev_scenarios((FIXTURE,))


def test_slot_numbers_come_from_the_calibrated_twin() -> None:
    payload = _payload()
    theta = TWIN.theta
    rows = trace_twin(TWIN.architecture, theta, horizon=TWIN.horizon, seed=TWIN.seed)
    slot = rows[-1]
    budget = payload["time_budget_ms"]
    capacity = slot["capacity"]
    bundles = {bundle["bundle_id"]: bundle for bundle in payload["candidate_bundles"]}
    reference = payload["reference_outcome"]

    assert abs(budget - 1000.0 * theta["block_interval_sec"] / 3.0) <= 0.5
    assert payload["mempool_summary"]["pending_tx_count"] == slot["pending_before"]
    assert payload["provenance"]["slot_block_capacity_tx"] == capacity
    assert payload["provenance"]["slot_block_executed_tx"] == slot["executed"]
    for bundle in bundles.values():
        assert bundle["gas_used"] == bundle["tx_count"] * theta["gas_per_tx"]
        assert bundle["latency_ms"] == round(bundle["tx_count"] * budget / capacity)
    selected = [bundles[name] for name in reference["selected_bundle_ids"]]
    assert sum(bundle["tx_count"] for bundle in selected) <= capacity
    assert reference["total_gas_used"] <= theta["block_gas_limit"]
    assert reference["total_value_eth"] > payload["baseline_outcome"]["total_value_eth"]


@pytest.mark.parametrize(("search", "reserve"), ((12_000.0, 0.0), (6_000.0, 573.3)))
def test_hand_thetas_reach_the_reference_within_the_budget(
    search: float, reserve: float
) -> None:
    payload = _payload()
    reference = payload["reference_outcome"]

    result = _evaluate(search, reserve)

    assert result.objectives["J_fit"] == 0.0
    assert result.objectives["J_stab"] == 0.0
    assert result.violations == ()
    assert result.runtime_metrics["mev_valid_block"] is True
    selected = result.conflict_report["selected_bundle_ids"]
    assert selected == reference["selected_bundle_ids"]
    assert result.runtime_metrics["mev_available_value"] == reference["total_value_eth"]
    latency = result.runtime_metrics["mev_selected_bundle_latency_ms"]
    assert latency == reference["total_latency_ms"]
    assert latency <= min(payload["time_budget_ms"], search) - round(reserve)


def test_a_reserve_beyond_the_slack_misses_the_reference() -> None:
    payload = _payload()
    slack = payload["time_budget_ms"] - payload["reference_outcome"]["total_latency_ms"]

    assert _evaluate(12_000.0, float(slack)).objectives["J_fit"] == 0.0
    assert _evaluate(12_000.0, float(slack + 1)).objectives["J_fit"] > 0.0
