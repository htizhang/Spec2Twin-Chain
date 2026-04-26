from __future__ import annotations

import json

import pytest

from dt_builder_backend.mev_pbs.fixture_loader import (
    SlotFixtureValidationError,
    default_fixture_pack_root,
    load_fixture_pack,
    load_slot_fixture,
)
from dt_builder_backend.mev_pbs.slot_schema import (
    BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE,
    REFERENCE_POLICY_CONFLICT_AWARE_EXACT,
    compute_reference_outcome,
)


REFERENCE_FIXTURE_RELATIVE_PATH = "fixtures/slot_2_2a_reference_0001.json"


def _load_reference_payload() -> tuple[object, dict[str, object]]:
    fixture_path = default_fixture_pack_root() / REFERENCE_FIXTURE_RELATIVE_PATH
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    return fixture_path, payload


def test_load_fixture_pack_success() -> None:
    pack = load_fixture_pack()

    assert pack.pack_id == "phase6_wave1_part2_mev"
    assert pack.schema_version == "1.0.0"
    assert len(pack.fixtures) == 1

    fixture = pack.fixtures[0]
    assert fixture.slot_id == "slot_2_2a_reference_0001"
    assert fixture.parent_block_id == "0x1111111111111111111111111111111111111111"
    assert fixture.time_budget_ms == 5000
    assert fixture.baseline_outcome.policy == BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE
    assert fixture.reference_outcome.policy == REFERENCE_POLICY_CONFLICT_AWARE_EXACT
    assert fixture.perturbations.latency_ms_by_bundle["bundle_beta"] == 300
    assert fixture.perturbations.risk_discount_bps_by_bundle["bundle_beta"] == 250


def test_load_slot_fixture_rejects_missing_budget(tmp_path) -> None:
    fixture_path, payload = _load_reference_payload()
    payload.pop("time_budget_ms")
    candidate = tmp_path / fixture_path.name
    candidate.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    with pytest.raises(SlotFixtureValidationError, match="time_budget_ms"):
        load_slot_fixture(candidate)


def test_load_slot_fixture_rejects_bundle_without_value_or_gas(tmp_path) -> None:
    fixture_path, payload = _load_reference_payload()
    first_bundle = payload["candidate_bundles"][0]
    assert isinstance(first_bundle, dict)
    first_bundle.pop("gross_value_eth", None)
    first_bundle.pop("gas_used", None)
    candidate = tmp_path / fixture_path.name
    candidate.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    with pytest.raises(
        SlotFixtureValidationError,
        match=r"candidate_bundles\[0\].*(gross_value_eth|gas_used)",
    ):
        load_slot_fixture(candidate)


def test_reference_outcome_is_deterministic() -> None:
    fixture = load_fixture_pack().fixtures[0]

    computed = compute_reference_outcome(fixture)

    assert computed == fixture.reference_outcome
    assert computed.selected_bundle_ids == ("bundle_alpha", "bundle_beta")
    assert computed.total_value_eth == pytest.approx(4.0575)
    assert computed.total_latency_ms == 4200
    assert computed.total_gas_used == 300000
