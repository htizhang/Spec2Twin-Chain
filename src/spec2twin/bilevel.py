"""Literal T-by-N bi-level loop and its complete run record."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields
from functools import partial
from typing import cast

from spec2twin.archive import (
    ArchiveMember,
    FeedbackVisibility,
    ProposalSummary,
    build_feedback,
    merge_archive,
    utility_scores,
)
from spec2twin.llm import Usage
from spec2twin.nsga2 import Candidate, NSGA2Settings, optimize
from spec2twin.proposers import ProposalCall, Proposer
from spec2twin.tasks.interface import (
    JsonValue,
    Task,
    TaskEvaluation,
)

_CONFIG_KEYS = frozenset(
    {
        "request",
        "iterations",
        "candidates_per_iteration",
        "feedback_visibility",
        "utility_weights",
        "feedback_top_k",
        "base_seed",
        "nsga2",
    }
)
_NSGA2_KEYS = frozenset(field.name for field in fields(NSGA2Settings))


@dataclass(frozen=True, slots=True)
class BilevelConfig:
    request: str
    iterations: int
    candidates_per_iteration: int
    feedback_visibility: tuple[FeedbackVisibility, ...]
    utility_weights: dict[str, float]
    feedback_top_k: int
    base_seed: int
    nsga2: NSGA2Settings

    @classmethod
    def from_mapping(
        cls,
        raw: Mapping[str, JsonValue],
        objective_names: Sequence[str],
    ) -> BilevelConfig:
        if set(raw) != _CONFIG_KEYS:
            raise ValueError("bi-level configuration keys do not match the contract")
        request = raw["request"]
        if not isinstance(request, str) or not request:
            raise ValueError("request must be a non-empty string")
        iterations = _positive_integer(raw["iterations"], "iterations")
        count = _positive_integer(
            raw["candidates_per_iteration"],
            "candidates_per_iteration",
        )
        visibility = raw["feedback_visibility"]
        if (
            not isinstance(visibility, list)
            or len(visibility) != iterations
            or any(item not in ("none", "score_only", "full") for item in visibility)
        ):
            raise ValueError(
                "feedback_visibility must have one valid entry per iteration"
            )
        raw_weights = raw["utility_weights"]
        if not isinstance(raw_weights, dict) or set(raw_weights) != set(
            objective_names
        ):
            raise ValueError("utility_weights must match the task objectives")
        weights: dict[str, float] = {}
        for name, value in raw_weights.items():
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or float(value) < 0.0
            ):
                raise ValueError(
                    f"utility weight {name} must be finite and nonnegative"
                )
            weights[name] = float(value)
        top_k = _positive_integer(raw["feedback_top_k"], "feedback_top_k")
        base_seed = raw["base_seed"]
        if isinstance(base_seed, bool) or not isinstance(base_seed, int):
            raise ValueError("base_seed must be an integer")
        raw_nsga2 = raw["nsga2"]
        if not isinstance(raw_nsga2, dict) or set(raw_nsga2) != _NSGA2_KEYS:
            raise ValueError("nsga2 keys do not match NSGA2Settings")
        settings = NSGA2Settings(**raw_nsga2)
        return cls(
            request=request,
            iterations=iterations,
            candidates_per_iteration=count,
            feedback_visibility=tuple(
                cast(FeedbackVisibility, item) for item in visibility
            ),
            utility_weights=weights,
            feedback_top_k=top_k,
            base_seed=base_seed,
            nsga2=settings,
        )


@dataclass(frozen=True, slots=True)
class CallRecord:
    iteration: int
    usage: Usage | None
    error: str | None
    seconds: float
    llm_call: bool


@dataclass(frozen=True, slots=True)
class ProposalRecord:
    iteration: int
    proposal: int
    raw_candidate: JsonValue
    rejection: str | None
    status: str
    violations: tuple[str, ...]
    nsga2_seed: int | None
    evaluation_count: int
    stop_reason: str | None
    frontier: tuple[ArchiveMember, ...]


@dataclass(frozen=True, slots=True)
class Selection:
    member: ArchiveMember
    utility: float


@dataclass(frozen=True, slots=True)
class RunTotals:
    proposals: int
    valid: int
    invalid: int
    failed_calls: int
    llm_calls: int
    input_tokens: int | None
    output_tokens: int | None
    lower_level_evaluations: int
    wall_seconds: float


@dataclass(frozen=True, slots=True)
class RunRecord:
    configuration: BilevelConfig
    proposals: tuple[ProposalRecord, ...]
    calls: tuple[CallRecord, ...]
    archive: tuple[ArchiveMember, ...]
    status: str
    selection: Selection | None
    totals: RunTotals


def _positive_integer(value: JsonValue, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _failed_proposals(
    iteration: int,
    count: int,
    error: str,
) -> list[ProposalRecord]:
    return [
        ProposalRecord(
            iteration=iteration,
            proposal=index,
            raw_candidate=None,
            rejection=error,
            status="failed",
            violations=(error,),
            nsga2_seed=None,
            evaluation_count=0,
            stop_reason=None,
            frontier=(),
        )
        for index in range(1, count + 1)
    ]


def _token_totals(
    calls: Sequence[CallRecord],
) -> tuple[int | None, int | None]:
    llm_calls = [call for call in calls if call.llm_call]
    if not llm_calls:
        return 0, 0
    if any(call.usage is None for call in llm_calls):
        return None, None
    return (
        sum(call.usage.input_tokens for call in llm_calls if call.usage is not None),
        sum(call.usage.output_tokens for call in llm_calls if call.usage is not None),
    )


def _archive_member(
    candidate: Candidate,
    *,
    iteration: int,
    proposal: int,
    architecture: dict[str, JsonValue],
) -> ArchiveMember:
    evaluation = cast(TaskEvaluation, candidate.evaluation)
    return ArchiveMember(
        iteration=iteration,
        proposal=proposal,
        architecture=cast(dict[str, object], architecture),
        theta=dict(candidate.parameters),
        objectives=dict(evaluation.objectives),
        violations=tuple(evaluation.violations),
        diagnostics=cast(dict[str, object], dict(evaluation.diagnostics)),
    )


def run_bilevel(
    task: Task,
    proposer: Proposer,
    configuration: Mapping[str, JsonValue],
) -> RunRecord:
    """Run Algorithm 1 with one N-candidate proposer call per iteration.

    A proposal's representative point is the member of its frontier with the
    highest U_R after min-max normalization within that frontier.
    """

    started = time.perf_counter()
    objective_names = tuple(task.objective_names)
    config = BilevelConfig.from_mapping(configuration, objective_names)
    archive: tuple[ArchiveMember, ...] = ()
    summaries: list[ProposalSummary] = []
    proposals: list[ProposalRecord] = []
    calls: list[CallRecord] = []
    # A task whose space changes during the run offers at_iteration(i), the task
    # that gives the space description, candidate checks and evaluation of i.
    at_iteration = getattr(task, "at_iteration", None)

    for iteration in range(1, config.iterations + 1):
        current: Task = task if at_iteration is None else at_iteration(iteration)
        feedback = build_feedback(
            config.feedback_visibility[iteration - 1],
            summaries,
            archive,
            objective_names,
            config.utility_weights,
            top_k=config.feedback_top_k,
        )
        call: ProposalCall = proposer.propose(
            iteration=iteration,
            count=config.candidates_per_iteration,
            request=config.request,
            space_description=current.space_description,
            feedback=cast(Mapping[str, JsonValue] | None, feedback),
        )
        call_error = call.error
        if (
            call_error is None
            and len(call.candidates) != config.candidates_per_iteration
        ):
            call_error = (
                f"proposer returned {len(call.candidates)} candidates; "
                f"expected {config.candidates_per_iteration}"
            )
        calls.append(
            CallRecord(
                iteration=iteration,
                usage=call.usage,
                error=call_error,
                seconds=call.seconds,
                llm_call=call.llm_call,
            )
        )
        if call_error is not None:
            failed = _failed_proposals(
                iteration,
                config.candidates_per_iteration,
                call_error,
            )
            proposals.extend(failed)
            summaries.extend(
                ProposalSummary(
                    iteration=item.iteration,
                    proposal=item.proposal,
                    architecture=None,
                    status=item.status,
                    best_objectives=None,
                    violations=item.violations,
                )
                for item in failed
            )
            continue

        for index, raw_candidate in enumerate(call.candidates, start=1):
            architecture, violations = current.parse(raw_candidate)
            if violations or architecture is None:
                measured = violations or ("task parser returned no architecture",)
                record = ProposalRecord(
                    iteration=iteration,
                    proposal=index,
                    raw_candidate=raw_candidate,
                    rejection="invalid proposal",
                    status="invalid",
                    violations=measured,
                    nsga2_seed=None,
                    evaluation_count=0,
                    stop_reason=None,
                    frontier=(),
                )
                proposals.append(record)
                summaries.append(
                    ProposalSummary(
                        iteration=iteration,
                        proposal=index,
                        architecture=(
                            cast(dict[str, object], dict(raw_candidate))
                            if isinstance(raw_candidate, dict)
                            else None
                        ),
                        status="invalid",
                        best_objectives=None,
                        violations=measured,
                    )
                )
                continue

            seed = (
                config.base_seed
                + (iteration - 1) * config.candidates_per_iteration
                + (index - 1)
            )
            architecture_record = current.architecture_record(architecture)
            result = optimize(
                current.variables(architecture),
                objective_names,
                partial(current.evaluate, architecture),
                config.nsga2,
                seed=seed,
            )
            all_members = tuple(
                _archive_member(
                    candidate,
                    iteration=iteration,
                    proposal=index,
                    architecture=architecture_record,
                )
                for candidate in result.evaluations
            )
            frontier = tuple(
                _archive_member(
                    candidate,
                    iteration=iteration,
                    proposal=index,
                    architecture=architecture_record,
                )
                for candidate in result.frontier
            )
            archive = merge_archive(archive, frontier, objective_names)
            if frontier:
                frontier_scores = utility_scores(
                    frontier,
                    objective_names,
                    config.utility_weights,
                )
                representative = max(
                    range(len(frontier)),
                    key=lambda position: frontier_scores[position],
                )
                best_objectives = dict(frontier[representative].objectives)
                status = "evaluated"
                proposal_violations: tuple[str, ...] = ()
            else:
                best_objectives = None
                status = "no_feasible_point"
                proposal_violations = tuple(
                    dict.fromkeys(
                        violation
                        for item in all_members
                        for violation in item.violations
                    )
                )
            proposals.append(
                ProposalRecord(
                    iteration=iteration,
                    proposal=index,
                    raw_candidate=raw_candidate,
                    rejection=None,
                    status=status,
                    violations=proposal_violations,
                    nsga2_seed=seed,
                    evaluation_count=len(result.evaluations),
                    stop_reason=result.stop_reason,
                    frontier=frontier,
                )
            )
            summaries.append(
                ProposalSummary(
                    iteration=iteration,
                    proposal=index,
                    architecture=cast(dict[str, object], architecture_record),
                    status=status,
                    best_objectives=best_objectives,
                    violations=proposal_violations,
                )
            )

    archive_scores = utility_scores(
        archive,
        objective_names,
        config.utility_weights,
    )
    if archive:
        selected_index = max(
            range(len(archive)),
            key=lambda position: archive_scores[position],
        )
        status = "selected"
        selection = Selection(archive[selected_index], archive_scores[selected_index])
    else:
        status = "no_feasible_point"
        selection = None
    input_tokens, output_tokens = _token_totals(calls)
    totals = RunTotals(
        proposals=config.iterations * config.candidates_per_iteration,
        valid=sum(
            item.status in ("evaluated", "no_feasible_point") for item in proposals
        ),
        invalid=sum(item.status == "invalid" for item in proposals),
        failed_calls=sum(call.error is not None for call in calls),
        llm_calls=sum(call.llm_call for call in calls),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        lower_level_evaluations=sum(item.evaluation_count for item in proposals),
        wall_seconds=time.perf_counter() - started,
    )
    return RunRecord(
        configuration=config,
        proposals=tuple(proposals),
        calls=tuple(calls),
        archive=archive,
        status=status,
        selection=selection,
        totals=totals,
    )


__all__ = [
    "BilevelConfig",
    "CallRecord",
    "ProposalRecord",
    "RunRecord",
    "RunTotals",
    "Selection",
    "run_bilevel",
]
