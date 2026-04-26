"""Helpers for deterministic MEV/PBS bundle evaluation."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from .slot_schema import CandidateBundle, SlotPerturbations

_ETH_QUANTUM = Decimal("0.000001")


def effective_latency_ms(
    bundle: CandidateBundle, perturbations: SlotPerturbations
) -> int:
    return int(bundle.latency_ms) + int(
        perturbations.latency_ms_by_bundle.get(bundle.bundle_id, 0)
    )


def effective_conflict_keys(
    bundle: CandidateBundle, perturbations: SlotPerturbations
) -> set[str]:
    return set(bundle.conflict_keys) | set(
        perturbations.additional_conflict_keys_by_bundle.get(bundle.bundle_id, ())
    )


def effective_value_eth(
    bundle: CandidateBundle, perturbations: SlotPerturbations
) -> float:
    risk_discount_bps = int(
        perturbations.risk_discount_bps_by_bundle.get(bundle.bundle_id, 0)
    )
    gross_value = Decimal(str(bundle.gross_value_eth))
    multiplier = Decimal("1") - (Decimal(risk_discount_bps) / Decimal("10000"))
    return float(
        (gross_value * multiplier).quantize(_ETH_QUANTUM, rounding=ROUND_HALF_UP)
    )


__all__ = [
    "effective_conflict_keys",
    "effective_latency_ms",
    "effective_value_eth",
]
