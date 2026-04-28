from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from paper_experiments.scripts.run_part2_mev_12s import run_part2_mev_12s

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_part2_mev_deterministic_smoke_creates_artifact_tree(tmp_path) -> None:
    manifest = run_part2_mev_12s(output_dir=tmp_path)

    for path in manifest.values():
        assert path

    assert (tmp_path / "artifacts.json").is_file()


def test_part2_mev_smoke_includes_parameter_admission_and_score_report(tmp_path) -> None:
    run_part2_mev_12s(output_dir=tmp_path)

    parameter_admission = json.loads(
        (tmp_path / "parameter_admission_report.json").read_text(encoding="utf-8")
    )
    score_report = json.loads(
        (tmp_path / "score_report.json").read_text(encoding="utf-8")
    )
    completion_metadata = json.loads(
        (tmp_path / "completion_metadata.json").read_text(encoding="utf-8")
    )

    assert parameter_admission["records"]
    assert completion_metadata["agentic_authoring_mode"] == "admit"
    assert completion_metadata["enable_custom_runtime"] is True
    assert "J_fit" in score_report["objective_values"]
    assert "J_stab" in score_report["objective_values"]
    assert "J_cost" in score_report["objective_values"]


def test_part2_mev_broadened_policy_knobs_are_admitted_as_package_scoped(tmp_path) -> None:
    run_part2_mev_12s(
        output_dir=tmp_path,
        policy_family="beam_search",
        beam_width=5,
        beam_depth=4,
        exact_subset_max_n=7,
    )

    report = json.loads(
        (tmp_path / "parameter_admission_report.json").read_text(encoding="utf-8")
    )
    by_runtime_key = {
        record["runtime_config_key"]: record for record in report["records"]
    }
    for key in (
        "mev_beam_search_width",
        "mev_beam_search_depth",
        "mev_exact_subset_max_n",
    ):
        assert key in by_runtime_key
        record = by_runtime_key[key]
        assert record["accepted"] is True
        assert record["classification"] == "component_parameter"
        assert record["optimizer_visible"] is True
        assert record["effective_key"] in report["parameter_bounds"]


def test_part2_mev_cli_accepts_short_policy_family_aliases(tmp_path) -> None:
    out_dir = str(tmp_path / "cli_out")
    result = subprocess.run(
        [
            sys.executable,
            "paper_experiments/scripts/run_part2_mev_12s.py",
            "--output-dir",
            out_dir,
            "--policy-family",
            "beam_search",
            "--beam-width",
            "5",
            "--beam-depth",
            "4",
        ],
        capture_output=True,
        text=True,
        cwd=str(PROJECT_ROOT),
    )
    assert result.returncode == 0, f"CLI failed:\n{result.stderr}"
    payload = json.loads(result.stdout)
    assert "mev_policy_architecture" in payload
