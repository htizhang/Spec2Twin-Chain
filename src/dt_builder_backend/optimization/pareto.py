"""Pareto frontier selection hooks."""

from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence


def _dominates(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    directions: Mapping[str, str],
) -> bool:
    left_obj = left.get("objectives") or {}
    right_obj = right.get("objectives") or {}
    if not isinstance(left_obj, dict) or not isinstance(right_obj, dict):
        return False

    better_any = False
    for objective, direction in directions.items():
        left_value = left_obj.get(objective)
        right_value = right_obj.get(objective)
        if not isinstance(left_value, (int, float)) or not isinstance(
            right_value, (int, float)
        ):
            continue
        if direction == "min":
            if left_value > right_value:
                return False
            if left_value < right_value:
                better_any = True
        else:
            if left_value < right_value:
                return False
            if left_value > right_value:
                better_any = True
    return better_any


def _candidate_sort_key(candidate: Mapping[str, Any]) -> tuple[float, float]:
    score = candidate.get("score")
    if not isinstance(score, (int, float)):
        score = float("inf")
    fit = (
        (candidate.get("objectives") or {}).get("blocksim_fit_error")
        if isinstance(candidate.get("objectives"), dict)
        else None
    )
    if not isinstance(fit, (int, float)):
        fit = float("inf")
    return float(score), float(fit)


def select_pareto_front(
    candidates: Sequence[Dict[str, Any]],
    *,
    objective_directions: Mapping[str, str] | None = None,
    max_size: int | None = None,
) -> list[Dict[str, Any]]:
    """Select non-dominated feasible candidates."""
    if not candidates:
        return []

    directions = {
        str(key): str(value)
        for key, value in (
            objective_directions or {"blocksim_fit_error": "min"}
        ).items()
    }
    feasible = [
        item for item in candidates if bool(item.get("constraints_satisfied", True))
    ]
    pool = feasible if feasible else list(candidates)

    front: list[Dict[str, Any]] = []
    for candidate in pool:
        dominated = False
        for peer in pool:
            if peer is candidate:
                continue
            if _dominates(peer, candidate, directions):
                dominated = True
                break
        if not dominated:
            front.append(candidate)

    front.sort(key=_candidate_sort_key)
    if max_size is not None and max_size > 0:
        return front[:max_size]
    return front
