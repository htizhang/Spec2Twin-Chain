"""Tests for the Phase 9 adversarial entry in paper_experiments/manifest.json.

Wave 8 spec: .omx/plans/prd-phase9-adversarial-implementation.md §Wave 8
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "paper_experiments" / "manifest.json"
VALIDATOR_SCRIPT = REPO_ROOT / "paper_experiments" / "scripts" / "validate_experiment_manifest.py"

sys.path.insert(0, str(REPO_ROOT / "paper_experiments" / "scripts"))
from validate_experiment_manifest import validate_manifest  # noqa: E402

ADVERSARIAL_ID = "part2_adversarial"
PREEXISTING_IDS = ("part1", "part2_congestion_2.1a", "part2_mev_2.2a", "part2_inclusion_2.2b")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _entry_by_id(manifest: dict, experiment_id: str) -> dict:
    for entry in manifest["entries"]:
        if entry["experiment_id"] == experiment_id:
            return entry
    raise KeyError(f"entry '{experiment_id}' not found in manifest")


# ---------------------------------------------------------------------------
# Wave 8 required tests
# ---------------------------------------------------------------------------

def test_manifest_validates_adversarial_entry():
    """Full manifest validation with the new 5th entry must exit 0."""
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), str(MANIFEST_PATH)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"validator exited {result.returncode}\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert "5 entries validated" in result.stdout, (
        f"expected '5 entries validated' in stdout, got: {result.stdout!r}"
    )


def test_manifest_validates_all_four_preexisting_entries_unchanged():
    """The four pre-existing Phase 8 entries still validate without modification."""
    manifest = _load_manifest()
    for experiment_id in PREEXISTING_IDS:
        entry = _entry_by_id(manifest, experiment_id)
        assert entry["experiment_id"] == experiment_id
        # Each pre-existing entry must still have all required fields
        for field in (
            "schema_version",
            "classification",
            "substrate_dependency",
            "input_config_files",
            "runner_command",
            "extraction_command",
            "expected_artifacts",
            "objective_definitions",
            "guardrails",
            "acceptance_thresholds",
            "paper_table_outputs",
            "reproducibility_status",
            "live_data_gate",
        ):
            assert field in entry, (
                f"pre-existing entry '{experiment_id}' is missing field '{field}'"
            )
        # objective_definitions must have J_fit, J_stab, J_cost
        obj = entry["objective_definitions"]
        for key in ("J_fit", "J_stab", "J_cost"):
            assert key in obj and isinstance(obj[key], str) and obj[key].strip(), (
                f"pre-existing entry '{experiment_id}' objective_definitions.{key} invalid"
            )

    # Run the full validator (covers the live-tree file-existence checks too)
    validated = validate_manifest(MANIFEST_PATH)
    validated_ids = {e["experiment_id"] for e in validated["entries"]}
    for experiment_id in PREEXISTING_IDS:
        assert experiment_id in validated_ids, (
            f"pre-existing entry '{experiment_id}' missing from validated manifest"
        )


def test_adversarial_entry_lists_all_five_fixture_files():
    """The adversarial entry's input_config_files must contain all 5 attack_scenario_*.json paths."""
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, ADVERSARIAL_ID)
    config_files = entry["input_config_files"]

    attack_scenario_paths = [p for p in config_files if "attack_scenario_" in p]
    assert len(attack_scenario_paths) == 5, (
        f"expected 5 attack_scenario_*.json paths, found {len(attack_scenario_paths)}: "
        f"{attack_scenario_paths}"
    )

    # Verify each attack scenario file is a distinct path ending in .json
    for path in attack_scenario_paths:
        assert path.endswith(".json"), f"attack scenario path does not end in .json: {path}"

    # Verify all 5 are distinct
    assert len(set(attack_scenario_paths)) == 5, (
        "attack_scenario paths are not all distinct"
    )


def test_adversarial_entry_classification_is_reserved_hybrid_value():
    """The adversarial entry must use the hybrid_calibration_policy_twin classification."""
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, ADVERSARIAL_ID)
    assert entry["classification"] == "hybrid_calibration_policy_twin", (
        f"expected classification 'hybrid_calibration_policy_twin', "
        f"got '{entry['classification']}'"
    )


def test_adversarial_entry_substrate_dependency_is_part1():
    """The adversarial entry must depend on an existing Part 1 manifest entry."""
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, ADVERSARIAL_ID)
    assert entry["substrate_dependency"] == "part1", (
        f"expected substrate_dependency 'part1', "
        f"got '{entry['substrate_dependency']}'"
    )


def test_adversarial_entry_reproducibility_status_is_deterministic_synthetic():
    """The adversarial entry must have reproducibility_status == 'deterministic_synthetic'."""
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, ADVERSARIAL_ID)
    assert entry["reproducibility_status"] == "deterministic_synthetic", (
        f"expected reproducibility_status 'deterministic_synthetic', "
        f"got '{entry['reproducibility_status']}'"
    )
