from __future__ import annotations

from types import SimpleNamespace

import dt_builder_backend.methodology.artifacts as artifacts_module
from dt_builder_backend.methodology import (
    MethodologyRuntimeResult,
    MethodologyStage2Result,
    best_iteration,
    frontier_or_best,
    new_archive_state,
    runtime_result_payload,
    write_stage2_outputs,
)


def test_frontier_or_best_prefers_explicit_frontier() -> None:
    stage2 = MethodologyStage2Result(frontier=({"objectives": {"fit": 1.0}},))

    frontier, source = frontier_or_best(stage2, primary_metric_key="fit")

    assert frontier == [{"objectives": {"fit": 1.0}}]
    assert source is None


def test_frontier_or_best_falls_back_to_best_simulation() -> None:
    stage2 = SimpleNamespace(
        summary={"best_iteration_index": 4},
        best_simulation={"fit_error": 0.12, "best_configuration": {"x": 1}},
    )

    frontier, source = frontier_or_best(stage2, primary_metric_key="fit_error")

    assert source == 4
    assert frontier[0]["configuration"] == {"x": 1}
    assert frontier[0]["objectives"] == {"fit_error": 0.12}


def test_best_iteration_min_metric() -> None:
    assert (
        best_iteration(
            [{"fit_error": 0.4, "id": 1}, {"fit_error": 0.2, "id": 2}],
            metric_key="fit_error",
            direction="min",
        )["id"]
        == 2
    )


def test_best_iteration_max_metric() -> None:
    assert (
        best_iteration(
            [{"score": 0.4, "id": 1}, {"score": 0.9, "id": 2}],
            metric_key="score",
            direction="max",
        )["id"]
        == 2
    )


def test_runtime_result_payload_serializes_archive_iterations_and_diagnostics() -> None:
    result = MethodologyRuntimeResult(
        status="complete",
        archive_state=new_archive_state(
            enabled=True,
            strategy_requested="top_k",
            exemplars_enabled=True,
            exemplar_top_k=3,
        ),
        diagnostics={"ok": True},
    )

    payload = runtime_result_payload(result)

    assert payload["status"] == "complete"
    assert payload["diagnostics"] == {"ok": True}
    assert payload["archive_state"]["enabled"] is True
    assert payload["iterations"] == []


def test_write_stage2_outputs_delegates_package_artifacts_and_writes_generic_json(
    tmp_path, monkeypatch
) -> None:
    calls: list[tuple[str, object, str]] = []

    monkeypatch.setattr(
        artifacts_module,
        "write_authored_package",
        lambda package, path: calls.append(("authored", package, str(path))),
    )
    monkeypatch.setattr(
        artifacts_module,
        "write_compiled_package",
        lambda artifacts, path: calls.append(("compiled", artifacts, str(path))),
    )
    monkeypatch.setattr(
        artifacts_module,
        "compile_skeleton_package",
        lambda package: SimpleNamespace(compiled_package={"compiled": package}),
    )
    stage2 = SimpleNamespace(
        final_package=SimpleNamespace(revision=2),
        final_compiled_artifacts=SimpleNamespace(name="final"),
        package_revisions={
            1: SimpleNamespace(revision=1),
            2: SimpleNamespace(revision=2),
        },
        summary={"best_iteration_index": 2},
        best_simulation={"dt_kpis": {"fit": 1.0}, "dt_block_history": [{"b": 1}]},
    )

    write_stage2_outputs(tmp_path, stage2)

    assert any(call[0] == "authored" for call in calls)
    assert any(call[0] == "compiled" for call in calls)
    assert (tmp_path / "summary.json").exists()
    assert (tmp_path / "best_simulation.json").exists()
    assert (tmp_path / "dt_kpis.json").exists()
