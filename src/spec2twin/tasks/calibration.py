"""Part 1 calibration objective against an explicit evidence KPI vector."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from spec2twin.spec import Architecture
from spec2twin.twin import KPIValue, Number, run_twin


@dataclass(frozen=True, slots=True)
class FitResult:
    """Mean relative error and the measured per-KPI contributions."""

    error: float
    metrics_compared: int
    relative_errors: dict[str, float]


@dataclass(frozen=True, slots=True)
class CalibrationResult:
    """Twin KPIs and their fit to one evidence vector."""

    kpis: dict[str, KPIValue]
    fit: FitResult


def _number(value: object, *, label: str) -> float:
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(float(value))
    ):
        raise ValueError(f"{label} must be numeric and finite")
    return float(value)


def fit_kpis(
    evidence_kpis: Mapping[str, Number],
    twin_kpis: Mapping[str, KPIValue],
) -> FitResult:
    """Compute the reported mean relative error without silent omissions."""

    if not evidence_kpis:
        raise ValueError("evidence KPIs must not be empty")
    relative_errors: dict[str, float] = {}
    total = 0.0
    for name, raw_target in evidence_kpis.items():
        if name not in twin_kpis:
            raise ValueError(f"missing twin KPI: {name}")
        target = _number(raw_target, label=f"evidence KPI {name}")
        value = _number(twin_kpis[name], label=f"twin KPI {name}")
        absolute_error = abs(value - target)
        denominator = abs(target) if abs(target) > 1e-9 else 1.0
        relative_error = absolute_error / denominator
        relative_errors[name] = relative_error
        total += relative_error
    return FitResult(
        error=total / float(len(relative_errors)),
        metrics_compared=len(relative_errors),
        relative_errors=relative_errors,
    )


def evaluate_calibration(
    architecture: Architecture,
    theta: Mapping[str, Number],
    evidence_kpis: Mapping[str, Number],
    *,
    horizon: int,
    seed: int,
) -> CalibrationResult:
    """Evaluate recorded (d, θ) against any calibration or held-out evidence."""

    kpis = run_twin(
        architecture,
        theta,
        horizon=horizon,
        seed=seed,
    )
    return CalibrationResult(kpis=kpis, fit=fit_kpis(evidence_kpis, kpis))


__all__ = [
    "CalibrationResult",
    "FitResult",
    "evaluate_calibration",
    "fit_kpis",
]
