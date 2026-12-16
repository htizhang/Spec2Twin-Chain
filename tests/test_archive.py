from __future__ import annotations

from spec2twin.archive import (
    ArchiveMember,
    ProposalSummary,
    build_feedback,
    merge_archive,
    utility_scores,
)


def _member(
    iteration: int,
    proposal: int,
    name: str,
    fit: float,
    cost: float,
    *,
    violations: tuple[str, ...] = (),
) -> ArchiveMember:
    return ArchiveMember(
        iteration=iteration,
        proposal=proposal,
        architecture={"family": name},
        theta={"rate": float(proposal)},
        objectives={"fit": fit, "cost": cost, "constant": 3.0},
        violations=violations,
        diagnostics={"fit_relative_error": fit / 10.0},
    )


def test_merge_keeps_the_nondominated_proposal_frontier_in_stable_order() -> None:
    first = _member(1, 1, "first", 2.0, 8.0)
    second = _member(1, 2, "second", 4.0, 4.0)
    dominated = _member(2, 1, "dominated", 6.0, 6.0)
    infeasible = _member(
        2,
        2,
        "infeasible",
        0.0,
        0.0,
        violations=("guardrail",),
    )

    archive = merge_archive(
        (),
        (first, second, dominated, infeasible),
        ("fit", "cost", "constant"),
    )

    assert archive == (first, second)


def test_merge_does_not_duplicate_an_identical_architecture_and_theta() -> None:
    first = _member(1, 1, "first", 2.0, 8.0)
    duplicate = ArchiveMember(
        iteration=2,
        proposal=1,
        architecture=dict(first.architecture),
        theta=dict(first.theta),
        objectives=dict(first.objectives),
        violations=(),
        diagnostics={"other": True},
    )

    assert merge_archive(
        (first,),
        (duplicate,),
        ("fit", "cost", "constant"),
    ) == (first,)


def test_merge_keeps_every_tied_point_and_drops_a_dominated_tie_group() -> None:
    tied = tuple(_member(1, index, "tied", 2.0, 4.0) for index in range(1, 4))
    worse = tuple(_member(2, index, "worse", 2.0, 5.0) for index in range(1, 3))
    other = _member(2, 3, "other", 1.0, 9.0)

    archive = merge_archive(
        worse[:1],
        (*tied, *worse[1:], other),
        ("fit", "cost", "constant"),
    )

    assert archive == (*tied, other)


def test_utility_is_weighted_min_max_normalization_for_minimized_objectives() -> None:
    first = _member(1, 1, "first", 2.0, 8.0)
    second = _member(1, 2, "second", 4.0, 4.0)

    scores = utility_scores(
        (first, second),
        ("fit", "cost", "constant"),
        {"fit": 0.75, "cost": 0.20, "constant": 0.05},
    )

    assert scores == (0.75, 0.20)


def test_feedback_views_expose_only_the_requested_history() -> None:
    first = _member(1, 1, "first", 2.0, 8.0)
    second = _member(1, 2, "second", 4.0, 4.0)
    summaries = (
        ProposalSummary(
            iteration=1,
            proposal=1,
            architecture={"family": "first"},
            status="evaluated",
            best_objectives=first.objectives,
            violations=(),
        ),
        ProposalSummary(
            iteration=1,
            proposal=2,
            architecture={"family": "invalid"},
            status="invalid",
            best_objectives=None,
            violations=("unknown_module",),
        ),
    )
    weights = {"fit": 0.75, "cost": 0.20, "constant": 0.05}

    assert (
        build_feedback(
            "none",
            summaries,
            (first, second),
            ("fit", "cost", "constant"),
            weights,
            top_k=1,
        )
        is None
    )
    assert build_feedback(
        "score_only",
        summaries,
        (first, second),
        ("fit", "cost", "constant"),
        weights,
        top_k=1,
    ) == {
        "proposals": [
            {
                "iteration": 1,
                "proposal": 1,
                "architecture": {"family": "first"},
                "status": "evaluated",
                "best_objectives": {
                    "fit": 2.0,
                    "cost": 8.0,
                    "constant": 3.0,
                },
            },
            {
                "iteration": 1,
                "proposal": 2,
                "architecture": {"family": "invalid"},
                "status": "invalid",
                "violations": ["unknown_module"],
            },
        ]
    }
    assert build_feedback(
        "full",
        summaries,
        (first, second),
        ("fit", "cost", "constant"),
        weights,
        top_k=1,
    ) == {
        "proposals": [
            {
                "iteration": 1,
                "proposal": 1,
                "architecture": {"family": "first"},
                "status": "evaluated",
                "best_objectives": {
                    "fit": 2.0,
                    "cost": 8.0,
                    "constant": 3.0,
                },
            },
            {
                "iteration": 1,
                "proposal": 2,
                "architecture": {"family": "invalid"},
                "status": "invalid",
                "violations": ["unknown_module"],
            },
        ],
        "archive": [
            {
                "iteration": 1,
                "proposal": 1,
                "architecture": {"family": "first"},
                "theta": {"rate": 1.0},
                "objectives": {
                    "fit": 2.0,
                    "cost": 8.0,
                    "constant": 3.0,
                },
                "utility": 0.75,
            }
        ],
        "best_diagnostics": {"fit_relative_error": 0.2},
    }
