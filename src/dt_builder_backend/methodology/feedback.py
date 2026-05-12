"""Generic metric-residual feedback helpers for methodology harnesses."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class MetricResidual:
    metric: str
    observed: float
    target: float
    absolute_delta: float
    relative_delta: float | None
    direction: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MetricFeedback:
    fit_error: float | None
    metrics_compared: int
    residuals: Mapping[str, MetricResidual]
    dominant_residuals: tuple[MetricResidual, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "fit_error": self.fit_error,
            "metrics_compared": int(self.metrics_compared),
            "residuals": {
                str(key): residual.to_dict() for key, residual in self.residuals.items()
            },
            "dominant_residuals": [
                residual.to_dict() for residual in self.dominant_residuals
            ],
        }


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _relative_delta(observed: float, target: float) -> float | None:
    if target == 0:
        return None
    return (observed - target) / abs(target)


def _direction(delta: float, relative_delta: float | None) -> str:
    score = abs(delta) if relative_delta is None else abs(relative_delta)
    if score <= 1e-6:
        return "matched"
    return "too_high" if delta > 0 else "too_low"


def _rank(residual: MetricResidual) -> tuple[float, float, str]:
    relative_score = (
        abs(float(residual.relative_delta))
        if residual.relative_delta is not None
        else 1.0
    )
    absolute_score = abs(float(residual.absolute_delta))
    return (-relative_score, -absolute_score, residual.metric)


def build_metric_residual_feedback(
    *,
    observed_metrics: Mapping[str, Any],
    target_metrics: Mapping[str, Any],
    fit_error: float | None = None,
    metrics_compared: int | None = None,
    max_dominant: int = 5,
) -> MetricFeedback:
    """Compare observed metrics to targets and rank dominant residuals."""
    residuals: dict[str, MetricResidual] = {}
    for key, target_value in sorted(dict(target_metrics or {}).items()):
        target = _numeric(target_value)
        observed = _numeric(dict(observed_metrics or {}).get(key))
        if target is None or observed is None:
            continue
        delta = observed - target
        rel_delta = _relative_delta(observed, target)
        residuals[str(key)] = MetricResidual(
            metric=str(key),
            observed=observed,
            target=target,
            absolute_delta=delta,
            relative_delta=rel_delta,
            direction=_direction(delta, rel_delta),
        )
    dominant = tuple(sorted(residuals.values(), key=_rank)[: max(0, int(max_dominant))])
    return MetricFeedback(
        fit_error=fit_error,
        metrics_compared=(
            int(metrics_compared) if metrics_compared is not None else len(residuals)
        ),
        residuals=residuals,
        dominant_residuals=dominant,
    )


__all__ = ["MetricFeedback", "MetricResidual", "build_metric_residual_feedback"]
