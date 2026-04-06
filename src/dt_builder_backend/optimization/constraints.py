"""Constraint checking hooks."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping

from dt_builder_backend.optimization.objectives import collect_metric_subset


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _constraint_metric(constraint: Mapping[str, Any]) -> str:
    metric = constraint.get("metric")
    if isinstance(metric, str) and metric:
        return metric
    return ""


def _constraint_operator(constraint: Mapping[str, Any]) -> str:
    op = constraint.get("operator", constraint.get("op", "<="))
    return str(op).strip()


def _constraint_threshold(constraint: Mapping[str, Any]) -> float | None:
    return _to_float(constraint.get("threshold", constraint.get("value")))


def _satisfies(value: float, operator: str, threshold: float) -> bool:
    if operator == "<=":
        return value <= threshold
    if operator == ">=":
        return value >= threshold
    if operator == "==":
        return abs(value - threshold) <= 1e-9
    if operator == "<":
        return value < threshold
    if operator == ">":
        return value > threshold
    return True


def evaluate_constraints(
    simulation_result: Dict[str, Any],
    *,
    constraints: Iterable[Mapping[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Evaluate configured hard constraints against simulation metrics."""
    constraint_list = list(constraints or [])
    if not constraint_list:
        return {
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
        }

    metrics = collect_metric_subset(
        simulation_result,
        [
            _constraint_metric(item)
            for item in constraint_list
            if _constraint_metric(item)
        ],
    )
    violations = []
    satisfied = 0
    evaluated = 0
    for idx, constraint in enumerate(constraint_list):
        metric = _constraint_metric(constraint)
        operator = _constraint_operator(constraint)
        threshold = _constraint_threshold(constraint)
        if not metric or threshold is None:
            continue

        value = metrics.get(metric)
        if value is None:
            value = _to_float(simulation_result.get(metric))
        if value is None:
            continue

        evaluated += 1
        ok = _satisfies(value, operator, threshold)
        if ok:
            satisfied += 1
            continue
        violations.append(
            {
                "index": idx,
                "metric": metric,
                "operator": operator,
                "threshold": threshold,
                "value": value,
            }
        )

    if evaluated <= 0:
        return {
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
        }

    ratio = float(satisfied) / float(evaluated)
    return {
        "constraints_satisfied": len(violations) == 0,
        "violations": violations,
        "constraint_ratio": ratio,
    }
