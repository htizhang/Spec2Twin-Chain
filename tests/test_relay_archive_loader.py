"""Phase 10 Wave 1 — relay archive loader unit tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from dt_builder_backend.mev_pbs.dataset import (
    HistoricalDataGateError,
    HistoricalDataSchemaError,
    RelayArchiveRecord,
    default_committed_archive_root,
    load_archive,
    load_committed_fixture_pack,
)

GATE_ENV = "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST"

VALID_BUILDER_PUBKEY = "0x" + "ab" * 48
VALID_PAYLOAD_HASH = "0x" + "cd" * 32


@pytest.fixture(autouse=True)
def _clear_gate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure the historical gate env is unset for each test by default."""
    monkeypatch.delenv(GATE_ENV, raising=False)


def _committed_default_pack() -> Path:
    return default_committed_archive_root() / "default"


def test_relay_archive_loader_loads_committed_ci_fixtures_deterministically() -> None:
    pack_dir = _committed_default_pack()
    assert pack_dir.is_dir(), f"committed historical fixture pack missing: {pack_dir}"

    records_first = load_committed_fixture_pack()
    records_second = load_committed_fixture_pack()
    assert records_first == records_second, "committed pack load is non-deterministic"
    assert len(records_first) >= 1
    assert all(isinstance(r, RelayArchiveRecord) for r in records_first)
    assert all(r.value_wei >= 0 for r in records_first)


def test_relay_archive_loader_rejects_record_with_missing_slot(tmp_path: Path) -> None:
    bad_record = {
        "block_number": 18000001,
        "value_wei": 100000,
        "builder_pubkey": VALID_BUILDER_PUBKEY,
        "relay_name": "flashbots",
        "timestamp_ms": 1700000012000,
        "payload_hash": VALID_PAYLOAD_HASH,
    }
    archive_path = tmp_path / "missing_slot.json"
    archive_path.write_text(json.dumps([bad_record]), encoding="utf-8")

    with pytest.raises(HistoricalDataSchemaError) as exc:
        load_archive(archive_path, committed_root=tmp_path)
    assert "slot" in str(exc.value).lower()


def test_relay_archive_loader_rejects_record_with_negative_value_wei(tmp_path: Path) -> None:
    bad_record = {
        "slot": 7654321,
        "block_number": 18000001,
        "value_wei": -1,
        "builder_pubkey": VALID_BUILDER_PUBKEY,
        "relay_name": "flashbots",
        "timestamp_ms": 1700000012000,
        "payload_hash": VALID_PAYLOAD_HASH,
    }
    archive_path = tmp_path / "negative_value.jsonl"
    archive_path.write_text(json.dumps(bad_record) + "\n", encoding="utf-8")

    with pytest.raises(HistoricalDataSchemaError) as exc:
        load_archive(archive_path, committed_root=tmp_path)
    assert "value_wei" in str(exc.value)


def test_relay_archive_loader_rejects_record_with_unknown_schema_field_by_default(
    tmp_path: Path,
) -> None:
    record = {
        "slot": 7654321,
        "block_number": 18000001,
        "value_wei": 100000,
        "builder_pubkey": VALID_BUILDER_PUBKEY,
        "relay_name": "flashbots",
        "timestamp_ms": 1700000012000,
        "payload_hash": VALID_PAYLOAD_HASH,
        "totally_unknown_field": "should_be_rejected",
    }
    archive_path = tmp_path / "extra_field.json"
    archive_path.write_text(json.dumps([record]), encoding="utf-8")

    with pytest.raises(HistoricalDataSchemaError) as exc:
        load_archive(archive_path, committed_root=tmp_path)
    assert "totally_unknown_field" in str(exc.value) or "additional" in str(exc.value).lower()

    # When allow_unknown_fields=True, the same record loads without error.
    records = load_archive(archive_path, committed_root=tmp_path, allow_unknown_fields=True)
    assert len(records) == 1
    assert records[0].slot == 7654321


def test_relay_archive_loader_raises_historical_data_gate_error_when_gate_env_absent(
    tmp_path: Path,
) -> None:
    # The path lives outside the committed archive root, so it counts as
    # "non-fixture" data and must be gated.
    record = {
        "slot": 1,
        "block_number": 1,
        "value_wei": 1,
        "builder_pubkey": VALID_BUILDER_PUBKEY,
        "relay_name": "flashbots",
        "timestamp_ms": 1,
        "payload_hash": VALID_PAYLOAD_HASH,
    }
    archive_path = tmp_path / "outside_committed.jsonl"
    archive_path.write_text(json.dumps(record) + "\n", encoding="utf-8")

    real_committed_root = default_committed_archive_root()
    with pytest.raises(HistoricalDataGateError) as exc:
        load_archive(archive_path, committed_root=real_committed_root)
    assert GATE_ENV in str(exc.value)

    # Also: explicit require_gate=True on a fixture path raises the gate error
    # when env is absent.
    fixture_file = next(_committed_default_pack().iterdir())
    with pytest.raises(HistoricalDataGateError):
        load_archive(fixture_file, require_gate=True)


def test_relay_archive_loader_schema_normalizes_relay_name_field() -> None:
    """Relay-name aliases (capitalization, hyphenation) normalize to canonical."""
    records = load_committed_fixture_pack()
    seen_names = {r.relay_name for r in records}
    # Both Flashbots-shape and bloXroute-shape (using the hyphenated alias
    # "bloxroute-max-profit") should be normalized to the canonical names.
    assert "flashbots" in seen_names
    assert "bloxroute_max_profit" in seen_names
    # Ensure no raw, unnormalized names leaked through.
    assert "bloxroute-max-profit" not in seen_names
    assert "Flashbots" not in seen_names
