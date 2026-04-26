from __future__ import annotations

import pytest

from dt_builder_backend.packages.scoring import evaluate_scoring_plan


def _simulation_result(
    *,
    reward_delta: float = 1.6575,
    invalid_conflicts: int = 0,
    risk_cap_breaches: int = 0,
    wall_clock_ms: int = 4200,
    timeout_used: int = 0,
    valid_block: int = 1,
) -> dict[str, object]:
    return {
        "dt_kpis": {},
        "episode_kpis": {},
        "final_telemetry": {
            "backend_metrics": {
                "mev_reward_delta": reward_delta,
                "mev_invalid_conflict_count": invalid_conflicts,
                "mev_risk_cap_breaches": risk_cap_breaches,
                "mev_wall_clock_ms": wall_clock_ms,
                "mev_timeout_used": timeout_used,
                "mev_valid_block": valid_block,
            }
        },
    }


def test_mev_fit_error_uses_reference_reward_distribution() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_fit",
                    "expression": "abs(raw.mev_reward_delta - targets.reference_reward_delta)",
                    "weight": 1.0,
                    "direction": "min",
                }
            ],
            "constraints": [],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {"reference_reward_delta": 1.6575},
            "metadata": {},
        },
        simulation_result=_simulation_result(),
        baseline_kpis={},
    )

    assert evaluation.objective_values["J_fit"] == pytest.approx(0.0)


def test_mev_stability_penalizes_invalid_conflicts() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_stab",
                    "expression": "raw.mev_invalid_conflict_count + ((1 - raw.mev_valid_block) * 1000)",
                    "weight": 1.0,
                    "direction": "min",
                }
            ],
            "constraints": [],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result=_simulation_result(invalid_conflicts=2, valid_block=0),
        baseline_kpis={},
    )

    assert evaluation.objective_values["J_stab"] == pytest.approx(1002.0)


def test_mev_stability_penalizes_risk_cap_breaches() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_stab",
                    "expression": "raw.mev_invalid_conflict_count + raw.mev_risk_cap_breaches",
                    "weight": 1.0,
                    "direction": "min",
                }
            ],
            "constraints": [],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result=_simulation_result(risk_cap_breaches=1),
        baseline_kpis={},
    )

    assert evaluation.objective_values["J_stab"] == pytest.approx(1.0)


def test_mev_cost_penalizes_wall_clock_and_timeout() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_cost",
                    "expression": "raw.mev_wall_clock_ms + (raw.mev_timeout_used * 1000)",
                    "weight": 1.0,
                    "direction": "min",
                }
            ],
            "constraints": [],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result=_simulation_result(wall_clock_ms=4200, timeout_used=1),
        baseline_kpis={},
    )

    assert evaluation.objective_values["J_cost"] == pytest.approx(5200.0)


def test_12s_guardrail_passes_under_budget() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
                "objective_specs": [],
                "constraints": [
                    {"name": "budget_within_12s", "expression": "raw.mev_wall_clock_ms", "operator": "<=", "threshold": 12000},
                    {"name": "no_invalid_conflicts", "expression": "raw.mev_invalid_conflict_count", "operator": "==", "threshold": 0},
                ],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result=_simulation_result(wall_clock_ms=4200, invalid_conflicts=0),
        baseline_kpis={},
    )

    assert evaluation.constraints_satisfied is True


def test_12s_guardrail_fails_over_budget() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
                "objective_specs": [],
                "constraints": [
                    {"name": "budget_within_12s", "expression": "raw.mev_wall_clock_ms", "operator": "<=", "threshold": 12000},
                ],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result=_simulation_result(wall_clock_ms=13000),
        baseline_kpis={},
    )

    assert evaluation.constraints_satisfied is False
