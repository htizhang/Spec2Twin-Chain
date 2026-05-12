from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from paper_experiments.scripts import run_part1_v3_sweep


def _write_fixture(tmp_path: Path) -> tuple[Path, Path]:
    config_dir = tmp_path / "config" / "part1_v3"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "tiers.json").write_text(
        json.dumps(
            {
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
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    source_run_root = tmp_path / "source" / "baseline" / "replay" / "seed_0"
    adapter_dir = source_run_root / "adapter"
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "baseline_kpis.json").write_text(
        json.dumps({"blocks": 33, "tps": 9.3, "tx_total": 4534}), encoding="utf-8"
    )
    (adapter_dir / "blocksim_spec.json").write_text(
        json.dumps({"model": "ethereum", "raw": {"hasUncles": True}}), encoding="utf-8"
    )
    (adapter_dir / "adapter_metadata.json").write_text(
        json.dumps(
            {
                "trace_block_count": 3,
                "simulation": {"block_interval_sec": 12.42, "tx_rate_tps": 20.0},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (adapter_dir / "trace.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"tick": 1, "block_timestamp": 12.0, "tx_count": 100}),
                json.dumps({"tick": 2, "block_timestamp": 24.0, "tx_count": 120}),
                json.dumps({"tick": 3, "block_timestamp": 36.5, "tx_count": 110}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    protocol_context_path = tmp_path / "config" / "part1" / "protocol_context.md"
    protocol_context_path.parent.mkdir(parents=True, exist_ok=True)
    protocol_context_path.write_text("PoW fidelity boundary.", encoding="utf-8")
    config_path = config_dir / "baseline.json"
    config_path.write_text(
        json.dumps(
            {
                "config_id": "baseline",
                "label": "Baseline",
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
                "parameter_targets": ["block_interval_sec", "base_tx_per_tick"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    matrix = {
        "version": 1,
        "config_dir": str(config_dir),
        "configs": [{"config_id": "baseline", "config_path": str(config_path)}],
        "phase_defaults": {"exploratory": {"tiers": ["T1", "T5"], "seeds": [0]}},
    }
    matrix_path = tmp_path / "results" / "part1_v3" / "sweep_matrix.json"
    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    matrix_path.write_text(json.dumps(matrix, indent=2), encoding="utf-8")
    return matrix_path, matrix_path.parent


def _fake_run_build(calls: list[dict[str, object]]):
    def _runner(**kwargs):
        calls.append(kwargs)
        output_dir = Path(str(kwargs["output_dir"]))
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "optimize").mkdir(parents=True, exist_ok=True)
        (output_dir / "package").mkdir(parents=True, exist_ok=True)
        fit = 0.22 if "T1" in str(output_dir) else 0.11
        (output_dir / "optimize" / "best_simulation.json").write_text(
            json.dumps(
                {
                    "fit_error_metrics_compared": 10,
                    "dt_kpis": {"blocks": 31, "tps": 9.1},
                }
            ),
            encoding="utf-8",
        )
        (output_dir / "package" / "compiled_package.json").write_text(
            json.dumps({"baseline_kpis": {"blocks": 33, "tps": 9.3, "tx_total": 4534}}),
            encoding="utf-8",
        )
        (output_dir / "run.json").write_text(
            json.dumps(
                {
                    "selected_skills": list(kwargs.get("skill_names") or []),
                    "candidate_budget": kwargs["candidate_budget"],
                    "stage2_max_iterations": kwargs["stage2_max_iterations"],
                    "metadata": {
                        "enable_stage2_redesign": kwargs["enable_stage2_redesign"]
                    },
                    "candidates": [
                        {
                            "candidate_index": 1,
                            "selected": True,
                            "primary_progress_value": fit,
                            "seed_names": ["family-evm-pow", "evaluation-calibration"],
                            "skill_names": list(kwargs.get("skill_names") or []),
                        }
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(
            run_dir=str(output_dir),
            run_manifest_path=str(output_dir / "run.json"),
            optimization_summary={
                "best_objectives": {"blocksim_fit_error": fit},
                "fit_error_metrics_compared": 10,
            },
        )

    return _runner


def _fake_degenerate_run_build(
    calls: list[dict[str, object]], *, baseline_kpis: dict[str, object]
):
    def _runner(**kwargs):
        calls.append(kwargs)
        output_dir = Path(str(kwargs["output_dir"]))
        (output_dir / "optimize").mkdir(parents=True, exist_ok=True)
        (output_dir / "package").mkdir(parents=True, exist_ok=True)
        (output_dir / "optimize" / "best_simulation.json").write_text(
            json.dumps(
                {
                    "blocksim_fit_error": 0.0,
                    "fit_error_metrics_compared": 0,
                    "dt_kpis": {"blocks": 31},
                }
            ),
            encoding="utf-8",
        )
        (output_dir / "package" / "compiled_package.json").write_text(
            json.dumps({"baseline_kpis": baseline_kpis}),
            encoding="utf-8",
        )
        (output_dir / "run.json").write_text(
            json.dumps(
                {
                    "selected_skills": list(kwargs.get("skill_names") or []),
                    "candidates": [
                        {
                            "candidate_index": 1,
                            "selected": True,
                            "primary_progress_value": 0.0,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(
            run_dir=str(output_dir),
            run_manifest_path=str(output_dir / "run.json"),
            optimization_summary={
                "best_objectives": {"blocksim_fit_error": 0.0},
                "fit_error_metrics_compared": 0,
            },
        )

    return _runner


def test_run_sweep_exploratory_persists_request_plans_and_prior_feedback(
    tmp_path: Path, monkeypatch
) -> None:
    matrix_path, results_root = _write_fixture(tmp_path)
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(run_part1_v3_sweep, "_run_build", _fake_run_build(calls))

    result = run_part1_v3_sweep.run_sweep(
        matrix_path, results_root=results_root, phase="exploratory"
    )

    assert result["run_count"] == 2
    assert len(calls) == 2
    assert all(call["enable_stage2_redesign"] is False for call in calls)
    assert all(call["reasoning_effort"] == "high" for call in calls)
    assert all(
        call["stage2_requirements"]
        == {
            "duration_ticks": 3,
            "max_ticks": 3,
            "trace_block_count": 3,
        }
        for call in calls
    )
    t1_plan = json.loads(
        (
            results_root
            / "exploratory"
            / "runs"
            / "baseline"
            / "T1"
            / "seed_0"
            / "request"
            / "request_plan.json"
        ).read_text(encoding="utf-8")
    )
    t5_plan = json.loads(
        (
            results_root
            / "exploratory"
            / "runs"
            / "baseline"
            / "T5"
            / "seed_0"
            / "request"
            / "request_plan.json"
        ).read_text(encoding="utf-8")
    )
    assert t1_plan["candidate_budget"] == 1
    assert t1_plan["stage2_requirements"]["max_ticks"] == 3
    assert t5_plan["prior_run_root"].endswith("T1\\seed_0") or t5_plan[
        "prior_run_root"
    ].endswith("T1/seed_0")
    assert (results_root / "sweep_execution_exploratory.json").is_file()


def test_run_sweep_resume_uses_existing_completed_entry(
    tmp_path: Path, monkeypatch
) -> None:
    matrix_path, results_root = _write_fixture(tmp_path)
    existing_run_root = (
        results_root / "exploratory" / "runs" / "baseline" / "T1" / "seed_0"
    )
    existing_run_root.mkdir(parents=True, exist_ok=True)
    (existing_run_root / "run_record.json").write_text(
        json.dumps(
            {
                "config_id": "baseline",
                "tier": "T1",
                "phase": "exploratory",
                "seed": 0,
                "status": "completed",
                "blocksim_fit_error": 0.2,
                "fit_error_metrics_compared": 10,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(run_part1_v3_sweep, "_run_build", _fake_run_build(calls))

    result = run_part1_v3_sweep.run_sweep(
        matrix_path, results_root=results_root, phase="exploratory"
    )

    assert result["run_count"] == 2
    assert len(calls) == 1
    assert str(calls[0]["output_dir"]).endswith("T5\\seed_0\\run") or str(
        calls[0]["output_dir"]
    ).endswith("T5/seed_0/run")


def test_run_single_rejects_zero_overlap_fit_after_persisting_invalid_record(
    tmp_path: Path, monkeypatch
) -> None:
    matrix_path, results_root = _write_fixture(tmp_path)
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        run_part1_v3_sweep,
        "_run_build",
        _fake_degenerate_run_build(calls, baseline_kpis={"blocks": 33, "tps": 9.3}),
    )

    config_path = json.loads(matrix_path.read_text(encoding="utf-8"))["configs"][0][
        "config_path"
    ]
    try:
        run_part1_v3_sweep.run_single(
            config_path, "T1", seed=0, results_root=results_root, force=True
        )
    except ValueError as exc:
        assert "non_comparable_part1_v3_run" in str(exc)
    else:  # pragma: no cover - test must fail before implementation exists
        raise AssertionError("expected non-comparable Part 1 v3 run to be rejected")

    record = json.loads(
        (
            results_root
            / "smoke"
            / "runs"
            / "baseline"
            / "T1"
            / "seed_0"
            / "run_record.json"
        ).read_text(encoding="utf-8")
    )
    assert record["status"] == "invalid"
    assert record["invalid_run"] is True
    assert "fit_error_metrics_compared_zero" in record["invalid_reasons"]


def test_run_single_rejects_empty_compiled_baseline_kpis(
    tmp_path: Path, monkeypatch
) -> None:
    matrix_path, results_root = _write_fixture(tmp_path)
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        run_part1_v3_sweep,
        "_run_build",
        _fake_degenerate_run_build(calls, baseline_kpis={}),
    )

    config_path = json.loads(matrix_path.read_text(encoding="utf-8"))["configs"][0][
        "config_path"
    ]
    try:
        run_part1_v3_sweep.run_single(
            config_path, "T1", seed=0, results_root=results_root, force=True
        )
    except ValueError as exc:
        assert "non_comparable_part1_v3_run" in str(exc)
    else:  # pragma: no cover - test must fail before implementation exists
        raise AssertionError("expected empty-baseline Part 1 v3 run to be rejected")

    record = json.loads(
        (
            results_root
            / "smoke"
            / "runs"
            / "baseline"
            / "T1"
            / "seed_0"
            / "run_record.json"
        ).read_text(encoding="utf-8")
    )
    assert "compiled_baseline_kpis_empty" in record["invalid_reasons"]
