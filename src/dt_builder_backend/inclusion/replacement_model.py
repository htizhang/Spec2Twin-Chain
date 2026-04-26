"""Deterministic replacement/resubmission model for sender-side inclusion policy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ReplacementAttempt:
    block_index: int
    original_fee_gwei: float
    replacement_fee_gwei: float
    bumped_pct: float
    is_valid: bool


@dataclass(frozen=True, slots=True)
class ReplacementConfig:
    bump_pct: float
    retry_interval_ms: int
    max_retries: int


@dataclass(frozen=True, slots=True)
class ReplacementModel:
    """Deterministic replacement/resubmission model.

    Applies EIP-1559-compatible bump rules: each replacement must raise the
    fee by at least ``config.bump_pct`` percent of the previous fee.
    Retries are capped at ``config.max_retries``.
    """

    def apply(
        self,
        scenario: Any,
        config: ReplacementConfig,
        policy: Any,
    ) -> list[ReplacementAttempt]:
        """Compute deterministic replacement attempts for *scenario* under *policy*.

        Parameters
        ----------
        scenario:
            An ``InclusionScenario`` or any object with ``base_fee_gwei_trace``,
            ``time_horizon_blocks``, and ``fee_budget_cap_gwei`` attributes.
        config:
            ``ReplacementConfig`` with ``bump_pct``, ``retry_interval_ms``, and
            ``max_retries``.
        policy:
            A ``SenderPolicyEvaluator`` or any object with ``base_fee_multiplier``
            and ``replacement_bump_pct`` attributes.

        Returns
        -------
        list[ReplacementAttempt]
        """
        base_fee_trace: tuple[float, ...] = tuple(
            float(f) for f in scenario.base_fee_gwei_trace
        )
        if not base_fee_trace:
            return []

        n_blocks = min(int(scenario.time_horizon_blocks), len(base_fee_trace))
        fee_cap = float(scenario.fee_budget_cap_gwei)

        # Initial fee bid from policy
        initial_fee = float(base_fee_trace[0]) * float(policy.base_fee_multiplier)
        initial_fee = min(initial_fee, fee_cap)

        attempts: list[ReplacementAttempt] = []
        current_fee = initial_fee
        retry_count = 0

        for block_idx in range(1, n_blocks):
            if retry_count >= int(config.max_retries):
                break

            block_fee = float(base_fee_trace[block_idx])
            # Replacement triggered when current fee is below block base fee
            if current_fee < block_fee:
                min_required_fee = current_fee * (1.0 + float(config.bump_pct) / 100.0)
                replacement_fee = min(
                    current_fee * (1.0 + float(policy.replacement_bump_pct) / 100.0),
                    fee_cap,
                )
                actual_bump_pct = (
                    (replacement_fee - current_fee) / current_fee * 100.0
                    if current_fee > 0.0
                    else 0.0
                )
                is_valid = (
                    replacement_fee >= min_required_fee
                    and replacement_fee <= fee_cap
                )
                attempts.append(
                    ReplacementAttempt(
                        block_index=int(block_idx),
                        original_fee_gwei=float(current_fee),
                        replacement_fee_gwei=float(replacement_fee),
                        bumped_pct=float(actual_bump_pct),
                        is_valid=bool(is_valid),
                    )
                )
                if is_valid:
                    current_fee = replacement_fee
                retry_count += 1

        return attempts


__all__ = ["ReplacementAttempt", "ReplacementConfig", "ReplacementModel"]
