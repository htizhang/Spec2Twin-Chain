"""Wave 1 adversarial fixture tests — Phase 9 US-001.

Covers:
- fixture_pack.json loads and enumerates all five scenario ids
- each scenario fixture is valid against adversary_module.schema.json
- schema validation rejects invalid fixtures with actionable errors
- attack_reference.json is deterministic and covers all five attack classes
- all five attack classes produce distinct disruption + detectability signatures
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_PACK_ROOT = (
    Path(__file__).parent.parent
    / "paper_experiments"
    / "config"
    / "part2_adversarial"
)

_FIXTURE_SCHEMA_PATH = _PACK_ROOT / "schemas" / "adversary_module.schema.json"
_ORACLE_SCHEMA_PATH = _PACK_ROOT / "schemas" / "detection_oracle.schema.json"
_PACK_MANIFEST_PATH = _PACK_ROOT / "fixture_pack.json"
_REFERENCE_PATH = _PACK_ROOT / "attack_reference.json"
_FIXTURES_DIR = _PACK_ROOT / "fixtures"

_EXPECTED_SCENARIO_IDS = {
    "attack_mempool_spam",
    "attack_frontrunning_injection",
    "attack_eclipse_network_impairment",
    "attack_selfish_mining_timing",
    "attack_covert_replacement",
}

_EXPECTED_ATTACK_CLASSES = {
    "mempool_spam",
    "frontrunning_injection",
    "eclipse_network_impairment",
    "selfish_mining_timing",
    "covert_replacement",
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _fixture_schema() -> dict[str, Any]:
    return _load_json(_FIXTURE_SCHEMA_PATH)


def _load_all_fixtures() -> list[dict[str, Any]]:
    pack: dict[str, Any] = _load_json(_PACK_MANIFEST_PATH)
    fixtures: list[dict[str, Any]] = []
    for rel_path in pack["fixtures"]:
        fixtures.append(_load_json(_PACK_ROOT / rel_path))
    return fixtures


def _validate_fixture(fixture: dict[str, Any]) -> list[jsonschema.ValidationError]:
    schema = _fixture_schema()
    validator = jsonschema.Draft202012Validator(schema)
    return list(validator.iter_errors(fixture))


# ---------------------------------------------------------------------------
# test_load_adversarial_fixture_pack_success
# ---------------------------------------------------------------------------


def test_load_adversarial_fixture_pack_success() -> None:
    pack = _load_json(_PACK_MANIFEST_PATH)

    assert pack["pack_id"] == "phase9_part2_adversarial"
    assert pack["schema_version"] == "1.0.0"

    fixture_paths: list[str] = pack["fixtures"]
    assert len(fixture_paths) == 5

    loaded = _load_all_fixtures()
    assert len(loaded) == 5

    # All fixtures validate against schema
    schema = _fixture_schema()
    validator = jsonschema.Draft202012Validator(schema)
    for fixture in loaded:
        errors = list(validator.iter_errors(fixture))
        assert not errors, (
            f"Fixture {fixture.get('scenario_id')} failed schema validation: "
            + "; ".join(e.message for e in errors)
        )


# ---------------------------------------------------------------------------
# test_fixture_pack_loads_all_five_scenario_ids
# ---------------------------------------------------------------------------


def test_fixture_pack_loads_all_five_scenario_ids() -> None:
    pack = _load_json(_PACK_MANIFEST_PATH)
    declared_ids = set(pack["scenario_ids"])
    assert declared_ids == _EXPECTED_SCENARIO_IDS, (
        f"Expected scenario IDs {_EXPECTED_SCENARIO_IDS}, got {declared_ids}"
    )

    loaded = _load_all_fixtures()
    loaded_ids = {f["scenario_id"] for f in loaded}
    assert loaded_ids == _EXPECTED_SCENARIO_IDS, (
        f"Loaded fixture IDs {loaded_ids} do not match expected {_EXPECTED_SCENARIO_IDS}"
    )


# ---------------------------------------------------------------------------
# test_load_adversarial_fixture_rejects_missing_attack_channel
# ---------------------------------------------------------------------------


def test_load_adversarial_fixture_rejects_missing_attack_channel() -> None:
    fixture: dict[str, Any] = {
        "scenario_id": "test_missing_channel",
        "attack_class": "mempool_spam",
        # attack_channel intentionally omitted
        "adversary_budget": 100.0,
        "concealment_level": 0.1,
        "expected_disruption_profile": [{"block": 0, "disruption": 0.5}],
        "expected_detectability_profile": [{"block": 0, "anomaly_score": 0.5}],
        "mempool_baseline_snapshot_ref": "some/path/baseline.json",
    }

    errors = _validate_fixture(fixture)
    assert errors, "Expected schema validation error for missing attack_channel"

    error_messages = " ".join(e.message for e in errors)
    all_paths = " ".join(str(e.absolute_path) for e in errors)
    assert "attack_channel" in error_messages or "attack_channel" in all_paths, (
        f"Expected 'attack_channel' in error output. Got: {error_messages}"
    )


# ---------------------------------------------------------------------------
# test_load_adversarial_fixture_rejects_negative_budget
# ---------------------------------------------------------------------------


def test_load_adversarial_fixture_rejects_negative_budget() -> None:
    fixture: dict[str, Any] = {
        "scenario_id": "test_negative_budget",
        "attack_class": "mempool_spam",
        "attack_channel": "tx_pool",
        "adversary_budget": -50.0,  # negative — violates minimum: 0
        "concealment_level": 0.1,
        "expected_disruption_profile": [{"block": 0, "disruption": 0.5}],
        "expected_detectability_profile": [{"block": 0, "anomaly_score": 0.5}],
        "mempool_baseline_snapshot_ref": "some/path/baseline.json",
    }

    errors = _validate_fixture(fixture)
    assert errors, "Expected schema validation error for negative adversary_budget"
    assert any("adversary_budget" in str(e.absolute_path) for e in errors), (
        "Expected error path to reference 'adversary_budget'"
    )


# ---------------------------------------------------------------------------
# test_load_adversarial_fixture_rejects_unresolvable_adversary_target
# ---------------------------------------------------------------------------


def test_load_adversarial_fixture_rejects_unresolvable_adversary_target() -> None:
    """An attack_channel value not in the enum is an unresolvable adversary target."""
    fixture: dict[str, Any] = {
        "scenario_id": "test_bad_channel",
        "attack_class": "mempool_spam",
        "attack_channel": "nonexistent_channel",  # not in enum
        "adversary_budget": 100.0,
        "concealment_level": 0.1,
        "expected_disruption_profile": [{"block": 0, "disruption": 0.5}],
        "expected_detectability_profile": [{"block": 0, "anomaly_score": 0.5}],
        "mempool_baseline_snapshot_ref": "some/path/baseline.json",
    }

    errors = _validate_fixture(fixture)
    assert errors, "Expected schema validation error for invalid attack_channel enum value"
    assert any(
        "nonexistent_channel" in e.message or "attack_channel" in str(e.absolute_path)
        for e in errors
    ), "Expected error message to reference the invalid channel value"


# ---------------------------------------------------------------------------
# test_attack_reference_is_deterministic
# ---------------------------------------------------------------------------


def test_attack_reference_is_deterministic() -> None:
    first_load: dict[str, Any] = _load_json(_REFERENCE_PATH)
    second_load: dict[str, Any] = _load_json(_REFERENCE_PATH)

    assert first_load == second_load, (
        "attack_reference.json must produce identical content on repeated loads"
    )

    assert first_load["schema_version"] == "1.0.0"
    attack_classes = first_load["attack_classes"]
    assert len(attack_classes) == 5
    for entry in attack_classes:
        assert len(entry["reference_disruption_profile"]) >= 1
        assert len(entry["reference_detectability_profile"]) >= 1


# ---------------------------------------------------------------------------
# test_adversary_module_schema_is_valid_json_schema
# ---------------------------------------------------------------------------


def test_adversary_module_schema_is_valid_json_schema() -> None:
    schema = _load_json(_FIXTURE_SCHEMA_PATH)
    # Validate that the schema itself is a valid Draft 2020-12 meta-schema
    meta_validator = jsonschema.Draft202012Validator
    meta_validator.check_schema(schema)
    assert schema.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    assert "required" in schema
    assert "properties" in schema


# ---------------------------------------------------------------------------
# test_detection_oracle_schema_is_valid_json_schema
# ---------------------------------------------------------------------------


def test_detection_oracle_schema_is_valid_json_schema() -> None:
    schema = _load_json(_ORACLE_SCHEMA_PATH)
    meta_validator = jsonschema.Draft202012Validator
    meta_validator.check_schema(schema)
    assert schema.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    required_fields = set(schema.get("required", []))
    assert required_fields == {
        "anomaly_score",
        "fingerprint_match",
        "covertness_estimate",
        "detection_latency_blocks",
        "detection_consistent",
    }


# ---------------------------------------------------------------------------
# test_all_five_attack_classes_produce_distinct_signatures
# ---------------------------------------------------------------------------


def _disruption_signature(fixture: dict[str, Any]) -> tuple[float, ...]:
    """Return disruption values as a tuple for comparison."""
    return tuple(
        entry["disruption"] for entry in fixture["expected_disruption_profile"]
    )


def _detectability_signature(fixture: dict[str, Any]) -> tuple[float, ...]:
    """Return anomaly_score values as a tuple for comparison."""
    return tuple(
        entry["anomaly_score"] for entry in fixture["expected_detectability_profile"]
    )


def test_all_five_attack_classes_produce_distinct_signatures() -> None:
    loaded = _load_all_fixtures()
    assert len(loaded) == 5

    disruption_sigs = [_disruption_signature(f) for f in loaded]
    detectability_sigs = [_detectability_signature(f) for f in loaded]

    # All disruption profiles must be pairwise distinct
    assert len(set(disruption_sigs)) == 5, (
        "Expected 5 distinct disruption profile signatures, "
        f"but found only {len(set(disruption_sigs))} unique profiles. "
        f"Duplicates: {[s for s in disruption_sigs if disruption_sigs.count(s) > 1]}"
    )

    # All detectability profiles must be pairwise distinct
    assert len(set(detectability_sigs)) == 5, (
        "Expected 5 distinct detectability profile signatures, "
        f"but found only {len(set(detectability_sigs))} unique profiles. "
        f"Duplicates: {[s for s in detectability_sigs if detectability_sigs.count(s) > 1]}"
    )

    # Verify covert classes have lower peak anomaly than overt classes
    by_id = {f["scenario_id"]: f for f in loaded}

    overt_ids = {"attack_mempool_spam", "attack_frontrunning_injection"}
    covert_ids = {"attack_covert_replacement", "attack_eclipse_network_impairment"}

    for overt_id in overt_ids:
        overt_peak = max(e["anomaly_score"] for e in by_id[overt_id]["expected_detectability_profile"])
        for covert_id in covert_ids:
            covert_peak = max(e["anomaly_score"] for e in by_id[covert_id]["expected_detectability_profile"])
            assert overt_peak > covert_peak, (
                f"Expected overt scenario {overt_id} (peak={overt_peak:.3f}) "
                f"to have higher anomaly than covert {covert_id} (peak={covert_peak:.3f})"
            )
