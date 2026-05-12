from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any

from dt_builder_backend.experiment_runner import pipeline as runner_pipeline
from dt_builder_backend.experiment_runner import (
    RequestNativeMethodologyInputs,
    run_request_native_methodology_iteration,
)


def test_request_native_methodology_iteration_is_packaged_runtime_adapter() -> None:
    source = inspect.getsource(runner_pipeline.run_request_native_methodology_iteration)

    assert "run_methodology_runtime(" in source
    assert "proposal_runner=" in source
    assert "stage2_runner=" in source


def test_request_native_methodology_iteration_chains_stage1_and_stage2() -> None:
    """The shared experiment runner owns the request-native Stage 1 → Stage 2 shell.

    Experiment scripts should contribute request text, evidence/config, worker
    runtime, and experiment-specific Stage-2 requirements; they should not each
    reimplement the canonical package-first pipeline choreography.
    """
    stage1_calls: dict[str, Any] = {}
    stage2_calls: dict[str, Any] = {}

    compiled_package = SimpleNamespace(
        baseline_kpis={"blocks": 33},
        # Deliberately conflicting with stage2_requirements below: the shared
        # methodology runner must forward the adapter/runtime Stage-2 contract,
        # not silently fall back to compiled-package runtime requirements.
        runtime_requirements={"request_native": True, "max_ticks": 100},
        scoring_plan={"primary_progress_metric": "blocksim_fit_error"},
        custom_components=[],
        skeleton_contract={"metadata": {"duration_ticks": 33}},
    )
    stage1_result = SimpleNamespace(
        authored_package=SimpleNamespace(revision=1),
        compiled_artifacts=SimpleNamespace(compiled_package=compiled_package),
        orchestrator_worker="part1_replay",
        verifier_worker="part1_replay",
    )
    stage2_result = SimpleNamespace(
        summary={"best_iteration_index": 0},
        best_simulation={"fit_error_metrics_compared": 10},
    )

    def fake_stage1_runner(**kwargs):
        stage1_calls.update(kwargs)
        return stage1_result

    def fake_stage2_runner(**kwargs):
        stage2_calls.update(kwargs)
        return stage2_result

    workflow_result = run_request_native_methodology_iteration(
        RequestNativeMethodologyInputs(
            request_text="Build a Part 1 request-native package",
            attachments=("blocksim_spec.json", "baseline_kpis.json"),
            manifest_path="request_stage1_manifest.json",
            requirements={"request_native": True, "max_ticks": 33},
            baseline_kpis={"blocks": 33},
            worker_runtime=SimpleNamespace(worker_name="part1_replay"),
            benchmark_metadata={"paper_experiment": "part1_calibration"},
            stage2_requirements={
                "max_ticks": 33,
                "enable_structural_feedback_loop": False,
                "duration_source": "adapter_trace_block_count",
            },
            max_iterations=2,
            seed=7,
            redesign_context={"paper_part1_wrapper": True},
        ),
        stage1_runner=fake_stage1_runner,
        stage2_runner=fake_stage2_runner,
    )

    assert workflow_result.stage1 is stage1_result
    assert workflow_result.stage2 is stage2_result
    assert stage1_calls["request_text"] == "Build a Part 1 request-native package"
    assert stage1_calls["attachments"] == ("blocksim_spec.json", "baseline_kpis.json")
    assert stage1_calls["manifest_path"] == "request_stage1_manifest.json"
    assert stage1_calls["requirements"]["max_ticks"] == 33
    assert stage1_calls["agentic_authoring_mode"] == "off"
    assert stage1_calls["enable_custom_runtime"] is False
    assert stage2_calls["authored_package"] is stage1_result.authored_package
    assert stage2_calls["compiled_package"] is compiled_package
    assert stage2_calls["baseline_kpis"] == {"blocks": 33}
    assert stage2_calls["extra_requirements"] == {
        "max_ticks": 33,
        "enable_structural_feedback_loop": False,
        "structural_feedback_use_llm": False,
        "duration_source": "adapter_trace_block_count",
    }
    assert stage2_calls["max_iterations"] == 2
    assert stage2_calls["seed"] == 7
    assert stage2_calls["redesign_context"]["paper_part1_wrapper"] is True
