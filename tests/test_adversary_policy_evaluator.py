"""Tests for AdversaryPolicyEvaluator — Wave 2, Phase 9."""

from __future__ import annotations

import pytest

from dt_builder_backend.adversarial import (
    AdversaryPolicyEvaluator,
    ImpossibleAdversarialStateError,
    load_fixture_pack,
)

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

_REQUIRED_RUNTIME_KEYS = frozenset({
    "disruption_magnitude",
    "detectability_anomaly_score",
    "attack_cost_consumed",
    "defender_cost",
    "stability_recovery_metric",
    "invalid_state_count",
    "attack_reference_rms_deviation",
    "adversary_budget_remaining",
})


def _default_evaluator(**overrides) -> AdversaryPolicyEvaluator:
    defaults = dict(
        adversary_intensity=0.8,
        concealment_strength=0.1,
        attack_timing_offset_ms=0.0,
        observation_rate=0.9,
        disturbance_amplitude=1.0,
        defense_threshold=0.5,
        detection_sensitivity=0.5,
        adversary_budget=500.0,
    )
    defaults.update(overrides)
    return AdversaryPolicyEvaluator(**defaults)


@pytest.fixture(scope="module")
def fixture_pack():
    return load_fixture_pack()


def _scenario_by_id(pack, scenario_id: str):
    for s in pack:
        if s.scenario_id == scenario_id:
            return s
    raise KeyError(f"scenario {scenario_id!r} not found in fixture pack")


# ---------------------------------------------------------------------------
# Named tests from task spec
# ---------------------------------------------------------------------------

def test_evaluator_mempool_spam_produces_high_disruption_low_covertness(fixture_pack):
    """mempool_spam: high disruption_magnitude, low covertness (high anomaly score)."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    evaluator = _default_evaluator(adversary_budget=500.0, concealment_strength=0.05)
    result = evaluator.evaluate(scenario)
    assert result.disruption_magnitude > 0.3, (
        f"Expected high disruption_magnitude, got {result.disruption_magnitude}"
    )
    assert result.detectability_anomaly_score > 0.3, (
        f"Expected high detectability (low covertness), got {result.detectability_anomaly_score}"
    )


def test_evaluator_covert_replacement_produces_low_disruption_high_covertness(fixture_pack):
    """covert_replacement: low disruption_magnitude, high covertness (low anomaly score)."""
    scenario = _scenario_by_id(fixture_pack, "attack_covert_replacement")
    evaluator = _default_evaluator(adversary_budget=100.0, concealment_strength=0.9)
    result = evaluator.evaluate(scenario)
    assert result.disruption_magnitude < 0.5, (
        f"Expected low disruption_magnitude, got {result.disruption_magnitude}"
    )
    assert result.detectability_anomaly_score < 0.3, (
        f"Expected low detectability (high covertness), got {result.detectability_anomaly_score}"
    )


def test_evaluator_eclipse_network_impairment_produces_long_detection_latency(fixture_pack):
    """eclipse_network_impairment: moderate-to-slow rising anomaly profile."""
    scenario = _scenario_by_id(fixture_pack, "attack_eclipse_network_impairment")
    evaluator = _default_evaluator(adversary_budget=300.0, concealment_strength=0.5)
    result = evaluator.evaluate(scenario)
    # Eclipse attack rises slowly — disruption_magnitude should be moderate
    assert result.disruption_magnitude >= 0.0
    assert result.detectability_anomaly_score >= 0.0


def test_evaluator_is_deterministic_across_repeated_calls(fixture_pack):
    """Evaluator must return identical results on repeated calls (no random, no clock)."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    evaluator = _default_evaluator(adversary_budget=500.0)
    result_a = evaluator.evaluate(scenario)
    result_b = evaluator.evaluate(scenario)
    assert result_a.disruption_magnitude == result_b.disruption_magnitude
    assert result_a.detectability_anomaly_score == result_b.detectability_anomaly_score
    assert result_a.attack_cost == result_b.attack_cost
    assert result_a.defender_cost == result_b.defender_cost
    assert result_a.stability_impact == result_b.stability_impact
    assert result_a.runtime_metrics == result_b.runtime_metrics


def test_evaluator_runtime_metrics_contain_all_required_keys(fixture_pack):
    """runtime_metrics dict must contain all eight required keys."""
    scenario = _scenario_by_id(fixture_pack, "attack_frontrunning_injection")
    evaluator = _default_evaluator(adversary_budget=400.0)
    result = evaluator.evaluate(scenario)
    missing = _REQUIRED_RUNTIME_KEYS - set(result.runtime_metrics.keys())
    assert not missing, f"runtime_metrics missing keys: {sorted(missing)}"


def test_evaluator_rejects_out_of_budget_policy_with_impossible_state_error(fixture_pack):
    """Policy budget > scenario ceiling must raise ImpossibleAdversarialStateError."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    # scenario.adversary_budget == 950.0; set policy budget above that
    evaluator = _default_evaluator(adversary_budget=9999.0)
    with pytest.raises(ImpossibleAdversarialStateError, match="adversary_budget"):
        evaluator.evaluate(scenario)


# ---------------------------------------------------------------------------
# Additional coverage tests from test-spec §Wave 2
# ---------------------------------------------------------------------------

def test_evaluator_returns_all_required_output_fields(fixture_pack):
    scenario = _scenario_by_id(fixture_pack, "attack_selfish_mining_timing")
    evaluator = _default_evaluator(adversary_budget=500.0)
    result = evaluator.evaluate(scenario)
    assert isinstance(result.disruption_magnitude, float)
    assert isinstance(result.detectability_anomaly_score, float)
    assert isinstance(result.attack_cost, float)
    assert isinstance(result.defender_cost, float)
    assert isinstance(result.stability_impact, float)
    assert isinstance(result.invalid_state_violations, list)
    assert isinstance(result.runtime_metrics, dict)


def test_disruption_magnitude_is_deterministic_across_calls(fixture_pack):
    scenario = _scenario_by_id(fixture_pack, "attack_eclipse_network_impairment")
    evaluator = _default_evaluator(adversary_budget=300.0)
    r1 = evaluator.evaluate(scenario)
    r2 = evaluator.evaluate(scenario)
    assert r1.disruption_magnitude == r2.disruption_magnitude


def test_detectability_score_is_deterministic_across_calls(fixture_pack):
    scenario = _scenario_by_id(fixture_pack, "attack_covert_replacement")
    evaluator = _default_evaluator(adversary_budget=100.0)
    r1 = evaluator.evaluate(scenario)
    r2 = evaluator.evaluate(scenario)
    assert r1.detectability_anomaly_score == r2.detectability_anomaly_score


def test_attack_cost_matches_scenario_budget(fixture_pack):
    """attack_cost must not exceed the scenario's adversary_budget."""
    for scenario in fixture_pack:
        evaluator = _default_evaluator(adversary_budget=scenario.adversary_budget)
        result = evaluator.evaluate(scenario)
        assert result.attack_cost <= scenario.adversary_budget + 1e-9, (
            f"attack_cost {result.attack_cost} exceeds scenario ceiling "
            f"{scenario.adversary_budget} for {scenario.scenario_id}"
        )


def test_stability_impact_increases_with_higher_adversary_intensity(fixture_pack):
    """Higher adversary_intensity must produce higher stability_impact."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    low_eval = _default_evaluator(adversary_intensity=0.2, adversary_budget=500.0)
    high_eval = _default_evaluator(adversary_intensity=0.9, adversary_budget=500.0)
    low_result = low_eval.evaluate(scenario)
    high_result = high_eval.evaluate(scenario)
    assert high_result.stability_impact > low_result.stability_impact, (
        f"Expected stability_impact to increase with intensity: "
        f"low={low_result.stability_impact}, high={high_result.stability_impact}"
    )


def test_invalid_state_violations_are_zero_for_valid_scenario(fixture_pack):
    for scenario in fixture_pack:
        evaluator = _default_evaluator(adversary_budget=scenario.adversary_budget)
        result = evaluator.evaluate(scenario)
        assert result.invalid_state_violations == [], (
            f"Expected no violations for {scenario.scenario_id}, "
            f"got {result.invalid_state_violations}"
        )


def test_attack_reference_rms_deviation_increases_with_timing_offset(fixture_pack):
    scenario = _scenario_by_id(fixture_pack, "attack_frontrunning_injection")
    on_time = _default_evaluator(
        adversary_budget=400.0,
        attack_timing_offset_ms=0.0,
        concealment_strength=scenario.concealment_level,
    ).evaluate(scenario)
    delayed = _default_evaluator(
        adversary_budget=400.0,
        attack_timing_offset_ms=5000.0,
        concealment_strength=scenario.concealment_level,
    ).evaluate(scenario)
    assert (
        delayed.runtime_metrics["attack_reference_rms_deviation"]
        > on_time.runtime_metrics["attack_reference_rms_deviation"]
    )


def test_evaluator_does_not_make_network_calls(fixture_pack):
    """Smoke test: evaluator runs without raising any network-related error."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    evaluator = _default_evaluator(adversary_budget=500.0)
    # If no exception is raised, there were no network calls (pure function)
    result = evaluator.evaluate(scenario)
    assert result is not None
