from __future__ import annotations

from typing import Any, Iterable, Mapping


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def compute_smape_components(
    baseline_kpis: Mapping[str, Any],
    dt_kpis: Mapping[str, Any],
) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for key, raw_target in dict(baseline_kpis).items():
        target = _to_float(raw_target)
        value = _to_float(dict(dt_kpis).get(key))
        if target is None or value is None:
            continue
        denom = (abs(target) + abs(value)) / 2.0
        if denom <= 1e-6:
            continue
        metrics[str(key)] = abs(target - value) / denom
    return metrics


def compute_mean_smape(
    baseline_kpis: Mapping[str, Any],
    dt_kpis: Mapping[str, Any],
) -> tuple[float | None, int]:
    components = compute_smape_components(baseline_kpis, dt_kpis)
    if not components:
        return None, 0
    values = list(components.values())
    return sum(values) / float(len(values)), len(values)


def mean(values: Iterable[float]) -> float | None:
    vals = [float(item) for item in values]
    if not vals:
        return None
    return sum(vals) / float(len(vals))


def stdev(values: Iterable[float]) -> float | None:
    vals = [float(item) for item in values]
    if len(vals) < 2:
        return 0.0 if vals else None
    avg = sum(vals) / float(len(vals))
    variance = sum((item - avg) ** 2 for item in vals) / float(len(vals))
    return variance ** 0.5
