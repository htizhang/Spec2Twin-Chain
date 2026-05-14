"""Phase 10 Wave 3 — paper-table generator unit tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "paper_experiments" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from generate_paper_tables import (  # type: ignore  # noqa: E402
    GeneratorError,
    MissingArtifactError,
    generate_paper_tables,
)

DEFAULT_MANIFEST = REPO_ROOT / "paper_experiments" / "manifest.json"
GATE_ENV = "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST"


@pytest.fixture(autouse=True)
def _clear_gate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(GATE_ENV, raising=False)


@pytest.fixture
def output_dir(tmp_path: Path) -> Path:
    return tmp_path / "paper_tables"


def test_generate_paper_tables_emits_all_five_table_files(output_dir: Path) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    assert sorted(tables.keys()) == [1, 2, 3, 4, 5]
    for slot, table in tables.items():
        assert table.json_path.is_file(), f"slot {slot} json missing"
        assert table.txt_path.is_file(), f"slot {slot} txt missing"
        assert table.row_count >= 1, f"slot {slot} has zero rows"


def test_generate_paper_tables_table1_part1_calibration_contains_required_fields(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[1].json_path.read_text(encoding="utf-8"))
    assert "Part 1" in payload["table_id"]
    assert payload["experiment_id"] == "part1_calibration"
    cols = set(payload["columns"])
    assert {
        "run_label",
        "blocksim_fit_error",
        "algorithm_iterations",
        "fit_error_metrics_compared",
    } <= cols
    assert min(float(row["blocksim_fit_error"]) for row in payload["rows"]) < 0.05
    assert payload["metadata"]["source_artifact"].endswith(
        "/iter_001/stage2/best_simulation.json"
    )


def test_generate_paper_tables_table2_congestion_breakdown_contains_required_fields(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[2].json_path.read_text(encoding="utf-8"))
    assert payload["experiment_id"].startswith("part2_congestion")
    cols = set(payload["columns"])
    assert {"scenario_id", "breakdown_threshold_tps"} <= cols


def test_generate_paper_tables_table3_adversarial_intensity_vs_detectability_contains_required_fields(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[3].json_path.read_text(encoding="utf-8"))
    assert payload["experiment_id"] == "part2_adversarial"
    cols = set(payload["columns"])
    assert {"scenario_id", "attack_intensity", "detectability_score"} <= cols


def test_generate_paper_tables_table4_reward_vs_mev_boost_synthetic_rows_always_present(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[4].json_path.read_text(encoding="utf-8"))
    synth = [r for r in payload["rows"] if r.get("row_kind") == "synthetic"]
    assert len(synth) >= 1, "Table 4 must always include synthetic rows"
    assert payload["metadata"]["synthetic_row_count"] == len(synth)


def test_generate_paper_tables_table4_archive_shaped_rows_present_from_committed_local_fixtures(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[4].json_path.read_text(encoding="utf-8"))
    archive = [r for r in payload["rows"] if r.get("row_kind") == "archive_shaped"]
    assert (
        len(archive) >= 1
    ), "Table 4 must include archive-shaped rows from committed historical fixtures"
    assert payload["metadata"]["archive_row_count"] == len(archive)


def test_generate_paper_tables_table4_historical_rows_absent_when_gate_unset(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[4].json_path.read_text(encoding="utf-8"))
    live = [r for r in payload["rows"] if r.get("row_kind") == "live"]
    assert len(live) == 0
    assert payload["metadata"]["live_row_count"] == 0
    assert "not set" in payload["metadata"]["live_rows_note"]


def test_generate_paper_tables_table4_historical_rows_absent_when_gate_set_but_data_unavailable(
    output_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(GATE_ENV, "1")
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[4].json_path.read_text(encoding="utf-8"))
    live = [r for r in payload["rows"] if r.get("row_kind") == "live"]
    # No live_data_source is configured (Wave 0 deferred), so even with the gate
    # set, live rows must be absent and the note must say so.
    assert len(live) == 0
    assert "DT_ENGINE_LIVE_MEV_ARCHIVE_PATH" in payload["metadata"]["live_rows_note"]


def test_generate_paper_tables_table5_fee_vs_inclusion_contains_required_fields(
    output_dir: Path,
) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    payload = json.loads(tables[5].json_path.read_text(encoding="utf-8"))
    assert payload["experiment_id"] == "part2_inclusion_2.2b"
    cols = set(payload["columns"])
    assert {
        "scenario_id",
        "min_fee_gwei",
        "achieved_inclusion_probability",
        "ks_delta",
    } <= cols


def test_generate_paper_tables_raises_missing_artifact_error_for_absent_result_file(
    tmp_path: Path,
) -> None:
    # Build a manifest whose part1 result_root points at an empty directory
    manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    empty_root = tmp_path / "empty_part1"
    empty_root.mkdir()
    # Use a relative path under tmp_path; manifest validator requires path
    # under repo root, so we point at the tmp_path's existing directory.
    rel = empty_root.relative_to(tmp_path).as_posix()
    # Point directly via absolute path - generator just does repo / result_root,
    # and we control the repo arg
    for entry in manifest["entries"]:
        if entry["paper_table_slot"] == 1:
            entry["result_root"] = rel
    broken_manifest = tmp_path / "manifest.json"
    broken_manifest.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(MissingArtifactError) as exc:
        generate_paper_tables(
            manifest_path=broken_manifest,
            output_dir=tmp_path / "out",
            repo_root=tmp_path,
        )
    # Error message must include the missing artifact path.
    assert "sweep_results.json" in str(exc.value)


def test_generate_paper_tables_missing_artifact_error_includes_artifact_path(
    tmp_path: Path,
) -> None:
    """Verify MissingArtifactError carries an artifact_path attribute and entry_id.

    Targets slot 2 by satisfying slot 1 first: stage a minimal Part 1 result
    tree in the temp repo root so the generator advances to slot 2 before
    failing.
    """
    manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))

    # Stage a minimal canonical Part 1 result tree so the generator advances to slot 2.
    fake_part1 = tmp_path / "paper_experiments" / "part1_calibration"
    fake_part1.mkdir(parents=True)
    (fake_part1 / "expected_results.json").write_text(
        json.dumps(
            {
                "experiment_id": "part1_calibration",
                "mode": "author",
                "algorithm_iterations": 1,
                "stage2_max_iterations": 1,
                "optimizer_population_size": 2,
                "optimizer_generations": 1,
                "fit_error_metrics_compared": 10,
                "best_validated_fit_error": 0.01,
                "claim_boundaries": ["stub"],
            }
        ),
        encoding="utf-8",
    )

    # Slot 2 result_root points at empty dir under tmp_path.
    empty_root = tmp_path / "empty_root"
    empty_root.mkdir()
    rel = empty_root.relative_to(tmp_path).as_posix()
    for entry in manifest["entries"]:
        if entry["paper_table_slot"] == 2:
            entry["result_root"] = rel
    broken_manifest = tmp_path / "manifest.json"
    broken_manifest.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(MissingArtifactError) as exc:
        generate_paper_tables(
            manifest_path=broken_manifest,
            output_dir=tmp_path / "out",
            repo_root=tmp_path,
        )
    err = exc.value
    assert "breakdown_curve_table.json" in err.artifact_path
    # And it's the named class (not bare FileNotFoundError)
    assert err.__class__.__name__ == "MissingArtifactError"
    # entry_id is captured for diagnostics.
    assert err.entry_id == "part2_congestion_2.1a"


def test_generate_paper_tables_output_json_is_valid_json(output_dir: Path) -> None:
    tables = generate_paper_tables(
        manifest_path=DEFAULT_MANIFEST, output_dir=output_dir
    )
    for slot, table in tables.items():
        payload = json.loads(table.json_path.read_text(encoding="utf-8"))
        assert "rows" in payload
        assert isinstance(payload["rows"], list)


def test_generate_paper_tables_accepts_custom_output_dir(tmp_path: Path) -> None:
    custom = tmp_path / "elsewhere" / "tables"
    tables = generate_paper_tables(manifest_path=DEFAULT_MANIFEST, output_dir=custom)
    for table in tables.values():
        assert custom in table.json_path.parents


def test_generate_paper_tables_fails_with_actionable_error_on_invalid_manifest(
    tmp_path: Path,
) -> None:
    bad = tmp_path / "bad_manifest.json"
    bad.write_text("this is not valid json", encoding="utf-8")
    with pytest.raises(GeneratorError) as exc:
        generate_paper_tables(manifest_path=bad, output_dir=tmp_path / "out")
    assert "manifest invalid" in str(exc.value).lower()
