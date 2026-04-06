"""Scoring helpers for Stage-2 evaluation."""

from __future__ import annotations

from typing import Any, Dict, Mapping


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def score_against_baseline(
    sim_result: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compute normalized fit error between simulation KPIs and baseline KPIs."""
    dt_kpis = sim_result.get("dt_kpis") or {}
    if not isinstance(dt_kpis, dict):
        dt_kpis = {}

    abs_error_sum = 0.0
    rel_error_sum = 0.0
    compared = 0
    for key, raw_target in baseline_kpis.items():
        target = _to_float(raw_target)
        value = _to_float(dt_kpis.get(key))
        if target is None or value is None:
            continue
        compared += 1
        abs_err = abs(value - target)
        abs_error_sum += abs_err
        denom = abs(target) if abs(target) > 1e-9 else 1.0
        rel_error_sum += abs_err / denom

    if compared <= 0:
        return {
            "blocksim_fit_error": 0.0,
            "fit_error_abs_sum": 0.0,
            "fit_error_rel_mean": 0.0,
            "fit_error_metrics_compared": 0,
        }

    return {
        "blocksim_fit_error": rel_error_sum / float(compared),
        "fit_error_abs_sum": abs_error_sum,
        "fit_error_rel_mean": rel_error_sum / float(compared),
        "fit_error_metrics_compared": compared,
    }
