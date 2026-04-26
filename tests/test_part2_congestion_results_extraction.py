from __future__ import annotations

import os

import pytest


def test_extract_part2_congestion_results_validates_required_fields(tmp_path) -> None:
    from paper_experiments.scripts.extract_part2_congestion_results import (
        extract_part2_congestion_results,
    )
    from paper_experiments.scripts.run_part2_congestion import run_part2_congestion

    run_part2_congestion(output_dir=tmp_path)

    summary = extract_part2_congestion_results(tmp_path)

    assert summary["experiment_id"] == "2.1a_congestion_scaling"
    assert summary["scenario_count"] == 3
    assert summary["constraints_satisfied"] is True
    assert summary["breakdown_threshold_tps"] > 0
    assert "J_fit" in summary["objective_values"]
    assert summary["table_rows"]


def test_extract_part2_congestion_results_rejects_missing_curve_table(tmp_path) -> None:
    from paper_experiments.scripts.extract_part2_congestion_results import (
        extract_part2_congestion_results,
    )
    from paper_experiments.scripts.run_part2_congestion import run_part2_congestion

    run_part2_congestion(output_dir=tmp_path)
    os.remove(tmp_path / "breakdown_curve_table.json")

    with pytest.raises(FileNotFoundError, match="breakdown_curve_table.json"):
        extract_part2_congestion_results(tmp_path)
