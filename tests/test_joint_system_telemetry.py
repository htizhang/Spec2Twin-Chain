"""Tests for JointSystemTelemetry — Wave 2, Phase 9."""

from __future__ import annotations

import json

import pytest

from dt_builder_backend.adversarial import (
    AdversaryPolicyEvaluator,
    JointSystemTelemetry,
    load_fixture_pack,
)
from dt_builder_backend.adversarial.joint_system_telemetry import build_joint_telemetry


@pytest.fixture(scope="module")
def fixture_pack():
    return load_fixture_pack()


def _scenario_by_id(pack, scenario_id: str):
    for s in pack:
        if s.scenario_id == scenario_id:
            return s
    raise KeyError(f"scenario {scenario_id!r} not found")


def _build_telemetry_for(scenario):
    ev = AdversaryPolicyEvaluator(
        adversary_intensity=0.7,
        concealment_strength=0.2,
        attack_timing_offset_ms=0.0,
        observation_rate=0.9,
        disturbance_amplitude=1.0,
        defense_threshold=0.5,
        detection_sensitivity=0.5,
        adversary_budget=scenario.adversary_budget,
    )
    metrics = ev.evaluate(scenario).runtime_metrics
    return build_joint_telemetry(scenario, metrics)


# ---------------------------------------------------------------------------
# Named tests from task spec
# ---------------------------------------------------------------------------

def test_telemetry_reconciles_environment_and_adversary_sides(fixture_pack):
    """JointSystemTelemetry must include both environment and adversary summaries."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    telemetry = _build_telemetry_for(scenario)
    assert telemetry.scenario_id == scenario.scenario_id
    assert telemetry.environment is not None
    assert telemetry.adversary is not None
    assert telemetry.environment.block_count > 0
    assert telemetry.adversary.attack_class == scenario.attack_class


def test_telemetry_no_silent_schema_drift(fixture_pack):
    """Environment and adversary side field names must not overlap."""
    scenario = _scenario_by_id(fixture_pack, "attack_frontrunning_injection")
    # Build telemetry — __post_init__ raises if field names conflict
    telemetry = _build_telemetry_for(scenario)
    env_keys = set(telemetry.environment.__dataclass_fields__.keys())  # type: ignore[attr-defined]
    adv_keys = set(telemetry.adversary.__dataclass_fields__.keys())  # type: ignore[attr-defined]
    overlap = env_keys & adv_keys
    assert overlap == set(), (
        f"Schema drift: environment and adversary sides share field names: {overlap}"
    )


def test_telemetry_round_trips_to_dict(fixture_pack):
    """to_dict() must produce a JSON-serialisable dict with expected keys."""
    scenario = _scenario_by_id(fixture_pack, "attack_covert_replacement")
    telemetry = _build_telemetry_for(scenario)
    d = telemetry.to_dict()
    assert "scenario_id" in d
    assert "environment" in d
    assert "adversary" in d
    # Must be JSON serialisable
    json_str = json.dumps(d)
    restored = json.loads(json_str)
    assert restored["scenario_id"] == scenario.scenario_id


# ---------------------------------------------------------------------------
# Additional coverage from test-spec §Wave 2
# ---------------------------------------------------------------------------

def test_telemetry_includes_disruption_and_detectability(fixture_pack):
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    telemetry = _build_telemetry_for(scenario)
    d = telemetry.to_dict()
    adv = d["adversary"]
    assert "disruption_magnitude" in adv
    assert "detectability_anomaly_score" in adv


def test_telemetry_payload_is_bounded_summary_not_raw_fixture(fixture_pack):
    """Telemetry to_dict must not contain raw disruption/detectability profile lists."""
    scenario = _scenario_by_id(fixture_pack, "attack_eclipse_network_impairment")
    telemetry = _build_telemetry_for(scenario)
    d = telemetry.to_dict()
    # Raw fixture profiles must not appear as lists in the telemetry payload
    assert "expected_disruption_profile" not in d
    assert "expected_detectability_profile" not in d
    assert "expected_disruption_profile" not in d.get("environment", {})
    assert "expected_disruption_profile" not in d.get("adversary", {})


def test_telemetry_is_serializable_to_json(fixture_pack):
    for scenario in fixture_pack:
        telemetry = _build_telemetry_for(scenario)
        json_str = telemetry.to_json()
        restored = json.loads(json_str)
        assert restored["scenario_id"] == scenario.scenario_id
