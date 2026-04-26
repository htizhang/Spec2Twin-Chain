from __future__ import annotations

import pytest


def test_congestion_evaluator_reports_breakdown_and_guardrails() -> None:
    from dt_builder_backend.congestion import (
        evaluate_breakdown_curve,
        load_fixture_pack,
    )

    fixture = load_fixture_pack().fixtures[0]
    evaluation = evaluate_breakdown_curve(fixture)

    assert evaluation.scenario_id == fixture.scenario_id
    assert evaluation.min_throughput_tps >= fixture.guardrails["throughput_floor_tps"]
    assert evaluation.max_queue_depth_txs <= fixture.guardrails["max_queue_depth_txs"]
    assert evaluation.diverged is False
    assert evaluation.guardrails_satisfied is True
    assert "congestion_queue_depth_txs" in evaluation.to_runtime_metrics()
    assert evaluation.breakdown_threshold_tps > 0
    assert "congestion_breakdown_threshold_tps" in evaluation.to_runtime_metrics()


def test_congestion_evaluator_penalizes_overloaded_parameters() -> None:
    from dt_builder_backend.congestion import (
        CongestionParameters,
        evaluate_breakdown_curve,
        load_fixture_pack,
    )

    fixture = load_fixture_pack().fixtures[0]
    stable = evaluate_breakdown_curve(fixture)
    overloaded = evaluate_breakdown_curve(
        fixture,
        parameters=CongestionParameters(
            traffic_rate_multiplier=1.8,
            queue_threshold_txs=250,
            backpressure_coeff=0.05,
            elasticity_exponent=1.1,
            latency_sensitivity=1.8,
        ),
    )

    assert overloaded.max_queue_depth_txs > stable.max_queue_depth_txs
    assert overloaded.rms_throughput_error > stable.rms_throughput_error
    assert overloaded.guardrails_satisfied is False


def test_congestion_fixture_pack_aggregate_metrics_are_stable() -> None:
    from dt_builder_backend.congestion import evaluate_fixture_pack, load_fixture_pack

    summary = evaluate_fixture_pack(load_fixture_pack())

    assert summary.scenario_count == 3
    assert summary.average_rms_throughput_error == pytest.approx(0.0)
    assert summary.guardrails_satisfied is True
    assert summary.to_runtime_metrics()["congestion_scenario_count"] == 3
    assert summary.min_breakdown_threshold_tps > 0
    assert "congestion_breakdown_threshold_tps" in summary.to_runtime_metrics()


def test_canonical_congestion_parameter_keys_feed_the_evaluator() -> None:
    from dt_builder_backend.congestion import (
        congestion_parameters_from_config,
        evaluate_breakdown_curve,
        load_fixture_pack,
    )

    fixture = load_fixture_pack().fixtures[0]
    baseline = evaluate_breakdown_curve(fixture)
    tuned = evaluate_breakdown_curve(
        fixture,
        parameters=congestion_parameters_from_config(
            {
                "congestion_traffic_rate_multiplier": 1.55,
                "congestion_queue_threshold": 240.0,
                "congestion_backpressure_coeff": 0.05,
                "congestion_elasticity_exponent": 1.1,
                "congestion_latency_sensitivity": 1.75,
            }
        ),
    )

    assert tuned.max_queue_depth_txs > baseline.max_queue_depth_txs
    assert tuned.breakdown_threshold_tps <= baseline.breakdown_threshold_tps


def test_congestion_parameter_bound_validation_accepts_and_rejects_surfaces() -> None:
    from dt_builder_backend.congestion import validate_congestion_parameter_bounds

    valid = validate_congestion_parameter_bounds(
        {
            "congestion_traffic_rate_multiplier": [0.5, 2.0],
            "congestion_queue_threshold": [100.0, 5_000.0],
            "congestion_backpressure_coeff": [0.0, 1.0],
            "congestion_elasticity_exponent": [0.5, 3.0],
            "congestion_latency_sensitivity": [0.1, 5.0],
        }
    )

    assert valid["congestion_queue_threshold"] == (100.0, 5_000.0)

    with pytest.raises(ValueError, match="invalid_congestion_parameter_bounds"):
        validate_congestion_parameter_bounds(
            {"congestion_queue_threshold": [5_000.0, 100.0]}
        )

    with pytest.raises(ValueError, match="outside_supported_congestion_range"):
        validate_congestion_parameter_bounds(
            {"congestion_backpressure_coeff": [-0.1, 1.0]}
        )
