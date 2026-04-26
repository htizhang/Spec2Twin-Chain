"""Phase 10 Wave 1 — historical comparison unit tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dt_builder_backend.mev_pbs.dataset import (
    HistoricalComparisonError,
    HistoricalComparisonReport,
    PerSlotDelta,
    RelayArchiveRecord,
    compare_to_historical,
    default_deterministic_smoke_result_root,
    load_committed_fixture_pack,
)

VALID_BUILDER_PUBKEY = "0x" + "ab" * 48
VALID_PAYLOAD_HASH = "0x" + "cd" * 32


def _make_record(slot: int, value_wei: int, *, builder_suffix: str = "00") -> RelayArchiveRecord:
    return RelayArchiveRecord(
        slot=slot,
        block_number=18000000 + slot,
        value_wei=value_wei,
        builder_pubkey="0x" + "ab" * 47 + builder_suffix,
        relay_name="flashbots",
        timestamp_ms=1700000000000 + slot * 12000,
        payload_hash=VALID_PAYLOAD_HASH,
    )


def test_historical_comparison_produces_report_over_ci_fixtures() -> None:
    archive = load_committed_fixture_pack()
    synthetic_rows = _load_committed_per_slot_rows()
    report = compare_to_historical(synthetic_rows, archive)
    assert isinstance(report, HistoricalComparisonReport)
    assert len(report.per_slot_deltas) >= 1
    assert "slot_count" in report.aggregate_metrics


def test_historical_comparison_report_contains_per_slot_reward_delta() -> None:
    archive = load_committed_fixture_pack()
    synthetic_rows = _load_committed_per_slot_rows()
    report = compare_to_historical(synthetic_rows, archive)
    assert all(isinstance(d, PerSlotDelta) for d in report.per_slot_deltas)
    for delta in report.per_slot_deltas:
        # reward_delta_eth must equal (synthetic - archive) exactly
        assert pytest.approx(
            delta.reward_delta_eth, rel=0, abs=1e-12
        ) == delta.synthetic_value_eth - delta.archive_value_eth


def test_historical_comparison_report_contains_aggregate_metrics() -> None:
    archive = load_committed_fixture_pack()
    synthetic_rows = _load_committed_per_slot_rows()
    report = compare_to_historical(synthetic_rows, archive)
    expected_keys = {
        "slot_count",
        "mean_reward_delta_eth",
        "median_reward_delta_eth",
        "max_reward_delta_eth",
        "min_reward_delta_eth",
        "stdev_reward_delta_eth",
        "synthetic_total_value_eth",
        "archive_total_value_eth",
    }
    assert expected_keys <= set(report.aggregate_metrics.keys())
    assert report.aggregate_metrics["slot_count"] >= 1


def test_historical_comparison_aligns_slots_by_slot_number_not_timestamp() -> None:
    """If archive timestamp differs but slot matches, alignment uses slot."""
    synthetic = [{"slot": 100, "total_value_eth": 0.10}]
    archive = (
        # different timestamp_ms, same slot — must still align
        RelayArchiveRecord(
            slot=100,
            block_number=18000100,
            value_wei=80_000_000_000_000_000,
            builder_pubkey=VALID_BUILDER_PUBKEY,
            relay_name="flashbots",
            timestamp_ms=9999999999,
            payload_hash=VALID_PAYLOAD_HASH,
        ),
    )
    report = compare_to_historical(synthetic, archive)
    assert len(report.per_slot_deltas) == 1
    assert report.per_slot_deltas[0].slot == 100
    # Synthetic 0.10 ETH minus archive 0.08 ETH = 0.02 ETH delta
    assert pytest.approx(report.per_slot_deltas[0].reward_delta_eth, abs=1e-12) == 0.02


def test_historical_comparison_handles_empty_archive_gracefully() -> None:
    synthetic = [{"slot": 1, "total_value_eth": 0.05}]
    report = compare_to_historical(synthetic, ())
    assert len(report.per_slot_deltas) == 1
    assert report.per_slot_deltas[0].slot == 1
    assert report.per_slot_deltas[0].archive_value_eth == 0.0
    assert report.per_slot_deltas[0].relay_name == "<missing>"
    assert report.aggregate_metrics["slot_count"] == 1.0
    assert report.aggregate_metrics["archive_total_value_eth"] == 0.0


def test_historical_comparison_raises_when_synthetic_and_archive_slot_ranges_do_not_overlap() -> None:
    synthetic = [{"slot": 1, "total_value_eth": 0.05}]
    archive = (_make_record(slot=999_999, value_wei=10**16),)
    with pytest.raises(HistoricalComparisonError):
        compare_to_historical(synthetic, archive)


def test_historical_comparison_uses_committed_part2_mev_deterministic_result_root() -> None:
    """Phase 10 Table 4 generator reads the committed deterministic result root."""
    result_root = default_deterministic_smoke_result_root()
    assert result_root.is_dir(), f"deterministic 2.2a result root missing: {result_root}"
    per_slot_path = result_root / "historical_synthetic_per_slot.json"
    assert per_slot_path.is_file(), (
        f"per-slot synthetic table missing: {per_slot_path}; the deterministic "
        "result root must include the Phase 10 Table 4 source artifact"
    )
    payload = json.loads(per_slot_path.read_text(encoding="utf-8"))
    assert "rows" in payload and len(payload["rows"]) >= 1
    # And the comparison routine accepts the committed table directly.
    archive = load_committed_fixture_pack()
    report = compare_to_historical(payload["rows"], archive)
    assert len(report.per_slot_deltas) >= 1


def _load_committed_per_slot_rows() -> list[dict[str, object]]:
    path = default_deterministic_smoke_result_root() / "historical_synthetic_per_slot.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return list(payload["rows"])
