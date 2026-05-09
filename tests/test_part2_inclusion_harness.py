from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_part2_inclusion_deterministic_smoke_creates_artifact_tree(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    artifact_map = run_part2_inclusion(tmp_path)

    expected_artifacts = {
        "request_pack",
        "fixture_summary",
        "parameter_admission_report",
        "component_contract_report",
        "sender_policy_architecture",
        "optimizer_summary",
        "score_report",
        "completion_metadata",
        "paper_table_inclusion_curve",
    }
    for name in expected_artifacts:
        assert name in artifact_map, f"artifact '{name}' missing from manifest"
        assert (tmp_path / f"{name}.json").is_file(), f"{name}.json not on disk"

    assert (tmp_path / "artifacts.json").is_file()


def test_part2_inclusion_smoke_includes_score_and_guardrails(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    score_report = json.loads(
        (tmp_path / "score_report.json").read_text(encoding="utf-8")
    )
    completion_metadata = json.loads(
        (tmp_path / "completion_metadata.json").read_text(encoding="utf-8")
    )
    optimizer_summary = json.loads(
        (tmp_path / "optimizer_summary.json").read_text(encoding="utf-8")
    )

    # Score report must contain all three objectives as numeric values
    objective_values = score_report["objective_values"]
    for key in ("J_fit", "J_stab", "J_cost"):
        assert key in objective_values, f"'{key}' missing from objective_values"
        assert isinstance(objective_values[key], (int, float)), (
            f"'{key}' must be numeric, got {objective_values[key]!r}"
        )

    # Guardrail summary must be present
    assert "guardrails_satisfied" in score_report
    assert "guardrail_violations" in score_report

    # Completion metadata
    assert completion_metadata["experiment_id"] == "2.2b_inclusion_policy_twin"
    assert completion_metadata["phase"] == 8
    assert completion_metadata["live_network_dependency"] is False

    # Optimizer summary must cover all 5 scenarios
    assert optimizer_summary["scenario_count"] == 5
    assert len(optimizer_summary["per_scenario_results"]) == 5


def test_part2_inclusion_default_smoke_is_fully_feasible(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    score_report = json.loads(
        (tmp_path / "score_report.json").read_text(encoding="utf-8")
    )
    assert score_report["constraints_satisfied"] is True
    assert score_report["guardrails_satisfied"] is True
    assert score_report["guardrail_violations"] == []


def test_part2_inclusion_smoke_is_deterministic_across_two_runs(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"

    run_part2_inclusion(out_a)
    run_part2_inclusion(out_b)

    for artifact in (
        "score_report.json",
        "optimizer_summary.json",
        "fixture_summary.json",
    ):
        data_a = json.loads((out_a / artifact).read_text(encoding="utf-8"))
        data_b = json.loads((out_b / artifact).read_text(encoding="utf-8"))
        # Compare excluding timestamp fields
        _strip_timestamps(data_a)
        _strip_timestamps(data_b)
        assert data_a == data_b, f"{artifact} differs across two deterministic runs"


def test_part2_inclusion_smoke_includes_request_pack(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    request_pack = json.loads(
        (tmp_path / "request_pack.json").read_text(encoding="utf-8")
    )
    assert "normalized_problem" in request_pack
    assert "experiment_id" in request_pack
    assert request_pack["experiment_id"] == "2.2b_inclusion_policy_twin"
    assert "requested_outcomes" in request_pack
    assert len(request_pack["requested_outcomes"]) > 0


def test_part2_inclusion_smoke_includes_fixture_summary(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    fixture_summary = json.loads(
        (tmp_path / "fixture_summary.json").read_text(encoding="utf-8")
    )
    assert fixture_summary["scenario_count"] == 5
    assert len(fixture_summary["scenario_ids"]) == 5
    assert len(fixture_summary["scenario_classes"]) == 5
    assert "inclusion_target_horizon" in fixture_summary["scenario_ids"]


def test_part2_inclusion_smoke_includes_parameter_admission_report(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    admission = json.loads(
        (tmp_path / "parameter_admission_report.json").read_text(encoding="utf-8")
    )
    assert "records" in admission
    # All six inclusion_* keys must be present in the admission records
    records_by_runtime_key = {
        record["runtime_config_key"]: record for record in admission["records"]
    }
    for key in (
        "inclusion_base_fee_multiplier",
        "inclusion_urgency_threshold",
        "inclusion_retry_interval_ms",
        "inclusion_replacement_bump_pct",
        "inclusion_target_horizon_blocks",
        "inclusion_fee_cap_eth",
    ):
        assert key in records_by_runtime_key, (
            f"'{key}' missing from parameter admission records"
        )
        record = records_by_runtime_key[key]
        assert record["accepted"] is True
        assert record["classification"] == "component_parameter"
        assert record["optimizer_visible"] is True
        assert record["effective_key"] in admission["parameter_bounds"]


def test_part2_inclusion_smoke_includes_architecture_report(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    architecture = json.loads(
        (tmp_path / "sender_policy_architecture.json").read_text(encoding="utf-8")
    )
    assert architecture["target_system"] == "2.2b_sender_policy_twin"
    assert architecture["substrate_dependency"] == "part1"
    assert "candidate_parameter_surface" in architecture


def test_part2_inclusion_smoke_includes_evaluator_summary(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    optimizer_summary = json.loads(
        (tmp_path / "optimizer_summary.json").read_text(encoding="utf-8")
    )
    assert optimizer_summary["scenario_count"] == 5
    for row in optimizer_summary["per_scenario_results"]:
        assert "scenario_id" in row
        assert "inclusion_probability_over_n_blocks" in row
        assert "total_fee_paid_gwei" in row
        assert "overpayment_gwei" in row
        assert "invalid_replacement_count" in row
        assert "target_horizon_satisfied" in row


def test_part2_inclusion_smoke_includes_score_report(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    score_report = json.loads(
        (tmp_path / "score_report.json").read_text(encoding="utf-8")
    )
    assert {"J_fit", "J_stab", "J_cost"}.issubset(score_report["objective_values"])
    assert "fee_cap_gwei" in score_report["compiled_constraint_names"]


def test_part2_inclusion_smoke_includes_completion_metadata(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    run_part2_inclusion(tmp_path)

    completion_metadata = json.loads(
        (tmp_path / "completion_metadata.json").read_text(encoding="utf-8")
    )
    assert "timestamp" in completion_metadata
    assert "fixture_pack_id" in completion_metadata
    assert "script_version" in completion_metadata
    assert completion_metadata["phase"] == 8


def test_part2_inclusion_smoke_includes_fee_vs_inclusion_result_table(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion
    from paper_experiments.scripts.extract_part2_inclusion_results import (
        extract_part2_inclusion_results,
    )

    run_part2_inclusion(tmp_path)
    assert (tmp_path / "paper_table_inclusion_curve.json").is_file()
    summary = extract_part2_inclusion_results(tmp_path)

    assert (tmp_path / "paper_table_inclusion_curve.json").is_file()
    assert len(summary["paper_table_rows"]) == 5

    required_columns = {
        "scenario_id",
        "target_horizon_blocks",
        "min_fee_gwei",
        "achieved_inclusion_probability",
        "guardrail_pass",
    }
    for row in summary["paper_table_rows"]:
        for col in required_columns:
            assert col in row, f"column '{col}' missing from table row"


def test_part2_inclusion_harness_has_no_live_network_dependency_in_default_mode(
    tmp_path,
) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion

    # Should complete without network access
    run_part2_inclusion(tmp_path)

    completion_metadata = json.loads(
        (tmp_path / "completion_metadata.json").read_text(encoding="utf-8")
    )
    assert completion_metadata["live_network_dependency"] is False
    assert completion_metadata["historical_data_used"] is False


# ---------------------------------------------------------------------------
# Optional subprocess smoke (invokes the CLI entry point)
# ---------------------------------------------------------------------------


def test_part2_inclusion_cli_entry_point_via_subprocess(tmp_path) -> None:
    """Invoke run_part2_inclusion as a subprocess to verify the __main__ entry point."""
    out_dir = str(tmp_path / "cli_out")
    result = subprocess.run(
        [
            sys.executable,
            "paper_experiments/scripts/run_part2_inclusion.py",
            "--output-dir",
            out_dir,
        ],
        capture_output=True,
        text=True,
        cwd=str(PROJECT_ROOT),
    )
    assert result.returncode == 0, f"CLI failed:\n{result.stderr}"
    manifest = json.loads(result.stdout)
    assert "score_report" in manifest
    assert "artifacts.json" not in manifest  # artifacts.json is written separately


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _strip_timestamps(d: dict) -> None:
    """Remove timestamp fields in-place to allow deterministic comparison."""
    for key in ("timestamp",):
        d.pop(key, None)
    for v in d.values():
        if isinstance(v, dict):
            _strip_timestamps(v)


def test_part2_inclusion_discovery_report_keeps_surface_package_scoped(
    tmp_path,
) -> None:
    from paper_experiments.scripts.run_part2_inclusion import (
        _PARAMETER_SURFACE,
        run_part2_inclusion,
    )

    manifest = run_part2_inclusion(tmp_path)

    assert "parameter_surface_discovery_report" in manifest
    report = json.loads(
        (tmp_path / "parameter_surface_discovery_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert set(report["selected_keys"]) == set(_PARAMETER_SURFACE)
    assert report["suggested_canonical_bounds"] == {}
    assert report["selected_for_guidance_bounds"] == {}
    assert set(report["package_scoped_candidates"]) == set(_PARAMETER_SURFACE)
