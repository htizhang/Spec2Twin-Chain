from __future__ import annotations

from pathlib import Path

import pytest

from dt_builder_backend.optimization._telemetry import (
    AUTO_BENCH_OUTPUT,
    create_telemetry_writer,
    load_telemetry_events,
    resolve_bench_output_root,
    summarize_telemetry_events,
)


def test_telemetry_helpers_are_disabled_by_default(tmp_path: Path) -> None:
    assert resolve_bench_output_root(None, default_root=tmp_path) is None
    assert create_telemetry_writer(None, default_root=tmp_path) is None
    assert load_telemetry_events(tmp_path / "missing.jsonl") == []


@pytest.mark.phase1_telemetry_flag_on
def test_telemetry_writer_writes_parseable_jsonl_events(tmp_path: Path) -> None:
    writer = create_telemetry_writer(
        AUTO_BENCH_OUTPUT,
        default_root=tmp_path / "run",
    )
    assert writer is not None
    assert writer.path == tmp_path / "run" / "bench" / "telemetry.jsonl"

    writer.emit("started", command="optimize")
    writer.emit("completed", command="optimize", status="completed")

    events = load_telemetry_events(writer.root)
    assert [event["kind"] for event in events] == ["started", "completed"]
    assert summarize_telemetry_events(events) == {
        "event_count": 2,
        "kinds": {"completed": 1, "started": 1},
    }
