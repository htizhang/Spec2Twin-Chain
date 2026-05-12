from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.methodology import build_metric_residual_feedback


def test_metric_residual_feedback_classifies_high_low_matched() -> None:
    feedback = build_metric_residual_feedback(
        observed_metrics={"high": 12, "low": 5, "same": 7},
        target_metrics={"high": 10, "low": 10, "same": 7},
    )

    assert feedback.residuals["high"].direction == "too_high"
    assert feedback.residuals["low"].direction == "too_low"
    assert feedback.residuals["same"].direction == "matched"


def test_metric_residual_feedback_handles_zero_target_without_division_error() -> None:
    feedback = build_metric_residual_feedback(
        observed_metrics={"zero": 5}, target_metrics={"zero": 0}
    )

    residual = feedback.residuals["zero"]
    assert residual.relative_delta is None
    assert residual.absolute_delta == 5


def test_metric_residual_feedback_ranks_dominant_residuals() -> None:
    feedback = build_metric_residual_feedback(
        observed_metrics={"small": 11, "large": 30, "absolute": 5},
        target_metrics={"small": 10, "large": 10, "absolute": 0},
        max_dominant=2,
    )

    assert [item.metric for item in feedback.dominant_residuals] == [
        "large",
        "absolute",
    ]


def test_metric_feedback_to_dict_is_json_serializable() -> None:
    feedback = build_metric_residual_feedback(
        observed_metrics={"fit": 0.8},
        target_metrics={"fit": 1.0},
        fit_error=0.2,
        metrics_compared=1,
    )

    payload = feedback.to_dict()
    assert payload["fit_error"] == 0.2
    assert payload["metrics_compared"] == 1
    assert json.loads(json.dumps(payload))["residuals"]["fit"]["direction"] == "too_low"


def test_feedback_module_has_no_part1_specific_keys() -> None:
    source = Path("src/dt_builder_backend/methodology/feedback.py").read_text(
        encoding="utf-8"
    )

    assert "kpi_residuals" not in source
    assert "dominant_kpi_residuals" not in source
    assert "uncle_rate" not in source
