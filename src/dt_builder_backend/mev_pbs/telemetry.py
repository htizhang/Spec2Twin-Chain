"""Telemetry helpers for deterministic MEV/PBS policy evaluation."""

from __future__ import annotations

from typing import Any, Dict

from .policy_evaluator import PolicyEvaluation


def evaluation_runtime_updates(
    evaluation: PolicyEvaluation,
    *,
    builder_efficiency: float,
) -> dict[str, Any]:
    payload: Dict[str, Any] = {
        **evaluation.to_runtime_metrics(),
        "builder_efficiency": float(builder_efficiency),
        "mev_selected_bundle_count": len(evaluation.selected_bundle_ids),
    }
    return payload


__all__ = ["evaluation_runtime_updates"]
