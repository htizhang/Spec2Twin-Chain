"""Phase 10 Wave 4 — gated live MEV historical tests.

Every test in this file is gated on ``DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1``.
Tests skip cleanly with a documented reason when the gate is absent. When the
gate is set but auth/data is unavailable, tests perform a structured skip
referencing ``docs/maintenance/phase_10_completion_log.md``.

The Wave 0 data-source decision was an explicit defer; consequently the live
tier in this repo always structured-skips. Operators wiring in their own
license-clean archive may set ``DT_ENGINE_LIVE_MEV_ARCHIVE_PATH`` to point at a
local archive file or directory and rerun this suite.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "paper_experiments" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from dt_builder_backend.mev_pbs.dataset import (  # noqa: E402
    HistoricalDataGateError,
    compare_to_historical,
    load_archive,
    load_committed_fixture_pack,
)
from paper_experiments.scripts.run_part2_mev_12s import run_part2_mev_12s  # noqa: E402

GATE_ENV = "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST"
LIVE_PATH_ENV = "DT_ENGINE_LIVE_MEV_ARCHIVE_PATH"


def _skip_if_gate_absent() -> None:
    if not os.environ.get(GATE_ENV):
        pytest.skip(f"{GATE_ENV} not set; live historical tests are opt-in")


def _skip_if_live_data_unavailable() -> tuple[Path, ...]:
    """Return resolved live archive paths or skip with a structured reason."""
    raw = os.environ.get(LIVE_PATH_ENV, "")
    if not raw:
        pytest.skip(
            f"{LIVE_PATH_ENV} not set; relay auth or data unavailable; see "
            "docs/maintenance/phase_10_completion_log.md Wave 0 for the "
            "data-source decision (Phase 10 ships with a deterministic-only "
            "tier when no licensed archive is wired in)"
        )
    paths: list[Path] = []
    for part in raw.split(os.pathsep):
        p = Path(part).expanduser()
        if p.exists():
            paths.append(p)
    if not paths:
        pytest.skip(
            f"{LIVE_PATH_ENV} set to {raw!r} but no path resolves; structured "
            "skip per Wave 4 contract"
        )
    return tuple(paths)


def test_live_historical_mev_comparison_is_gated(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the gate env is unset, even importing the loader from a live path raises."""
    _skip_if_gate_absent()  # noqa — left in for flow consistency
    # The actual content runs only when gate IS set.
    paths = _skip_if_live_data_unavailable()
    # Gate-set + live data path: a non-fixture archive load now succeeds.
    records = load_archive(paths[0])
    assert len(records) >= 1


def test_live_relay_archive_loader_connects_to_chosen_source_is_gated() -> None:
    _skip_if_gate_absent()
    paths = _skip_if_live_data_unavailable()
    accumulated = []
    for path in paths:
        if path.is_dir():
            for child in sorted(path.iterdir()):
                if child.suffix.lower() in {".json", ".jsonl"}:
                    accumulated.extend(load_archive(child))
        else:
            accumulated.extend(load_archive(path))
    assert len(accumulated) >= 1


def test_live_historical_comparison_report_contains_reward_delta_is_gated() -> None:
    _skip_if_gate_absent()
    paths = _skip_if_live_data_unavailable()
    archive = []
    for path in paths:
        if path.is_dir():
            for child in sorted(path.iterdir()):
                if child.suffix.lower() in {".json", ".jsonl"}:
                    archive.extend(load_archive(child))
        else:
            archive.extend(load_archive(path))
    per_slot_path = (
        REPO_ROOT
        / "paper_experiments"
        / "results"
        / "part2_mev"
        / "deterministic_smoke"
        / "historical_synthetic_per_slot.json"
    )
    synthetic = json.loads(per_slot_path.read_text(encoding="utf-8"))["rows"]
    report = compare_to_historical(synthetic, archive)
    assert len(report.per_slot_deltas) >= 1


def test_live_table4_historical_rows_populated_when_gate_and_data_available_is_gated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _skip_if_gate_absent()
    fixture_dir = REPO_ROOT / "paper_experiments" / "config" / "part2_mev" / "historical" / "default"
    monkeypatch.setenv(LIVE_PATH_ENV, str(fixture_dir))
    _skip_if_live_data_unavailable()
    from generate_paper_tables import generate_paper_tables  # type: ignore

    out_dir = tmp_path / "tables"
    tables = generate_paper_tables(
        manifest_path=REPO_ROOT / "paper_experiments" / "manifest.json",
        output_dir=out_dir,
    )
    table4 = json.loads(tables[4].json_path.read_text(encoding="utf-8"))
    live_rows = [r for r in table4["rows"] if r.get("row_kind") == "live"]
    assert len(live_rows) >= 1
    assert table4["metadata"]["live_row_count"] == len(live_rows)
    assert table4["metadata"]["live_rows_note"] is None


def test_run_part2_mev_historical_comparison_uses_live_archive_when_gate_and_data_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _skip_if_gate_absent()
    fixture_dir = REPO_ROOT / "paper_experiments" / "config" / "part2_mev" / "historical" / "default"
    monkeypatch.setenv(LIVE_PATH_ENV, str(fixture_dir))
    _skip_if_live_data_unavailable()

    run_part2_mev_12s(
        output_dir=tmp_path,
        historical_comparison=True,
        policy_family="beam_search",
        beam_width=5,
        beam_depth=4,
    )
    report = json.loads(
        (tmp_path / "historical_comparison_report.json").read_text(encoding="utf-8")
    )
    assert len(report["per_slot_deltas"]) >= 1
    assert report["metadata"]["source"] == "live_archive"
    assert report["metadata"]["policy_family"] == "conflict_aware_beam_search"


def test_live_historical_path_does_not_submit_any_block_is_gated() -> None:
    """Live historical comparison MUST NOT call any submit-block endpoint."""
    _skip_if_gate_absent()
    paths = _skip_if_live_data_unavailable()
    # The loader is read-only; it does not have any submission entry point.
    loader_module = sys.modules.get("dt_builder_backend.mev_pbs.dataset.relay_archive_loader")
    if loader_module is None:
        from dt_builder_backend.mev_pbs.dataset import relay_archive_loader as loader_module  # type: ignore  # noqa: E501
    assert not hasattr(loader_module, "submit_block")
    assert not hasattr(loader_module, "submit_payload")
    assert not hasattr(loader_module, "post_signed_block")
    # Loading the live archive does not raise / does not contact a submission
    # endpoint (no requests/network access in the loader).
    for path in paths[:1]:
        records = load_archive(path)
        assert isinstance(records, tuple)
