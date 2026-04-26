from __future__ import annotations

import json
import os

import pytest


def test_extract_part2_inclusion_results_validates_required_fields(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion
    from paper_experiments.scripts.extract_part2_inclusion_results import (
        extract_part2_inclusion_results,
    )

    run_part2_inclusion(tmp_path)
    summary = extract_part2_inclusion_results(tmp_path)

    assert summary["experiment_id"] == "2.2b_inclusion_policy_twin"
    assert summary["scenario_count"] == 5
    assert len(summary["scenario_ids"]) == 5
    assert "objective_values" in summary
    assert {"J_fit", "J_stab", "J_cost"}.issubset(summary["objective_values"])
    # All objective values must be numeric
    for key in ("J_fit", "J_stab", "J_cost"):
        val = summary["objective_values"][key]
        assert isinstance(val, (int, float)), f"'{key}' must be numeric, got {val!r}"


def test_extract_part2_inclusion_results_rejects_missing_score_report(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion
    from paper_experiments.scripts.extract_part2_inclusion_results import (
        MissingArtifactError,
        extract_part2_inclusion_results,
    )

    run_part2_inclusion(tmp_path)
    os.remove(tmp_path / "score_report.json")

    with pytest.raises(MissingArtifactError, match="score_report.json"):
        extract_part2_inclusion_results(tmp_path)


def test_extract_part2_inclusion_results_rejects_missing_evaluator_summary(
    tmp_path,
) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion
    from paper_experiments.scripts.extract_part2_inclusion_results import (
        MissingArtifactError,
        extract_part2_inclusion_results,
    )

    run_part2_inclusion(tmp_path)
    os.remove(tmp_path / "optimizer_summary.json")

    with pytest.raises(MissingArtifactError, match="optimizer_summary.json"):
        extract_part2_inclusion_results(tmp_path)


def test_extract_part2_inclusion_fee_vs_inclusion_table_has_required_columns(
    tmp_path,
) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion
    from paper_experiments.scripts.extract_part2_inclusion_results import (
        extract_part2_inclusion_results,
    )

    run_part2_inclusion(tmp_path)
    summary = extract_part2_inclusion_results(tmp_path)

    assert (tmp_path / "paper_table_inclusion_curve.json").is_file()
    rows = summary["paper_table_rows"]
    assert len(rows) == 5, f"expected 5 table rows, got {len(rows)}"

    required_columns = {
        "scenario_id",
        "target_horizon_blocks",
        "min_fee_gwei",
        "achieved_inclusion_probability",
        "reference_inclusion_probability",
        "ks_delta",
        "guardrail_pass",
    }
    for row in rows:
        missing = required_columns - set(row)
        assert not missing, f"table row missing columns: {missing}"
        # Types
        assert isinstance(row["scenario_id"], str)
        assert isinstance(row["target_horizon_blocks"], int)
        assert isinstance(row["min_fee_gwei"], (int, float))
        assert 0.0 <= row["achieved_inclusion_probability"] <= 1.0
        assert 0.0 <= row["reference_inclusion_probability"] <= 1.0
        assert row["ks_delta"] >= 0.0
        assert isinstance(row["guardrail_pass"], bool)


def test_extract_part2_inclusion_results_produces_paper_table_json(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_inclusion import run_part2_inclusion
    from paper_experiments.scripts.extract_part2_inclusion_results import (
        extract_part2_inclusion_results,
    )

    run_part2_inclusion(tmp_path)
    extract_part2_inclusion_results(tmp_path)

    table_path = tmp_path / "paper_table_inclusion_curve.json"
    assert table_path.is_file()

    table = json.loads(table_path.read_text(encoding="utf-8"))
    assert "experiment_id" in table
    assert "columns" in table
    assert "rows" in table
    assert len(table["rows"]) == 5

    # Columns list must include the required paper-facing fields
    required = {"scenario_id", "target_horizon_blocks", "min_fee_gwei",
                "achieved_inclusion_probability", "reference_inclusion_probability",
                "ks_delta", "guardrail_pass"}
    assert required.issubset(set(table["columns"]))
