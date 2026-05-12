from __future__ import annotations

from dataclasses import fields, is_dataclass
from typing import Any

from dt_builder_backend.methodology.runtime import (
    MethodologyRuntimeConfig,
    MethodologyRuntimeInputs,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    Stage2Request,
    run_methodology_runtime,
)
from dt_builder_backend.methodology.parameter_surface import (
    sanitize_parameter_surface_discovery_report,
)
from dt_builder_backend.packages.contracts import CompiledPackage, SkeletonPackage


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
            consumed_prompt_history_hash=request.methodology_prompt_history_hash,
        )


class _AckingStage2Runner(_RecordingStage2Runner):
    def __call__(self, request):  # noqa: ANN001
        base = super().__call__(request)
        return MethodologyStage2Result(
            frontier=base.frontier,
            consumed_methodology_feedback_context_hash=request.methodology_feedback_context_hash,
        )


class _FeedbackStage2Runner(_RecordingStage2Runner):
    def __call__(self, request):  # noqa: ANN001
        base = super().__call__(request)
        return MethodologyStage2Result(
            frontier=base.frontier,
            feedback={
                "kpi_residuals": {"block_time_avg": {"direction": "too_low"}},
                "architecture_revision_hints": [
                    "revise the timing mechanism exposed by the skeleton"
                ],
            },
        )


class _SurfaceChangingProposalRunner:
    def __init__(self) -> None:
        self.requests: list[ProposalRequest] = []

    def __call__(self, request: ProposalRequest) -> ProposalResult:
        self.requests.append(request)
        low = float(request.iteration_index)
        high = low + 1.0
        return ProposalResult(
            candidates=(
                ProposalCandidate(
                    design={
                        "skeleton_id": "surface-search",
                        "compiled_package_hash": f"surface-{request.iteration_index}",
                        "chain_profile": "evm_pow",
                        "enabled_modules": ["consensus", "execution"],
                        "parameter_bounds": {"block_interval_sec": [low, high]},
                        "discrete_choices": [
                            {
                                "component": "consensus",
                                "parameter": "consensus_technique",
                                "options": ["pow"],
                            }
                        ],
                        "objectives": {"fit": 1.0},
                        "evaluation_contract": {
                            "primary_progress_metric": "fit",
                            "primary_progress_direction": "max",
                        },
                    },
                    metadata={"candidate_dir": f"surface_{request.iteration_index}"},
                ),
            ),
            consumed_prompt_history_hash=request.methodology_prompt_history_hash,
        )


class _ExplicitSurfaceProjectionProposalRunner:
    def __init__(self) -> None:
        self.requests: list[ProposalRequest] = []

    def __call__(self, request: ProposalRequest) -> ProposalResult:
        self.requests.append(request)
        stale_skeleton = {
            "skeleton_id": "runtime_surface_projection",
            "compiled_package_hash": "stale_hash",
            "chain_profile": "evm_pow",
            "enabled_modules": ["consensus", "execution"],
            "parameter_bounds": {"block_interval_sec": [1.0, 2.0]},
            "evaluation_contract": {
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
            },
        }
        admitted_surface = {
            "parameter_bounds": {
                "block_interval_sec": [10.0, 20.0],
                "network_latency_ms": [1000.0, 3000.0],
            }
        }
        return ProposalResult(
            candidates=(
                ProposalCandidate(
                    design=stale_skeleton,
                    authored_package=SkeletonPackage(
                        artifact_kind="skeleton_package",
                        skeleton_contract=dict(stale_skeleton),
                    ),
                    compiled_package=CompiledPackage(
                        artifact_kind="compiled_package",
                        skeleton_contract=dict(stale_skeleton),
                    ),
                    metadata={
                        "candidate_dir": "surface_projection",
                        "candidate_parameter_surface": admitted_surface,
                    },
                ),
            ),
            consumed_prompt_history_hash=request.methodology_prompt_history_hash,
        )


def test_proposal_runner_contract_is_typed_and_carries_h_t() -> None:
    assert is_dataclass(ProposalRequest)
    request_fields = {field.name for field in fields(ProposalRequest)}
    assert {
        "methodology_prompt_history",
        "methodology_prompt_history_hash",
        "methodology_exemplars",
        "iteration_index",
    }.issubset(request_fields)

    assert is_dataclass(ProposalCandidate)
    output_fields = {field.name for field in fields(ProposalCandidate)}
    assert "design" in output_fields

    assert is_dataclass(Stage2Request)
    stage2_request_fields = {field.name for field in fields(Stage2Request)}
    assert {
        "methodology_feedback_context",
        "methodology_feedback_context_hash",
        "lower_level_max_iterations",
    }.issubset(stage2_request_fields)
    assert "redesign_context" not in stage2_request_fields
    assert "stage2_max_iterations" not in stage2_request_fields

    assert is_dataclass(MethodologyStage2Result)
    stage2_result_fields = {field.name for field in fields(MethodologyStage2Result)}
    assert "feedback" in stage2_result_fields


def test_request_dataclasses_preserve_previous_keyword_construction_without_hashes() -> (
    None
):
    proposal_request = ProposalRequest(
        iteration_index=1,
        request_inputs=MethodologyRuntimeInputs(),
        methodology_prompt_history={},
        methodology_exemplars={},
        candidate_budget=1,
    )
    stage2_request = Stage2Request(
        iteration_index=1,
        candidate_index=1,
        candidate=_candidate(1),
        lower_level_max_iterations=1,
        seed=0,
        methodology_feedback_context={},
    )

    assert proposal_request.methodology_prompt_history_hash is None
    assert stage2_request.methodology_feedback_context_hash is None


def test_runtime_separates_algorithm_iterations_from_stage2_iterations() -> None:
    config_fields = {field.name for field in fields(MethodologyRuntimeConfig)}
    assert "lower_level_max_iterations" in config_fields
    assert "stage2_max_iterations" not in config_fields

    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            algorithm_iterations=2,
            candidate_budget_per_iteration=1,
            lower_level_max_iterations=3,
        ),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert result.status == "complete"
    assert len(stage2_runner.requests) == 2
    assert [
        request.lower_level_max_iterations for request in stage2_runner.requests
    ] == [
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


def test_runtime_merges_frontier_and_builds_next_methodology_feedback_context() -> None:
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=stage2_runner,
    )

    assert result.archive_state.member_count == 2
    second_context = stage2_runner.requests[1].methodology_feedback_context
    assert second_context["methodology_archive"]["member_count"] == 1
    assert second_context["methodology_exemplars"]["members"]
    assert second_context["methodology_prompt_history"]["iteration_index"] == 1


def test_runtime_builds_generic_stage2_feedback_for_next_prompt_history() -> None:
    proposal_runner = _RecordingProposalRunner()

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(),
    )

    feedback = proposal_runner.requests[1].methodology_prompt_history[
        "previous_feedback"
    ]
    assert feedback["source_iteration_index"] == 1
    assert feedback["frontier_member_count"] == 1
    assert feedback["best_member"]["primary_progress_metric"] == "fit"
    assert feedback["best_member"]["primary_progress_direction"] == "max"
    assert feedback["best_member"]["primary_progress_value"] == 0.6
    assert feedback["best_member"]["objective_values"] == {"fit": 0.6, "risk": 0.9}
    assert feedback["best_member"]["configuration_keys"] == ["block_interval_sec"]


def test_runtime_threads_stage2_runner_feedback_to_next_contexts() -> None:
    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _FeedbackStage2Runner()

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    prompt_feedback = proposal_runner.requests[1].methodology_prompt_history[
        "previous_feedback"
    ]
    redesign_feedback = stage2_runner.requests[1].methodology_feedback_context[
        "methodology_prompt_history"
    ]["previous_feedback"]
    assert prompt_feedback["runner_feedback"] == {
        "kpi_residuals": {"block_time_avg": {"direction": "too_low"}},
        "architecture_revision_hints": [
            "revise the timing mechanism exposed by the skeleton"
        ],
    }
    assert redesign_feedback == prompt_feedback


def test_runtime_promotes_candidate_parameter_surface_to_next_history() -> None:
    proposal_runner = _SurfaceChangingProposalRunner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(empty=True),
    )

    second_history = proposal_runner.requests[1].methodology_prompt_history
    assert second_history["candidate_parameter_surface"] == {
        "parameter_bounds": {"block_interval_sec": [1.0, 2.0]},
        "discrete_choices": [
            {
                "component": "consensus",
                "parameter": "consensus_technique",
                "options": ["pow"],
            }
        ],
        "objectives": {"fit": 1.0},
        "primary_progress_metric": "fit",
        "primary_progress_direction": "max",
        "enabled_modules": ["consensus", "execution"],
    }
    assert second_history["candidate_parameter_surface_hash"]
    assert (
        second_history["candidate_parameter_surface_hash"]
        == result.iterations[0].candidate_parameter_surface_hash
    )
    assert (
        result.iterations[0].candidate_parameter_surface_hash
        != result.iterations[1].candidate_parameter_surface_hash
    )
    assert result.status == "complete"


def test_runtime_projects_explicit_candidate_surface_into_stage2_candidate() -> None:
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=1),
        proposal_runner=_ExplicitSurfaceProjectionProposalRunner(),
        stage2_runner=stage2_runner,
    )

    request = stage2_runner.requests[0]
    bounds = request.candidate.design["parameter_bounds"]
    assert bounds["block_interval_sec"] == [10.0, 20.0]
    assert bounds["network_latency_ms"] == [1000.0, 3000.0]
    assert result.iterations[0].candidate_parameter_surface == {
        "parameter_bounds": {
            "block_interval_sec": [10.0, 20.0],
            "network_latency_ms": [1000.0, 3000.0],
        },
        "primary_progress_metric": "fit",
        "primary_progress_direction": "max",
        "enabled_modules": ["consensus", "execution"],
    }


def test_runtime_projects_explicit_candidate_surface_into_stage2_packages() -> None:
    stage2_runner = _RecordingStage2Runner()

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=1),
        proposal_runner=_ExplicitSurfaceProjectionProposalRunner(),
        stage2_runner=stage2_runner,
    )

    candidate = stage2_runner.requests[0].candidate
    authored_bounds = candidate.authored_package.skeleton_contract["parameter_bounds"]
    compiled_bounds = candidate.compiled_package.skeleton_contract["parameter_bounds"]
    assert authored_bounds["block_interval_sec"] == [10.0, 20.0]
    assert authored_bounds["network_latency_ms"] == [1000.0, 3000.0]
    assert compiled_bounds["block_interval_sec"] == [10.0, 20.0]
    assert compiled_bounds["network_latency_ms"] == [1000.0, 3000.0]
    assert candidate.metadata["runtime_admitted_parameter_surface"] == {
        "source": "candidate_parameter_surface",
        "parameter_count": 2,
        "parameters": ["block_interval_sec", "network_latency_ms"],
    }


def test_runtime_passes_top_k_context_to_later_lower_level_feedback_context() -> None:
    stage2_runner = _RecordingStage2Runner()

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2, exemplar_top_k=1),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=stage2_runner,
    )

    second_context = stage2_runner.requests[1].methodology_feedback_context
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
    assert second_record.methodology_feedback_context_input_hash
    assert second_record.proposal_consumed_prompt_history_hash is None
    assert second_record.stage2_consumed_methodology_feedback_context_hash is None
    assert second_record.prompt_history_consumed is False


def test_runtime_records_proposal_prompt_history_ack_hash() -> None:
    proposal_runner = _AckingProposalRunner()
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(),
    )

    second_record = result.iterations[1]
    assert second_record.prompt_history_consumed is True
    assert (
        second_record.proposal_consumed_prompt_history_hash
        == second_record.prompt_history_input_hash
    )
    assert (
        proposal_runner.requests[1].methodology_prompt_history_hash
        == second_record.prompt_history_input_hash
    )


def test_runtime_records_stage2_methodology_feedback_context_ack_hash() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_RecordingProposalRunner(),
        stage2_runner=_AckingStage2Runner(),
    )

    second_record = result.iterations[1]
    assert second_record.prompt_history_consumed is True
    assert (
        second_record.stage2_consumed_methodology_feedback_context_hash
        == second_record.methodology_feedback_context_input_hash
    )


def test_runtime_exposes_expected_ack_hashes_on_runner_requests() -> None:
    proposal_runner = _AckingProposalRunner()
    stage2_runner = _AckingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert proposal_runner.requests[0].methodology_prompt_history_hash is None
    assert proposal_runner.requests[1].methodology_prompt_history_hash
    assert stage2_runner.requests[0].methodology_feedback_context_hash is None
    assert stage2_runner.requests[1].methodology_feedback_context_hash
    assert (
        proposal_runner.requests[1].methodology_prompt_history_hash
        == result.iterations[1].prompt_history_input_hash
    )
    assert (
        stage2_runner.requests[1].methodology_feedback_context_hash
        == result.iterations[1].methodology_feedback_context_input_hash
    )


def test_runtime_normalizes_mapping_candidate_design_and_metadata() -> None:
    class MappingProposalRunner:
        def __call__(self, request: ProposalRequest) -> dict[str, Any]:
            return {
                "candidates": [
                    {
                        "design": dict(_candidate(7).design),
                        "metadata": {"candidate_dir": "from_mapping"},
                    }
                ]
            }

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=1),
        proposal_runner=MappingProposalRunner(),
        stage2_runner=_RecordingStage2Runner(),
    )

    member = result.archive_state.buckets[0].members[0]
    assert member.skeleton_id == "skeleton_7"
    assert member.candidate_dir == "from_mapping"


def test_runtime_rejects_structured_mapping_candidate_with_non_mapping_design() -> None:
    class MalformedProposalRunner:
        def __call__(self, request: ProposalRequest) -> dict[str, Any]:
            return {
                "candidates": [
                    {
                        "design": "not-a-mapping",
                        "metadata": {"candidate_dir": "malformed"},
                    }
                ]
            }

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=1),
        proposal_runner=MalformedProposalRunner(),
        stage2_runner=_RecordingStage2Runner(),
    )

    assert result.status == "stage_failed"
    assert "proposal_candidate_design_must_be_mapping" in result.diagnostics["error"]


def _discovery_report() -> dict[str, Any]:
    return {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "suggest",
        "selected_keys": ["congestion_queue_threshold"],
        "suggested_canonical_bounds": {"congestion_queue_threshold": [100.0, 5000.0]},
        "selected_for_guidance_bounds": {"congestion_queue_threshold": [100.0, 5000.0]},
        "package_scoped_candidates": {},
        "candidate_records": [],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 1, "package_scoped": 0},
        "warnings": [],
        "provenance_summary": {},
    }


class _DiscoveryAckProposalRunner(_RecordingProposalRunner):
    def __call__(self, request: ProposalRequest) -> ProposalResult:
        self.requests.append(request)
        return ProposalResult(
            candidates=(_candidate(request.iteration_index),),
            consumed_prompt_history_hash=request.methodology_prompt_history_hash,
            consumed_parameter_surface_discovery_hash=request.parameter_surface_discovery_hash,
        )


class _DiscoveryAckStage2Runner(_RecordingStage2Runner):
    def __call__(self, request):  # noqa: ANN001
        base = super().__call__(request)
        return MethodologyStage2Result(
            frontier=base.frontier,
            consumed_methodology_feedback_context_hash=request.methodology_feedback_context_hash,
            consumed_parameter_surface_discovery_hash=request.parameter_surface_discovery_hash,
        )


def test_runtime_normalizes_inputs_metadata_none_to_empty_mapping() -> None:
    proposal_runner = _RecordingProposalRunner()
    run_methodology_runtime(
        config=MethodologyRuntimeConfig(),
        inputs=MethodologyRuntimeInputs(metadata=None),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(),
    )

    assert proposal_runner.requests[0].request_inputs.metadata == {}


def test_runtime_off_ignores_preexisting_discovery_report_for_contexts() -> None:
    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(),
        inputs=MethodologyRuntimeInputs(
            metadata={"parameter_surface_discovery_report": _discovery_report()}
        ),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert (
        "parameter_surface_discovery"
        not in proposal_runner.requests[0].methodology_prompt_history
    )
    assert (
        "parameter_surface_discovery" not in stage2_runner.requests[0].methodology_feedback_context
    )
    assert result.diagnostics["ignored_parameter_surface_discovery_report"] is True
    assert "parameter_surface_discovery_hash" not in result.diagnostics


def test_runtime_audit_records_discovery_hash_without_prompt_or_stage2_context_exposure() -> (
    None
):
    proposal_runner = _RecordingProposalRunner()
    stage2_runner = _RecordingStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            parameter_surface_discovery_enabled=True,
            discovery_mode="audit",
        ),
        inputs=MethodologyRuntimeInputs(
            metadata={"parameter_surface_discovery_report": _discovery_report()}
        ),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    assert result.diagnostics["parameter_surface_discovery_hash"]
    assert result.diagnostics["parameter_surface_discovery_mode"] == "audit"
    assert (
        "parameter_surface_discovery"
        not in proposal_runner.requests[0].methodology_prompt_history
    )
    assert proposal_runner.requests[0].parameter_surface_discovery_hash is None
    assert (
        "parameter_surface_discovery" not in stage2_runner.requests[0].methodology_feedback_context
    )
    assert stage2_runner.requests[0].parameter_surface_discovery_hash is None
    proposal_metadata = proposal_runner.requests[0].request_inputs.metadata
    assert proposal_metadata is not None
    assert (
        "parameter_surface_discovery_report"
        not in proposal_metadata
    )
    assert "discovery_mode" not in proposal_metadata


def test_runtime_auto_discovers_package_scoped_capability_seed_for_suggest_mode() -> (
    None
):
    proposal_runner = _RecordingProposalRunner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            parameter_surface_discovery_enabled=True,
            discovery_mode="suggest",
        ),
        inputs=MethodologyRuntimeInputs(
            request_text=(
                "Optimize sender-side transaction inclusion probability with "
                "fee bidding, replacement policy, and fee-cost guardrails."
            ),
            requirements={
                "enabled_capabilities": ["inclusion_policy"],
                "scoring_intent": {
                    "primary_progress_metric": "inclusion_prob_final",
                    "objectives": ["fee_cost", "sender_policy_stability"],
                },
            },
        ),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(),
    )

    report = proposal_runner.requests[0].methodology_prompt_history[
        "parameter_surface_discovery"
    ]
    assert result.diagnostics["parameter_surface_discovery_selected_counts"] == {
        "canonical": 0,
        "package_scoped": 6,
    }
    assert set(report["package_scoped_candidates"]) == {
        "inclusion_base_fee_multiplier",
        "inclusion_urgency_threshold",
        "inclusion_retry_interval_ms",
        "inclusion_replacement_bump_pct",
        "inclusion_target_horizon_blocks",
        "inclusion_fee_cap_eth",
    }


def test_runtime_suggest_rejects_tampered_supplied_report_guidance() -> None:
    proposal_runner = _RecordingProposalRunner()
    report = _discovery_report()
    report["selected_keys"] = ["congestion_queue_threshold", "inclusion_fee_cap_eth"]
    report["selected_for_guidance_bounds"] = {
        "congestion_queue_threshold": [100.0, 5000.0],
        "inclusion_fee_cap_eth": [0.001, 1.0],
    }
    report["suggested_canonical_bounds"] = {
        "congestion_queue_threshold": [100.0, 5000.0],
        "inclusion_fee_cap_eth": [0.001, 1.0],
    }
    report["package_scoped_candidates"] = {
        "inclusion_fee_cap_eth": {"bounds": [0.001, 1.0]}
    }
    report["content_hash"] = "not-the-canonical-report-hash"

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            parameter_surface_discovery_enabled=True,
            discovery_mode="suggest",
        ),
        inputs=MethodologyRuntimeInputs(
            metadata={"parameter_surface_discovery_report": report}
        ),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(),
    )

    exposed = proposal_runner.requests[0].methodology_prompt_history[
        "parameter_surface_discovery"
    ]
    assert exposed["selected_for_guidance_bounds"] == {}
    assert exposed["suggested_canonical_bounds"] == {}
    assert exposed["integrity_status"] == "hash_mismatch"
    assert "provenance_summary" not in exposed
    assert "inclusion_fee_cap_eth" in exposed["package_scoped_candidates"]
    assert "inclusion_fee_cap_eth" not in exposed["selected_for_guidance_bounds"]


def test_runtime_suggest_exposes_discovery_to_iteration_one_and_records_consumption_hash() -> (
    None
):
    proposal_runner = _DiscoveryAckProposalRunner()
    stage2_runner = _DiscoveryAckStage2Runner()

    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            parameter_surface_discovery_enabled=True,
            discovery_mode="suggest",
        ),
        inputs=MethodologyRuntimeInputs(
            metadata={"parameter_surface_discovery_report": _discovery_report()}
        ),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )

    request = proposal_runner.requests[0]
    stage2_request = stage2_runner.requests[0]
    record = result.iterations[0]
    assert request.methodology_prompt_history["parameter_surface_discovery"][
        "selected_keys"
    ] == ["congestion_queue_threshold"]
    assert (
        stage2_request.methodology_feedback_context["parameter_surface_discovery"][
            "selected_counts"
        ]["canonical"]
        == 1
    )
    assert (
        request.parameter_surface_discovery_hash
        == result.diagnostics["parameter_surface_discovery_hash"]
    )
    assert (
        stage2_request.parameter_surface_discovery_hash
        == result.diagnostics["parameter_surface_discovery_hash"]
    )
    assert (
        record.parameter_surface_discovery_hash
        == result.diagnostics["parameter_surface_discovery_hash"]
    )
    assert (
        record.proposal_consumed_parameter_surface_discovery_hash
        == record.parameter_surface_discovery_hash
    )
    assert (
        record.stage2_consumed_parameter_surface_discovery_hash
        == record.parameter_surface_discovery_hash
    )


def test_stage2_request_candidate_surface_remains_compiled_design_bounds_in_suggest_mode() -> (
    None
):
    class CompiledSurfaceProposalRunner(_DiscoveryAckProposalRunner):
        def __call__(self, request: ProposalRequest) -> ProposalResult:
            self.requests.append(request)
            candidate = ProposalCandidate(
                design={
                    "skeleton_id": "compiled_surface",
                    "compiled_package_hash": "hash_compiled",
                    "chain_profile": "evm_pow",
                    "enabled_modules": ["execution"],
                    "parameter_bounds": {"block_interval_sec": [8.0, 20.0]},
                    "evaluation_contract": {
                        "primary_progress_metric": "fit",
                        "primary_progress_direction": "max",
                    },
                }
            )
            return ProposalResult(
                candidates=(candidate,),
                consumed_parameter_surface_discovery_hash=request.parameter_surface_discovery_hash,
            )

    stage2_runner = _DiscoveryAckStage2Runner()
    report = _discovery_report()
    report["package_scoped_candidates"] = {
        "not_a_real_parameter": {"bounds": [1.0, 2.0]}
    }
    report["selected_keys"] = ["block_interval_sec", "not_a_real_parameter"]

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            parameter_surface_discovery_enabled=True,
            discovery_mode="suggest",
        ),
        inputs=MethodologyRuntimeInputs(
            metadata={"parameter_surface_discovery_report": report}
        ),
        proposal_runner=CompiledSurfaceProposalRunner(),
        stage2_runner=stage2_runner,
    )

    assert set(stage2_runner.requests[0].candidate.design["parameter_bounds"]) == {
        "block_interval_sec"
    }
    assert (
        "not_a_real_parameter"
        not in stage2_runner.requests[0].candidate.design["parameter_bounds"]
    )


def test_runtime_threads_normalized_discovery_metadata_to_proposal_request() -> None:
    proposal_runner = _RecordingProposalRunner()
    report = _discovery_report()

    run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            parameter_surface_discovery_enabled=True,
            discovery_mode="suggest",
        ),
        inputs=MethodologyRuntimeInputs(
            metadata={"parameter_surface_discovery_report": report}
        ),
        proposal_runner=proposal_runner,
        stage2_runner=_RecordingStage2Runner(),
    )

    metadata = proposal_runner.requests[0].request_inputs.metadata
    assert metadata is not None
    sanitized_report = sanitize_parameter_surface_discovery_report(report)
    assert sanitized_report is not None
    sanitized_report.pop("provenance_summary", None)
    assert metadata["parameter_surface_discovery_enabled"] is True
    assert metadata["discovery_mode"] == "suggest"
    assert metadata["parameter_surface_discovery_report"] == sanitized_report
