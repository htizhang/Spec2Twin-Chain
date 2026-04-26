"""Tests for paper_experiments/manifest.json and validate_experiment_manifest.py.

Wave 8 test spec: .omx/plans/test-spec-phase8-inclusion-manifest-implementation.md §Wave 8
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
from validate_experiment_manifest import (  # noqa: E402
    ManifestValidationError,
    validate_manifest,
)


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
# Top-level shape tests
# ---------------------------------------------------------------------------

def test_manifest_top_level_shape_is_valid():
    manifest = _load_manifest()
    # Manifest schema evolves additively; v1.x.x is acceptable. Phase 10 bumped
    # to 1.1.0 by adding optional fields without removing any v1.0.0 contract.
    assert manifest["manifest_version"].startswith("1.")
    assert manifest["schema_version"].startswith("1.")
    assert isinstance(manifest["classification_whitelist"], list)
    assert len(manifest["classification_whitelist"]) >= 3
    assert isinstance(manifest["entries"], list)
    assert len(manifest["entries"]) >= 4


def test_manifest_classification_whitelist_includes_reserved_hybrid_value():
    manifest = _load_manifest()
    assert "hybrid_calibration_policy_twin" in manifest["classification_whitelist"]
    assert "construction" in manifest["classification_whitelist"]
    assert "application" in manifest["classification_whitelist"]


def test_manifest_json_exists_at_expected_path():
    assert MANIFEST_PATH.is_file(), f"manifest not found at {MANIFEST_PATH}"


def test_manifest_validates_four_entries():
    manifest = validate_manifest(MANIFEST_PATH)
    assert len(manifest["entries"]) >= 4


# ---------------------------------------------------------------------------
# Per-entry field completeness tests
# ---------------------------------------------------------------------------

REQUIRED_ENTRY_FIELDS = (
    "experiment_id",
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
)


def _assert_entry_has_all_required_fields(entry: dict) -> None:
    for field in REQUIRED_ENTRY_FIELDS:
        assert field in entry, f"entry '{entry.get('experiment_id')}' missing field '{field}'"
    # objective_definitions must have J_fit, J_stab, J_cost
    obj = entry["objective_definitions"]
    for key in ("J_fit", "J_stab", "J_cost"):
        assert key in obj, f"objective_definitions missing '{key}'"
        assert isinstance(obj[key], str) and obj[key].strip()
    # guardrails non-empty
    assert entry["guardrails"]
    # paper_table_outputs non-empty
    assert entry["paper_table_outputs"]
    # expected_artifacts non-empty
    assert entry["expected_artifacts"]


def test_manifest_validates_part1_entry():
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, "part1")
    _assert_entry_has_all_required_fields(entry)
    assert entry["classification"] == "construction"
    assert entry["substrate_dependency"] is None
    assert entry["reproducibility_status"] == "deterministic_synthetic"


def test_manifest_validates_part2_congestion_entry():
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, "part2_congestion_2.1a")
    _assert_entry_has_all_required_fields(entry)
    assert entry["classification"] == "construction"
    assert entry["reproducibility_status"] == "deterministic_synthetic"


def test_manifest_validates_part2_mev_entry():
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, "part2_mev_2.2a")
    _assert_entry_has_all_required_fields(entry)
    assert entry["classification"] == "application"
    assert entry["substrate_dependency"] == "part1"
    assert entry["reproducibility_status"] == "deterministic_synthetic"


def test_manifest_validates_part2_inclusion_entry():
    manifest = _load_manifest()
    entry = _entry_by_id(manifest, "part2_inclusion_2.2b")
    _assert_entry_has_all_required_fields(entry)
    assert entry["classification"] == "application"
    assert entry["substrate_dependency"] == "part1"
    assert entry["reproducibility_status"] == "deterministic_synthetic"


# ---------------------------------------------------------------------------
# Manifest-level field checks
# ---------------------------------------------------------------------------

def test_manifest_all_input_config_files_exist_in_live_tree():
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        for cfg in entry["input_config_files"]:
            path = REPO_ROOT / cfg
            assert path.is_file(), (
                f"entry '{entry['experiment_id']}': input_config_file not found: '{cfg}'"
            )


def test_manifest_all_runner_commands_are_valid_shell_invocations():
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        cmd = entry["runner_command"]
        assert isinstance(cmd, str) and cmd.strip(), (
            f"entry '{entry['experiment_id']}': runner_command is empty"
        )
        # Check the .py script token exists
        tokens = cmd.split()
        py_tokens = [t for t in tokens if t.endswith(".py")]
        assert py_tokens, f"entry '{entry['experiment_id']}': runner_command has no .py script token"
        for token in py_tokens:
            assert (REPO_ROOT / token).is_file(), (
                f"entry '{entry['experiment_id']}': runner script not found: '{token}'"
            )


def test_manifest_all_paper_table_outputs_are_nonempty():
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        outputs = entry["paper_table_outputs"]
        assert outputs, f"entry '{entry['experiment_id']}': paper_table_outputs is empty"
        for label in outputs:
            assert isinstance(label, str) and label.strip(), (
                f"entry '{entry['experiment_id']}': paper_table_outputs contains empty label"
            )


def test_manifest_reproducibility_status_is_valid_enum_value():
    valid = {"deterministic_synthetic", "deterministic_historical", "live_historical"}
    manifest = _load_manifest()
    for entry in manifest["entries"]:
        assert entry["reproducibility_status"] in valid, (
            f"entry '{entry['experiment_id']}': invalid reproducibility_status "
            f"'{entry['reproducibility_status']}'"
        )


def test_manifest_substrate_dependencies_reference_existing_entries():
    manifest = _load_manifest()
    entry_ids = {entry["experiment_id"] for entry in manifest["entries"]}
    for entry in manifest["entries"]:
        dependency = entry["substrate_dependency"]
        if dependency is not None:
            assert dependency in entry_ids, (
                f"entry '{entry['experiment_id']}': substrate_dependency "
                f"'{dependency}' is not an experiment_id in the manifest"
            )


# ---------------------------------------------------------------------------
# Validator script CLI test
# ---------------------------------------------------------------------------

def test_validate_experiment_manifest_script_exits_zero():
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), str(MANIFEST_PATH)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"validator exited {result.returncode}\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert "OK" in result.stdout


def test_validate_experiment_manifest_script_fails_on_missing_field(tmp_path):
    manifest = _load_manifest()
    # Remove a required field from the first entry
    broken = dict(manifest)
    broken["entries"] = [dict(manifest["entries"][0])]
    del broken["entries"][0]["runner_command"]
    broken_path = tmp_path / "broken_manifest.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), str(broken_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "runner_command" in result.stderr


def test_validate_experiment_manifest_script_fails_on_missing_config_file(tmp_path):
    manifest = _load_manifest()
    broken = dict(manifest)
    broken["entries"] = [dict(manifest["entries"][0])]
    broken["entries"][0] = dict(broken["entries"][0])
    broken["entries"][0]["input_config_files"] = ["paper_experiments/config/does_not_exist.json"]
    broken_path = tmp_path / "broken_manifest2.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), str(broken_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "does_not_exist" in result.stderr


# ---------------------------------------------------------------------------
# Classification whitelist / hybrid reservation tests (MANDATORY)
# ---------------------------------------------------------------------------

def test_manifest_classification_accepts_reserved_hybrid_value_from_phase9(tmp_path):
    """Validator must accept classification='hybrid_calibration_policy_twin' without error.

    This is the reviewer-required test that converts the Phase 9 extension into a
    designed path rather than a schema rewrite.  A Phase 9 entry uses this value;
    the validator must accept it additively because the value already appears in
    classification_whitelist.
    """
    manifest = _load_manifest()

    # Build a minimal but fully-valid Phase 9 entry using the reserved value
    phase9_entry = {
        "experiment_id": "part2_adversarial_2.1b_phase9",
        "schema_version": "1.0.0",
        "classification": "hybrid_calibration_policy_twin",
        "substrate_dependency": "part1",
        "input_config_files": [
            "paper_experiments/config/part2_inclusion/fixture_pack.json",
        ],
        "runner_command": "python paper_experiments/scripts/run_part2_inclusion.py",
        "extraction_command": "python paper_experiments/scripts/extract_part2_inclusion_results.py paper_experiments/results/part2_inclusion/deterministic_smoke",
        "expected_artifacts": ["score_report.json"],
        "objective_definitions": {
            "J_fit": "RMS distance from adversarial reference curve.",
            "J_stab": "Variance under adversarial perturbations.",
            "J_cost": "Total cost under adversarial fee pressure.",
        },
        "guardrails": ["fee_cap_eth guardrail"],
        "acceptance_thresholds": {"J_fit": "KS distances populated for all scenarios"},
        "paper_table_outputs": ["Table 5: Adversarial joint-system results"],
        "reproducibility_status": "deterministic_synthetic",
        "live_data_gate": None,
    }

    # Add the Phase 9 entry to a copy of the manifest and validate — must not raise
    extended = dict(manifest)
    extended["entries"] = list(manifest["entries"]) + [phase9_entry]
    extended_path = tmp_path / "extended_manifest.json"
    extended_path.write_text(json.dumps(extended), encoding="utf-8")

    # validate_manifest must return without raising ManifestValidationError
    result = validate_manifest(extended_path)
    ids = [e["experiment_id"] for e in result["entries"]]
    assert "part2_adversarial_2.1b_phase9" in ids


def test_manifest_validator_rejects_unknown_classification(tmp_path):
    manifest = _load_manifest()
    broken = dict(manifest)
    broken["entries"] = [dict(manifest["entries"][0])]
    broken["entries"][0] = dict(broken["entries"][0])
    broken["entries"][0]["classification"] = "totally_unknown_phase99_value"
    broken_path = tmp_path / "unknown_class_manifest.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ManifestValidationError, match="totally_unknown_phase99_value"):
        validate_manifest(broken_path)


def test_manifest_validator_rejects_missing_required_field(tmp_path):
    manifest = _load_manifest()
    broken = dict(manifest)
    broken["entries"] = [dict(manifest["entries"][0])]
    broken["entries"][0] = dict(broken["entries"][0])
    del broken["entries"][0]["objective_definitions"]
    broken_path = tmp_path / "missing_field_manifest.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ManifestValidationError, match="objective_definitions"):
        validate_manifest(broken_path)


def test_manifest_validator_rejects_entry_with_missing_config_file(tmp_path):
    manifest = _load_manifest()
    broken = dict(manifest)
    broken["entries"] = [dict(manifest["entries"][0])]
    broken["entries"][0] = dict(broken["entries"][0])
    broken["entries"][0]["input_config_files"] = ["paper_experiments/config/no_such_file.json"]
    broken_path = tmp_path / "missing_config_manifest.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ManifestValidationError, match="no_such_file"):
        validate_manifest(broken_path)


def test_manifest_validator_rejects_missing_substrate_dependency(tmp_path):
    manifest = _load_manifest()
    broken = dict(manifest)
    broken["entries"] = [dict(entry) for entry in manifest["entries"]]
    for entry in broken["entries"]:
        if entry["experiment_id"] == "part2_inclusion_2.2b":
            entry["substrate_dependency"] = "definitely_missing_entry"
            break
    broken_path = tmp_path / "missing_dependency_manifest.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ManifestValidationError, match="definitely_missing_entry"):
        validate_manifest(broken_path)


# ---------------------------------------------------------------------------
# Round-trip test
# ---------------------------------------------------------------------------

def test_manifest_round_trips_on_disk(tmp_path):
    """Load, re-serialize, reload, and assert equality."""
    original_text = MANIFEST_PATH.read_text(encoding="utf-8")
    original = json.loads(original_text)

    round_tripped_path = tmp_path / "rt_manifest.json"
    round_tripped_path.write_text(json.dumps(original, indent=2, sort_keys=True), encoding="utf-8")

    reloaded = json.loads(round_tripped_path.read_text(encoding="utf-8"))
    assert reloaded == original, "manifest does not round-trip through JSON serialization"


# ---------------------------------------------------------------------------
# Template doc tests
# ---------------------------------------------------------------------------

def test_experiment_template_doc_exists():
    template_path = REPO_ROOT / "paper_experiments" / "docs" / "experiment_template.md"
    assert template_path.is_file(), f"template doc not found at {template_path}"


def test_experiment_template_doc_references_seven_surface_stack():
    template_path = REPO_ROOT / "paper_experiments" / "docs" / "experiment_template.md"
    content = template_path.read_text(encoding="utf-8")
    assert "seven-surface" in content.lower() or "seven surface" in content.lower(), (
        "template doc does not reference the seven-surface stack"
    )


def test_experiment_template_doc_includes_manifest_entry_schema():
    template_path = REPO_ROOT / "paper_experiments" / "docs" / "experiment_template.md"
    content = template_path.read_text(encoding="utf-8")
    for field in ("experiment_id", "classification", "objective_definitions", "reproducibility_status"):
        assert field in content, f"template doc does not mention field '{field}'"
