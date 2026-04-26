from __future__ import annotations

from dt_builder_backend.mev_pbs import evaluate_greedy_policy, load_fixture_pack


def test_policy_selects_higher_reward_under_budget() -> None:
    fixture = load_fixture_pack().fixtures[0]

    evaluation = evaluate_greedy_policy(fixture, candidate_bundle_limit=2)

    assert evaluation.selected_bundle_ids == ("bundle_alpha", "bundle_beta")
    assert evaluation.total_value_eth > fixture.baseline_outcome.total_value_eth
    assert evaluation.total_latency_ms <= fixture.time_budget_ms
    assert evaluation.valid_block is True


def test_policy_reports_timeout_when_budget_exceeded() -> None:
    fixture = load_fixture_pack().fixtures[0]

    evaluation = evaluate_greedy_policy(
        fixture,
        candidate_bundle_limit=2,
        search_budget_ms=1500,
    )

    assert evaluation.timeout_used is True
    assert evaluation.total_latency_ms <= 1500
    assert evaluation.selected_bundle_ids
