from __future__ import annotations

from collections.abc import Mapping

from spec2twin.bilevel import run_bilevel
from spec2twin.codex import CodexUsage
from spec2twin.nsga2 import RealVariable
from spec2twin.proposers import ExpertProposer, ProposalCall
from spec2twin.tasks.interface import TaskEvaluation


class _Task:
    objective_names = ("left", "right")
    space_description = {
        "families": ["valid", "invalid", "guardrail"],
        "experiment_ranges": {"x": [0.0, 1.0]},
    }
    candidate_schema = {"type": "object"}

    def finite_space(self) -> tuple[dict[str, object], ...]:
        return (
            {"family": "valid"},
            {"family": "guardrail"},
        )

    def parse(
        self,
        raw: object,
    ) -> tuple[dict[str, object] | None, tuple[str, ...]]:
        if not isinstance(raw, Mapping) or raw.get("family") == "invalid":
            return None, ("invalid architecture",)
        return dict(raw), ()

    def variables(
        self,
        architecture: Mapping[str, object],
    ) -> tuple[RealVariable, ...]:
        del architecture
        return (RealVariable("x", 0.0, 1.0),)

    def architecture_record(
        self,
        architecture: Mapping[str, object],
    ) -> dict[str, object]:
        return dict(architecture)

    def evaluate(
        self,
        architecture: Mapping[str, object],
        theta: Mapping[str, float | int | str],
    ) -> TaskEvaluation:
        value = float(theta["x"])
        violations = (
            ("measured guardrail violation",)
            if architecture["family"] == "guardrail"
            else ()
        )
        return TaskEvaluation(
            objectives={"left": value, "right": 1.0 - value},
            violations=violations,
            diagnostics={"measured": value},
        )


def _configuration(
    *,
    iterations: int,
    candidates: int,
    feedback: list[str],
) -> dict[str, object]:
    return {
        "request": "find a tradeoff",
        "iterations": iterations,
        "candidates_per_iteration": candidates,
        "feedback_visibility": feedback,
        "utility_weights": {"left": 0.5, "right": 0.5},
        "feedback_top_k": 2,
        "base_seed": 41,
        "nsga2": {
            "population_size": 2,
            "max_generations": 1,
            "max_evaluations": 2,
            "plateau_patience": 2,
            "minimum_improvement": 0.0,
            "crossover_probability": 0.9,
            "mutation_probability": "one_over_dimension",
            "categorical_mutation_probability": "one_over_dimension",
            "crossover_eta": 20.0,
            "mutation_eta": 20.0,
        },
    }


def test_algorithm_accounts_for_every_proposal_and_merges_each_frontier() -> None:
    proposer = ExpertProposer(
        (
            ({"family": "valid"}, {"family": "invalid"}),
            ({"family": "valid"}, {"family": "valid"}),
        )
    )

    record = run_bilevel(
        _Task(),
        proposer,
        _configuration(
            iterations=2,
            candidates=2,
            feedback=["none", "score_only"],
        ),
    )

    assert record.totals.proposals == 4
    assert record.totals.valid == 3
    assert record.totals.invalid == 1
    assert record.totals.lower_level_evaluations == 6
    frontier_members = [
        member for proposal in record.proposals for member in proposal.frontier
    ]
    unique_designs = {
        (
            str(member.architecture),
            tuple(sorted(member.theta.items())),
        )
        for member in frontier_members
    }
    assert len(record.archive) == len(unique_designs)
    assert [proposal.nsga2_seed for proposal in record.proposals] == [
        41,
        None,
        43,
        44,
    ]
    invalid = record.proposals[1]
    assert invalid.evaluation_count == 0
    assert invalid.frontier == ()
    assert record.totals.llm_calls == 0
    assert record.totals.input_tokens == 0
    assert record.totals.output_tokens == 0


class _CapturingProposer:
    def __init__(self) -> None:
        self.feedback: list[Mapping[str, object] | None] = []

    def propose(self, **arguments: object) -> ProposalCall:
        feedback = arguments["feedback"]
        assert feedback is None or isinstance(feedback, Mapping)
        self.feedback.append(feedback)
        return ProposalCall(
            candidates=({"family": "valid"},),
            usage=None,
            error=None,
            seconds=0.01,
            llm_call=False,
        )


def test_runner_passes_none_score_only_and_full_feedback_views() -> None:
    proposer = _CapturingProposer()

    run_bilevel(
        _Task(),
        proposer,
        _configuration(
            iterations=3,
            candidates=1,
            feedback=["none", "score_only", "full"],
        ),
    )

    assert proposer.feedback[0] is None
    assert set(proposer.feedback[1]) == {"proposals"}
    assert set(proposer.feedback[2]) == {
        "proposals",
        "archive",
        "best_diagnostics",
    }


def test_no_feasible_point_records_measured_violations_without_selection() -> None:
    record = run_bilevel(
        _Task(),
        ExpertProposer((({"family": "guardrail"},),)),
        _configuration(iterations=1, candidates=1, feedback=["none"]),
    )

    assert record.status == "no_feasible_point"
    assert record.selection is None
    assert record.archive == ()
    assert record.proposals[0].status == "no_feasible_point"
    assert record.proposals[0].violations == ("measured guardrail violation",)


class _FailedLlmProposer:
    def propose(self, **arguments: object) -> ProposalCall:
        del arguments
        return ProposalCall(
            candidates=(),
            usage=CodexUsage(12, 4),
            error="failed call",
            seconds=0.25,
            llm_call=True,
        )


def test_failed_call_creates_n_failed_proposals_and_keeps_ledger_identity() -> None:
    record = run_bilevel(
        _Task(),
        _FailedLlmProposer(),
        _configuration(iterations=1, candidates=2, feedback=["none"]),
    )

    assert len(record.calls) == 1
    assert len(record.proposals) == record.totals.proposals == 2
    assert all(proposal.status == "failed" for proposal in record.proposals)
    assert record.totals.failed_calls == 1
    assert record.totals.llm_calls == 1
    assert record.totals.input_tokens == 12
    assert record.totals.output_tokens == 4
    assert record.totals.lower_level_evaluations == 0
