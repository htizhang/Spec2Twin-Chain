"""Tests for impossible-state rejection guardrails — Wave 2, Phase 9."""

from __future__ import annotations

import pytest

from dt_builder_backend.adversarial import (
    AdversaryPolicyEvaluator,
    ImpossibleAdversarialStateError,
    load_fixture_pack,
)
from dt_builder_backend.adversarial.fixture_loader import (
    AdversarialFixtureValidationError,
    AttackScenario,
    DetectabilityPoint,
    DisruptionPoint,
)


@pytest.fixture(scope="module")
def fixture_pack():
    return load_fixture_pack()


def _scenario_by_id(pack, scenario_id: str):
    for s in pack:
        if s.scenario_id == scenario_id:
            return s
    raise KeyError(f"scenario {scenario_id!r} not found")


def _make_scenario(**overrides) -> AttackScenario:
    """Build a minimal valid AttackScenario with optional field overrides."""
    defaults: dict = dict(
        scenario_id="test_scenario",
        attack_class="mempool_spam",
        attack_channel="tx_pool",
        adversary_budget=500.0,
        concealment_level=0.1,
        expected_disruption_profile=(
            DisruptionPoint(block=0, disruption=0.0),
            DisruptionPoint(block=1, disruption=0.5),
        ),
        expected_detectability_profile=(
            DetectabilityPoint(block=0, anomaly_score=0.0),
            DetectabilityPoint(block=1, anomaly_score=0.7),
        ),
        mempool_baseline_snapshot_ref="paper_experiments/config/part1/baseline.json",
        perturbation_fields={},
    )
    defaults.update(overrides)
    return AttackScenario(**defaults)


def _default_evaluator(**overrides) -> AdversaryPolicyEvaluator:
    defaults = dict(
        adversary_intensity=0.8,
        concealment_strength=0.1,
        attack_timing_offset_ms=0.0,
        observation_rate=0.9,
        disturbance_amplitude=1.0,
        defense_threshold=0.5,
        detection_sensitivity=0.5,
        adversary_budget=400.0,
    )
    defaults.update(overrides)
    return AdversaryPolicyEvaluator(**defaults)


# ---------------------------------------------------------------------------
# Named tests from task spec
# ---------------------------------------------------------------------------

def test_impossible_attack_vector_budget_overflow_rejected(fixture_pack):
    """Policy adversary_budget > scenario ceiling must be rejected."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    # scenario.adversary_budget == 950.0; use 10000 to trigger rejection
    evaluator = _default_evaluator(adversary_budget=10000.0)
    with pytest.raises(ImpossibleAdversarialStateError, match="adversary_budget"):
        evaluator.evaluate(scenario)


def test_impossible_attack_vector_unknown_channel_rejected():
    """Scenario with unrecognised attack_channel must be rejected."""
    # We cannot easily pass an invalid channel through the fixture loader
    # (it validates). Instead, we build a scenario directly bypassing validation.
    bad_scenario = _make_scenario(
        attack_channel="unknown_channel_xyz",
        # Override frozen field via object.__setattr__ is blocked for frozen dataclasses.
        # Instead, create via object creation with monkeypatched field.
    )
    # The evaluator checks the channel; channel "unknown_channel_xyz" is not in
    # _VALID_ATTACK_CHANNELS, so ImpossibleAdversarialStateError is raised.
    evaluator = _default_evaluator(adversary_budget=400.0)
    with pytest.raises(ImpossibleAdversarialStateError, match="attack_channel"):
        evaluator.evaluate(bad_scenario)


def test_impossible_attack_vector_negative_observation_rate_rejected(fixture_pack):
    """Negative observation_rate must be rejected as an impossible state."""
    scenario = _scenario_by_id(fixture_pack, "attack_mempool_spam")
    evaluator = _default_evaluator(adversary_budget=500.0, observation_rate=-0.1)
    with pytest.raises(ImpossibleAdversarialStateError, match="observation_rate"):
        evaluator.evaluate(scenario)


# ---------------------------------------------------------------------------
# Additional coverage from test-spec §Wave 2
# ---------------------------------------------------------------------------

def test_structurally_invalid_attack_vector_is_rejected_before_evaluation():
    """Budget overflow is detected before any evaluation logic runs."""
    scenario = _make_scenario(adversary_budget=100.0)
    evaluator = _default_evaluator(adversary_budget=9999.0)
    with pytest.raises(ImpossibleAdversarialStateError):
        evaluator.evaluate(scenario)


def test_adversary_targeting_nonexistent_component_produces_guardrail_violation():
    """Unknown attack_channel triggers the impossible-state guardrail."""
    scenario = _make_scenario(attack_channel="nonexistent_component")
    evaluator = _default_evaluator(adversary_budget=400.0)
    with pytest.raises(ImpossibleAdversarialStateError, match="attack_channel"):
        evaluator.evaluate(scenario)


def test_attack_exceeding_budget_ceiling_produces_guardrail_violation(fixture_pack):
    scenario = _scenario_by_id(fixture_pack, "attack_covert_replacement")
    # scenario.adversary_budget == 175.0; use 1000 to overflow
    evaluator = _default_evaluator(adversary_budget=1000.0)
    with pytest.raises(ImpossibleAdversarialStateError, match="adversary_budget"):
        evaluator.evaluate(scenario)


def test_valid_scenario_produces_no_impossible_state_violations(fixture_pack):
    """All five committed scenarios with matching budget must pass guardrails."""
    for scenario in fixture_pack:
        evaluator = _default_evaluator(adversary_budget=scenario.adversary_budget)
        result = evaluator.evaluate(scenario)
        assert result.invalid_state_violations == [], (
            f"Expected no violations for {scenario.scenario_id}, "
            f"got {result.invalid_state_violations}"
        )
