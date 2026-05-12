from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

import dt_builder_backend.methodology.experiment_harness as harness_module
from dt_builder_backend.methodology import (
    MethodologyExperimentHarness,
    MethodologyExperimentHooks,
    MethodologyHarnessInputs,
    MethodologyRuntimeInputs,
    ProposalRequest,
    Stage2Request,
)


@dataclass
class _Hooks:
    feedback: Mapping[str, Any] | None = None

    def build_iteration_requirements(
        self, *, base_requirements: Mapping[str, Any], request: ProposalRequest
    ) -> Mapping[str, Any]:
        requirements = dict(base_requirements)
        if request.methodology_prompt_history:
            requirements["saw_history"] = True
        return requirements

    def build_base_request_text(self, *, request: ProposalRequest) -> str:
        return f"domain request {request.iteration_index}"

    def build_stage2_feedback(
        self, *, stage2_result: Any, baseline_kpis: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        return dict(
            self.feedback or {"fit_error": stage2_result.best_simulation["fit"]}
        )


class _Stage1Runner:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(
            authored_package=SimpleNamespace(revision=1),
            compiled_artifacts=SimpleNamespace(
                compiled_package=SimpleNamespace(
                    skeleton_contract={
                        "skeleton_id": "fake",
                        "chain_profile": "evm_pow",
                        "enabled_modules": ["consensus"],
                    },
                    scoring_plan={"objectives": {"fit": 1.0}},
                    content_hash="compiled-hash",
                )
            ),
        )


class _Stage2Runner:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(
            best_simulation={"fit": 0.2, "best_configuration": {"x": 1}},
            summary={"best_iteration_index": 1, "redesign_events": 0},
        )


def _harness(tmp_path, hooks: _Hooks | None = None):
    stage1 = _Stage1Runner()
    stage2 = _Stage2Runner()
    inputs = MethodologyHarnessInputs(
        output_dir=tmp_path,
        runtime_inputs=MethodologyRuntimeInputs(
            request_text="base", attachments=("a.json",), metadata={"run": "test"}
        ),
        requirements={"parameter_bounds": {"alpha": [0, 1]}},
        baseline_kpis={"fit": 1.0},
        worker_runtime=SimpleNamespace(worker_name="worker"),
        verifier_runtime=SimpleNamespace(worker_name="verifier"),
        stage1_runner=stage1,
        stage2_runner=stage2,
        agentic_authoring_mode="off",
        enable_custom_runtime=False,
        benchmark_metadata={"bench": "yes"},
    )
    return (
        MethodologyExperimentHarness(inputs=inputs, hooks=hooks or _Hooks()),
        stage1,
        stage2,
    )


def test_harness_proposal_runner_invokes_stage1_with_common_inputs(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    harness, stage1, _stage2 = _harness(tmp_path)

    harness.proposal_runner(
        ProposalRequest(
            iteration_index=1,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={},
            methodology_exemplars={},
            candidate_budget=1,
        )
    )

    call = stage1.calls[0]
    assert "METHODOLOGY_RUNTIME_CONTEXT_JSON" in call["request_text"]
    assert call["attachments"] == ("a.json",)
    assert call["worker_runtime"].worker_name == "worker"
    assert call["baseline_kpis"] == {"fit": 1.0}


def test_harness_proposal_runner_owns_methodology_context_suffix(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    harness, stage1, _stage2 = _harness(tmp_path)

    harness.proposal_runner(
        ProposalRequest(
            iteration_index=2,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={"previous_feedback": {"fit": 0.2}},
            methodology_exemplars={"top_k": []},
            candidate_budget=1,
            methodology_prompt_history_hash="hash",
        )
    )

    assert stage1.calls[0]["request_text"].startswith("domain request 2")
    assert '"previous_feedback"' in stage1.calls[0]["request_text"]


def test_harness_proposal_runner_returns_candidate_with_surface_and_paths(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    harness, _stage1, _stage2 = _harness(tmp_path)

    result = harness.proposal_runner(
        ProposalRequest(
            iteration_index=1,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={},
            methodology_exemplars={},
            candidate_budget=1,
        )
    )

    candidate = result.candidates[0]
    assert candidate.metadata["candidate_parameter_surface"] == {
        "parameter_bounds": {"alpha": [0.0, 1.0]}
    }
    assert "proposal_request" in candidate.metadata["source_paths"]


def test_harness_proposal_runner_forwards_stage1_execution_controls(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    harness, stage1, _stage2 = _harness(tmp_path)

    harness.proposal_runner(
        ProposalRequest(
            iteration_index=1,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={},
            methodology_exemplars={},
            candidate_budget=1,
        )
    )

    call = stage1.calls[0]
    assert call["verifier_runtime"].worker_name == "verifier"
    assert call["agentic_authoring_mode"] == "off"
    assert call["enable_custom_runtime"] is False
    assert call["benchmark_metadata"]["bench"] == "yes"


def test_harness_prompt_history_ack_requires_context_marker(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    harness, _stage1, _stage2 = _harness(tmp_path)

    result = harness.proposal_runner(
        ProposalRequest(
            iteration_index=2,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={"x": 1},
            methodology_exemplars={},
            candidate_budget=1,
            methodology_prompt_history_hash="history-hash",
        )
    )

    assert result.consumed_prompt_history_hash == "history-hash"


def test_harness_stage2_runner_invokes_fixed_architecture_lower_level_stage2(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_stage2_outputs", lambda *_args, **_kwargs: None
    )
    harness, _stage1, stage2 = _harness(tmp_path)
    proposal = harness.proposal_runner(
        ProposalRequest(
            iteration_index=1,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={},
            methodology_exemplars={},
            candidate_budget=1,
        )
    )

    stage2_result = harness.stage2_runner(
        Stage2Request(
            iteration_index=1,
            candidate_index=1,
            candidate=proposal.candidates[0],
            lower_level_max_iterations=4,
            seed=10,
            methodology_feedback_context={"history": True},
            methodology_feedback_context_hash="feedback-hash",
        )
    )

    call = stage2.calls[0]
    assert call["max_iterations"] == 4
    assert call["seed"] == 10
    assert call["extra_requirements"]["enable_structural_feedback_loop"] is False
    assert call["extra_requirements"]["structural_feedback_use_llm"] is False
    assert call["redesign_context"] == {"history": True}
    assert call["redesign_worker"] is None
    assert stage2_result.consumed_methodology_feedback_context_hash == "feedback-hash"


def test_harness_stage2_runner_returns_methodology_stage2_result(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        harness_module, "write_authored_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_compiled_package", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        harness_module, "write_stage2_outputs", lambda *_args, **_kwargs: None
    )
    harness, _stage1, _stage2 = _harness(tmp_path)
    proposal = harness.proposal_runner(
        ProposalRequest(
            iteration_index=1,
            request_inputs=MethodologyRuntimeInputs(),
            methodology_prompt_history={},
            methodology_exemplars={},
            candidate_budget=1,
        )
    )

    result = harness.stage2_runner(
        Stage2Request(
            iteration_index=1,
            candidate_index=1,
            candidate=proposal.candidates[0],
            lower_level_max_iterations=1,
            seed=1,
            methodology_feedback_context={},
            methodology_feedback_context_hash=None,
        )
    )

    assert result.feedback == {"fit_error": 0.2}
    assert result.frontier


def test_harness_has_no_part1_specific_feedback_by_default(tmp_path) -> None:
    harness, _stage1, _stage2 = _harness(
        tmp_path, hooks=_Hooks(feedback={"fit_error": 0.2})
    )

    assert "kpi_residuals" not in str(harness.hooks.build_stage2_feedback)


def test_harness_hook_protocol_has_bounded_method_count() -> None:
    methods = [
        name
        for name, value in MethodologyExperimentHooks.__dict__.items()
        if callable(value) and not name.startswith("_")
    ]

    assert methods == [
        "build_iteration_requirements",
        "build_base_request_text",
        "build_stage2_feedback",
    ]


def test_harness_reuses_artifact_package_writer_wrappers() -> None:
    source = Path("src/dt_builder_backend/methodology/experiment_harness.py").read_text(
        encoding="utf-8"
    )

    assert "from .artifacts import" in source
    assert "write_authored_package" in source
    assert "write_compiled_package" in source
    assert "def write_authored_package" not in source
    assert "def write_compiled_package" not in source
