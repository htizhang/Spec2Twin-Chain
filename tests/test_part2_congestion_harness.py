from __future__ import annotations

import json


def test_part2_congestion_deterministic_smoke_creates_artifact_tree(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_congestion import run_part2_congestion

    manifest = run_part2_congestion(output_dir=tmp_path)

    for path in manifest.values():
        assert path

    assert (tmp_path / "artifacts.json").is_file()
    assert (tmp_path / "breakdown_curve_table.json").is_file()


def test_part2_congestion_smoke_includes_score_and_guardrails(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_congestion import run_part2_congestion

    run_part2_congestion(output_dir=tmp_path)

    score_report = json.loads(
        (tmp_path / "score_report.json").read_text(encoding="utf-8")
    )
    completion_metadata = json.loads(
        (tmp_path / "completion_metadata.json").read_text(encoding="utf-8")
    )
    optimizer_summary = json.loads(
        (tmp_path / "optimizer_summary.json").read_text(encoding="utf-8")
    )
    curve_table = json.loads(
        (tmp_path / "breakdown_curve_table.json").read_text(encoding="utf-8")
    )
    admission = json.loads(
        (tmp_path / "parameter_admission_report.json").read_text(encoding="utf-8")
    )

    assert completion_metadata["status"] == "ok"
    assert completion_metadata["experiment_id"] == "2.1a_congestion_scaling"
    assert optimizer_summary["scenario_count"] == 3
    assert optimizer_summary["breakdown_threshold_tps"] > 0
    assert curve_table["scenario_thresholds"]
    assert score_report["constraints_satisfied"] is True
    assert {"J_fit", "J_stab", "J_cost"}.issubset(score_report["objective_values"])
    records = {record["raw_key"]: record for record in admission["records"]}
    assert records["congestion_queue_threshold"]["reason"] == "registry_admitted"
    assert records["congestion_queue_threshold"]["owner_component"] == "congestion"


def test_part2_congestion_discovery_report_matches_hardcoded_surface(tmp_path) -> None:
    from paper_experiments.scripts.run_part2_congestion import (
        PARAMETER_SURFACE,
        run_part2_congestion,
    )

    manifest = run_part2_congestion(output_dir=tmp_path)

    assert "parameter_surface_discovery_report" in manifest
    report = json.loads(
        (tmp_path / "parameter_surface_discovery_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert set(report["selected_keys"]) == set(PARAMETER_SURFACE)
    assert report["selected_for_guidance_bounds"] == PARAMETER_SURFACE
    assert report["package_scoped_candidates"] == {}
