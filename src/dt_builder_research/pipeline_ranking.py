"""Ranking and feedback helpers for the research builder pipeline."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .contracts import (
    CandidateFeedbackSummary,
    CompiledSkeletonArtifact,
    SeedTemplate,
    SkeletonCandidateRecord,
    Stage2ScoreSummary,
)
from .skills import SkillDefinition
from dt_builder_backend.packages.compiler import build_score_report


def _compiled_skeleton_artifact(payload: Mapping[str, Any]) -> CompiledSkeletonArtifact:
    parameter_bounds = dict(payload.get("parameter_bounds", {}) or {})
    discrete_choices = list(payload.get("discrete_choices", []) or [])
    evaluation_contract = dict(payload.get("evaluation_contract", {}) or {})
    return CompiledSkeletonArtifact(
        skeleton_id=str(payload.get("skeleton_id", "")),
        chain_profile=str(payload.get("chain_profile", "")),
        compiled_package_hash=str(payload.get("compiled_package_hash", "")),
        parameter_keys=tuple(sorted(str(key) for key in parameter_bounds.keys())),
        discrete_choice_keys=tuple(
            sorted(
                str(item.get("parameter", item.get("key", "")))
                for item in discrete_choices
                if isinstance(item, Mapping)
            )
        ),
        primary_progress_metric=str(
            evaluation_contract.get("primary_progress_metric", "blocksim_fit_error")
        ),
        payload=dict(payload),
    )


def _normalized_error_text(exc: Exception | str) -> str:
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    if not lines:
        return str(exc)
    return lines[0]


def _candidate_stage2_seed(*, seed: int, candidate_index: int) -> int:
    return int(seed) + max(0, int(candidate_index) - 1)


def _compact_metric_snapshot(
    metric_values: Mapping[str, Any],
    derived_metrics: Mapping[str, Any],
    *,
    limit: int = 6,
) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for source in (metric_values, derived_metrics):
        for key, value in dict(source).items():
            if len(snapshot) >= limit:
                return snapshot
            if isinstance(value, (int, float, str, bool)):
                snapshot[str(key)] = value
    return snapshot


def _score_summary_from_stage2(
    *,
    compiled_package: Any,
    stage2: Any,
) -> tuple[dict[str, Any], Stage2ScoreSummary]:
    score_report = build_score_report(
        compiled_package=compiled_package,
        best_record=stage2.best_record,
        summary=stage2.summary,
    )
    primary_direction = str(
        stage2.summary.get("primary_progress_direction", "min") or "min"
    )
    summary = Stage2ScoreSummary(
        primary_progress_metric=str(
            score_report.get("primary_progress_metric", "blocksim_fit_error")
        ),
        primary_progress_direction=primary_direction,
        primary_progress_value=(
            float(score_report["primary_progress_value"])
            if isinstance(score_report.get("primary_progress_value"), (int, float))
            else None
        ),
        acceptance_passed=bool(score_report.get("accepted", False)),
        constraint_ratio=(
            float(score_report["constraint_ratio"])
            if isinstance(score_report.get("constraint_ratio"), (int, float))
            else None
        ),
        best_iteration_index=(
            int(score_report["best_iteration_index"])
            if isinstance(score_report.get("best_iteration_index"), int)
            else None
        ),
        metric_values=dict(score_report.get("objective_values", {}) or {}),
        derived_metrics=dict(score_report.get("derived_metrics", {}) or {}),
        acceptance_details=dict(score_report.get("acceptance_details", {}) or {}),
    )
    return score_report, summary


def _feedback_from_compile_failure(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    skills: Sequence[SkillDefinition],
    compile_error: str,
) -> CandidateFeedbackSummary:
    return CandidateFeedbackSummary(
        candidate_index=int(candidate_index),
        outcome="compile_failed",
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in skills),
        compile_status="compile_failed",
        compile_error=_normalized_error_text(compile_error),
        notes=(
            "Use the compile error and prior feedback to propose a structurally different skeleton.",
        ),
    )


def _feedback_from_stage2(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    skills: Sequence[SkillDefinition],
    compile_status: str,
    score_summary: Stage2ScoreSummary,
) -> CandidateFeedbackSummary:
    notes = []
    if score_summary.acceptance_passed:
        notes.append(
            "This candidate passed acceptance; preserve the strong structural choices."
        )
    else:
        notes.append(
            "This candidate compiled but did not pass acceptance; change structure, objectives, or tunable surface."
        )
    return CandidateFeedbackSummary(
        candidate_index=int(candidate_index),
        outcome="stage2_evaluated",
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in skills),
        compile_status=str(compile_status),
        acceptance_passed=bool(score_summary.acceptance_passed),
        primary_progress_metric=score_summary.primary_progress_metric,
        primary_progress_direction=score_summary.primary_progress_direction,
        primary_progress_value=score_summary.primary_progress_value,
        constraint_ratio=score_summary.constraint_ratio,
        metric_snapshot=_compact_metric_snapshot(
            score_summary.metric_values,
            score_summary.derived_metrics,
        ),
        notes=tuple(notes),
    )


def _feedback_from_stage2_failure(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    skills: Sequence[SkillDefinition],
    stage2_error: str,
) -> CandidateFeedbackSummary:
    return CandidateFeedbackSummary(
        candidate_index=int(candidate_index),
        outcome="stage2_failed",
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in skills),
        compile_status="ok",
        metric_snapshot={},
        notes=(
            "Stage 2 failed for this candidate; propose a structurally safer evaluation surface in the next candidate.",
            _normalized_error_text(stage2_error),
        ),
    )


def _candidate_rank_key(
    record: SkeletonCandidateRecord,
) -> tuple[int, float, float, int]:
    if record.score_summary is None:
        return (0, float("-inf"), float("-inf"), -int(record.candidate_index))
    score = record.score_summary
    raw_value = score.primary_progress_value
    normalized_value = float("-inf")
    if isinstance(raw_value, (int, float)):
        normalized_value = float(raw_value)
        if str(score.primary_progress_direction).lower() == "min":
            normalized_value = -normalized_value
    constraint_ratio = (
        float(score.constraint_ratio)
        if isinstance(score.constraint_ratio, (int, float))
        else float("-inf")
    )
    return (
        1 if bool(score.acceptance_passed) else 0,
        normalized_value,
        constraint_ratio,
        -int(record.candidate_index),
    )


def _select_best_candidate(
    records: Sequence[SkeletonCandidateRecord],
) -> SkeletonCandidateRecord | None:
    eligible = [record for record in records if record.score_summary is not None]
    if not eligible:
        return None
    return max(eligible, key=_candidate_rank_key)
