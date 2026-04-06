from __future__ import annotations

from dt_builder_backend.packages.scoring import evaluate_scoring_plan


def test_evaluate_scoring_plan_uses_safe_fallback_for_missing_derived_metric_inputs() -> (
    None
):
    result = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [
                {
                    "name": "throughput_latency_tradeoff",
                    "expression": "dt_kpis.tps / max(dt_kpis.block_time_avg, 1)",
                }
            ],
            "objective_specs": [
                {
                    "name": "blocksim_fit_error",
                    "expression": "raw.blocksim_fit_error",
                    "weight": 1.0,
                    "direction": "min",
                    "fallback_value": 0.0,
                }
            ],
            "constraints": [],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result={
            "dt_kpis": {"tps": 10.0},
            "episode_kpis": {},
            "blocksim_fit_error": 0.0,
        },
        baseline_kpis={},
    )

    assert result.derived_metrics["throughput_latency_tradeoff"] == 0.0
