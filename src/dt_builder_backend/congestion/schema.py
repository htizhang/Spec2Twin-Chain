"""Schema and deterministic structures for congestion-regime fixtures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from jsonschema import Draft7Validator

SCHEMA_VERSION = "1.0.0"


class CongestionFixtureValidationError(ValueError):
    """Raised when a congestion fixture pack or fixture is invalid."""


@dataclass(frozen=True, slots=True)
class LoadProfilePoint:
    """One deterministic congestion-regime load point."""

    tick: int
    demand_tps: float
    block_capacity_tps: float
    base_latency_ms: float
    gas_multiplier: float = 1.0


@dataclass(frozen=True, slots=True)
class ReferenceCurvePoint:
    """Reference breakdown-curve point for a fixed deterministic policy."""

    tick: int
    throughput_tps: float
    latency_ms: float
    queue_depth_txs: float
    backpressure_signal: float
    eviction_rate: float


@dataclass(frozen=True, slots=True)
class CongestionFixture:
    """Validated congestion-regime fixture."""

    schema_version: str
    scenario_id: str
    description: str
    mempool_capacity_txs: int
    load_profile: tuple[LoadProfilePoint, ...]
    reference_curve: tuple[ReferenceCurvePoint, ...]
    guardrails: dict[str, float | int | bool] = field(default_factory=dict)


def fixture_pack_json_schema() -> dict[str, Any]:
    """Return the JSON Schema for congestion fixture-pack manifests."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["pack_id", "schema_version", "schemas", "fixtures"],
        "properties": {
            "pack_id": {"type": "string", "minLength": 1},
            "schema_version": {"type": "string", "const": SCHEMA_VERSION},
            "schemas": {
                "type": "object",
                "additionalProperties": False,
                "required": ["fixture_pack", "congestion_fixture"],
                "properties": {
                    "fixture_pack": {"type": "string", "minLength": 1},
                    "congestion_fixture": {"type": "string", "minLength": 1},
                },
            },
            "fixtures": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string", "minLength": 1},
            },
        },
    }


def congestion_fixture_json_schema() -> dict[str, Any]:
    """Return the JSON Schema for one congestion fixture."""
    non_empty = {"type": "string", "minLength": 1}
    profile_point = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "tick",
            "demand_tps",
            "block_capacity_tps",
            "base_latency_ms",
        ],
        "properties": {
            "tick": {"type": "integer", "minimum": 0},
            "demand_tps": {"type": "number", "minimum": 0},
            "block_capacity_tps": {"type": "number", "exclusiveMinimum": 0},
            "base_latency_ms": {"type": "number", "minimum": 0},
            "gas_multiplier": {"type": "number", "exclusiveMinimum": 0},
        },
    }
    curve_point = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "tick",
            "throughput_tps",
            "latency_ms",
            "queue_depth_txs",
            "backpressure_signal",
            "eviction_rate",
        ],
        "properties": {
            "tick": {"type": "integer", "minimum": 0},
            "throughput_tps": {"type": "number", "minimum": 0},
            "latency_ms": {"type": "number", "minimum": 0},
            "queue_depth_txs": {"type": "number", "minimum": 0},
            "backpressure_signal": {"type": "number", "minimum": 0},
            "eviction_rate": {"type": "number", "minimum": 0},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "scenario_id",
            "description",
            "mempool_capacity_txs",
            "load_profile",
            "reference_curve",
            "guardrails",
        ],
        "properties": {
            "schema_version": {"type": "string", "const": SCHEMA_VERSION},
            "scenario_id": {
                **non_empty,
                "pattern": "^[A-Za-z0-9._:-]+$",
            },
            "description": non_empty,
            "mempool_capacity_txs": {"type": "integer", "minimum": 1},
            "load_profile": {
                "type": "array",
                "minItems": 1,
                "items": profile_point,
            },
            "reference_curve": {
                "type": "array",
                "minItems": 1,
                "items": curve_point,
            },
            "guardrails": {
                "type": "object",
                "additionalProperties": {"type": ["number", "boolean"]},
                "required": [
                    "throughput_floor_tps",
                    "max_queue_depth_txs",
                    "max_eviction_rate",
                    "no_simulation_divergence",
                ],
                "properties": {
                    "throughput_floor_tps": {"type": "number", "minimum": 0},
                    "max_queue_depth_txs": {"type": "number", "minimum": 0},
                    "max_eviction_rate": {"type": "number", "minimum": 0},
                    "no_simulation_divergence": {"type": "boolean"},
                },
            },
        },
    }


def validate_fixture_pack_payload(payload: Mapping[str, Any]) -> None:
    """Validate a congestion fixture-pack payload before loading fixtures."""
    _validate_payload(payload, fixture_pack_json_schema())
    fixtures = list(payload.get("fixtures", []))
    if len(set(fixtures)) != len(fixtures):
        raise CongestionFixtureValidationError("fixtures entries must be unique")


def congestion_fixture_from_payload(payload: Mapping[str, Any]) -> CongestionFixture:
    """Validate and normalize one congestion fixture payload."""
    _validate_payload(payload, congestion_fixture_json_schema())
    fixture = _build_fixture(payload)
    _validate_fixture_semantics(fixture)
    return fixture


def _build_fixture(payload: Mapping[str, Any]) -> CongestionFixture:
    return CongestionFixture(
        schema_version=str(payload["schema_version"]),
        scenario_id=str(payload["scenario_id"]),
        description=str(payload["description"]),
        mempool_capacity_txs=int(payload["mempool_capacity_txs"]),
        load_profile=tuple(
            _build_profile_point(item)
            for item in _sequence(payload.get("load_profile", ()))
        ),
        reference_curve=tuple(
            _build_reference_point(item)
            for item in _sequence(payload.get("reference_curve", ()))
        ),
        guardrails=dict(payload.get("guardrails", {}) or {}),
    )


def _build_profile_point(raw: object) -> LoadProfilePoint:
    item = _mapping(raw, "load_profile entries")
    return LoadProfilePoint(
        tick=int(item["tick"]),
        demand_tps=float(item["demand_tps"]),
        block_capacity_tps=float(item["block_capacity_tps"]),
        base_latency_ms=float(item["base_latency_ms"]),
        gas_multiplier=float(item.get("gas_multiplier", 1.0)),
    )


def _build_reference_point(raw: object) -> ReferenceCurvePoint:
    item = _mapping(raw, "reference_curve entries")
    return ReferenceCurvePoint(
        tick=int(item["tick"]),
        throughput_tps=float(item["throughput_tps"]),
        latency_ms=float(item["latency_ms"]),
        queue_depth_txs=float(item["queue_depth_txs"]),
        backpressure_signal=float(item["backpressure_signal"]),
        eviction_rate=float(item["eviction_rate"]),
    )


def _validate_fixture_semantics(fixture: CongestionFixture) -> None:
    profile_ticks = [point.tick for point in fixture.load_profile]
    if len(set(profile_ticks)) != len(profile_ticks):
        raise CongestionFixtureValidationError("load_profile ticks must be unique")
    if tuple(sorted(profile_ticks)) != tuple(profile_ticks):
        raise CongestionFixtureValidationError("load_profile ticks must be sorted")

    reference_ticks = [point.tick for point in fixture.reference_curve]
    if reference_ticks != profile_ticks:
        raise CongestionFixtureValidationError(
            "reference_curve ticks must match load_profile ticks"
        )


def _validate_payload(payload: Mapping[str, Any], schema: Mapping[str, Any]) -> None:
    validator = Draft7Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.path))
    if not errors:
        return

    first = errors[0]
    prefix = _json_path(first.absolute_path)
    message = first.message
    if prefix:
        raise CongestionFixtureValidationError(f"{prefix}: {message}")
    raise CongestionFixtureValidationError(message)


def _json_path(parts: Iterable[object]) -> str:
    tokens: list[str] = []
    for part in parts:
        if isinstance(part, int):
            if tokens:
                tokens[-1] = f"{tokens[-1]}[{part}]"
            else:
                tokens.append(f"[{part}]")
            continue
        tokens.append(str(part))
    return ".".join(tokens).replace(".[", "[")


def _sequence(value: object) -> Sequence[object]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return value
    raise CongestionFixtureValidationError("expected array value")


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    raise CongestionFixtureValidationError(f"{label} must be objects")


__all__ = [
    "SCHEMA_VERSION",
    "CongestionFixture",
    "CongestionFixtureValidationError",
    "LoadProfilePoint",
    "ReferenceCurvePoint",
    "congestion_fixture_from_payload",
    "congestion_fixture_json_schema",
    "fixture_pack_json_schema",
    "validate_fixture_pack_payload",
]
