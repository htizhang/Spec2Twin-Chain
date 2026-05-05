from __future__ import annotations

import pytest

from dt_builder_backend.packages.contracts import ScoringSpec
from dt_builder_backend.packages.scoring import (
    ScoringDslError,
    compile_scoring_spec,
    evaluate_scoring_plan,
)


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


def test_compile_scoring_spec_rejects_unsupported_ast_even_if_frontend_sanitizer_missed_it() -> (
    None
):
    scoring_spec = ScoringSpec(
        artifact_kind="scoring_spec",
        lineage_id="lineage-1",
        revision=1,
        derived_metrics=(
            {
                "name": "bad_metric",
                "expression": "dt_kpis['tps']",
            },
        ),
        objectives={"blocksim_fit_error": {"expression": "raw.blocksim_fit_error"}},
    )

    with pytest.raises(ScoringDslError, match="unsupported_ast_node:Subscript"):
        compile_scoring_spec(scoring_spec=scoring_spec)


def test_compile_scoring_spec_preserves_supported_dsl_normalization() -> None:
    scoring_spec = ScoringSpec(
        artifact_kind="scoring_spec",
        lineage_id="lineage-2",
        revision=1,
        derived_metrics=(
            {
                "name": "throughput_floor",
                "expression": "max(tps, sim.block_time_avg)",
            },
        ),
        objectives={
            "blocksim_fit_error": {"expression": "raw.blocksim_fit_error"},
            "fit_guard": {
                "expression": "round(derived.throughput_floor / max(target.block_time_avg, 1), 2)"
            },
        },
    )

    compiled = compile_scoring_spec(
        scoring_spec=scoring_spec,
        baseline_kpis={"block_time_avg": 12.0},
    )

    assert compiled["derived_metrics"] == [
        {
            "name": "throughput_floor",
            "expression": "max(dt_kpis.tps, dt_kpis.block_time_avg)",
        }
    ]
    assert compiled["objective_specs"][1]["expression"] == (
        "round(derived.throughput_floor / max(targets.block_time_avg, 1), 2)"
    )


def test_request_native_blocksim_objective_falls_back_from_llm_shorthand() -> None:
    scoring_spec = ScoringSpec(
        artifact_kind="scoring_spec",
        lineage_id="lineage-request-native",
        revision=1,
        derived_metrics=(
            {
                "name": "transaction_flow_fit",
                "expression": "mean_normalized_relative_error(tps, tx_total)",
            },
        ),
        objectives={
            "blocksim_fit_error": {
                "expression": (
                    "mean_normalized_relative_error(block_time_avg, tps, uncle_rate)"
                ),
                "weight": 1.0,
            }
        },
    )

    compiled = compile_scoring_spec(
        scoring_spec=scoring_spec,
        package_metadata={"request_native": True},
    )

    assert compiled["objective_specs"] == [
        {
            "name": "blocksim_fit_error",
            "expression": "raw.blocksim_fit_error",
            "weight": 1.0,
            "direction": "min",
            "fallback_value": 0.0,
        }
    ]
    assert compiled["derived_metrics"] == []
    assert compiled["metadata"]["scoring_normalization_warnings"] == [
        "objective_expression_fallback:blocksim_fit_error:unsupported_function_call",
        "derived_metric_dropped:transaction_flow_fit:unsupported_function_call",
    ]
