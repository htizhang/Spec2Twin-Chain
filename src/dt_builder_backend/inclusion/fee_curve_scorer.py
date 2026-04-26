"""Fee-curve scorer computing KS distance and deviation metrics between inclusion curves."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FeeCurvePoint:
    fee_gwei: float
    inclusion_probability: float


@dataclass(frozen=True, slots=True)
class FeeCurveScore:
    ks_distance: float
    mean_absolute_deviation: float
    max_deviation_fee_gwei: float


@dataclass(frozen=True, slots=True)
class FeeCurveScorer:
    """Compute similarity metrics between an achieved and a reference fee-vs-inclusion curve.

    Both input curves are lists of ``{fee_gwei, inclusion_probability}`` dicts
    or ``FeeCurvePoint``-compatible objects.  Curves are interpolated onto a
    shared fee grid before comparison so different grid spacings are handled
    correctly.
    """

    def score(
        self,
        achieved_curve: list[dict[str, float]],
        reference_curve: list[dict[str, float]],
    ) -> FeeCurveScore:
        """Score *achieved_curve* against *reference_curve*.

        Parameters
        ----------
        achieved_curve:
            List of ``{"fee_gwei": float, "inclusion_probability": float}`` dicts.
        reference_curve:
            Same shape as *achieved_curve*.

        Returns
        -------
        FeeCurveScore
        """
        if not achieved_curve or not reference_curve:
            return FeeCurveScore(
                ks_distance=0.0,
                mean_absolute_deviation=0.0,
                max_deviation_fee_gwei=0.0,
            )

        achieved_sorted = sorted(achieved_curve, key=lambda p: float(p["fee_gwei"]))
        reference_sorted = sorted(reference_curve, key=lambda p: float(p["fee_gwei"]))

        achieved_fees = [float(p["fee_gwei"]) for p in achieved_sorted]
        achieved_probs = [float(p["inclusion_probability"]) for p in achieved_sorted]
        reference_fees = [float(p["fee_gwei"]) for p in reference_sorted]
        reference_probs = [float(p["inclusion_probability"]) for p in reference_sorted]

        # Build union grid of all fee values
        all_fees = sorted(set(achieved_fees) | set(reference_fees))

        achieved_interp = [_interpolate(fee, achieved_fees, achieved_probs) for fee in all_fees]
        reference_interp = [_interpolate(fee, reference_fees, reference_probs) for fee in all_fees]

        deviations = [abs(a - r) for a, r in zip(achieved_interp, reference_interp)]

        ks_distance = max(deviations) if deviations else 0.0
        mean_absolute_deviation = sum(deviations) / len(deviations) if deviations else 0.0

        max_dev_idx = deviations.index(max(deviations)) if deviations else 0
        max_deviation_fee_gwei = all_fees[max_dev_idx] if all_fees else 0.0

        return FeeCurveScore(
            ks_distance=float(ks_distance),
            mean_absolute_deviation=float(mean_absolute_deviation),
            max_deviation_fee_gwei=float(max_deviation_fee_gwei),
        )


def _interpolate(fee: float, fees: list[float], probs: list[float]) -> float:
    """Linearly interpolate *probs* at *fee*; clamp outside the range."""
    if not fees:
        return 0.0
    if fee <= fees[0]:
        return probs[0]
    if fee >= fees[-1]:
        return probs[-1]
    for i in range(len(fees) - 1):
        lo, hi = fees[i], fees[i + 1]
        if lo <= fee <= hi:
            t = (fee - lo) / (hi - lo)
            return probs[i] + t * (probs[i + 1] - probs[i])
    return probs[-1]


__all__ = ["FeeCurveScore", "FeeCurveScorer"]
