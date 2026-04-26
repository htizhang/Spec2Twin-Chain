from __future__ import annotations

import json
from copy import deepcopy

import pytest


def test_load_congestion_fixture_pack_success() -> None:
    from dt_builder_backend.congestion import load_fixture_pack

    pack = load_fixture_pack()

    assert pack.pack_id == "phase7_part2_congestion"
    assert pack.schema_version == "1.0.0"
    assert pack.reference_source is not None
    assert pack.reference_source.name == "congestion_reference.json"
    assert {fixture.scenario_id for fixture in pack.fixtures} == {
        "peak_load_tps_spike",
        "gas_spike_trace",
        "throughput_collapse",
    }
    assert all(fixture.reference_curve for fixture in pack.fixtures)


def test_load_congestion_fixture_pack_uses_external_reference_file(tmp_path) -> None:
    from dt_builder_backend.congestion import (
        default_fixture_pack_root,
        load_fixture_pack,
    )

    source_root = default_fixture_pack_root()
    source_fixture = json.loads(
        (source_root / "fixtures" / "peak_load_tps_spike.json").read_text(
            encoding="utf-8"
        )
    )
    original_reference = deepcopy(source_fixture["reference_curve"])
    source_fixture["reference_curve"][0]["throughput_tps"] = 999.0

    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "fixture_pack.schema.json").write_text(
        "{}", encoding="utf-8"
    )
    (tmp_path / "schemas" / "congestion_fixture.schema.json").write_text(
        "{}", encoding="utf-8"
    )
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "peak_load_tps_spike.json").write_text(
        json.dumps(source_fixture, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "fixture_pack.json").write_text(
        json.dumps(
            {
                "pack_id": "external_reference_test",
                "schema_version": "1.0.0",
                "schemas": {
                    "fixture_pack": "schemas/fixture_pack.schema.json",
                    "congestion_fixture": "schemas/congestion_fixture.schema.json",
                },
                "fixtures": ["fixtures/peak_load_tps_spike.json"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "congestion_reference.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "scenarios": [
                    {
                        "scenario_id": "peak_load_tps_spike",
                        "reference_curve": original_reference,
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    pack = load_fixture_pack(tmp_path / "fixture_pack.json")

    assert pack.fixtures[0].reference_curve[0].throughput_tps == pytest.approx(
        original_reference[0]["throughput_tps"]
    )


def test_load_congestion_fixture_rejects_missing_profile(tmp_path) -> None:
    from dt_builder_backend.congestion import (
        CongestionFixtureValidationError,
        default_fixture_pack_root,
        load_congestion_fixture,
    )

    source = default_fixture_pack_root() / "fixtures" / "peak_load_tps_spike.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload.pop("load_profile")
    candidate = tmp_path / source.name
    candidate.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    with pytest.raises(CongestionFixtureValidationError, match="load_profile"):
        load_congestion_fixture(candidate)


def test_congestion_reference_curve_is_deterministic() -> None:
    from dt_builder_backend.congestion import (
        evaluate_breakdown_curve,
        load_fixture_pack,
    )

    fixture = load_fixture_pack().fixtures[0]
    evaluation = evaluate_breakdown_curve(fixture)

    assert evaluation.throughput_curve_tps == pytest.approx(
        tuple(point.throughput_tps for point in fixture.reference_curve)
    )
    assert evaluation.latency_curve_ms == pytest.approx(
        tuple(point.latency_ms for point in fixture.reference_curve)
    )
