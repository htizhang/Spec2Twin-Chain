from __future__ import annotations

from dt_builder_backend.methodology.runtime import (
    MethodologyRuntimeConfig,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    run_methodology_runtime,
)


class _ProposalRunner:
    def __init__(self) -> None:
        self.requests: list[ProposalRequest] = []

    def __call__(self, request: ProposalRequest) -> ProposalResult:
        self.requests.append(request)
        return ProposalResult(
            candidates=(
                ProposalCandidate(
                    design={
                        "skeleton_id": "skeleton",
                        "compiled_package_hash": "hash",
                        "chain_profile": "evm_pow",
                        "enabled_modules": ["consensus"],
                        "evaluation_contract": {
                            "primary_progress_metric": "fit",
                            "primary_progress_direction": "max",
                        },
                    },
                    metadata={"candidate_dir": "candidate"},
                ),
            )
        )


class _StaticStage2Runner:
    def __init__(
        self, *, frontier: list[dict] | None = None, fail: bool = False
    ) -> None:
        self.frontier = list(frontier or [])
        self.fail = fail

    def __call__(self, request):  # noqa: ANN001
        if self.fail:
            raise RuntimeError("stage2 boom")
        return MethodologyStage2Result(frontier=self.frontier)


class _AdvancingStage2Runner:
    def __call__(self, request):  # noqa: ANN001
        return MethodologyStage2Result(
            frontier=[
                {
                    "configuration": {"iteration": request.iteration_index},
                    "objectives": {"fit": float(request.iteration_index)},
                    "constraints_satisfied": True,
                    "constraint_ratio": 1.0,
                    "score_evaluation": {
                        "objective_weights": {"fit": 1.0},
                        "objective_directions": {"fit": "max"},
                        "primary_progress_metric": "fit",
                        "primary_progress_direction": "max",
                        "primary_progress_value": float(request.iteration_index),
                    },
                }
            ]
        )


def test_multi_iteration_runtime_marks_incomplete_when_archive_never_advances() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_ProposalRunner(),
        stage2_runner=_StaticStage2Runner(frontier=[]),
    )

    assert result.status == "methodology_incomplete"
    assert (
        result.diagnostics["incomplete_reason"]
        == "no_algorithm2_progress_after_first_iteration"
    )


def test_single_iteration_runtime_allows_no_redesign_context() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=1),
        proposal_runner=_ProposalRunner(),
        stage2_runner=_StaticStage2Runner(frontier=[]),
    )

    assert result.status == "complete"


def test_multi_iteration_runtime_reports_complete_when_archive_and_redesign_context_advance() -> (
    None
):
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=2),
        proposal_runner=_ProposalRunner(),
        stage2_runner=_AdvancingStage2Runner(),
    )

    assert result.status == "complete"
    assert result.archive_state.member_count == 1


def test_runtime_reports_stage_failed_on_runner_exception() -> None:
    result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(algorithm_iterations=1),
        proposal_runner=_ProposalRunner(),
        stage2_runner=_StaticStage2Runner(fail=True),
    )

    assert result.status == "stage_failed"
    assert "stage2 boom" in result.diagnostics["error"]
