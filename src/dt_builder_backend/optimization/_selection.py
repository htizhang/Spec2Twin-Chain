"""Selection and ranking helpers for mixed NSGA-II."""

from __future__ import annotations

import random
from typing import Any, Dict, List, Mapping, Sequence, Tuple


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _constraint_penalty(candidate: Mapping[str, Any]) -> Tuple[float, float, float]:
    violations = candidate.get("violations") or []
    violation_count = float(len(violations)) if isinstance(violations, list) else 0.0
    ratio = float(candidate.get("constraint_ratio", 0.0))
    score = float(candidate.get("score", float("inf")))
    return (violation_count, -ratio, score)


def _objective_value(
    candidate: Mapping[str, Any],
    objective_name: str,
    direction: str,
) -> float:
    objectives = candidate.get("objectives") or {}
    if not isinstance(objectives, dict):
        return float("inf") if direction == "min" else float("-inf")
    value = _to_float(objectives.get(objective_name))
    if value is None:
        return float("inf") if direction == "min" else float("-inf")
    return value


def _dominates(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    directions: Mapping[str, str],
) -> bool:
    """Return strict Pareto dominance under the current feasibility policy.

    Score-based tie-breaking is intentionally *not* part of front membership.
    Lower score still acts as a deterministic tiebreak later in environmental
    selection and crowded tournament, after front ranks have been assigned.
    """
    left_feasible = bool(left.get("constraints_satisfied", True))
    right_feasible = bool(right.get("constraints_satisfied", True))
    if left_feasible and not right_feasible:
        return True
    if right_feasible and not left_feasible:
        return False
    if not left_feasible and not right_feasible:
        return _constraint_penalty(left) < _constraint_penalty(right)

    better_any = False
    for objective_name, direction in directions.items():
        lv = _objective_value(left, objective_name, direction)
        rv = _objective_value(right, objective_name, direction)
        if direction == "min":
            if lv > rv + 1e-12:
                return False
            if lv < rv - 1e-12:
                better_any = True
        else:
            if lv < rv - 1e-12:
                return False
            if lv > rv + 1e-12:
                better_any = True
    return better_any


def _fast_non_dominated_sort(
    population: Sequence[Dict[str, Any]],
    directions: Mapping[str, str],
) -> List[List[int]]:
    size = len(population)
    if size == 0:
        return []

    dominated: List[List[int]] = [[] for _ in range(size)]
    domination_count = [0 for _ in range(size)]
    fronts: List[List[int]] = [[]]

    for i in range(size):
        for j in range(i + 1, size):
            if _dominates(population[i], population[j], directions):
                dominated[i].append(j)
                domination_count[j] += 1
            elif _dominates(population[j], population[i], directions):
                dominated[j].append(i)
                domination_count[i] += 1

    for i, count in enumerate(domination_count):
        if count == 0:
            fronts[0].append(i)

    current = 0
    while current < len(fronts) and fronts[current]:
        next_front: List[int] = []
        for idx in fronts[current]:
            for dom_idx in dominated[idx]:
                domination_count[dom_idx] -= 1
                if domination_count[dom_idx] == 0:
                    next_front.append(dom_idx)
        current += 1
        if next_front:
            fronts.append(next_front)

    return fronts


def _assign_crowding_distance(
    population: Sequence[Dict[str, Any]],
    front: Sequence[int],
    directions: Mapping[str, str],
) -> None:
    if not front:
        return

    for idx in front:
        population[idx]["crowding_distance"] = 0.0

    if len(front) <= 2:
        for idx in front:
            population[idx]["crowding_distance"] = float("inf")
        return

    for objective_name, direction in directions.items():
        values = []
        for idx in front:
            values.append(
                (idx, _objective_value(population[idx], objective_name, direction))
            )
        finite_values = [
            value for _, value in values if value not in (float("inf"), float("-inf"))
        ]
        if len(finite_values) < 2:
            continue
        sorted_by_value = sorted(values, key=lambda item: item[1])
        min_value = sorted_by_value[0][1]
        max_value = sorted_by_value[-1][1]
        span = max_value - min_value
        if span <= 1e-14:
            continue
        population[sorted_by_value[0][0]]["crowding_distance"] = float("inf")
        population[sorted_by_value[-1][0]]["crowding_distance"] = float("inf")
        for pos in range(1, len(sorted_by_value) - 1):
            idx = sorted_by_value[pos][0]
            prev_val = sorted_by_value[pos - 1][1]
            next_val = sorted_by_value[pos + 1][1]
            current = float(population[idx].get("crowding_distance", 0.0))
            if current == float("inf"):
                continue
            population[idx]["crowding_distance"] = current + (
                (next_val - prev_val) / span
            )


def _annotate_population(
    population: Sequence[Dict[str, Any]],
    directions: Mapping[str, str],
) -> List[List[int]]:
    fronts = _fast_non_dominated_sort(population, directions)
    for rank, front in enumerate(fronts):
        for idx in front:
            population[idx]["front_rank"] = rank
        _assign_crowding_distance(population, front, directions)
    return fronts


def _environmental_selection(
    population: Sequence[Dict[str, Any]],
    *,
    population_size: int,
    directions: Mapping[str, str],
) -> List[Dict[str, Any]]:
    if not population:
        return []
    fronts = _annotate_population(population, directions)
    selected: List[Dict[str, Any]] = []
    for front in fronts:
        front_candidates = [population[idx] for idx in front]
        if len(selected) + len(front_candidates) <= population_size:
            selected.extend(front_candidates)
            continue
        front_sorted = sorted(
            front_candidates,
            key=lambda cand: (
                float(cand.get("crowding_distance", 0.0)),
                -float(cand.get("score", float("inf"))),
            ),
            reverse=True,
        )
        selected.extend(front_sorted[: population_size - len(selected)])
        break
    return list(selected)


def _crowded_tournament(
    population: Sequence[Dict[str, Any]],
    rng: random.Random,
) -> Dict[str, Any]:
    if len(population) == 1:
        return population[0]
    idx_a = rng.randrange(len(population))
    idx_b = rng.randrange(len(population))
    while idx_b == idx_a and len(population) > 1:
        idx_b = rng.randrange(len(population))
    cand_a = population[idx_a]
    cand_b = population[idx_b]
    rank_a = int(cand_a.get("front_rank", 10**9))
    rank_b = int(cand_b.get("front_rank", 10**9))
    if rank_a < rank_b:
        return cand_a
    if rank_b < rank_a:
        return cand_b
    crowd_a = float(cand_a.get("crowding_distance", 0.0))
    crowd_b = float(cand_b.get("crowding_distance", 0.0))
    if crowd_a > crowd_b:
        return cand_a
    if crowd_b > crowd_a:
        return cand_b
    score_a = float(cand_a.get("score", float("inf")))
    score_b = float(cand_b.get("score", float("inf")))
    if score_a <= score_b:
        return cand_a
    return cand_b
