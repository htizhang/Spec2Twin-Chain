"""Prompt-history and feedback-context helpers for the methodology runtime."""

from __future__ import annotations

from typing import Any, Mapping

from .archive import ArchiveState


def _jsonable_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
    return {str(key): item for key, item in dict(value or {}).items()}


def build_methodology_prompt_history(
    *,
    iteration_index: int,
    archive_state: ArchiveState,
    selected_exemplars: Mapping[str, Any],
    previous_feedback: Mapping[str, Any] | None = None,
    candidate_parameter_surface: Mapping[str, Any] | None = None,
    candidate_parameter_surface_hash: str | None = None,
) -> dict[str, Any]:
    """Build a prompt-safe Algorithm-2 history payload for the next iteration."""
    exemplar_payload = _jsonable_mapping(selected_exemplars)
    objective_signature = exemplar_payload.get("selected_bucket_signature")
    if objective_signature is None:
        non_empty = [bucket for bucket in archive_state.buckets if bucket.members]
        objective_signature = (
            [list(item) for item in non_empty[0].objective_signature]
            if len(non_empty) == 1
            else None
        )
    history = {
        "iteration_index": int(iteration_index),
        "archive_member_count": int(archive_state.member_count),
        "archive_bucket_count": int(archive_state.bucket_count),
        "selected_exemplars": exemplar_payload,
        "objective_signature": objective_signature,
        "fallback_reason": exemplar_payload.get("fallback_reason"),
        "previous_feedback": _jsonable_mapping(previous_feedback),
    }
    surface = _jsonable_mapping(candidate_parameter_surface)
    if surface:
        history["candidate_parameter_surface"] = surface
    if candidate_parameter_surface_hash:
        history["candidate_parameter_surface_hash"] = str(
            candidate_parameter_surface_hash
        )
    return history


def build_methodology_feedback_context_with_archive(
    *,
    archive_state: ArchiveState,
    selected_exemplars: Mapping[str, Any],
    methodology_prompt_history: Mapping[str, Any],
    base_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return lower-level feedback context containing first-class methodology state."""
    context = _jsonable_mapping(base_context)
    context.update(
        {
            "methodology_archive": archive_state.to_dict(),
            "methodology_exemplars": _jsonable_mapping(selected_exemplars),
            "methodology_prompt_history": _jsonable_mapping(methodology_prompt_history),
        }
    )
    return context


__all__ = [
    "build_methodology_prompt_history",
    "build_methodology_feedback_context_with_archive",
]
