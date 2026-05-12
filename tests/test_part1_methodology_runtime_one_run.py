from __future__ import annotations

import json
from pathlib import Path

import pytest

from paper_experiments.scripts.run_part1_methodology_runtime_one_run import (
    _base_request_text,
    _build_evidence_requirements,
    _build_part1_stage2_feedback,
    _candidate_parameter_surface_from_requirements,
    _iteration_request_text,
    _require_complete_runtime_status,
    _requirements_for_methodology_iteration,
)
from dt_builder_backend.methodology import MethodologyRuntimeInputs, ProposalRequest


def test_part1_methodology_requirements_use_convergence_not_target_threshold(
    tmp_path,
) -> None:
    requirements_path = tmp_path / "requirements.json"
    requirements_path.write_text(json.dumps({"parameter_bounds": {}}), encoding="utf-8")
    blocksim_spec_path = tmp_path / "blocksim_spec.json"
    blocksim_spec_path.write_text(
        json.dumps(
            {
                "sim_time_sec": 500,
                "consensus": {"type": "proof_of_work", "interval_sec": 15.0},
                "tx_model": {"rate": 20, "block_gas_limit": 8_000_000},
                "raw": {"nodes": [{"hash_power": 0.5}, {"hash_power": 0.5}]},
            }
        ),
        encoding="utf-8",
    )
    inputs_config_path = tmp_path / "inputs_config.py"
    trace_path = tmp_path / "trace.jsonl"
    baseline_kpis_path = tmp_path / "baseline_kpis.json"
    inputs_config_path.write_text("", encoding="utf-8")
    trace_path.write_text("", encoding="utf-8")
    baseline_kpis_path.write_text("{}", encoding="utf-8")

    requirements = _build_evidence_requirements(
        config={"paths": {"requirements": str(requirements_path)}},
        adapter_result={
            "blocksim_spec_path": str(blocksim_spec_path),
            "inputs_config_path": str(inputs_config_path),
            "trace_path": str(trace_path),
            "baseline_kpis_path": str(baseline_kpis_path),
            "trace_block_count": 33,
        },
        baseline_kpis={
            "blocks": 33,
            "tx_total": 4534,
            "tx_avg_per_block": 137.39,
            "total_gas_used": 199_100_000,
            "block_time_avg": 15.2,
        },
        duration=33,
    )

    assert requirements["fit_error_threshold"] == 0.1
    assert "optimizer_target_threshold" not in requirements
    assert requirements["optimizer_convergence_patience"] == 12


def test_diagnostic_downgraded_request_removes_mechanism_hints_but_keeps_contract() -> (
    None
):
    evidence = {
        "target_kpis": {
            "blocks": 33,
            "tx_total": 4534,
            "block_time_avg": 15.2,
        }
    }
    requirements = {
        "parameter_bounds": {
            "block_interval_sec": [10.0, 16.0],
            "network_latency_ms": [3000.0, 9000.0],
        }
    }

    full = _base_request_text(
        evidence=evidence,
        requirements=requirements,
        request_detail_profile="full",
    )
    downgraded = _base_request_text(
        evidence=evidence,
        requirements=requirements,
        request_detail_profile="diagnostic_downgraded",
    )

    assert len(downgraded) < len(full)
    assert "stochastic PoW timing" in full
    assert "stochastic PoW timing" not in downgraded
    assert "Parameter bounds supplied by evidence" in full
    assert "Parameter bounds supplied by evidence" not in downgraded
    assert "duration_ticks" in downgraded
    assert "max_ticks" in downgraded
    assert "trace_block_count" in downgraded
    assert "blocksim_fit_error" in downgraded
    assert (
        "Do not duplicate blocksim_fit_error as a name-only derived metric"
        in downgraded
    )
    assert (
        "Every scoring_intent.derived_metrics item must include an expression"
        in downgraded
    )
    assert (
        "Do not author constraint_satisfaction_ratio as a derived metric" in downgraded
    )


def test_part1_stage2_feedback_summarizes_kpi_residuals_and_hints() -> None:
    feedback = _build_part1_stage2_feedback(
        best_simulation={
            "blocksim_fit_error": 0.3007,
            "fit_error_metrics_compared": 3,
            "dt_kpis": {
                "block_time_avg": 10.0,
                "tx_total": 95.0,
                "uncle_rate": 0.55,
            },
        },
        baseline_kpis={
            "block_time_avg": 15.0,
            "tx_total": 100.0,
            "uncle_rate": 0.25,
        },
    )

    assert feedback["fit_error"] == 0.3007
    assert feedback["fit_error_metrics_compared"] == 3
    assert feedback["kpi_residuals"]["block_time_avg"]["direction"] == "too_low"
    assert feedback["kpi_residuals"]["uncle_rate"]["direction"] == "too_high"
    assert feedback["dominant_kpi_residuals"][0]["kpi"] == "uncle_rate"
    assert any(
        "block_time_avg" in hint and "block_interval_sec" in hint
        for hint in feedback["architecture_revision_hints"]
    )
    assert any(
        "uncle_rate" in hint and "network_latency_ms" in hint
        for hint in feedback["architecture_revision_hints"]
    )


def test_part1_iteration_request_text_exposes_previous_kpi_feedback() -> None:
    request = ProposalRequest(
        iteration_index=2,
        request_inputs=MethodologyRuntimeInputs(),
        methodology_prompt_history={
            "previous_feedback": {
                "runner_feedback": {
                    "kpi_residuals": {
                        "block_time_avg": {"direction": "too_low"},
                    },
                    "architecture_revision_hints": [
                        "block_time_avg is too_low; revise block_interval_sec exposure."
                    ],
                }
            }
        },
        methodology_exemplars={},
        candidate_budget=1,
        methodology_prompt_history_hash="history-hash",
    )

    text = _iteration_request_text(
        base_request_text="Use previous feedback when available.",
        request=request,
    )

    assert '"previous_feedback"' in text
    assert '"kpi_residuals"' in text
    assert "block_time_avg is too_low" in text


def test_part1_feedback_guided_iteration_requirements_admit_calibration_region() -> (
    None
):
    base_requirements = {
        "parameter_bounds": {
            "block_interval_sec": [10.0, 16.0],
            "base_tx_per_tick": [150.0, 320.0],
            "network_latency_ms": [3000.0, 9000.0],
            "gas_per_tx": [21000.0, 500000.0],
            "block_gas_limit": [6000000.0, 12000000.0],
        },
        "blocksim_reference": {
            "transactions": {"block_gas_limit": 8_000_000},
        },
    }
    baseline_kpis = {
        "blocks": 33,
        "block_time_avg": 15.22113720890188,
        "tx_avg_per_block": 137.3939393939394,
        "tx_total": 4534.0,
        "total_gas_used": 199106942.0,
    }
    feedback = _build_part1_stage2_feedback(
        best_simulation={
            "blocksim_fit_error": 0.3007,
            "fit_error_metrics_compared": 10,
            "dt_kpis": {
                "blocks": 33,
                "block_time_avg": 10.570100136341415,
                "tx_avg_per_block": 137.0,
                "tx_total": 4521.0,
                "total_gas_used": 199100319.0,
                "uncle_rate": 0.5757575757575758,
            },
        },
        baseline_kpis={**baseline_kpis, "uncle_rate": 0.2727272727272727},
    )
    request = ProposalRequest(
        iteration_index=2,
        request_inputs=MethodologyRuntimeInputs(),
        methodology_prompt_history={
            "previous_feedback": {"runner_feedback": feedback},
            "candidate_parameter_surface": {
                "parameter_bounds": dict(base_requirements["parameter_bounds"])
            },
        },
        methodology_exemplars={},
        candidate_budget=1,
        methodology_prompt_history_hash="history-hash",
    )

    requirements = _requirements_for_methodology_iteration(
        base_requirements=base_requirements,
        request=request,
        baseline_kpis=baseline_kpis,
    )

    bounds = requirements["parameter_bounds"]
    assert bounds["network_latency_ms"][0] <= 1730.0 <= bounds["network_latency_ms"][1]
    assert bounds["base_tx_per_tick"][0] <= 139.0 <= bounds["base_tx_per_tick"][1]
    assert bounds["block_interval_sec"][0] <= 14.76 <= bounds["block_interval_sec"][1]
    assert bounds["execution_tx_multiplier"] == [0.75, 1.35]
    assert bounds["execution_jitter"] == [0.0, 0.0]
    assert requirements["methodology_surface_adaptation"]["source"] == (
        "previous_stage2_feedback"
    )


def test_part1_declares_candidate_surface_for_packaged_runtime_projection() -> None:
    requirements = {
        "parameter_bounds": {
            "network_latency_ms": [1000.0, 3000.0],
            "base_tx_per_tick": [98.0, 226.0],
            "block_interval_sec": [9.8, 19.0],
            "ignored_bad_bound": ["low", "high"],
        }
    }

    assert _candidate_parameter_surface_from_requirements(requirements) == {
        "parameter_bounds": {
            "base_tx_per_tick": [98.0, 226.0],
            "block_interval_sec": [9.8, 19.0],
            "network_latency_ms": [1000.0, 3000.0],
        }
    }


def test_part1_script_uses_packaged_methodology_harness() -> None:
    script = Path("paper_experiments/scripts/run_part1_methodology_runtime_one_run.py")
    text = script.read_text(encoding="utf-8")

    assert "MethodologyExperimentHarness" in text
    assert "class _Part1MethodologyHarness" not in text


def test_part1_feedback_adapter_preserves_existing_keys() -> None:
    feedback = _build_part1_stage2_feedback(
        best_simulation={
            "blocksim_fit_error": 0.1,
            "fit_error_metrics_compared": 1,
            "dt_kpis": {"block_time_avg": 10.0},
        },
        baseline_kpis={"block_time_avg": 15.0},
    )

    assert set(feedback) >= {
        "fit_error",
        "fit_error_metrics_compared",
        "kpi_residuals",
        "dominant_kpi_residuals",
        "architecture_revision_hints",
    }


def test_part1_replay_worker_uses_packaged_replay_factory() -> None:
    script = Path("paper_experiments/scripts/run_part1_methodology_runtime_one_run.py")
    text = script.read_text(encoding="utf-8")

    assert "create_replay_worker_runtime" in text
    assert "class _MethodologyReplayWorker" not in text


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {"status": "stage_failed", "diagnostics": {"error": "stage2 boom"}},
            "stage_failed.*stage2 boom",
        ),
        (
            {
                "status": "methodology_incomplete",
                "diagnostics": {
                    "incomplete_reason": "no_algorithm2_progress_after_first_iteration"
                },
            },
            "methodology_incomplete.*no_algorithm2_progress_after_first_iteration",
        ),
    ],
)
def test_part1_one_run_rejects_failed_packaged_runtime_status(
    payload, expected
) -> None:
    with pytest.raises(RuntimeError, match=expected):
        _require_complete_runtime_status(payload)


def test_part1_one_run_accepts_complete_packaged_runtime_status() -> None:
    _require_complete_runtime_status({"status": "complete"})


def test_part1_iteration_two_still_reads_previous_feedback_kpi_residuals() -> None:
    feedback = {
        "fit_error": 0.4,
        "fit_error_metrics_compared": 1,
        "kpi_residuals": {"block_time_avg": {"direction": "too_low"}},
        "dominant_kpi_residuals": [],
        "architecture_revision_hints": [],
    }
    request = ProposalRequest(
        iteration_index=2,
        request_inputs=MethodologyRuntimeInputs(),
        methodology_prompt_history={
            "previous_feedback": {"runner_feedback": feedback},
            "candidate_parameter_surface": {
                "parameter_bounds": {"block_interval_sec": [10.0, 16.0]}
            },
        },
        methodology_exemplars={},
        candidate_budget=1,
        methodology_prompt_history_hash="history-hash",
    )

    requirements = _requirements_for_methodology_iteration(
        base_requirements={"parameter_bounds": {"block_interval_sec": [10.0, 16.0]}},
        request=request,
        baseline_kpis={"block_time_avg": 15.0},
    )

    assert requirements["methodology_surface_adaptation"]["source"] == (
        "previous_stage2_feedback"
    )
