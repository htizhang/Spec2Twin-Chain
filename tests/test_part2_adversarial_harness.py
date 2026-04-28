from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_timestamps(d: dict) -> None:
    """Remove timestamp fields in-place to allow deterministic comparison."""
    d.pop("timestamp", None)
    for v in d.values():
        if isinstance(v, dict):
            _strip_timestamps(v)


def _run_harness(tmp_path):
    """Run the harness and return the artifact map."""
    from paper_experiments.scripts.run_part2_adversarial import run_part2_adversarial
    return run_part2_adversarial(tmp_path)


# ---------------------------------------------------------------------------
# Core artifact-tree tests
# ---------------------------------------------------------------------------

def test_harness_produces_full_artifact_tree(tmp_path) -> None:
    """test_harness_produces_full_artifact_tree: all 10 named artifacts exist on disk."""
    artifact_map = _run_harness(tmp_path)

    expected_artifacts = {
        "request_pack",
        "fixture_summary",
        "parameter_admission_report",
        "adversarial_scenario_architecture",
        "evaluator_summary",
        "score_report",
        "attack_intensity_vs_detectability_frontier",
        "stability_impact_table",
        "guardrail_violation_summary",
        "completion_metadata",
    }
    for name in expected_artifacts:
        assert name in artifact_map, f"artifact '{name}' missing from manifest"
        assert (tmp_path / f"{name}.json").is_file(), f"{name}.json not on disk"

    assert (tmp_path / "artifacts.json").is_file()


def test_harness_produces_request_pack(tmp_path) -> None:
    """test_harness_produces_request_pack: request_pack has required fields."""
    _run_harness(tmp_path)

    request_pack = json.loads((tmp_path / "request_pack.json").read_text(encoding="utf-8"))
    assert "normalized_problem" in request_pack
    assert "experiment_id" in request_pack
    assert request_pack["experiment_id"] == "2.1b_adversarial_joint_system_twin"
    assert "requested_outcomes" in request_pack
    assert len(request_pack["requested_outcomes"]) > 0


def test_harness_produces_fixture_summary_with_five_scenarios(tmp_path) -> None:
    """test_harness_produces_fixture_summary_with_five_scenarios: exactly 5 scenarios."""
    _run_harness(tmp_path)

    fixture_summary = json.loads(
        (tmp_path / "fixture_summary.json").read_text(encoding="utf-8")
    )
    assert fixture_summary["scenario_count"] == 5
    assert len(fixture_summary["scenario_ids"]) == 5
    assert len(fixture_summary["attack_classes"]) == 5
    assert len(fixture_summary["attack_channels"]) == 5


def test_harness_produces_parameter_admission_report(tmp_path) -> None:
    """test_harness_produces_parameter_admission_report: all 8 adversarial keys present."""
    _run_harness(tmp_path)

    admission = json.loads(
        (tmp_path / "parameter_admission_report.json").read_text(encoding="utf-8")
    )
    assert "records" in admission
    records_by_key = {record["raw_key"]: record for record in admission["records"]}
    for key in (
        "adversarial.adversary_intensity",
        "adversarial.concealment_strength",
        "adversarial.attack_timing_offset_ms",
        "adversarial.observation_rate",
        "adversarial.disturbance_amplitude",
        "adversarial.defense_threshold",
        "adversarial.detection_sensitivity",
        "adversarial.adversary_budget",
    ):
        assert key in records_by_key, f"'{key}' missing from parameter admission records"
        record = records_by_key[key]
        assert record["accepted"] is True
        assert record["classification"] == "component_parameter"
        assert record["optimizer_visible"] is True
        assert key in admission["parameter_bounds"]


def test_harness_produces_component_contract_report(tmp_path) -> None:
    """test_harness_produces_component_contract_report: hybrid architecture fields present."""
    _run_harness(tmp_path)

    arch = json.loads(
        (tmp_path / "adversarial_scenario_architecture.json").read_text(encoding="utf-8")
    )
    assert arch["target_system"] == "2.1b_adversarial_joint_system_twin"
    assert arch["substrate_dependency"] == "part1"
    assert arch["hybrid_template"] is True
    assert "candidate_parameter_surface" in arch
    assert "detection_oracle_contract" in arch


def test_harness_produces_evaluator_summary(tmp_path) -> None:
    """test_harness_produces_evaluator_summary: per-scenario disruption/detectability/cost."""
    _run_harness(tmp_path)

    evaluator_summary = json.loads(
        (tmp_path / "evaluator_summary.json").read_text(encoding="utf-8")
    )
    assert evaluator_summary["scenario_count"] == 5
    assert len(evaluator_summary["per_scenario_results"]) == 5
    for row in evaluator_summary["per_scenario_results"]:
        assert "scenario_id" in row
        assert "disruption_magnitude" in row
        assert "detectability_anomaly_score" in row
        assert "attack_cost" in row
        assert isinstance(row["disruption_magnitude"], (int, float))
        assert isinstance(row["detectability_anomaly_score"], (int, float))
        assert isinstance(row["attack_cost"], (int, float))


def test_harness_produces_score_report_with_three_objectives(tmp_path) -> None:
    """test_harness_produces_score_report_with_three_objectives: J_fit/J_stab/J_cost numeric."""
    _run_harness(tmp_path)

    score_report = json.loads(
        (tmp_path / "score_report.json").read_text(encoding="utf-8")
    )
    objective_values = score_report["objective_values"]
    for key in ("J_fit", "J_stab", "J_cost"):
        assert key in objective_values, f"'{key}' missing from objective_values"
        assert isinstance(
            objective_values[key], (int, float)
        ), f"'{key}' must be numeric, got {objective_values[key]!r}"

    assert "objective_source" in score_report
    assert score_report["objective_source"]["J_fit"] == "attack_reference_rms_deviation"
    assert score_report["objective_source"]["J_stab"] == "external_harness_aggregate"
    assert score_report["objective_source"]["J_cost"] == "external_harness_aggregate"
    assert score_report["objective_values"]["J_fit"] == score_report["metric_values"][
        "attack_reference_rms_deviation"
    ]
    assert {
        "no_impossible_adversarial_state",
        "valid_attack_channel",
        "covertness_threshold",
        "detection_consistency",
        "resource_budget",
    }.issubset(set(score_report["compiled_constraint_names"]))


def test_harness_produces_attack_intensity_vs_detectability_frontier(tmp_path) -> None:
    """test_harness_produces_attack_intensity_vs_detectability_frontier: non-empty, Pareto-ordered, >= 2 non-dominated rows."""
    _run_harness(tmp_path)

    frontier = json.loads(
        (tmp_path / "attack_intensity_vs_detectability_frontier.json").read_text(encoding="utf-8")
    )
    rows = frontier["rows"]
    assert len(rows) > 0, "frontier rows must be non-empty"

    # Rows sorted by attack_intensity ascending
    intensities = [r["attack_intensity"] for r in rows]
    assert intensities == sorted(intensities), "frontier rows must be sorted by attack_intensity ascending"

    # Each row has required fields
    for row in rows:
        assert "scenario_id" in row
        assert "attack_intensity" in row
        assert "detectability_anomaly_score" in row
        assert "dominated" in row

    # At least 2 non-dominated rows
    non_dominated = [r for r in rows if not r["dominated"]]
    assert len(non_dominated) >= 2, (
        f"expected >= 2 non-dominated rows, got {len(non_dominated)}: "
        f"{[r['scenario_id'] for r in non_dominated]}"
    )

    assert frontier["non_dominated_count"] == len(non_dominated)


def test_harness_produces_stability_impact_table(tmp_path) -> None:
    """test_harness_produces_stability_impact_table: per-scenario stability_impact present."""
    _run_harness(tmp_path)

    stability = json.loads(
        (tmp_path / "stability_impact_table.json").read_text(encoding="utf-8")
    )
    rows = stability["rows"]
    assert len(rows) == 5
    for row in rows:
        assert "scenario_id" in row
        assert "attack_class" in row
        assert "attack_channel" in row
        assert "stability_impact" in row
        assert isinstance(row["stability_impact"], (int, float))


def test_harness_produces_guardrail_violation_summary(tmp_path) -> None:
    """test_harness_produces_guardrail_violation_summary: summary fields present."""
    _run_harness(tmp_path)

    summary = json.loads(
        (tmp_path / "guardrail_violation_summary.json").read_text(encoding="utf-8")
    )
    assert "guardrails_satisfied" in summary
    assert "violation_count" in summary
    assert "violations" in summary
    assert "guardrail_definitions" in summary
    assert set(summary["guardrail_definitions"]) >= {
        "no_impossible_adversarial_state",
        "valid_attack_channel",
        "covertness_threshold",
        "detection_consistency",
        "resource_budget",
    }
    assert isinstance(summary["guardrails_satisfied"], bool)
    assert isinstance(summary["violations"], list)


def test_harness_produces_completion_metadata_with_gap_resolution_delta(tmp_path) -> None:
    """test_harness_produces_completion_metadata_with_gap_resolution_delta: metadata fields present."""
    _run_harness(tmp_path)

    completion_metadata = json.loads(
        (tmp_path / "completion_metadata.json").read_text(encoding="utf-8")
    )
    assert "timestamp" in completion_metadata
    assert "fixture_pack_id" in completion_metadata
    assert "script_version" in completion_metadata
    assert completion_metadata["phase"] == 9
    assert completion_metadata["live_network_dependency"] is False
    assert completion_metadata["historical_data_used"] is False
    assert "gap_resolution_delta" in completion_metadata
    gap = completion_metadata["gap_resolution_delta"]
    assert "note" in gap
    assert "wave" in gap
    assert "status" in gap


# ---------------------------------------------------------------------------
# CLI / subprocess test
# ---------------------------------------------------------------------------

def test_harness_cli_accepts_output_dir_arg(tmp_path) -> None:
    """test_harness_cli_accepts_output_dir_arg: subprocess invocation exits 0 and produces artifacts."""
    out_dir = str(tmp_path / "cli_out")
    result = subprocess.run(
        [
            sys.executable,
            "paper_experiments/scripts/run_part2_adversarial.py",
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
    assert "attack_intensity_vs_detectability_frontier" in manifest


# ---------------------------------------------------------------------------
# Determinism test
# ---------------------------------------------------------------------------

def test_harness_is_deterministic(tmp_path) -> None:
    """test_harness_is_deterministic: two runs produce byte-identical artifacts except completion_metadata.timestamp."""
    from paper_experiments.scripts.run_part2_adversarial import run_part2_adversarial

    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"

    run_part2_adversarial(out_a)
    run_part2_adversarial(out_b)

    for artifact in (
        "score_report.json",
        "evaluator_summary.json",
        "fixture_summary.json",
        "attack_intensity_vs_detectability_frontier.json",
        "stability_impact_table.json",
    ):
        data_a = json.loads((out_a / artifact).read_text(encoding="utf-8"))
        data_b = json.loads((out_b / artifact).read_text(encoding="utf-8"))
        _strip_timestamps(data_a)
        _strip_timestamps(data_b)
        assert data_a == data_b, f"{artifact} differs across two deterministic runs"
