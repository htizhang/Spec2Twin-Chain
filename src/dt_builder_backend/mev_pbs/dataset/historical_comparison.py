"""Historical-vs-synthetic MEV/PBS comparison for Phase 10 Table 4.

Pure-function comparison: given a set of synthetic per-slot results (from the
existing 2.2a deterministic harness) and a set of relay-archive records (from
:mod:`dt_builder_backend.mev_pbs.dataset.relay_archive_loader`), this module
aligns slots by ``slot`` number and emits a deterministic
:class:`HistoricalComparisonReport`.

No I/O, no clock reads, no network. Same inputs always produce the same output.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from dt_builder_backend._paths import find_repo_root

from .dataset_schema import RelayArchiveRecord


class HistoricalComparisonError(ValueError):
    """Raised on comparison-input errors (e.g. non-overlapping slot ranges)."""


@dataclass(frozen=True, slots=True)
class PerSlotDelta:
    """One per-slot row of the historical comparison table."""

    slot: int
    synthetic_value_eth: float
    archive_value_eth: float
    reward_delta_eth: float
    relay_name: str
    builder_pubkey: str

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "slot": int(self.slot),
            "synthetic_value_eth": float(self.synthetic_value_eth),
            "archive_value_eth": float(self.archive_value_eth),
            "reward_delta_eth": float(self.reward_delta_eth),
            "relay_name": str(self.relay_name),
            "builder_pubkey": str(self.builder_pubkey),
        }


@dataclass(frozen=True, slots=True)
class HistoricalComparisonReport:
    """Result of comparing synthetic 2.2a results against relay-archive records."""

    per_slot_deltas: tuple[PerSlotDelta, ...]
    aggregate_metrics: dict[str, float]
    metadata: dict[str, str]

    def to_dict(self) -> dict[str, object]:
        return {
            "per_slot_deltas": [delta.to_dict() for delta in self.per_slot_deltas],
            "aggregate_metrics": dict(self.aggregate_metrics),
            "metadata": dict(self.metadata),
        }


def default_deterministic_smoke_result_root(
    start: str | Path | None = None,
) -> Path:
    """Return the canonical committed deterministic 2.2a result root."""
    return (
        find_repo_root(start)
        / "paper_experiments"
        / "results"
        / "part2_mev"
        / "deterministic_smoke"
    )


def compare_to_historical(
    synthetic_results: Sequence[Mapping[str, object]],
    archive_records: Sequence[RelayArchiveRecord],
    *,
    metadata: Mapping[str, str] | None = None,
) -> HistoricalComparisonReport:
    """Align synthetic per-slot results with relay-archive records by slot.

    Parameters
    ----------
    synthetic_results:
        Sequence of mapping objects, each containing at minimum ``slot`` and
        ``total_value_eth`` keys. Slots not present in ``archive_records`` are
        emitted with ``archive_value_eth=0.0`` and a flagged delta.
    archive_records:
        Validated :class:`RelayArchiveRecord` instances. Rows with duplicate
        ``slot`` values are deduplicated by keeping the highest ``value_wei``
        (deterministic tie-break by ``builder_pubkey`` ascending).
    metadata:
        Optional metadata to record on the report (e.g. ``source``,
        ``runtime``).

    Returns
    -------
    HistoricalComparisonReport
        Deterministic, sorted by slot ascending.

    Raises
    ------
    HistoricalComparisonError
        Slot ranges do not overlap (no intersection between synthetic slots and
        archive slots) and at least one of the inputs was non-empty.
    """
    synthetic_index = _index_synthetic(synthetic_results)
    archive_index = _index_archive(archive_records)

    if synthetic_index and archive_index:
        synthetic_slots = set(synthetic_index)
        archive_slots = set(archive_index)
        if not (synthetic_slots & archive_slots):
            raise HistoricalComparisonError(
                "synthetic_results and archive_records have non-overlapping "
                f"slot ranges: synthetic={sorted(synthetic_slots)}, "
                f"archive={sorted(archive_slots)}"
            )

    aligned_slots = sorted(set(synthetic_index) | set(archive_index))
    per_slot: list[PerSlotDelta] = []
    for slot in aligned_slots:
        syn_row = synthetic_index.get(slot)
        arc_row = archive_index.get(slot)
        synthetic_value = float(syn_row["total_value_eth"]) if syn_row else 0.0
        archive_value = arc_row.value_eth if arc_row else 0.0
        per_slot.append(
            PerSlotDelta(
                slot=int(slot),
                synthetic_value_eth=synthetic_value,
                archive_value_eth=archive_value,
                reward_delta_eth=synthetic_value - archive_value,
                relay_name=arc_row.relay_name if arc_row else "<missing>",
                builder_pubkey=arc_row.builder_pubkey if arc_row else "<missing>",
            )
        )

    aggregate = _compute_aggregate_metrics(per_slot)
    return HistoricalComparisonReport(
        per_slot_deltas=tuple(per_slot),
        aggregate_metrics=aggregate,
        metadata=dict(metadata or {}),
    )


def _index_synthetic(
    synthetic_results: Iterable[Mapping[str, object]],
) -> dict[int, Mapping[str, object]]:
    indexed: dict[int, Mapping[str, object]] = {}
    for row in synthetic_results:
        slot_raw = row.get("slot")
        if slot_raw is None:
            continue
        slot = int(slot_raw)
        if "total_value_eth" not in row:
            raise HistoricalComparisonError(
                f"synthetic_results row for slot {slot} missing 'total_value_eth'"
            )
        if slot in indexed:
            raise HistoricalComparisonError(
                f"synthetic_results contains duplicate slot {slot}"
            )
        indexed[slot] = row
    return indexed


def _index_archive(
    archive_records: Iterable[RelayArchiveRecord],
) -> dict[int, RelayArchiveRecord]:
    candidates: dict[int, list[RelayArchiveRecord]] = {}
    for record in archive_records:
        candidates.setdefault(record.slot, []).append(record)
    indexed: dict[int, RelayArchiveRecord] = {}
    for slot, rows in candidates.items():
        rows.sort(key=lambda r: (-r.value_wei, r.builder_pubkey))
        indexed[slot] = rows[0]
    return indexed


def _compute_aggregate_metrics(
    per_slot: Sequence[PerSlotDelta],
) -> dict[str, float]:
    if not per_slot:
        return {
            "slot_count": 0.0,
            "mean_reward_delta_eth": 0.0,
            "median_reward_delta_eth": 0.0,
            "max_reward_delta_eth": 0.0,
            "min_reward_delta_eth": 0.0,
            "stdev_reward_delta_eth": 0.0,
            "synthetic_total_value_eth": 0.0,
            "archive_total_value_eth": 0.0,
        }
    deltas = [row.reward_delta_eth for row in per_slot]
    return {
        "slot_count": float(len(per_slot)),
        "mean_reward_delta_eth": float(statistics.fmean(deltas)),
        "median_reward_delta_eth": float(statistics.median(deltas)),
        "max_reward_delta_eth": float(max(deltas)),
        "min_reward_delta_eth": float(min(deltas)),
        "stdev_reward_delta_eth": float(statistics.pstdev(deltas)),
        "synthetic_total_value_eth": float(
            sum(row.synthetic_value_eth for row in per_slot)
        ),
        "archive_total_value_eth": float(
            sum(row.archive_value_eth for row in per_slot)
        ),
    }


__all__ = [
    "HistoricalComparisonError",
    "HistoricalComparisonReport",
    "PerSlotDelta",
    "compare_to_historical",
    "default_deterministic_smoke_result_root",
]
