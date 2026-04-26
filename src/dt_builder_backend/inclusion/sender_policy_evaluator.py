"""Deterministic sender-policy evaluator for the 2.2b inclusion policy oracle."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .fee_curve_scorer import FeeCurveScorer
from .replacement_model import ReplacementAttempt, ReplacementConfig, ReplacementModel


@dataclass(frozen=True, slots=True)
class SenderPolicyEvaluation:
    inclusion_probability_over_n_blocks: list[float]
    total_fee_paid_gwei: float
    overpayment_gwei: float
    invalid_replacement_count: int
    target_horizon_satisfied: bool
    runtime_metrics: dict[str, float]


@dataclass(frozen=True, slots=True)
class SenderPolicyEvaluator:
    """Deterministic sender-policy evaluator.

    All fields are policy hyper-parameters consumed by ``evaluate()``.
    No random, clock, or I/O calls are made — the evaluation is a pure
    function of (policy, scenario).
    """

    base_fee_multiplier: float
    urgency_threshold: float
    retry_interval_ms: int
    replacement_bump_pct: float
    target_horizon_blocks: int
    fee_cap_gwei: float

    def evaluate(self, scenario: Any) -> SenderPolicyEvaluation:
        """Evaluate this policy against *scenario*.

        Parameters
        ----------
        scenario:
            An ``InclusionScenario`` (or compatible object) with fields:
            ``base_fee_gwei_trace``, ``mempool_pressure_trace``,
            ``time_horizon_blocks``, ``reference_inclusion_curve``,
            ``min_required_inclusion_prob``, ``fee_budget_cap_gwei``,
            and optional ``replacement_config``.

        Returns
        -------
        SenderPolicyEvaluation
        """
        base_fee_trace = tuple(float(f) for f in scenario.base_fee_gwei_trace)
        mempool_trace = tuple(float(p) for p in scenario.mempool_pressure_trace)
        n_blocks = int(scenario.time_horizon_blocks)
        fee_cap_scenario = float(scenario.fee_budget_cap_gwei)
        min_prob_floor = float(scenario.min_required_inclusion_prob)

        # Effective fee cap: min of policy cap and scenario cap
        effective_fee_cap = min(float(self.fee_cap_gwei), fee_cap_scenario)

        # Initial bid fee
        initial_fee = float(base_fee_trace[0]) * float(self.base_fee_multiplier)
        initial_fee = min(initial_fee, effective_fee_cap)

        # Compute per-block inclusion probability
        inclusion_probs = self._compute_inclusion_probs(
            base_fee_trace=base_fee_trace,
            mempool_trace=mempool_trace,
            n_blocks=n_blocks,
            initial_fee=initial_fee,
            scenario=scenario,
        )

        # Replacement model
        replacement_config = _get_replacement_config(scenario, self)
        replacement_model = ReplacementModel()
        attempts: list[ReplacementAttempt] = replacement_model.apply(
            scenario, replacement_config, self
        )
        invalid_replacement_count = sum(1 for a in attempts if not a.is_valid)

        # Fee paid: effective fee used after replacements
        total_fee_paid = _compute_fee_paid(initial_fee, attempts)

        # Minimum sufficient fee from reference curve
        ref_curve = [
            {"fee_gwei": float(p.fee_gwei), "inclusion_probability": float(p.inclusion_probability)}
            for p in scenario.reference_inclusion_curve
        ]
        min_sufficient_fee = _min_sufficient_fee(ref_curve, min_prob_floor)
        overpayment = max(0.0, total_fee_paid - min_sufficient_fee)

        # Target horizon check: is inclusion probability at target_horizon_blocks >= floor?
        horizon_idx = min(int(self.target_horizon_blocks), len(inclusion_probs)) - 1
        horizon_idx = max(0, horizon_idx)
        prob_at_horizon = inclusion_probs[horizon_idx] if inclusion_probs else 0.0
        target_horizon_satisfied = bool(prob_at_horizon >= min_prob_floor)

        # KS distance vs reference
        achieved_curve = [
            {
                "fee_gwei": initial_fee,
                "inclusion_probability": max(inclusion_probs) if inclusion_probs else 0.0,
            }
        ]
        scorer = FeeCurveScorer()
        ks_result = scorer.score(achieved_curve, ref_curve)

        final_prob = inclusion_probs[-1] if inclusion_probs else 0.0

        runtime_metrics: dict[str, float] = {
            "inclusion_prob_final": float(final_prob),
            "inclusion_prob_at_horizon": float(prob_at_horizon),
            "fee_paid_gwei": float(total_fee_paid),
            "overpayment_gwei": float(overpayment),
            "replacement_attempts": float(len(attempts)),
            "replacement_invalid_count": float(invalid_replacement_count),
            "target_horizon_blocks": float(self.target_horizon_blocks),
            "inclusion_reference_ks_distance": float(ks_result.ks_distance),
        }

        return SenderPolicyEvaluation(
            inclusion_probability_over_n_blocks=list(inclusion_probs),
            total_fee_paid_gwei=float(total_fee_paid),
            overpayment_gwei=float(overpayment),
            invalid_replacement_count=int(invalid_replacement_count),
            target_horizon_satisfied=bool(target_horizon_satisfied),
            runtime_metrics=runtime_metrics,
        )

    def _compute_inclusion_probs(
        self,
        *,
        base_fee_trace: tuple[float, ...],
        mempool_trace: tuple[float, ...],
        n_blocks: int,
        initial_fee: float,
        scenario: Any,
    ) -> list[float]:
        """Compute per-block inclusion probability for blocks 1..n_blocks.

        Uses a deterministic logistic model parameterised by the ratio of
        (effective bid fee) to (block base fee) and mempool pressure.
        The reference curve anchors the absolute probability scale.
        """
        ref_curve = [
            (float(p.fee_gwei), float(p.inclusion_probability))
            for p in scenario.reference_inclusion_curve
        ]
        ref_curve_sorted = sorted(ref_curve, key=lambda x: x[0])

        probs: list[float] = []
        current_fee = initial_fee
        fee_cap = float(scenario.fee_budget_cap_gwei)

        for k in range(n_blocks):
            block_idx = min(k, len(base_fee_trace) - 1)
            block_base_fee = float(base_fee_trace[block_idx])
            pressure = float(mempool_trace[min(k, len(mempool_trace) - 1)])

            # Effective fee for this block (replacement may apply in later blocks)
            if k > 0 and current_fee < block_base_fee:
                bumped = current_fee * (1.0 + float(self.replacement_bump_pct) / 100.0)
                current_fee = min(bumped, fee_cap)

            # Probability from reference curve at current_fee, scaled by pressure
            base_prob = _interpolate_curve(ref_curve_sorted, current_fee)
            # Pressure reduces inclusion probability
            adjusted_prob = base_prob * (1.0 - 0.5 * pressure)
            # Accumulate: probability of inclusion by block k is
            # 1 - product(1 - p_i) for i in 0..k
            if k == 0:
                cumulative = adjusted_prob
            else:
                prev_fail = 1.0 - probs[-1]
                block_prob = max(0.0, min(1.0, adjusted_prob))
                cumulative = 1.0 - (prev_fail * (1.0 - block_prob))

            probs.append(float(max(0.0, min(1.0, cumulative))))

        return probs


def _interpolate_curve(sorted_curve: list[tuple[float, float]], fee: float) -> float:
    """Linearly interpolate inclusion probability from a sorted (fee, prob) list."""
    if not sorted_curve:
        return 0.0
    if fee <= sorted_curve[0][0]:
        return sorted_curve[0][1]
    if fee >= sorted_curve[-1][0]:
        return sorted_curve[-1][1]
    for i in range(len(sorted_curve) - 1):
        lo_fee, lo_prob = sorted_curve[i]
        hi_fee, hi_prob = sorted_curve[i + 1]
        if lo_fee <= fee <= hi_fee:
            t = (fee - lo_fee) / (hi_fee - lo_fee)
            return lo_prob + t * (hi_prob - lo_prob)
    return sorted_curve[-1][1]


def _min_sufficient_fee(
    ref_curve: list[dict[str, float]], min_prob: float
) -> float:
    """Return the minimum fee on the reference curve achieving *min_prob*."""
    sorted_curve = sorted(ref_curve, key=lambda p: float(p["fee_gwei"]))
    for point in sorted_curve:
        if float(point["inclusion_probability"]) >= min_prob:
            return float(point["fee_gwei"])
    return float(sorted_curve[-1]["fee_gwei"]) if sorted_curve else 0.0


def _compute_fee_paid(initial_fee: float, attempts: list[ReplacementAttempt]) -> float:
    """Return the highest fee actually submitted (last valid replacement or initial)."""
    fee = initial_fee
    for attempt in attempts:
        if attempt.is_valid:
            fee = attempt.replacement_fee_gwei
    return float(fee)


def _get_replacement_config(scenario: Any, policy: "SenderPolicyEvaluator") -> ReplacementConfig:
    """Extract replacement config from scenario or fall back to policy defaults."""
    raw = getattr(scenario, "replacement_config", None)
    if raw is not None:
        # InclusionScenario.replacement_config is already a ReplacementConfig-like object
        return ReplacementConfig(
            bump_pct=float(raw.bump_pct),
            retry_interval_ms=int(raw.retry_interval_ms),
            max_retries=int(raw.max_retries),
        )
    return ReplacementConfig(
        bump_pct=float(policy.replacement_bump_pct),
        retry_interval_ms=int(policy.retry_interval_ms),
        max_retries=3,
    )


__all__ = ["SenderPolicyEvaluation", "SenderPolicyEvaluator"]
