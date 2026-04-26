"""Telemetry helpers for deterministic congestion-regime evaluation."""

from __future__ import annotations

from typing import Any

from .breakdown_evaluator import CongestionEvaluation, CongestionPackEvaluation


def evaluation_runtime_updates(
    evaluation: CongestionEvaluation | CongestionPackEvaluation,
) -> dict[str, Any]:
    """Return aggregate runtime telemetry for congestion scoring."""
    return dict(evaluation.to_runtime_metrics())


__all__ = ["evaluation_runtime_updates"]
