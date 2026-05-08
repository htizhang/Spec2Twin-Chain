from __future__ import annotations

import hashlib
import json
from dataclasses import fields, is_dataclass
from typing import Any

from dt_builder_backend.methodology.runtime import (
    MethodologyRuntimeConfig,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    run_methodology_runtime,
)


def _hash_payload(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _candidate(index: int = 1) -> ProposalCandidate:
    return ProposalCandidate(
        design={
            "skeleton_id": f"skeleton_{index}",
            "compiled_package_hash": f"hash_{index}",
            "chain_profile": "evm_pow",
            "enabled_modules": ["consensus", "execution"],
            "evaluation_contract": {
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
            },
        },
        metadata={"candidate_dir": f"candidate_{index:02d}"},
    )


class _RecordingProposalRunner:
    def __init__(self) -> None:
        self.requests: list[ProposalRequest] = []

    def __call__(self, request: ProposalRequest) -> ProposalResult:
        self.requests.append(request)
        return ProposalResult(candidates=(_candidate(request.iteration_index),))


class _RecordingStage2Runner:
    def __init__(self, *, empty: bool = False) -> None:
        self.requests: list[Any] = []
        self.empty = empty

    def __call__(self, request):  # noqa: ANN001
        self.requests.append(request)
        frontier = (
            []
            if self.empty
            else [
                {
                    "configuration": {
                        "block_interval_sec": 12.0 + request.iteration_index
                    },
                    "objectives": {
                        "fit": 0.5 + (request.iteration_index * 0.1),
                        "risk": 1.0 - (request.iteration_index * 0.1),
                    },
                    "constraints_satisfied": True,
                    "constraint_ratio": 1.0,
                    "score_evaluation": {
                        "objective_weights": {"fit": 1.0, "risk": 1.0},
                        "objective_directions": {"fit": "max", "risk": "max"},
                        "primary_progress_metric": "fit",
                        "primary_progress_direction": "max",
                        "primary_progress_value": 0.5 + (request.iteration_index * 0.1),
                    },
                }
            ]
        )
        return MethodologyStage2Result(frontier=frontier)


class _AckingProposalRunner(_RecordingProposalRunner):
    def __call__(self, request: ProposalRequest) -> ProposalResult:
        self.requests.append(request)
        return ProposalResult(
            candidates=(_candidate(request.iteration_index),),
            consumed_prompt_history_hash=(
                _hash_payload(request.methodology_prompt_history)
                if request.methodology_prompt_history
                else None
            ),
        )


class _AckingStage2Runner(_RecordingStage2Runner):
    def __call__(self, request):  # noqa: ANN001
        base = super().__call__(request)
        return MethodologyStage2Result(
            frontier=base.frontier,
            consumed_redesign_context_hash=(
                _hash_payload(request.redesign_context)
                if request.redesign_context
                else None
            ),
        )


def test_proposal_runner_contract_is_typed_and_carries_h_t() -> None:
    assert is_dataclass(ProposalRequest)
    request_fields = {field.name for field in fields(ProposalRequest)}
    assert {
        "methodology_prompt_history",
        "methodology_exemplars",
        "iteration_index",
    }.issubset(request_fields)

    assert is_dataclass(ProposalCandidate)
    output_fields = {field.name for field in fields(ProposalCandidate)}
    assert "design" in output_fields


def test_runtime_separates_algorithm_iterations_from_stage2_iterations() -> None:
    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            algorithm_iterations=2,
            candidate_budget_per_iteration=1,
            stage2_max_iterations=3,
        ),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert result.status == "complete"
    assert len(stage2_runner.requests) == 2
    assert [request.stage2_max_iterations for request in stage2_runner.requests] == [
        3,
        3,
    ]
    assert [request.iteration_index for request in stage2_runner.requests] == [1, 2]


def test_runtime_records_bounded_single_candidate_status_when_budget_is_one() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(candidate_budget_per_iteration=1),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=_RecordingStage2Runner(),
    )

    assert result.candidate_budget_status == "bounded_single_candidate"
    assert result.diagnostics["candidate_budget_per_iteration"] == 1


def test_runtime_rejects_or_honors_candidate_budget_above_one_without_silent_downcast() -> (
    None
):
    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(candidate_budget_per_iteration=5),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert result.candidate_budget_status == "unsupported_candidate_budget"
    assert result.diagnostics["requested_candidate_budget"] == 5
    assert proposal_runner.requests == []
    assert stage2_runner.requests == []


def test_runtime_passes_h_t_to_next_upper_level_proposal_surface() -> None:
    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert result.status == "complete"
    second_request = proposal_runner.requests[1]
    assert second_request.methodology_prompt_history["iteration_index"] == 1
    assert second_request.methodology_prompt_history["archive_member_count"] == 1
    assert second_request.methodology_exemplars["members"]


def test_runtime_merges_frontier_and_builds_next_redesign_context() -> None:
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=stage2_runner,
    )

    assert result.archive_state.member_count == 2
    second_context = stage2_runner.requests[1].redesign_context
    assert second_context["methodology_archive"]["member_count"] == 1
    assert second_context["methodology_exemplars"]["members"]
    assert second_context["methodology_prompt_history"]["iteration_index"] == 1


def test_runtime_passes_top_k_context_to_later_stage2_redesign() -> None:
    stage2_runner = _RecordingStage2Runner()

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2, exemplar_top_k=1),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=stage2_runner,
    )

    second_context = stage2_runner.requests[1].redesign_context
    assert second_context["methodology_exemplars"]["top_k"] == 1
    assert second_context["methodology_exemplars"]["members"][0]["candidate_index"] == 1


def test_runtime_does_not_mark_prompt_history_consumed_without_runner_ack() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=_RecordingStage2Runner(),
    )

    second_record = result.iterations[1]
    assert second_record.prompt_history_input_hash
    assert second_record.redesign_context_input_hash
    assert second_record.proposal_consumed_prompt_history_hash is None
    assert second_record.stage2_consumed_redesign_context_hash is None
    assert second_record.prompt_history_consumed is False


def test_runtime_records_proposal_prompt_history_ack_hash() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_AckingProposalRunner(),
        stage2_runner=_RecordingStage2Runner(),
    )

    second_record = result.iterations[1]
    assert second_record.prompt_history_consumed is True
    assert (
        second_record.proposal_consumed_prompt_history_hash
        == second_record.prompt_history_input_hash
    )


def test_runtime_records_stage2_redesign_context_ack_hash() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=_AckingStage2Runner(),
    )

    second_record = result.iterations[1]
    assert second_record.prompt_history_consumed is True
    assert (
        second_record.stage2_consumed_redesign_context_hash
        == second_record.redesign_context_input_hash
    )
