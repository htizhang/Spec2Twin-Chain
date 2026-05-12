from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts import part1_v3_request_builder as request_builder


def _write_fixture(tmp_path: Path) -> tuple[Path, Path]:
    config_dir = tmp_path / "config" / "part1_v3"
    config_dir.mkdir(parents=True, exist_ok=True)

    tiers = {
        "T1": {
            "candidate_budget": 1,
            "stage2_max_iterations": 3,
            "repair_attempts": 2,
            "reasoning_effort": "high",
            "include_protocol_context": False,
            "include_trace_summary": False,
            "include_seed_guidance": False,
            "include_prior_feedback": False,
            "include_outer_loop_history": False,
            "enable_stage2_redesign": False,
        },
        "T4": {
            "candidate_budget": 1,
            "stage2_max_iterations": 3,
            "repair_attempts": 2,
            "reasoning_effort": "high",
            "include_protocol_context": True,
            "include_trace_summary": True,
            "include_seed_guidance": True,
            "include_prior_feedback": False,
            "include_outer_loop_history": False,
            "enable_stage2_redesign": False,
        },
        "T5": {
            "candidate_budget": 1,
            "stage2_max_iterations": 3,
            "repair_attempts": 2,
            "reasoning_effort": "high",
            "include_protocol_context": True,
            "include_trace_summary": True,
            "include_seed_guidance": True,
            "include_prior_feedback": True,
            "include_outer_loop_history": False,
            "enable_stage2_redesign": False,
        },
    }
    (config_dir / "tiers.json").write_text(
        json.dumps(tiers, indent=2), encoding="utf-8"
    )

    source_run_root = tmp_path / "source" / "baseline" / "replay" / "seed_0"
    adapter_dir = source_run_root / "adapter"
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "baseline_kpis.json").write_text(
        json.dumps(
            {
                "blocks": 33,
                "block_time_avg": 15.2,
                "block_time_p95": 33.9,
                "block_time_p99": 35.3,
                "tps": 9.3,
                "tx_total": 4534,
                "tx_avg_per_block": 137.4,
                "total_gas_used": 199106942.0,
                "uncle_count_total": 9,
                "uncle_rate": 0.27,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (adapter_dir / "blocksim_spec.json").write_text(
        json.dumps(
            {
                "model": "ethereum",
                "consensus": {
                    "type": "proof_of_work",
                    "interval_sec": 12.42,
                    "block_propagation_delay_sec": 6.0,
                },
                "tx_model": {"rate": 20.0, "block_gas_limit": 8000000},
                "raw": {"hasUncles": True, "Buncles": 2},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (adapter_dir / "adapter_metadata.json").write_text(
        json.dumps(
            {
                "trace_block_count": 33,
                "simulation": {
                    "block_interval_sec": 12.42,
                    "block_propagation_delay_sec": 6.0,
                    "tx_rate_tps": 20.0,
                    "block_gas_limit": 8000000,
                    "has_uncles": True,
                    "max_uncles": 2,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (adapter_dir / "trace.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"tick": 1, "block_timestamp": 12.0, "tx_count": 100}),
                json.dumps({"tick": 2, "block_timestamp": 24.5, "tx_count": 120}),
                json.dumps({"tick": 3, "block_timestamp": 37.1, "tx_count": 130}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    protocol_context_path = tmp_path / "config" / "part1" / "protocol_context.md"
    protocol_context_path.parent.mkdir(parents=True, exist_ok=True)
    protocol_context_path.write_text(
        "PoW-era fidelity boundary applies.", encoding="utf-8"
    )

    config_path = config_dir / "baseline.json"
    config_path.write_text(
        json.dumps(
            {
                "config_id": "baseline",
                "label": "Baseline Ethereum PoW mempool calibration",
                "source_run_root": str(source_run_root),
                "protocol_context_path": str(protocol_context_path),
                "chain_profile": "evm_pow",
                "required_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "mining",
                    "state",
                    "telemetry",
                ],
                "domain_skills": [
                    "part1-evm-pow-calibration",
                    "blockchain-component-catalog",
                    "evaluation-normalization",
                    "blockchain-mempool-modeling",
                    "reference-family-evm-pow",
                ],
                "suggested_seed_names": ["family-evm-pow", "evaluation-calibration"],
                "parameter_targets": [
                    "block_interval_sec",
                    "network_latency_ms",
                    "base_tx_per_tick",
                    "block_gas_limit",
                    "pow_hash_rate",
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    prior_run_root = tmp_path / "prior_run"
    (prior_run_root / "run" / "optimize").mkdir(parents=True, exist_ok=True)
    (prior_run_root / "run" / "optimize" / "best_simulation.json").write_text(
        json.dumps(
            {
                "fit_error_metrics_compared": 10,
                "dt_kpis": {
                    "blocks": 30,
                    "block_time_avg": 16.0,
                    "block_time_p95": 31.0,
                    "block_time_p99": 34.0,
                    "tps": 8.9,
                    "tx_total": 4400,
                    "tx_avg_per_block": 140.0,
                    "total_gas_used": 190000000.0,
                    "uncle_count_total": 8,
                    "uncle_rate": 0.24,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (prior_run_root / "run" / "run.json").write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_index": 1,
                        "primary_progress_value": 0.31,
                        "seed_names": ["family-evm-pow", "evaluation-calibration"],
                        "skill_names": ["reference-family-evm-pow"],
                    }
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return config_path, prior_run_root


def test_build_request_plan_t1_uses_minimal_request_surface(tmp_path: Path) -> None:
    config_path, _prior_run_root = _write_fixture(tmp_path)

    plan = request_builder.build_request_plan(
        config_path,
        "T1",
        seed=0,
        phase="exploratory",
        request_dir=tmp_path / "request_t1",
    )

    assert plan["config_id"] == "baseline"
    assert plan["tier"] == "T1"
    assert plan["candidate_budget"] == 1
    assert plan["stage2_requirements"] == {
        "duration_ticks": 33,
        "max_ticks": 33,
        "trace_block_count": 33,
    }
    assert "Stage 2 runtime horizon" in plan["request_text"]
    assert plan["enable_stage2_redesign"] is False
    assert plan["skill_names"] == []
    assert len(plan["attachments"]) == 3
    assert all(Path(path).is_absolute() for path in plan["attachments"])
    assert "Suggested seed bundles" not in plan["request_text"]
    assert not (tmp_path / "request_t1" / "trace_summary.json").exists()


def test_build_request_plan_t4_materializes_trace_summary_and_guidance(
    tmp_path: Path,
) -> None:
    config_path, _prior_run_root = _write_fixture(tmp_path)

    plan = request_builder.build_request_plan(
        config_path,
        "T4",
        seed=1,
        phase="exploratory",
        request_dir=tmp_path / "request_t4",
    )

    assert plan["skill_names"] == [
        "part1-evm-pow-calibration",
        "blockchain-component-catalog",
        "evaluation-normalization",
        "blockchain-mempool-modeling",
        "reference-family-evm-pow",
    ]
    assert any(path.endswith("protocol_context.md") for path in plan["attachments"])
    assert any(path.endswith("trace_summary.json") for path in plan["attachments"])
    assert "Suggested seed bundles" in plan["request_text"]
    assert "Parameter-surface guidance" in plan["request_text"]
    assert "network_latency_ms" in plan["request_text"]
    assert "base_tx_per_tick" in plan["request_text"]
    assert "target around None" not in plan["request_text"]
    trace_summary = json.loads(
        (tmp_path / "request_t4" / "trace_summary.json").read_text(encoding="utf-8")
    )
    assert trace_summary["block_count"] == 3
    assert trace_summary["tx_count_avg"] == 116.66666666666667


def test_build_request_plan_t5_includes_prior_kpi_feedback_when_available(
    tmp_path: Path,
) -> None:
    config_path, prior_run_root = _write_fixture(tmp_path)

    plan = request_builder.build_request_plan(
        config_path,
        "T5",
        seed=2,
        phase="exploratory",
        request_dir=tmp_path / "request_t5",
        prior_run_root=prior_run_root,
    )

    assert plan["tier"] == "T5"
    assert "Prior best KPI deltas" in plan["request_text"]
    assert (tmp_path / "request_t5" / "prior_kpi_feedback.json").is_file()
    feedback = json.loads(
        (tmp_path / "request_t5" / "prior_kpi_feedback.json").read_text(
            encoding="utf-8"
        )
    )
    assert feedback["fit_error_metrics_compared"] == 10
    assert feedback["kpi_delta"]["blocks"]["baseline"] == 33.0
    assert feedback["kpi_delta"]["blocks"]["candidate"] == 30.0
