"""Tests for the Wave 2 fee-curve scorer."""

from __future__ import annotations

import pytest

from dt_builder_backend.inclusion import FeeCurveScorer
from dt_builder_backend.inclusion.fee_curve_scorer import FeeCurveScore


def _make_curve(pairs: list[tuple[float, float]]) -> list[dict[str, float]]:
    return [{"fee_gwei": fee, "inclusion_probability": prob} for fee, prob in pairs]


# ---------------------------------------------------------------------------
# Named test functions required by the task spec
# ---------------------------------------------------------------------------

def test_ks_distance_is_zero_for_identical_curves() -> None:
    """KS distance between a curve and itself must be 0."""
    curve = _make_curve([(10.0, 0.4), (15.0, 0.7), (20.0, 0.95), (30.0, 1.0)])
    scorer = FeeCurveScorer()
    result = scorer.score(curve, curve)
    assert isinstance(result, FeeCurveScore)
    assert result.ks_distance == pytest.approx(0.0, abs=1e-9)


def test_ks_distance_is_positive_for_divergent_curves() -> None:
    """KS distance must be positive when achieved and reference curves differ."""
    achieved = _make_curve([(10.0, 0.1), (20.0, 0.5), (30.0, 0.9)])
    reference = _make_curve([(10.0, 0.9), (20.0, 0.95), (30.0, 1.0)])
    scorer = FeeCurveScorer()
    result = scorer.score(achieved, reference)
    assert result.ks_distance > 0.0, f"Expected positive KS distance, got {result.ks_distance}"


def test_mean_absolute_deviation_computed_correctly() -> None:
    """MAD should equal the average of pointwise absolute differences."""
    # Achieved is uniformly 0.2 below reference at every fee level
    achieved = _make_curve([(10.0, 0.3), (20.0, 0.5), (30.0, 0.7)])
    reference = _make_curve([(10.0, 0.5), (20.0, 0.7), (30.0, 0.9)])
    scorer = FeeCurveScorer()
    result = scorer.score(achieved, reference)
    # On the shared grid {10, 20, 30}, deviation is exactly 0.2 at each point
    assert result.mean_absolute_deviation == pytest.approx(0.2, abs=1e-9)


def test_max_deviation_fee_gwei_points_to_worst_discrepancy() -> None:
    """max_deviation_fee_gwei must identify the fee at which deviation is largest."""
    # At fee=20 the gap is 0.5; at fee=10 the gap is 0.1; at fee=30 the gap is 0.1
    achieved = _make_curve([(10.0, 0.4), (20.0, 0.2), (30.0, 0.8)])
    reference = _make_curve([(10.0, 0.5), (20.0, 0.7), (30.0, 0.9)])
    scorer = FeeCurveScorer()
    result = scorer.score(achieved, reference)
    assert result.max_deviation_fee_gwei == pytest.approx(20.0, abs=1e-9)
