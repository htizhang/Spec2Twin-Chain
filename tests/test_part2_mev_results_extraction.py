from __future__ import annotations

import os

import pytest

from paper_experiments.scripts.extract_part2_mev_results import extract_part2_mev_results
from paper_experiments.scripts.run_part2_mev_12s import run_part2_mev_12s


def test_extract_part2_mev_results_validates_required_fields(tmp_path) -> None:
    run_part2_mev_12s(output_dir=tmp_path)

    summary = extract_part2_mev_results(tmp_path)

    assert summary["slot_id"]
    assert isinstance(summary["selected_bundle_ids"], list)
    assert "J_fit" in summary["objective_values"]


def test_extract_part2_mev_results_rejects_missing_score_report(tmp_path) -> None:
    run_part2_mev_12s(output_dir=tmp_path)
    os.remove(tmp_path / "score_report.json")

    with pytest.raises(FileNotFoundError, match="score_report.json"):
        extract_part2_mev_results(tmp_path)
