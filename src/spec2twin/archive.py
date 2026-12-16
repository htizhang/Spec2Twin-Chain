"""Run-scoped Pareto archive, utility U_R, and feedback H_t."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from spec2twin.nsga2 import Value, dominates

FeedbackVisibility = Literal["none", "score_only", "full"]


@dataclass(frozen=True, slots=True)
class ArchiveMember:
    """One lower-level evaluation eligible for the global archive."""

    iteration: int
    proposal: int
    architecture: dict[str, object]
    theta: dict[str, Value]
    objectives: dict[str, float]
    violations: tuple[str, ...]
    diagnostics: dict[str, object]


@dataclass(frozen=True, slots=True)
class ProposalSummary:
    """The proposal-level information visible in later feedback."""

    iteration: int
    proposal: int
    architecture: dict[str, object] | None
    status: str
    best_objectives: dict[str, float] | None
    violations: tuple[str, ...]


def _validate_objectives(
    members: Sequence[ArchiveMember],
    objective_names: Sequence[str],
) -> None:
    expected = set(objective_names)
    if not objective_names or len(expected) != len(objective_names):
        raise ValueError("objective names must be unique and non-empty")
    for member in members:
        if set(member.objectives) != expected:
            raise ValueError("archive member objectives do not match the contract")
        if any(not math.isfinite(float(value)) for value in member.objectives.values()):
            raise ValueError("archive objectives must be finite")


def merge_archive(
    archive: Sequence[ArchiveMember],
    frontier: Sequence[ArchiveMember],
    objective_names: Sequence[str],
) -> tuple[ArchiveMember, ...]:
    """Apply Eq. 3.6 to one proposal frontier in stable input order."""

    unique: list[ArchiveMember] = []
    seen: set[object] = set()
    for member in (*archive, *frontier):
        if member.violations:
            continue
        key = (_hashable(member.architecture), _hashable(member.theta))
        if key in seen:
            continue
        seen.add(key)
        unique.append(member)
    pool = tuple(unique)
    _validate_objectives(pool, objective_names)
    # Every pool member is feasible and equal vectors never dominate each other, so
    # dominance is decided once per distinct objective vector; frontiers of tied
    # points would otherwise make this quadratic in the archive size.
    vectors = {_vector(member, objective_names): member for member in pool}
    kept = {
        vector
        for vector, member in vectors.items()
        if not any(
            dominates(other, member, objective_names) for other in vectors.values()
        )
    }
    return tuple(member for member in pool if _vector(member, objective_names) in kept)


def _hashable(value: object) -> object:
    """Return a hashable value with the same equality as a JSON-like value."""

    if isinstance(value, Mapping):
        return frozenset((key, _hashable(item)) for key, item in value.items())
    if isinstance(value, list):
        return tuple(_hashable(item) for item in value)
    return value


def _vector(member: ArchiveMember, objective_names: Sequence[str]) -> tuple[float, ...]:
    return tuple(float(member.objectives[name]) for name in objective_names)


def _validate_weights(
    objective_names: Sequence[str],
    weights: Mapping[str, float],
) -> None:
    if set(weights) != set(objective_names):
        raise ValueError("utility weights must match the objective names")
    for name, value in weights.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) < 0.0
        ):
            raise ValueError(f"utility weight {name} must be finite and nonnegative")


def utility_scores(
    archive: Sequence[ArchiveMember],
    objective_names: Sequence[str],
    weights: Mapping[str, float],
) -> tuple[float, ...]:
    """Compute Eq. 3.7 after orienting every minimized objective upward."""

    _validate_objectives(archive, objective_names)
    _validate_weights(objective_names, weights)
    if not archive:
        return ()
    extrema = {
        name: (
            min(member.objectives[name] for member in archive),
            max(member.objectives[name] for member in archive),
        )
        for name in objective_names
    }
    scores: list[float] = []
    for member in archive:
        score = 0.0
        for name in objective_names:
            minimum, maximum = extrema[name]
            span = maximum - minimum
            normalized = (
                0.0 if span == 0.0 else (maximum - member.objectives[name]) / span
            )
            score += float(weights[name]) * normalized
        scores.append(score)
    return tuple(scores)


def _proposal_rows(summaries: Sequence[ProposalSummary]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for summary in summaries:
        row: dict[str, object] = {
            "iteration": summary.iteration,
            "proposal": summary.proposal,
            "architecture": summary.architecture,
            "status": summary.status,
        }
        if summary.best_objectives is not None:
            row["best_objectives"] = dict(summary.best_objectives)
        else:
            row["violations"] = list(summary.violations)
        rows.append(row)
    return rows


def build_feedback(
    visibility: FeedbackVisibility,
    summaries: Sequence[ProposalSummary],
    archive: Sequence[ArchiveMember],
    objective_names: Sequence[str],
    weights: Mapping[str, float],
    *,
    top_k: int,
) -> dict[str, object] | None:
    """Build the none, score-only, or full view for the next iteration."""

    if visibility == "none":
        return None
    if visibility not in ("score_only", "full"):
        raise ValueError(f"unknown feedback visibility: {visibility}")
    proposals = _proposal_rows(summaries)
    if visibility == "score_only":
        return {"proposals": proposals}
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be a positive integer")
    scores = utility_scores(archive, objective_names, weights)
    ranked = sorted(
        zip(archive, scores, strict=True),
        key=lambda item: item[1],
        reverse=True,
    )
    archive_rows = [
        {
            "iteration": member.iteration,
            "proposal": member.proposal,
            "architecture": member.architecture,
            "theta": member.theta,
            "objectives": member.objectives,
            "utility": score,
        }
        for member, score in ranked[:top_k]
    ]
    best_diagnostics = dict(ranked[0][0].diagnostics) if ranked else None
    return {
        "proposals": proposals,
        "archive": archive_rows,
        "best_diagnostics": best_diagnostics,
    }


__all__ = [
    "ArchiveMember",
    "FeedbackVisibility",
    "ProposalSummary",
    "build_feedback",
    "merge_archive",
    "utility_scores",
]
