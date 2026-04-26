"""Deterministic fixture loader for congestion-regime packs."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from dt_builder_backend._paths import find_repo_root

from .schema import (
    SCHEMA_VERSION,
    CongestionFixture,
    CongestionFixtureValidationError,
    ReferenceCurvePoint,
    congestion_fixture_from_payload,
    validate_fixture_pack_payload,
)


@dataclass(frozen=True, slots=True)
class FixturePack:
    """A validated collection of deterministic congestion fixtures."""

    pack_id: str
    schema_version: str
    source_root: Path
    fixtures: tuple[CongestionFixture, ...]
    reference_source: Path | None = None


def default_fixture_pack_root(start: str | Path | None = None) -> Path:
    """Return the canonical repo-local congestion fixture-pack directory."""
    return find_repo_root(start) / "paper_experiments" / "config" / "part2_congestion"


def default_fixture_pack_manifest(start: str | Path | None = None) -> Path:
    """Return the default congestion fixture-pack manifest path."""
    return default_fixture_pack_root(start) / "fixture_pack.json"


def default_congestion_reference_path(start: str | Path | None = None) -> Path:
    """Return the default external congestion-reference path."""
    return default_fixture_pack_root(start) / "congestion_reference.json"


def load_congestion_fixture(path: str | Path) -> CongestionFixture:
    """Load and validate one deterministic congestion fixture."""
    fixture_path = Path(path).resolve()
    payload = _read_json(fixture_path)
    try:
        return congestion_fixture_from_payload(payload)
    except CongestionFixtureValidationError as exc:
        raise CongestionFixtureValidationError(f"{fixture_path}: {exc}") from exc


def load_fixture_pack(manifest_path: str | Path | None = None) -> FixturePack:
    """Load the default deterministic congestion fixture manifest and fixtures."""
    manifest = Path(manifest_path or default_fixture_pack_manifest()).resolve()
    payload = _read_json(manifest)
    try:
        validate_fixture_pack_payload(payload)
    except CongestionFixtureValidationError as exc:
        raise CongestionFixtureValidationError(f"{manifest}: {exc}") from exc

    source_root = manifest.parent
    _validate_schema_paths(payload, source_root)
    fixtures = tuple(
        load_congestion_fixture(source_root / relative_path)
        for relative_path in payload.get("fixtures", [])
    )
    reference_source = source_root / "congestion_reference.json"
    if reference_source.exists():
        fixtures = _apply_reference_curves(
            fixtures,
            load_congestion_reference(reference_source),
            source=reference_source,
        )
    else:
        reference_source = None
    return FixturePack(
        pack_id=str(payload["pack_id"]),
        schema_version=str(payload.get("schema_version", SCHEMA_VERSION)),
        source_root=source_root,
        fixtures=fixtures,
        reference_source=reference_source,
    )


def load_congestion_reference(
    reference_path: str | Path | None = None,
) -> dict[str, tuple[ReferenceCurvePoint, ...]]:
    """Load external deterministic reference curves by scenario id."""
    path = Path(reference_path or default_congestion_reference_path()).resolve()
    payload = _read_json(path)
    if str(payload.get("schema_version", "")) != SCHEMA_VERSION:
        raise CongestionFixtureValidationError(
            f"{path}: schema_version must be {SCHEMA_VERSION}"
        )
    raw_scenarios = payload.get("scenarios", [])
    if not isinstance(raw_scenarios, Sequence) or isinstance(
        raw_scenarios, (str, bytes, bytearray)
    ):
        raise CongestionFixtureValidationError(f"{path}: scenarios must be an array")
    references: dict[str, tuple[ReferenceCurvePoint, ...]] = {}
    for raw in raw_scenarios:
        scenario = _mapping(raw, "reference scenarios")
        scenario_id = str(scenario.get("scenario_id", "")).strip()
        if not scenario_id:
            raise CongestionFixtureValidationError(
                f"{path}: reference scenario_id is required"
            )
        if scenario_id in references:
            raise CongestionFixtureValidationError(
                f"{path}: duplicate reference scenario_id:{scenario_id}"
            )
        raw_curve = scenario.get("reference_curve", ())
        if not isinstance(raw_curve, Sequence) or isinstance(
            raw_curve, (str, bytes, bytearray)
        ):
            raise CongestionFixtureValidationError(
                f"{path}: reference_curve must be an array"
            )
        references[scenario_id] = tuple(
            _reference_point_from_payload(point) for point in raw_curve
        )
    return references


def _apply_reference_curves(
    fixtures: tuple[CongestionFixture, ...],
    references: Mapping[str, tuple[ReferenceCurvePoint, ...]],
    *,
    source: Path,
) -> tuple[CongestionFixture, ...]:
    updated: list[CongestionFixture] = []
    for fixture in fixtures:
        if fixture.scenario_id not in references:
            raise CongestionFixtureValidationError(
                f"{source}: missing reference scenario_id:{fixture.scenario_id}"
            )
        curve = references[fixture.scenario_id]
        profile_ticks = tuple(point.tick for point in fixture.load_profile)
        reference_ticks = tuple(point.tick for point in curve)
        if reference_ticks != profile_ticks:
            raise CongestionFixtureValidationError(
                f"{source}: reference ticks must match {fixture.scenario_id}"
            )
        updated.append(replace(fixture, reference_curve=curve))
    return tuple(updated)


def _reference_point_from_payload(raw: object) -> ReferenceCurvePoint:
    item = _mapping(raw, "reference_curve entries")
    return ReferenceCurvePoint(
        tick=int(item["tick"]),
        throughput_tps=float(item["throughput_tps"]),
        latency_ms=float(item["latency_ms"]),
        queue_depth_txs=float(item["queue_depth_txs"]),
        backpressure_signal=float(item["backpressure_signal"]),
        eviction_rate=float(item["eviction_rate"]),
    )


def _validate_schema_paths(payload: dict[str, Any], root: Path) -> None:
    schemas = payload.get("schemas", {})
    if not isinstance(schemas, dict):
        raise CongestionFixtureValidationError("schemas must be an object")
    missing = [
        str(root / relative_path)
        for relative_path in schemas.values()
        if not (root / str(relative_path)).exists()
    ]
    if missing:
        raise CongestionFixtureValidationError(
            f"missing schema files: {', '.join(missing)}"
        )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise CongestionFixtureValidationError(f"JSON file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise CongestionFixtureValidationError(f"{path} must contain a JSON object")
    return payload


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    raise CongestionFixtureValidationError(f"{label} must be objects")


__all__ = [
    "FixturePack",
    "CongestionFixtureValidationError",
    "default_congestion_reference_path",
    "default_fixture_pack_manifest",
    "default_fixture_pack_root",
    "load_congestion_reference",
    "load_congestion_fixture",
    "load_fixture_pack",
]
