from __future__ import annotations

from dt_builder_backend.mev_pbs import (
    evaluate_greedy_policy,
    load_fixture_pack,
    measure_with_monotonic_clock,
)
from dt_builder_backend.packages.scoring import evaluate_scoring_plan


def test_optimizer_records_budget_violation() -> None:
    fixture = load_fixture_pack().fixtures[0]

    evaluation = evaluate_greedy_policy(
        fixture,
        candidate_bundle_limit=2,
        search_budget_ms=1500,
    )

    assert evaluation.timeout_used is True
    assert evaluation.total_latency_ms <= 1500


def test_fake_clock_budget_is_deterministic() -> None:
    fixture = load_fixture_pack().fixtures[0]

    first = evaluate_greedy_policy(fixture, candidate_bundle_limit=2, search_budget_ms=2000)
    second = evaluate_greedy_policy(fixture, candidate_bundle_limit=2, search_budget_ms=2000)

    assert first == second


def test_live_budget_measurement_uses_monotonic_clock() -> None:
    clock_values = iter([10.0, 10.125])

    result, elapsed_ms = measure_with_monotonic_clock(
        lambda: "ok",
        clock=lambda: next(clock_values),
    )

    assert result == "ok"
    assert elapsed_ms == 125


def test_budget_telemetry_comes_from_evaluator_not_prompt_text() -> None:
    evaluation = evaluate_scoring_plan(
        compiled_scoring_plan={
                "derived_metrics": [],
                "objective_specs": [],
                "constraints": [
                    {"name": "budget_within_12s", "expression": "raw.mev_wall_clock_ms", "operator": "<=", "threshold": 12000},
                ],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {"prompt_budget_hint_ms": 4000},
        },
        simulation_result={
            "dt_kpis": {},
            "episode_kpis": {},
            "final_telemetry": {"backend_metrics": {"mev_wall_clock_ms": 13000}},
        },
        baseline_kpis={},
    )

    assert evaluation.constraints_satisfied is False
