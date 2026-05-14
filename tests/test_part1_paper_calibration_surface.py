from __future__ import annotations

import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PART1_ROOT = PROJECT_ROOT / "paper_experiments" / "part1_calibration"


def test_part1_calibration_has_canonical_paper_surface() -> None:
    readme = PART1_ROOT / "README.md"
    expected = PART1_ROOT / "expected_results.json"
    legacy = PART1_ROOT / "legacy_inventory.md"

    assert readme.is_file()
    assert expected.is_file()
    assert legacy.is_file()

    readme_text = readme.read_text(encoding="utf-8")
    assert "packaged methodology runtime" in readme_text
    assert "BlockSim" in readme_text
    assert "not" in readme_text and "PBS" in readme_text
    assert "blocksim_fit_error < 0.05" in readme_text


def test_part1_expected_results_are_paper_ready_and_bounded() -> None:
    payload = json.loads((PART1_ROOT / "expected_results.json").read_text())

    assert payload["experiment_id"] == "part1_calibration"
    assert payload["paper_role"] == "canonical_methodology_validation"
    assert payload["primary_metric"] == "blocksim_fit_error"
    assert payload["target_threshold"] == 0.05
    assert payload["best_validated_fit_error"] < payload["target_threshold"]
    assert payload["fit_error_metrics_compared"] == 10
    assert payload["duration_ticks"] == 33
    assert payload["algorithm_iterations"] >= 1
    assert payload["stage2_max_iterations"] >= 15
    assert payload["optimizer_population_size"] >= 100
    assert payload["optimizer_generations"] >= 50
    assert payload["evidence_guided_bounds"] is True
    assert "not_post_merge_ethereum_fidelity" in payload["claim_boundaries"]

    assert len(payload["kpi_comparison"]) == payload["fit_error_metrics_compared"]

    kpis = {row["kpi"]: row for row in payload["kpi_comparison"]}
    assert kpis["blocks"]["relative_error"] == 0.0
    assert kpis["tx_total"]["relative_error"] == 0.0
    assert kpis["tx_avg_per_block"]["relative_error"] == 0.0
    assert kpis["uncle_rate"]["relative_error"] == 0.0
    assert 0.0 < kpis["block_time_avg"]["relative_error"] < 0.2


def test_part1_paper_table_uses_current_canonical_result_not_legacy_sweep() -> None:
    table_path = (
        PROJECT_ROOT
        / "paper_experiments"
        / "results"
        / "paper_tables"
        / "table_1_part1.json"
    )
    table = json.loads(table_path.read_text(encoding="utf-8"))

    assert table["experiment_id"] == "part1_calibration"
    assert table["table_id"] == "Table 1: Part 1 BlockSim calibration result"
    assert (
        table["metadata"]["canonical_surface"] == "paper_experiments/part1_calibration"
    )
    assert table["rows"]
    assert min(float(row["blocksim_fit_error"]) for row in table["rows"]) < 0.05
    assert all(int(row["fit_error_metrics_compared"]) == 10 for row in table["rows"])


def test_part1_legacy_inventory_prevents_old_lanes_from_being_canonical() -> None:
    legacy = (PART1_ROOT / "legacy_inventory.md").read_text(encoding="utf-8")

    assert "run_part1_calibration.py" in legacy
    assert "run_part1_methodology_runtime_one_run.py" in legacy
    assert "run_part1_v3_sweep.py" in legacy
    assert "part1_v3_refresh" in legacy
    assert "Canonical paper-facing surface" in legacy


def test_local_ad_hoc_part1_result_roots_are_gitignored() -> None:
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "paper_experiments/results/part1_autoresearch_goal/" in gitignore
    assert "paper_experiments/results/part1_live_codex_current_repo/" in gitignore
    assert "paper_experiments/results/part1_v3_refresh_*/" in gitignore


def test_manifest_routes_part1_to_canonical_calibration_surface() -> None:
    manifest = json.loads(
        (PROJECT_ROOT / "paper_experiments" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    part1 = next(
        entry for entry in manifest["entries"] if entry["experiment_id"] == "part1"
    )

    assert (
        part1["runner_command"]
        == "python paper_experiments/scripts/run_part1_methodology_runtime_one_run.py"
    )
    assert (
        "paper_experiments/part1_calibration/expected_results.json"
        in part1["table_source_artifacts"]
    )
    assert part1["paper_table_outputs"] == [
        "Table 1: Part 1 BlockSim calibration result"
    ]
    assert part1["result_root"] == "paper_experiments/part1_calibration"


def test_legacy_part1_results_draft_is_a_redirect_not_stale_matrix() -> None:
    draft = PROJECT_ROOT / "paper_experiments" / "paper_drafts" / "part1_results.md"
    text = draft.read_text(encoding="utf-8")

    assert "superseded by the canonical Part 1 calibration surface" in text
    assert "paper_experiments/part1_calibration/expected_results.json" in text
    assert "blocksim_fit_error < 0.05" in text
    assert "baseline | author" not in text
