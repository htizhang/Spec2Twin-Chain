"""Progress invariants for the Algorithm-2 methodology runtime."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class ProgressSignal:
    """Iteration-level objective progress signal used to reject fake loops."""

    iteration_index: int
    archive_member_count: int
    archive_state_hash: str
    top_k_selection_hash: str
    redesign_event_count: int = 0
    package_reauthor_event_count: int = 0
    prompt_history_consumed: bool = False
    candidate_parameter_surface_hash: str | None = None


def iteration_advanced(previous: ProgressSignal, current: ProgressSignal) -> bool:
    """Return whether an Algorithm-2 iteration advanced method state."""
    if int(current.archive_member_count) > int(previous.archive_member_count):
        return True
    if current.archive_state_hash != previous.archive_state_hash:
        return True
    if current.top_k_selection_hash != previous.top_k_selection_hash:
        return True
    if (
        current.candidate_parameter_surface_hash
        and current.candidate_parameter_surface_hash
        != previous.candidate_parameter_surface_hash
    ):
        return bool(current.prompt_history_consumed)
    event_count = int(current.redesign_event_count) + int(
        current.package_reauthor_event_count
    )
    return bool(event_count > 0 and current.prompt_history_consumed)


def validate_methodology_progress(
    signals: Sequence[ProgressSignal],
) -> tuple[bool, str]:
    """Validate that multi-iteration runs are not byte-identical no-ops."""
    if len(signals) <= 1:
        return True, "single_iteration"
    for previous, current in zip(signals, signals[1:]):
        if iteration_advanced(previous, current):
            continue
        if int(previous.iteration_index) == 1:
            return False, "no_algorithm2_progress_after_first_iteration"
        return (
            False,
            f"no_algorithm2_progress_after_iteration_{int(previous.iteration_index)}",
        )
    return True, "advanced"


__all__ = ["ProgressSignal", "iteration_advanced", "validate_methodology_progress"]
