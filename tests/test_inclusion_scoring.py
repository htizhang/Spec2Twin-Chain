"""Wave 4 scoring and guardrail tests for the inclusion policy twin (2.2b).

Each test constructs a minimal runtime_metrics dict that mirrors what
``SenderPolicyEvaluator.evaluate()`` emits, wraps it in a simulation_result
dict, and invokes ``evaluate_scoring_plan`` against a compiled scoring plan
built from the objectives / guardrails in evaluation-inclusion-policy.json.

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
    inclusion_reference_ks_distance: float = 0.0,
    inclusion_prob_final: float = 0.9,
    inclusion_prob_at_horizon: float = 0.9,
    fee_paid_gwei: float = 1000.0,
    overpayment_gwei: float = 0.0,
    replacement_attempts: float = 0.0,
    replacement_invalid_count: float = 0.0,
    target_horizon_blocks: float = 6.0,
) -> dict[str, object]:
    """Return a simulation_result whose top-level numeric keys land in ``raw``."""
    return {
        "dt_kpis": {},
        "episode_kpis": {},
        "inclusion_reference_ks_distance": inclusion_reference_ks_distance,
        "inclusion_prob_final": inclusion_prob_final,
        "inclusion_prob_at_horizon": inclusion_prob_at_horizon,
        "fee_paid_gwei": fee_paid_gwei,
        "overpayment_gwei": overpayment_gwei,
        "replacement_attempts": replacement_attempts,
        "replacement_invalid_count": replacement_invalid_count,
        "target_horizon_blocks": target_horizon_blocks,
    }


def _j_fit_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [
            {
                "name": "J_fit",
                "expression": "raw.inclusion_reference_ks_distance",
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
                "expression": "abs(raw.inclusion_prob_final - raw.inclusion_prob_at_horizon)",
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
                "expression": "raw.fee_paid_gwei + raw.overpayment_gwei",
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


def _min_inclusion_prob_plan(floor: float = 0.8) -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [],
        "constraints": [
            {
                "name": "min_inclusion_prob_over_N_blocks",
                "expression": "raw.inclusion_prob_at_horizon",
                "operator": ">=",
                "threshold": floor,
            }
        ],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _fee_cap_plan(cap: float = 50_000_000.0) -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [],
        "constraints": [
            {
                "name": "fee_cap_gwei",
                "expression": "raw.fee_paid_gwei",
                "operator": "<=",
                "threshold": cap,
            }
        ],
        "acceptance_rules": {"all_of": [], "any_of": []},
        "targets": {},
        "metadata": {},
    }


def _no_invalid_replacement_plan() -> dict[str, object]:
    return {
        "derived_metrics": [],
        "objective_specs": [],
        "constraints": [
            {
                "name": "no_invalid_replacement",
                "expression": "raw.replacement_invalid_count",
                "operator": "==",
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

def test_inclusion_j_fit_is_zero_when_achieved_curve_matches_reference() -> None:
    """J_fit = raw.inclusion_reference_ks_distance; when KS distance is 0.0 the
    objective value must be exactly 0."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_j_fit_plan(),
        simulation_result=_sim(inclusion_reference_ks_distance=0.0),
        baseline_kpis={},
    )
    assert "J_fit" in result.objective_values
    assert result.objective_values["J_fit"] == pytest.approx(0.0, abs=1e-9)


def test_inclusion_j_fit_is_positive_when_curves_diverge() -> None:
    """J_fit must be positive when KS distance is non-zero (curves differ)."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_j_fit_plan(),
        simulation_result=_sim(inclusion_reference_ks_distance=0.35),
        baseline_kpis={},
    )
    assert result.objective_values["J_fit"] == pytest.approx(0.35, abs=1e-9)
    assert result.objective_values["J_fit"] > 0.0


# ---------------------------------------------------------------------------
# J_stab tests
# ---------------------------------------------------------------------------

def test_inclusion_j_stab_penalizes_cross_regime_variance() -> None:
    """J_stab = abs(inclusion_prob_final - inclusion_prob_at_horizon).

    When final and horizon probabilities diverge the stability penalty is
    positive; when they match it is zero.
    """
    # Regime-sensitive policy: final prob is 0.95 but horizon prob is 0.5
    result_sensitive = evaluate_scoring_plan(
        compiled_scoring_plan=_j_stab_plan(),
        simulation_result=_sim(inclusion_prob_final=0.95, inclusion_prob_at_horizon=0.5),
        baseline_kpis={},
    )
    assert result_sensitive.objective_values["J_stab"] == pytest.approx(0.45, abs=1e-9)

    # Stable policy: final and horizon prob match
    result_stable = evaluate_scoring_plan(
        compiled_scoring_plan=_j_stab_plan(),
        simulation_result=_sim(inclusion_prob_final=0.9, inclusion_prob_at_horizon=0.9),
        baseline_kpis={},
    )
    assert result_stable.objective_values["J_stab"] == pytest.approx(0.0, abs=1e-9)

    # Sensitive > stable
    assert result_sensitive.objective_values["J_stab"] > result_stable.objective_values["J_stab"]


# ---------------------------------------------------------------------------
# J_cost tests
# ---------------------------------------------------------------------------

def test_inclusion_j_cost_sums_fee_and_overpayment() -> None:
    """J_cost = fee_paid_gwei + overpayment_gwei."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_j_cost_plan(),
        simulation_result=_sim(fee_paid_gwei=2000.0, overpayment_gwei=500.0),
        baseline_kpis={},
    )
    assert result.objective_values["J_cost"] == pytest.approx(2500.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Guardrail: min inclusion probability
# ---------------------------------------------------------------------------

def test_inclusion_guardrail_min_inclusion_prob_passes_above_floor() -> None:
    """Guardrail must pass when inclusion probability at horizon >= 0.8."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_min_inclusion_prob_plan(floor=0.8),
        simulation_result=_sim(inclusion_prob_at_horizon=0.85),
        baseline_kpis={},
    )
    assert result.constraints_satisfied is True
    assert result.violations == []


def test_inclusion_guardrail_min_inclusion_prob_fails_below_floor() -> None:
    """Guardrail must fail when inclusion probability at horizon < 0.8."""
    result = evaluate_scoring_plan(
        compiled_scoring_plan=_min_inclusion_prob_plan(floor=0.8),
        simulation_result=_sim(inclusion_prob_at_horizon=0.6),
        baseline_kpis={},
    )
    assert result.constraints_satisfied is False
    assert len(result.violations) == 1
    assert result.violations[0]["name"] == "min_inclusion_prob_over_N_blocks"


# ---------------------------------------------------------------------------
# Guardrail: fee cap
# ---------------------------------------------------------------------------

def test_inclusion_guardrail_fee_cap_rejects_overspend() -> None:
    """fee_cap_gwei guardrail: passes when fee <= cap, fails when fee > cap."""
    cap = 50_000_000.0

    result_ok = evaluate_scoring_plan(
        compiled_scoring_plan=_fee_cap_plan(cap=cap),
        simulation_result=_sim(fee_paid_gwei=1000.0),
        baseline_kpis={},
    )
    assert result_ok.constraints_satisfied is True

    result_over = evaluate_scoring_plan(
        compiled_scoring_plan=_fee_cap_plan(cap=cap),
        simulation_result=_sim(fee_paid_gwei=cap + 1.0),
        baseline_kpis={},
    )
    assert result_over.constraints_satisfied is False
    assert result_over.violations[0]["name"] == "fee_cap_gwei"


# ---------------------------------------------------------------------------
# Guardrail: no invalid replacement
# ---------------------------------------------------------------------------

def test_inclusion_guardrail_no_invalid_replacement_rejects_any_invalid() -> None:
    """no_invalid_replacement guardrail: passes at 0, fails at any positive count."""
    result_ok = evaluate_scoring_plan(
        compiled_scoring_plan=_no_invalid_replacement_plan(),
        simulation_result=_sim(replacement_invalid_count=0.0),
        baseline_kpis={},
    )
    assert result_ok.constraints_satisfied is True

    result_fail = evaluate_scoring_plan(
        compiled_scoring_plan=_no_invalid_replacement_plan(),
        simulation_result=_sim(replacement_invalid_count=1.0),
        baseline_kpis={},
    )
    assert result_fail.constraints_satisfied is False
    assert result_fail.violations[0]["name"] == "no_invalid_replacement"
