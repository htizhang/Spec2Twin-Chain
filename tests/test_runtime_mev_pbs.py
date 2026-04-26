from __future__ import annotations

from dt_builder_backend.runtime.engine.state import OrchestratorState
from dt_builder_backend.runtime.handlers.mev_pbs import run


def _state(**config):
    return OrchestratorState(
        tick=1,
        max_ticks=10,
        seed=0,
        profile_name="deterministic_opt",
        profile_metadata={},
        config=dict(config),
        runtime={"pending_txs": 100},
        backend_name="core",
    )


def test_simple_builder_efficiency_fallback_still_sets_candidate_txs() -> None:
    state = _state(builder_efficiency=0.5)

    result = run(state)

    assert result.runtime["candidate_txs"] == 50
    assert result.runtime["builder_efficiency"] == 0.5


def test_fixture_policy_sets_mev_runtime_telemetry() -> None:
    state = _state(
        builder_efficiency=0.8,
        mev_fixture_path="paper_experiments/config/part2_mev/fixtures/slot_2_2a_reference_0001.json",
        mev_candidate_bundle_limit=2,
    )

    result = run(state)

    assert result.runtime["candidate_txs"] == 5
    assert result.runtime["mev_captured_value"] > 0.0
    assert result.runtime["mev_capture_rate"] > 0.0
    assert result.runtime["mev_valid_block"] is True
    assert result.backend_metrics["mev_capture_rate"] > 0.0


def test_invalid_conflict_sets_guardrail_violation_metric() -> None:
    state = _state(
        builder_efficiency=0.8,
        mev_fixture_path="paper_experiments/config/part2_mev/fixtures/slot_2_2a_reference_0001.json",
        mev_candidate_bundle_limit=2,
        mev_allow_conflicting_bundles=True,
        mev_latency_penalty_weight=1.0,
    )

    result = run(state)

    assert result.runtime["mev_invalid_conflict_count"] > 0
    assert result.runtime["mev_valid_block"] is False
    assert "mev_invalid_block" in result.safety_events


def test_mev_risk_cap_rejects_high_risk_bundle() -> None:
    state = _state(
        builder_efficiency=0.8,
        mev_fixture_path="paper_experiments/config/part2_mev/fixtures/slot_2_2a_reference_0001.json",
        mev_candidate_bundle_limit=2,
        mev_risk_cap=100,
    )

    result = run(state)

    assert result.runtime["mev_risk_cap_breaches"] > 0
    assert result.runtime["candidate_txs"] == 4


def test_mev_risk_cap_allows_bundles_within_threshold() -> None:
    state = _state(
        builder_efficiency=0.8,
        mev_fixture_path="paper_experiments/config/part2_mev/fixtures/slot_2_2a_reference_0001.json",
        mev_candidate_bundle_limit=2,
        mev_risk_cap=500,
    )

    result = run(state)

    assert result.runtime["mev_risk_cap_breaches"] == 0
    assert result.runtime["candidate_txs"] == 5
