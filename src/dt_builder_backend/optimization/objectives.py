"""Objective calculation hooks."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping

_MINIMIZE_SUFFIXES = ("_error",)
_MINIMIZE_EXPLICIT = {
    "blocksim_fit_error",
    "fee_volatility",
    "mempool_latency",
    "uncle_rate",
    "hash_rate_stability",
    "stale_probability_avg",
    "finality_time",
}


def objective_direction(objective_name: str) -> str:
    """Return optimization direction for an objective."""
    normalized = str(objective_name).strip().lower()
    if normalized in _MINIMIZE_EXPLICIT:
        return "min"
    if normalized.endswith(_MINIMIZE_SUFFIXES):
        return "min"
    return "max"


def infer_metric_name(objective_name: str) -> str:
    """Map objective key to the metric key looked up in simulation outputs."""
    normalized = str(objective_name).strip()
    if normalized.endswith("_error"):
        return normalized[: -len("_error")]
    return normalized


def objective_directions(objectives: Mapping[str, Any]) -> Dict[str, str]:
    """Build objective-direction map from objective definitions."""
    return {str(key): objective_direction(str(key)) for key in objectives.keys()}


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _metric_value(
    *,
    metric_name: str,
    simulation_result: Mapping[str, Any],
    dt_kpis: Mapping[str, Any],
) -> float | None:
    direct = _to_float(simulation_result.get(metric_name))
    if direct is not None:
        return direct
    dotted = _to_float(simulation_result.get(f"dt_kpis.{metric_name}"))
    if dotted is not None:
        return dotted
    return _to_float(dt_kpis.get(metric_name))


def evaluate_objectives(
    simulation_result: Dict[str, Any],
    *,
    objective_weights: Mapping[str, Any] | None = None,
    baseline_kpis: Mapping[str, Any] | None = None,
) -> Dict[str, float]:
    """Evaluate configured objective values from one simulation result."""
    baseline_kpis = baseline_kpis or {}
    dt_kpis = simulation_result.get("dt_kpis") or {}
    if not isinstance(dt_kpis, dict):
        dt_kpis = {}

    configured = objective_weights or {"blocksim_fit_error": 1.0}
    objective_values: Dict[str, float] = {}
    for raw_key in configured.keys():
        key = str(raw_key)
        metric = infer_metric_name(key)
        metric_value = _metric_value(
            metric_name=metric,
            simulation_result=simulation_result,
            dt_kpis=dt_kpis,
        )

        if key.endswith("_error"):
            target = _to_float(baseline_kpis.get(metric))
            if metric_value is not None and target is not None:
                objective_values[key] = abs(metric_value - target)
                continue
            if key == "blocksim_fit_error":
                fit = _to_float(simulation_result.get("blocksim_fit_error"))
                objective_values[key] = fit if fit is not None else 0.0
                continue
            objective_values[key] = 0.0
            continue

        if metric_value is not None:
            objective_values[key] = metric_value
            continue

        if key == "constraint_satisfaction_ratio":
            sat = _to_float(simulation_result.get("constraints_satisfied"))
            objective_values[key] = sat if sat is not None else 1.0
        else:
            objective_values[key] = 0.0

    if "blocksim_fit_error" not in objective_values:
        fit = _to_float(simulation_result.get("blocksim_fit_error")) or 0.0
        objective_values["blocksim_fit_error"] = fit

    return objective_values


def scalarize_objectives(
    objective_values: Mapping[str, float],
    objective_weights: Mapping[str, Any],
    *,
    directions: Mapping[str, str] | None = None,
) -> float:
    """Collapse objective vector into scalar score for tie-breaking."""
    total = 0.0
    direction_map = directions or objective_directions(objective_weights)
    for key, raw_weight in objective_weights.items():
        objective_key = str(key)
        value = float(objective_values.get(objective_key, 0.0))
        weight = float(raw_weight)
        sign = 1.0 if direction_map.get(objective_key, "min") == "min" else -1.0
        total += sign * weight * value
    return total


def collect_metric_subset(
    simulation_result: Mapping[str, Any],
    metric_keys: Iterable[str],
) -> Dict[str, float]:
    """Extract numeric metric subset from simulation result."""
    dt_kpis = simulation_result.get("dt_kpis") or {}
    if not isinstance(dt_kpis, dict):
        dt_kpis = {}
    subset: Dict[str, float] = {}
    for key in metric_keys:
        value = _metric_value(
            metric_name=key, simulation_result=simulation_result, dt_kpis=dt_kpis
        )
        if value is not None:
            subset[key] = value
    return subset
