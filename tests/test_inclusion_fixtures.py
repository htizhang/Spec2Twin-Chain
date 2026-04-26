from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

# Root of the inclusion fixture pack relative to this file's location
_PACK_ROOT = (
    Path(__file__).parent.parent
    / "paper_experiments"
    / "config"
    / "part2_inclusion"
)

_FIXTURE_SCHEMA_PATH = _PACK_ROOT / "schemas" / "inclusion_fixture.schema.json"
_PACK_SCHEMA_PATH = _PACK_ROOT / "schemas" / "fixture_pack.schema.json"
_PACK_MANIFEST_PATH = _PACK_ROOT / "fixture_pack.json"
_REFERENCE_PATH = _PACK_ROOT / "inclusion_reference.json"

_EXPECTED_SCENARIO_IDS = {
    "inclusion_low_congestion",
    "inclusion_high_congestion",
    "inclusion_fee_spike",
    "inclusion_replacement",
    "inclusion_target_horizon",
}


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


# ---------------------------------------------------------------------------
# test_load_inclusion_fixture_pack_success
# ---------------------------------------------------------------------------


def test_load_inclusion_fixture_pack_success() -> None:
    pack = _load_json(_PACK_MANIFEST_PATH)

    assert pack["pack_id"] == "phase8_part2_inclusion"
    assert pack["schema_version"] == "1.0.0"

    fixture_paths: list[str] = pack["fixtures"]
    assert len(fixture_paths) == 5

    loaded: list[dict[str, Any]] = _load_all_fixtures()
    scenario_ids = {f["scenario_id"] for f in loaded}
    assert scenario_ids == _EXPECTED_SCENARIO_IDS


# ---------------------------------------------------------------------------
# test_load_inclusion_fixture_rejects_missing_scenario_class
# ---------------------------------------------------------------------------


def test_load_inclusion_fixture_rejects_missing_scenario_class(
    tmp_path: Path,
) -> None:
    schema = _fixture_schema()
    # Build a minimal valid fixture then strip the required field
    fixture: dict[str, Any] = {
        "scenario_id": "test_missing_class",
        # scenario_class intentionally omitted
        "time_horizon_blocks": 3,
        "base_fee_gwei_trace": [10.0, 11.0, 10.5],
        "mempool_pressure_trace": [0.1, 0.2, 0.15],
        "reference_inclusion_curve": [
            {"fee_gwei": 10.0, "inclusion_probability": 0.5}
        ],
        "min_required_inclusion_prob": 0.8,
        "fee_budget_cap_gwei": 50.0,
    }

    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(fixture))
    error_messages = " ".join(str(e.message) for e in errors)

    assert errors, "Expected a validation error for missing scenario_class"
    assert "scenario_class" in error_messages or any(
        "scenario_class" in str(e.path) or "scenario_class" in e.message
        for e in errors
    )


# ---------------------------------------------------------------------------
# test_load_inclusion_fixture_rejects_empty_reference_curve
# ---------------------------------------------------------------------------


def test_load_inclusion_fixture_rejects_empty_reference_curve(
    tmp_path: Path,
) -> None:
    schema = _fixture_schema()
    fixture: dict[str, Any] = {
        "scenario_id": "test_empty_curve",
        "scenario_class": "low_congestion",
        "time_horizon_blocks": 3,
        "base_fee_gwei_trace": [10.0, 11.0, 10.5],
        "mempool_pressure_trace": [0.1, 0.2, 0.15],
        "reference_inclusion_curve": [],  # empty — violates minItems: 1
        "min_required_inclusion_prob": 0.8,
        "fee_budget_cap_gwei": 50.0,
    }

    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(fixture))

    assert errors, "Expected a validation error for empty reference_inclusion_curve"


# ---------------------------------------------------------------------------
# test_load_inclusion_fixture_rejects_negative_fee_budget
# ---------------------------------------------------------------------------


def test_load_inclusion_fixture_rejects_negative_fee_budget(
    tmp_path: Path,
) -> None:
    schema = _fixture_schema()
    fixture: dict[str, Any] = {
        "scenario_id": "test_negative_budget",
        "scenario_class": "low_congestion",
        "time_horizon_blocks": 3,
        "base_fee_gwei_trace": [10.0, 11.0, 10.5],
        "mempool_pressure_trace": [0.1, 0.2, 0.15],
        "reference_inclusion_curve": [
            {"fee_gwei": 10.0, "inclusion_probability": 0.5}
        ],
        "min_required_inclusion_prob": 0.8,
        "fee_budget_cap_gwei": -5.0,  # negative — violates minimum: 0
    }

    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(fixture))

    assert errors, "Expected a validation error for negative fee_budget_cap_gwei"
    assert any("fee_budget_cap_gwei" in str(e.absolute_path) for e in errors)


# ---------------------------------------------------------------------------
# test_inclusion_reference_curve_is_deterministic
# ---------------------------------------------------------------------------


def test_inclusion_reference_curve_is_deterministic() -> None:
    first_load: dict[str, Any] = _load_json(_REFERENCE_PATH)
    second_load: dict[str, Any] = _load_json(_REFERENCE_PATH)

    assert first_load == second_load, (
        "inclusion_reference.json must produce identical content on repeated loads"
    )

    # Verify the content is non-trivial
    assert first_load["schema_version"] == "1.0.0"
    assert len(first_load["scenarios"]) == 5
    for scenario in first_load["scenarios"]:
        assert len(scenario["reference_inclusion_curve"]) >= 1


# ---------------------------------------------------------------------------
# test_fixture_pack_enumerates_all_five_scenario_ids
# ---------------------------------------------------------------------------


def test_fixture_pack_enumerates_all_five_scenario_ids() -> None:
    loaded = _load_all_fixtures()
    scenario_ids = {f["scenario_id"] for f in loaded}

    assert scenario_ids == _EXPECTED_SCENARIO_IDS, (
        f"Expected scenario IDs {_EXPECTED_SCENARIO_IDS}, got {scenario_ids}"
    )


def test_inclusion_fixture_pack_has_dedicated_target_horizon_scenario() -> None:
    loaded = _load_all_fixtures()
    target = next(
        (f for f in loaded if f["scenario_id"] == "inclusion_target_horizon"),
        None,
    )
    assert target is not None
    assert target["scenario_class"] == "target_horizon"
    assert target["time_horizon_blocks"] >= 6


# ---------------------------------------------------------------------------
# test_inclusion_scenario_trace_lengths_match_time_horizon
# ---------------------------------------------------------------------------


def test_inclusion_scenario_trace_lengths_match_time_horizon() -> None:
    loaded = _load_all_fixtures()

    for fixture in loaded:
        horizon: int = fixture["time_horizon_blocks"]
        base_fee_len = len(fixture["base_fee_gwei_trace"])
        pressure_len = len(fixture["mempool_pressure_trace"])

        assert base_fee_len == horizon, (
            f"Scenario {fixture['scenario_id']}: base_fee_gwei_trace length "
            f"{base_fee_len} does not match time_horizon_blocks {horizon}"
        )
        assert pressure_len == horizon, (
            f"Scenario {fixture['scenario_id']}: mempool_pressure_trace length "
            f"{pressure_len} does not match time_horizon_blocks {horizon}"
        )
