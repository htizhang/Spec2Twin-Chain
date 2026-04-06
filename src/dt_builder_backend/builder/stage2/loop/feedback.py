"""Feedback synthesis hooks for Stage-2."""

from __future__ import annotations

from typing import Any, Dict, Mapping


def summarize_iteration_feedback(
    iteration_payload: Mapping[str, Any],
) -> Dict[str, Any]:
    """Summarize one iteration in a stable machine-readable structure."""
    best_objectives = iteration_payload.get("best_objectives") or {}
    primary_metric = str(
        iteration_payload.get("primary_progress_metric", "blocksim_fit_error")
    )
    primary_value = (
        best_objectives.get(primary_metric)
        if isinstance(best_objectives, dict)
        else None
    )
    fit_error = (
        best_objectives.get("blocksim_fit_error")
        if isinstance(best_objectives, dict)
        else None
    )
    acceptance_passed = bool(iteration_payload.get("acceptance_passed", False))
    constraint_ratio = iteration_payload.get("constraint_ratio", 1.0)
    metric_values = iteration_payload.get("metric_values", {})
    total_evaluations = iteration_payload.get("total_evaluations", 0)
    frontier_size = iteration_payload.get("frontier_size", 0)
    improved = bool(iteration_payload.get("improved", False))
    no_improvement_streak = iteration_payload.get("no_improvement_streak", 0)
    skeleton_id = iteration_payload.get("skeleton_id")

    summary = {
        "primary_progress_metric": primary_metric,
        "primary_progress_value": (
            float(primary_value) if isinstance(primary_value, (int, float)) else None
        ),
        "fit_error": float(fit_error) if isinstance(fit_error, (int, float)) else None,
        "acceptance_passed": acceptance_passed,
        "constraint_ratio": (
            float(constraint_ratio)
            if isinstance(constraint_ratio, (int, float))
            else 1.0
        ),
        "metric_values": dict(metric_values) if isinstance(metric_values, dict) else {},
        "total_evaluations": (
            int(total_evaluations) if isinstance(total_evaluations, int) else 0
        ),
        "frontier_size": int(frontier_size) if isinstance(frontier_size, int) else 0,
        "improved_over_previous": improved,
        "no_improvement_streak": (
            int(no_improvement_streak) if isinstance(no_improvement_streak, int) else 0
        ),
        "skeleton_id": str(skeleton_id) if isinstance(skeleton_id, str) else None,
    }
    if summary["primary_progress_value"] is None and summary["fit_error"] is None:
        summary["status"] = "no_numeric_primary_metric"
    elif summary["acceptance_passed"]:
        summary["status"] = "accepted"
    else:
        summary["status"] = "ok"
    return summary
