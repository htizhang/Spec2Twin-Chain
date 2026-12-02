from __future__ import annotations

import json
from pathlib import Path

import pytest

from spec2twin.tasks.calibration import fit_kpis

RESULT_PATH = (
    Path(__file__).parents[1]
    / "experiments"
    / "part1_calibration"
    / "results"
    / "expected_results.json"
)


def test_reported_part1_fit_is_recomputed_from_committed_kpi_pairs() -> None:
    result = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    evidence = {
        comparison["kpi"]: comparison["blocksim"]
        for comparison in result["kpi_comparison"]
    }
    twin = {
        comparison["kpi"]: comparison["dt"] for comparison in result["kpi_comparison"]
    }

    fit = fit_kpis(evidence, twin)

    assert fit.error == result["best_validated_fit_error"]
    assert fit.metrics_compared == result["fit_error_metrics_compared"]
    assert fit.relative_errors == {
        comparison["kpi"]: comparison["relative_error"]
        for comparison in result["kpi_comparison"]
    }


def test_fit_uses_absolute_error_when_the_evidence_value_is_zero() -> None:
    fit = fit_kpis({"zero": 0.0}, {"zero": 0.25})

    assert fit.error == 0.25
    assert fit.relative_errors == {"zero": 0.25}


def test_fit_fails_when_no_kpi_can_be_compared() -> None:
    with pytest.raises(ValueError, match="evidence KPIs must not be empty"):
        fit_kpis({}, {})
    with pytest.raises(ValueError, match="missing twin KPI: blocks"):
        fit_kpis({"blocks": 10}, {})
    with pytest.raises(ValueError, match="evidence KPI blocks must be numeric"):
        fit_kpis({"blocks": None}, {"blocks": 10})
