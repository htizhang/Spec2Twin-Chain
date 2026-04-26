"""Deterministic fixture loader for synthetic Part 2 MEV/PBS slot packs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dt_builder_backend._paths import find_repo_root

from .slot_schema import (
    SCHEMA_VERSION,
    SlotFixture,
    SlotFixtureValidationError,
    slot_fixture_from_payload,
    validate_fixture_pack_payload,
)


@dataclass(frozen=True, slots=True)
class FixturePack:
    """A validated collection of deterministic slot fixtures."""

    pack_id: str
    schema_version: str
    source_root: Path
    fixtures: tuple[SlotFixture, ...]


def default_fixture_pack_root(start: str | Path | None = None) -> Path:
    """Return the canonical repo-local Part 2 MEV fixture pack directory."""
    return find_repo_root(start) / "paper_experiments" / "config" / "part2_mev"


def default_fixture_pack_manifest(start: str | Path | None = None) -> Path:
    """Return the default manifest path for the synthetic fixture pack."""
    return default_fixture_pack_root(start) / "fixture_pack.json"


def load_slot_fixture(path: str | Path) -> SlotFixture:
    """Load and validate one deterministic synthetic slot fixture."""
    fixture_path = Path(path).resolve()
    payload = _read_json(fixture_path)
    try:
        return slot_fixture_from_payload(payload)
    except SlotFixtureValidationError as exc:
        raise SlotFixtureValidationError(f"{fixture_path}: {exc}") from exc


def load_fixture_pack(manifest_path: str | Path | None = None) -> FixturePack:
    """Load the default deterministic MEV/PBS fixture manifest + fixture set."""
    manifest = Path(manifest_path or default_fixture_pack_manifest()).resolve()
    payload = _read_json(manifest)
    try:
        validate_fixture_pack_payload(payload)
    except SlotFixtureValidationError as exc:
        raise SlotFixtureValidationError(f"{manifest}: {exc}") from exc

    source_root = manifest.parent
    _validate_schema_paths(payload, source_root)

    fixtures = tuple(
        load_slot_fixture(source_root / relative_path)
        for relative_path in payload.get("fixtures", [])
    )
    return FixturePack(
        pack_id=str(payload["pack_id"]),
        schema_version=str(payload.get("schema_version", SCHEMA_VERSION)),
        source_root=source_root,
        fixtures=fixtures,
    )


def _validate_schema_paths(payload: dict[str, Any], root: Path) -> None:
    schemas = payload.get("schemas", {})
    if not isinstance(schemas, dict):
        raise SlotFixtureValidationError("schemas must be an object")
    missing = [
        str(root / relative_path)
        for relative_path in schemas.values()
        if not (root / str(relative_path)).exists()
    ]
    if missing:
        joined = ", ".join(missing)
        raise SlotFixtureValidationError(f"missing schema files: {joined}")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SlotFixtureValidationError(f"JSON file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise SlotFixtureValidationError(f"{path} must contain a JSON object")
    return payload


__all__ = [
    "FixturePack",
    "SlotFixtureValidationError",
    "default_fixture_pack_manifest",
    "default_fixture_pack_root",
    "load_fixture_pack",
    "load_slot_fixture",
]
