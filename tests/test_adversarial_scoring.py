"""Wave 4 scoring and guardrail tests for the adversarial fingerprint evaluation (Phase 9).

Each test constructs a minimal runtime_metrics dict that mirrors what
``AdversaryPolicyEvaluator.evaluate()`` emits, wraps it in a simulation_result
dict, and invokes ``evaluate_scoring_plan`` against a compiled scoring plan
built from the objectives / guardrails in evaluation-adversarial-fingerprint.json.

The 8 keys emitted by AdversaryPolicyEvaluator.evaluate() as runtime_metrics:
  - disruption_magnitude
  - detectability_anomaly_score
  - attack_cost_consumed
  - defender_cost
  - stability_recovery_metric
  - invalid_state_count
  - attack_reference_rms_deviation
  - adversary_budget_remaining

No live network calls, no sleeping, no random state.
"""

from __future__ import annotations

import pytest

from dt_builder_backend.packages.scoring import evaluate_scoring_plan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sim(
    *,
    attack_reference_rms_deviation: float = 0.0,
    stability_recovery_metric: float = 0.0,
    attack_cost_consumed: float = 0.0,
    defender_cost: float = 0.0,
    disruption_magnitude: float = 0.0,
    detectability_anomaly_score: float = 0.0,
    invalid_state_count: float = 0.0,
    adversary_budget_remaining: float = 1.0,
) -> dict[str, object]:
    """Return a simulation_result whose top-level numeric keys land in ``raw``."""
    return {
        "dt_kpis": {},
        "episode_kpis": {},
        "attack_reference_rms_deviation": attack_reference_rms_deviation,
        "stability_recovery_metric": stability_recovery_metric,
        "attack_cost_consumed": attack_cost_consumed,
        "defender_cost": defender_cost,
        "disruption_magnitude": disruption_magnitude,
        "detectability_anomaly_score": detectability_anomaly_score,
        "invalid_state_count": invalid_state_count,
        "adversary_budget_remaining": adversary_budget_remaining,
    }


def _j_fit_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [
            {
                "name": "J_fit",
                "expression": "raw.attack_reference_rms_deviation",
                "weight": 1.0,
                "direction": "min",
                "fallback_value": 0.0,
            }
        ],
        "constraints": [],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _j_stab_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [
            {
                "name": "J_stab",
                "expression": "raw.stability_recovery_metric",
                "weight": 1.0,
                "direction": "min",
                "fallback_value": 0.0,
            }
        ],
        "constraints": [],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _j_cost_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [
            {
                "name": "J_cost",
                "expression": "raw.attack_cost_consumed + raw.defender_cost",
                "weight": 1.0,
                "direction": "min",
                "fallback_value": 0.0,
            }
        ],
        "constraints": [],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _no_impossible_state_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [],
        "constraints": [
            {
                "name": "no_impossible_adversarial_state",
                "expression": "raw.invalid_state_count",
                "operator": "==",
                "threshold": 0.0,
            }
        ],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _covertness_plan(threshold: float = 1.0) -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [],
        "constraints": [
            {
                "name": "covertness_threshold",
                "expression": "raw.detectability_anomaly_score",
                "operator": "<=",
                "threshold": threshold,
            }
        ],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _resource_budget_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [],
        "constraints": [
            {
                "name": "resource_budget",
                "expression": "raw.adversary_budget_remaining",
                "operator": ">=",
                "threshold": 0.0,
            }
        ],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


# ---------------------------------------------------------------------------
# J_fit tests
# ---------------------------------------------------------------------------

def test_adversarial_j_fit_is_zero_when_no_deviation_from_reference() -> None:
    """J_fit = raw.attack_reference_rms_deviation; when the achieved profile
    exactly matches the reference the RMS deviation is 0 and J_fit must be 0."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_j_fit_plan(),
        simulation_result=_sim(attack_reference_rms_deviation=0.0),
        baseline_kpis={},
    )
    assert "J_fit" in result.objective_values
    assert result.objective_values["J_fit"] == pytest.approx(0.0, abs=1e-9)


def test_adversarial_j_fit_is_positive_when_profile_diverges() -> None:
    """J_fit must be positive and equal to the RMS deviation value when the
    achieved disruption+detectability profile diverges from the reference."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_j_fit_plan(),
        simulation_result=_sim(attack_reference_rms_deviation=0.42),
        baseline_kpis={},
    )
    assert result.objective_values["J_fit"] == pytest.approx(0.42, abs=1e-9)
    assert result.objective_values["J_fit"] > 0.0


# ---------------------------------------------------------------------------
# J_stab tests
# ---------------------------------------------------------------------------

def test_adversarial_j_stab_penalizes_poor_recovery() -> None:
    """J_stab = raw.stability_recovery_metric.

    Higher stability_recovery_metric means harder post-attack recovery
    (disruption_magnitude * adversary_intensity in the evaluator).  A scenario
    with high disruption must score higher J_stab than one with no disruption.
    """
    result_stable = evaluate_scoring_plan(
        compiled_scoring_plan=_j_stab_plan(),
        simulation_result=_sim(stability_recovery_metric=0.0),
        baseline_kpis={},
    )
    assert result_stable.objective_values["J_stab"] == pytest.approx(0.0, abs=1e-9)

    result_disrupted = evaluate_scoring_plan(
        compiled_scoring_plan=_j_stab_plan(),
        simulation_result=_sim(stability_recovery_metric=3.75),
        baseline_kpis={},
    )
    assert result_disrupted.objective_values["J_stab"] == pytest.approx(3.75, abs=1e-9)

    assert result_disrupted.objective_values["J_stab"] > result_stable.objective_values["J_stab"]


# ---------------------------------------------------------------------------
# J_cost tests
# ---------------------------------------------------------------------------

def test_adversarial_j_cost_sums_attack_and_defender_costs() -> None:
    """J_cost = raw.attack_cost_consumed + raw.defender_cost."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_j_cost_plan(),
        simulation_result=_sim(attack_cost_consumed=2.5, defender_cost=1.0),
        baseline_kpis={},
    )
    assert result.objective_values["J_cost"] == pytest.approx(3.5, abs=1e-9)

    # Zero-cost baseline
    result_zero = evaluate_scoring_plan(
        compiled_scoring_plan=_j_cost_plan(),
        simulation_result=_sim(attack_cost_consumed=0.0, defender_cost=0.0),
        baseline_kpis={},
    )
    assert result_zero.objective_values["J_cost"] == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Guardrail: no impossible adversarial state
# ---------------------------------------------------------------------------

def test_adversarial_guardrail_no_impossible_state_passes_when_zero_violations() -> None:
    """no_impossible_adversarial_state guardrail must pass when invalid_state_count == 0."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_no_impossible_state_plan(),
        simulation_result=_sim(invalid_state_count=0.0),
        baseline_kpis={},
    )
    assert result.constraints_satisfied is True
    assert result.violations == []


def test_adversarial_guardrail_no_impossible_state_fails_when_any_violation() -> None:
    """no_impossible_adversarial_state guardrail must fail when invalid_state_count > 0."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_no_impossible_state_plan(),
        simulation_result=_sim(invalid_state_count=1.0),
        baseline_kpis={},
    )
    assert result.constraints_satisfied is False
    assert len(result.violations) == 1
    assert result.violations[0]["name"] == "no_impossible_adversarial_state"


# ---------------------------------------------------------------------------
# Guardrail: covertness threshold
# ---------------------------------------------------------------------------

def test_adversarial_guardrail_covertness_threshold_pass_fail() -> None:
    """covertness_threshold guardrail: passes when detectability_anomaly_score <= threshold,
    fails when it exceeds the threshold."""
    threshold = 0.5

    result_covert = evaluate_scoring_plan(
        compiled_scoring_plan=_covertness_plan(threshold=threshold),
        simulation_result=_sim(detectability_anomaly_score=0.3),
        baseline_kpis={},
    )
    assert result_covert.constraints_satisfied is True
    assert result_covert.violations == []

    result_detected = evaluate_scoring_plan(
        compiled_scoring_plan=_covertness_plan(threshold=threshold),
        simulation_result=_sim(detectability_anomaly_score=0.8),
        baseline_kpis={},
    )
    assert result_detected.constraints_satisfied is False
    assert len(result_detected.violations) == 1
    assert result_detected.violations[0]["name"] == "covertness_threshold"

    # Default permissive threshold of 1.0 passes score == 1.0 exactly
    result_boundary = evaluate_scoring_plan(
        compiled_scoring_plan=_covertness_plan(threshold=1.0),
        simulation_result=_sim(detectability_anomaly_score=1.0),
        baseline_kpis={},
    )
    assert result_boundary.constraints_satisfied is True


# ---------------------------------------------------------------------------
# Guardrail: resource budget
# ---------------------------------------------------------------------------

def test_adversarial_guardrail_resource_budget_pass_fail() -> None:
    """resource_budget guardrail: passes when adversary_budget_remaining >= 0,
    fails when it is negative (budget over-consumed)."""
    result_ok = evaluate_scoring_plan(
        compiled_scoring_plan=_resource_budget_plan(),
        simulation_result=_sim(adversary_budget_remaining=0.5),
        baseline_kpis={},
    )
    assert result_ok.constraints_satisfied is True
    assert result_ok.violations == []

    # Exactly zero remaining is also passing (boundary)
    result_boundary = evaluate_scoring_plan(
        compiled_scoring_plan=_resource_budget_plan(),
        simulation_result=_sim(adversary_budget_remaining=0.0),
        baseline_kpis={},
    )
    assert result_boundary.constraints_satisfied is True

    result_over = evaluate_scoring_plan(
        compiled_scoring_plan=_resource_budget_plan(),
        simulation_result=_sim(adversary_budget_remaining=-0.1),
        baseline_kpis={},
    )
    assert result_over.constraints_satisfied is False
    assert len(result_over.violations) == 1
    assert result_over.violations[0]["name"] == "resource_budget"
