from __future__ import annotations

import json

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run_harness(tmp_path):
    from paper_experiments.scripts.run_part2_adversarial import run_part2_adversarial
    return run_part2_adversarial(tmp_path)


def _run_extraction(tmp_path):
    from paper_experiments.scripts.extract_part2_adversarial_results import (
        extract_part2_adversarial_results,
    )
    return extract_part2_adversarial_results(tmp_path)


# ---------------------------------------------------------------------------
# Extraction success tests
# ---------------------------------------------------------------------------

def test_extraction_produces_paper_table_attack_frontier(tmp_path) -> None:
    """test_extraction_produces_paper_table_attack_frontier: frontier table file exists and is non-empty."""
    _run_harness(tmp_path)
    summary = _run_extraction(tmp_path)

    assert (tmp_path / "paper_table_attack_frontier.json").is_file()
    frontier_rows = summary["frontier_rows"]
    assert len(frontier_rows) > 0

    required_columns = {"scenario_id", "attack_intensity", "detectability_anomaly_score", "dominated", "pareto_label"}
    for row in frontier_rows:
        for col in required_columns:
            assert col in row, f"column '{col}' missing from frontier row"

    # At least 2 non-dominated rows
    non_dominated = [r for r in frontier_rows if not r["dominated"]]
    assert len(non_dominated) >= 2, (
        f"expected >= 2 non-dominated rows, got {len(non_dominated)}"
    )


def test_extraction_produces_paper_table_stability_impact(tmp_path) -> None:
    """test_extraction_produces_paper_table_stability_impact: stability table file exists with 5 rows."""
    _run_harness(tmp_path)
    summary = _run_extraction(tmp_path)

    assert (tmp_path / "paper_table_stability_impact.json").is_file()
    stability_rows = summary["stability_rows"]
    assert len(stability_rows) == 5

    required_columns = {"scenario_id", "attack_class", "attack_channel", "stability_impact", "disruption_magnitude", "attack_cost"}
    for row in stability_rows:
        for col in required_columns:
            assert col in row, f"column '{col}' missing from stability row"


def test_extract_validates_required_fields_in_artifact_tree(tmp_path) -> None:
    """test_extract_validates_required_fields_in_artifact_tree: extraction validates J_fit/J_stab/J_cost."""
    _run_harness(tmp_path)
    summary = _run_extraction(tmp_path)

    objective_values = summary["objective_values"]
    for key in ("J_fit", "J_stab", "J_cost"):
        assert key in objective_values, f"'{key}' missing from extracted objective_values"
        assert isinstance(objective_values[key], (int, float)), (
            f"'{key}' must be numeric, got {objective_values[key]!r}"
        )


def test_extract_produces_paper_ready_frontier_json(tmp_path) -> None:
    """test_extract_produces_paper_ready_frontier_json: frontier JSON has paper-ready structure."""
    _run_harness(tmp_path)
    _run_extraction(tmp_path)

    frontier_table = json.loads(
        (tmp_path / "paper_table_attack_frontier.json").read_text(encoding="utf-8")
    )
    assert "experiment_id" in frontier_table
    assert "description" in frontier_table
    assert "columns" in frontier_table
    assert "rows" in frontier_table
    assert "non_dominated_count" in frontier_table
    assert "pareto_semantics" in frontier_table
    assert frontier_table["non_dominated_count"] >= 2


# ---------------------------------------------------------------------------
# Failure / graceful-degradation tests
# ---------------------------------------------------------------------------

def test_extraction_fails_gracefully_on_missing_artifact(tmp_path) -> None:
    """test_extraction_fails_gracefully_on_missing_artifact: MissingArtifactError for absent files."""
    from paper_experiments.scripts.extract_part2_adversarial_results import MissingArtifactError

    # No harness run — directory is empty
    with pytest.raises(MissingArtifactError, match="missing required result files"):
        _run_extraction(tmp_path)


def test_extract_rejects_missing_frontier_table(tmp_path) -> None:
    """test_extract_rejects_missing_frontier_table: MissingArtifactError when frontier file absent."""
    from paper_experiments.scripts.extract_part2_adversarial_results import MissingArtifactError

    _run_harness(tmp_path)
    # Delete the frontier file
    (tmp_path / "attack_intensity_vs_detectability_frontier.json").unlink()

    with pytest.raises(MissingArtifactError):
        _run_extraction(tmp_path)


def test_extract_rejects_missing_score_report(tmp_path) -> None:
    """test_extract_rejects_missing_score_report: MissingArtifactError when score_report absent."""
    from paper_experiments.scripts.extract_part2_adversarial_results import MissingArtifactError

    _run_harness(tmp_path)
    # Delete the score report file
    (tmp_path / "score_report.json").unlink()

    with pytest.raises(MissingArtifactError):
        _run_extraction(tmp_path)
