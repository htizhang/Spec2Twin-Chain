"""Phase 10 Wave 5 — manifest 1.1.0 schema evolution tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "paper_experiments" / "manifest.json"
VALIDATOR_SCRIPT = (
    REPO_ROOT / "paper_experiments" / "scripts" / "validate_experiment_manifest.py"
)
SCRIPTS_DIR = REPO_ROOT / "paper_experiments" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from validate_experiment_manifest import (  # type: ignore  # noqa: E402
    ManifestValidationError,
    validate_manifest,
)

PHASE10_ADDITIVE_FIELDS = (
    "live_data_source",
    "license_notes",
    "historical_fixture_path",
    "deterministic_fallback",
    "result_root",
    "paper_table_slot",
    "table_source_artifacts",
)


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_manifest_schema_version_bumps_semver_additively() -> None:
    manifest = _load_manifest()
    # Phase 10 evolution target: 1.1.0
    assert manifest["manifest_version"] == "1.1.0"
    assert manifest["schema_version"] == "1.1.0"


def test_manifest_all_five_entries_validate_under_phase10_schema() -> None:
    validated = validate_manifest(MANIFEST_PATH)
    assert len(validated["entries"]) == 5
    for entry in validated["entries"]:
        assert entry["schema_version"] == "1.1.0"
        for field in PHASE10_ADDITIVE_FIELDS:
            assert field in entry, f"entry {entry['experiment_id']} missing {field}"


def test_manifest_live_data_gate_remains_canonical() -> None:
    """live_data_gate stays the canonical gate field; no rename or deprecation."""
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        assert "live_data_gate" in entry
        gate = entry["live_data_gate"]
        assert gate is None or (isinstance(gate, str) and gate.strip())
        # No alias is present unless it equals live_data_gate.
        if "ingestion_gate_env" in entry:
            assert entry["ingestion_gate_env"] == gate


def test_manifest_live_data_source_field_is_present_or_none() -> None:
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        v = entry["live_data_source"]
        assert v is None or (isinstance(v, str) and v.strip())


def test_manifest_deterministic_fallback_is_true_for_all_entries() -> None:
    """Historical upgrade must NOT remove the synthetic path for any entry."""
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        assert entry["deterministic_fallback"] is True, (
            f"{entry['experiment_id']} must keep deterministic_fallback=true"
        )


def test_manifest_historical_fixture_path_points_to_existing_ci_fixture_when_set() -> None:
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        path = entry["historical_fixture_path"]
        if path is None:
            continue
        resolved = REPO_ROOT / path
        assert resolved.exists(), (
            f"{entry['experiment_id']} historical_fixture_path '{path}' missing"
        )


def test_manifest_license_notes_field_is_non_empty_string_for_each_entry() -> None:
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        notes = entry["license_notes"]
        assert isinstance(notes, str) and notes.strip(), (
            f"{entry['experiment_id']} must have non-empty license_notes"
        )


def test_manifest_result_root_points_to_existing_result_tree() -> None:
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        rr = REPO_ROOT / entry["result_root"]
        assert rr.is_dir(), (
            f"{entry['experiment_id']} result_root '{entry['result_root']}' missing"
        )


def test_manifest_paper_table_slots_cover_one_to_five_without_collision() -> None:
    manifest = _load_manifest()
    slots = sorted(entry["paper_table_slot"] for entry in manifest["entries"])
    assert slots == [1, 2, 3, 4, 5]


def test_manifest_table_source_artifacts_are_declared_for_all_entries() -> None:
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        tsa = entry["table_source_artifacts"]
        assert isinstance(tsa, list) and len(tsa) >= 1
        for art in tsa:
            assert isinstance(art, str) and art.strip()


def test_manifest_extraction_metadata_is_normalized_for_generator_use() -> None:
    """Extraction commands must use the {result_root} placeholder OR be absolute."""
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        cmd = entry["extraction_command"]
        assert isinstance(cmd, str) and cmd.strip()
        # Either uses placeholder OR pre-baked path that contains result_root
        if "{result_root}" in cmd:
            continue
        # legacy pre-baked path: must contain the entry's result_root
        assert entry["result_root"] in cmd, (
            f"{entry['experiment_id']} extraction_command must reference its "
            "result_root or use the {result_root} placeholder"
        )


def test_manifest_current_style_entries_still_pass_with_additive_fields() -> None:
    """Legacy 1.0.0 entries continue to validate when added to a 1.1.0 manifest."""
    manifest = _load_manifest()
    legacy_entry = {
        "experiment_id": "legacy_v1_phantom",
        "schema_version": "1.0.0",
        "classification": "construction",
        "substrate_dependency": None,
        "input_config_files": [
            "paper_experiments/config/part1/adapter_config.json"
        ],
        "runner_command": "python paper_experiments/scripts/run_part1_calibration.py",
        "extraction_command": "python paper_experiments/scripts/extract_part1_results.py paper_experiments/results/part1",
        "expected_artifacts": ["sweep_results.json"],
        "objective_definitions": {
            "J_fit": "x",
            "J_stab": "y",
            "J_cost": "z",
        },
        "guardrails": ["non-empty"],
        "acceptance_thresholds": {"J_fit": "ok"},
        "paper_table_outputs": ["S99: legacy"],
        "reproducibility_status": "deterministic_synthetic",
        "live_data_gate": None,
    }
    extended = dict(manifest)
    extended["entries"] = list(manifest["entries"]) + [legacy_entry]
    # Should validate without raising — additive fields not required on 1.0.0 entry.
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(extended, f)
        f.flush()
        validated = validate_manifest(f.name)
    assert any(e["experiment_id"] == "legacy_v1_phantom" for e in validated["entries"])


def test_manifest_validator_script_exits_zero_on_valid_manifest() -> None:
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), str(MANIFEST_PATH)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_manifest_validator_script_exits_nonzero_on_missing_required_field(
    tmp_path: Path,
) -> None:
    manifest = _load_manifest()
    broken = json.loads(json.dumps(manifest))  # deep copy
    # Remove paper_table_slot from the first entry — required when schema_version >= 1.1.0
    del broken["entries"][0]["paper_table_slot"]
    broken_path = tmp_path / "broken.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), str(broken_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "paper_table_slot" in result.stderr
