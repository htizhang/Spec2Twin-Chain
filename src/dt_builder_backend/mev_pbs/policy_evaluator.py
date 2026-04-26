"""Deterministic policy evaluator for synthetic MEV/PBS slots.

Phase 6 (greedy) is the default and remains the runtime handler's only path.
Phase 10 broadens the harness-side surface with two additional families:

- :func:`evaluate_exact_subset_policy` — exhaustive subset search up to ``max_n``
  bundles; raises :class:`ExactSubsetBudgetExceeded` for ``n > max_n``.
- :func:`evaluate_beam_search_policy` — bounded beam search with deterministic
  value-descending ordering and per-step pruning.

Selection between families is an architecture/request-metadata choice
(:class:`PolicyFamily`) — *not* a numeric package-scoped parameter. Numeric
knobs that drive the new families (``mev_beam_search_width``,
``mev_beam_search_depth``, ``mev_exact_subset_max_n``) start package-scoped per
the close-all-gaps correction 1; they are not in the canonical parameter
registry.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from itertools import combinations
from typing import Callable, Iterable, Sequence, TypeVar

from .bundle_model import (
    effective_conflict_keys,
    effective_latency_ms,
    effective_value_eth,
)
from .conflict_graph import build_conflict_graph
from .slot_schema import CandidateBundle, SlotFixture

_T = TypeVar("_T")


class PolicyFamily(str, Enum):
    """Policy family selector for MEV/PBS bundle selection.

    String-valued so it round-trips cleanly through JSON/CLI/manifest metadata.
    """

    GREEDY = "conflict_aware_greedy"
    EXACT_SUBSET = "conflict_aware_exact_subset"
    BEAM_SEARCH = "conflict_aware_beam_search"


KNOWN_POLICY_FAMILY_VALUES: frozenset[str] = frozenset(
    member.value for member in PolicyFamily
)


class ExactSubsetBudgetExceeded(ValueError):
    """Raised when an exact-subset search would exceed the configured budget."""


class UnknownPolicyFamilyError(ValueError):
    """Raised by the policy-family dispatcher on an unknown family value."""


@dataclass(frozen=True, slots=True)
class PolicyEvaluation:
    policy_name: str
    selected_bundle_ids: tuple[str, ...]
    selected_tx_count: int
    total_value_eth: float
    total_gas_used: int
    total_latency_ms: int
    conflicts_seen: int
    conflicts_resolved: int
    invalid_conflict_count: int
    risk_cap_breaches: int
    timeout_used: bool
    valid_block: bool
    considered_bundle_ids: tuple[str, ...]
    rejected_bundle_ids: tuple[str, ...]
    mev_capture_rate: float
    reward_delta_eth: float

    def to_runtime_metrics(self) -> dict[str, float | int | bool]:
        return {
            "candidate_txs": int(self.selected_tx_count),
            "mev_available_value": float(self.total_value_eth),
            "mev_captured_value": float(self.total_value_eth),
            "mev_capture_rate": float(self.mev_capture_rate),
            "mev_baseline_value": float(self.total_value_eth - self.reward_delta_eth),
            "mev_reward_delta": float(self.reward_delta_eth),
            "mev_bundle_conflicts_seen": int(self.conflicts_seen),
            "mev_bundle_conflicts_resolved": int(self.conflicts_resolved),
            "mev_invalid_conflict_count": int(self.invalid_conflict_count),
            "mev_risk_cap_breaches": int(self.risk_cap_breaches),
            "mev_wall_clock_ms": int(self.total_latency_ms),
            "mev_timeout_used": bool(self.timeout_used),
            "mev_valid_block": bool(self.valid_block),
            "mev_external_block_submission_count": 0,
        }


def evaluate_greedy_policy(
    fixture: SlotFixture,
    *,
    candidate_bundle_limit: int | None = None,
    search_budget_ms: int | None = None,
    timeout_reserve_ms: int = 0,
    value_weight: float = 1.0,
    latency_penalty_weight: float = 0.0,
    conflict_penalty: float = 0.0,
    risk_cap_bps: int | None = None,
    pruning_threshold: float | None = None,
    allow_conflicting_bundles: bool = False,
) -> PolicyEvaluation:
    budget_ms = int(
        max(
            0,
            min(
                fixture.time_budget_ms,
                search_budget_ms if search_budget_ms is not None else fixture.time_budget_ms,
            )
            - int(timeout_reserve_ms),
        )
    )
    bundle_limit = int(candidate_bundle_limit or len(fixture.candidate_bundles))
    graph = build_conflict_graph(fixture)
    scored = sorted(
        fixture.candidate_bundles,
        key=lambda bundle: (
            -_bundle_score(
                bundle,
                fixture=fixture,
                graph=graph,
                value_weight=float(value_weight),
                latency_penalty_weight=float(latency_penalty_weight),
                conflict_penalty=float(conflict_penalty),
            ),
            bundle.bundle_id,
        ),
    )

    selected: list[str] = []
    rejected: list[str] = []
    selected_conflicts: set[str] = set()
    total_value = 0.0
    total_gas = 0
    total_latency = 0
    total_txs = 0
    conflicts_seen = 0
    conflicts_resolved = 0
    invalid_conflicts = 0
    risk_cap_breaches = 0
    timeout_used = False

    for bundle in scored:
        if len(selected) >= bundle_limit:
            rejected.append(bundle.bundle_id)
            continue
        bundle_score = _bundle_score(
            bundle,
            fixture=fixture,
            graph=graph,
            value_weight=float(value_weight),
            latency_penalty_weight=float(latency_penalty_weight),
            conflict_penalty=float(conflict_penalty),
        )
        if pruning_threshold is not None and bundle_score < float(pruning_threshold):
            rejected.append(bundle.bundle_id)
            continue
        bundle_latency = effective_latency_ms(bundle, fixture.perturbations)
        if total_latency + bundle_latency > budget_ms:
            timeout_used = True
            rejected.append(bundle.bundle_id)
            continue
        bundle_risk_bps = int(
            fixture.perturbations.risk_discount_bps_by_bundle.get(bundle.bundle_id, 0)
        )
        if risk_cap_bps is not None and bundle_risk_bps > int(risk_cap_bps):
            risk_cap_breaches += 1
            rejected.append(bundle.bundle_id)
            continue
        bundle_conflicts = effective_conflict_keys(bundle, fixture.perturbations)
        overlap = selected_conflicts & bundle_conflicts
        if overlap:
            conflicts_seen += len(overlap)
            if not allow_conflicting_bundles:
                conflicts_resolved += len(overlap)
                rejected.append(bundle.bundle_id)
                continue
            invalid_conflicts += len(overlap)
        selected.append(bundle.bundle_id)
        selected_conflicts.update(bundle_conflicts)
        total_value += effective_value_eth(bundle, fixture.perturbations)
        total_gas += int(bundle.gas_used)
        total_latency += bundle_latency
        total_txs += int(bundle.tx_count)

    baseline_value = float(fixture.baseline_outcome.total_value_eth)
    reference_value = float(fixture.reference_outcome.total_value_eth or 0.0)
    capture_rate = 0.0 if reference_value <= 0.0 else float(total_value) / reference_value
    valid_block = invalid_conflicts == 0

    return PolicyEvaluation(
        policy_name="greedy_conflict_aware" if not allow_conflicting_bundles else "greedy_allow_conflicts",
        selected_bundle_ids=tuple(selected),
        selected_tx_count=int(total_txs),
        total_value_eth=float(total_value),
        total_gas_used=int(total_gas),
        total_latency_ms=int(total_latency),
        conflicts_seen=int(conflicts_seen),
        conflicts_resolved=int(conflicts_resolved),
        invalid_conflict_count=int(invalid_conflicts),
        risk_cap_breaches=int(risk_cap_breaches),
        timeout_used=bool(timeout_used),
        valid_block=bool(valid_block),
        considered_bundle_ids=tuple(bundle.bundle_id for bundle in scored),
        rejected_bundle_ids=tuple(rejected),
        mev_capture_rate=float(capture_rate),
        reward_delta_eth=float(total_value - baseline_value),
    )


def evaluate_exact_subset_policy(
    fixture: SlotFixture,
    *,
    max_n: int = 6,
    search_budget_ms: int | None = None,
    timeout_reserve_ms: int = 0,
) -> PolicyEvaluation:
    """Exhaustive subset search up to ``max_n`` bundles.

    Raises
    ------
    ExactSubsetBudgetExceeded
        ``n > max_n``, where ``n`` is the candidate-bundle count.
    """
    bundles = list(fixture.candidate_bundles)
    n = len(bundles)
    if n > int(max_n):
        raise ExactSubsetBudgetExceeded(
            f"exact-subset search refused: candidate_bundles={n} > max_n={max_n}"
        )
    budget_ms = int(
        max(
            0,
            min(
                fixture.time_budget_ms,
                search_budget_ms if search_budget_ms is not None else fixture.time_budget_ms,
            )
            - int(timeout_reserve_ms),
        )
    )

    best_subset: tuple[CandidateBundle, ...] = ()
    best_metrics: tuple[float, int, int, tuple[str, ...]] | None = None
    for subset_size in range(1, n + 1):
        for subset in combinations(bundles, subset_size):
            metrics = _eval_subset(subset, fixture, budget_ms=budget_ms)
            if metrics is None:
                continue
            if best_metrics is None or _is_better(metrics, best_metrics):
                best_metrics = metrics
                best_subset = subset

    return _selection_to_policy_evaluation(
        fixture=fixture,
        policy_name=PolicyFamily.EXACT_SUBSET.value,
        subset=best_subset,
        budget_ms=budget_ms,
    )


def evaluate_beam_search_policy(
    fixture: SlotFixture,
    *,
    beam_width: int = 4,
    beam_depth: int = 3,
    search_budget_ms: int | None = None,
    timeout_reserve_ms: int = 0,
) -> PolicyEvaluation:
    """Bounded beam search.

    At each depth level, expand each beam state by appending one not-yet-included
    candidate that does not introduce a conflict; keep the top ``beam_width``
    states by (descending value, ascending latency, ascending gas, ascending
    sorted bundle ids).
    """
    if int(beam_width) < 1:
        raise ValueError(f"beam_width must be >= 1, got {beam_width}")
    if int(beam_depth) < 1:
        raise ValueError(f"beam_depth must be >= 1, got {beam_depth}")

    bundles = list(fixture.candidate_bundles)
    budget_ms = int(
        max(
            0,
            min(
                fixture.time_budget_ms,
                search_budget_ms if search_budget_ms is not None else fixture.time_budget_ms,
            )
            - int(timeout_reserve_ms),
        )
    )

    # Initial beam: empty selection.
    beam: list[tuple[CandidateBundle, ...]] = [()]
    best_subset: tuple[CandidateBundle, ...] = ()
    best_metrics: tuple[float, int, int, tuple[str, ...]] | None = None

    for _ in range(int(beam_depth)):
        next_states: list[tuple[CandidateBundle, ...]] = []
        seen: set[tuple[str, ...]] = set()
        for state in beam:
            already = {b.bundle_id for b in state}
            for bundle in bundles:
                if bundle.bundle_id in already:
                    continue
                trial = state + (bundle,)
                key = tuple(sorted(b.bundle_id for b in trial))
                if key in seen:
                    continue
                seen.add(key)
                metrics = _eval_subset(trial, fixture, budget_ms=budget_ms)
                if metrics is None:
                    continue
                next_states.append(trial)
                if best_metrics is None or _is_better(metrics, best_metrics):
                    best_metrics = metrics
                    best_subset = trial
        if not next_states:
            break

        next_states.sort(
            key=lambda state: _beam_sort_key(state, fixture, budget_ms),
        )
        beam = next_states[: int(beam_width)]

    return _selection_to_policy_evaluation(
        fixture=fixture,
        policy_name=PolicyFamily.BEAM_SEARCH.value,
        subset=best_subset,
        budget_ms=budget_ms,
    )


def evaluate_policy(
    fixture: SlotFixture,
    *,
    family: PolicyFamily | str = PolicyFamily.GREEDY,
    greedy_kwargs: dict | None = None,
    exact_subset_max_n: int = 6,
    beam_width: int = 4,
    beam_depth: int = 3,
    search_budget_ms: int | None = None,
    timeout_reserve_ms: int = 0,
) -> PolicyEvaluation:
    """Architecture/request-metadata level policy-family dispatcher.

    ``family`` is a string-valued architectural choice. Numeric knobs for
    non-greedy families pass through this dispatcher only; they are not
    promoted to the canonical parameter registry by virtue of being accepted
    here.
    """
    if isinstance(family, PolicyFamily):
        family_value = family.value
    else:
        family_value = str(family)
        if family_value not in KNOWN_POLICY_FAMILY_VALUES:
            raise UnknownPolicyFamilyError(
                f"unknown policy family {family_value!r}; expected one of "
                f"{sorted(KNOWN_POLICY_FAMILY_VALUES)}"
            )

    if family_value == PolicyFamily.GREEDY.value:
        return evaluate_greedy_policy(fixture, **(greedy_kwargs or {}))
    if family_value == PolicyFamily.EXACT_SUBSET.value:
        return evaluate_exact_subset_policy(
            fixture,
            max_n=int(exact_subset_max_n),
            search_budget_ms=search_budget_ms,
            timeout_reserve_ms=int(timeout_reserve_ms),
        )
    if family_value == PolicyFamily.BEAM_SEARCH.value:
        return evaluate_beam_search_policy(
            fixture,
            beam_width=int(beam_width),
            beam_depth=int(beam_depth),
            search_budget_ms=search_budget_ms,
            timeout_reserve_ms=int(timeout_reserve_ms),
        )
    raise UnknownPolicyFamilyError(family_value)  # pragma: no cover


def _bundle_score(
    bundle,
    *,
    fixture: SlotFixture,
    graph: dict[str, set[str]],
    value_weight: float,
    latency_penalty_weight: float,
    conflict_penalty: float,
) -> float:
    return (
        (value_weight * effective_value_eth(bundle, fixture.perturbations))
        - (latency_penalty_weight * (effective_latency_ms(bundle, fixture.perturbations) / 1000.0))
        - (conflict_penalty * len(graph.get(bundle.bundle_id, set())))
    )


def _eval_subset(
    subset: Sequence[CandidateBundle],
    fixture: SlotFixture,
    *,
    budget_ms: int,
) -> tuple[float, int, int, tuple[str, ...]] | None:
    """Return (total_value_eth, total_gas, total_latency, sorted_ids) or None.

    Returns ``None`` when the subset is invalid (conflict, latency budget
    exceeded). Latency uses ``effective_latency_ms``; conflicts include
    perturbed conflict keys.
    """
    seen_conflicts: set[str] = set()
    total_latency = 0
    total_gas = 0
    total_value = 0.0
    for bundle in subset:
        conflicts = effective_conflict_keys(bundle, fixture.perturbations)
        if seen_conflicts & conflicts:
            return None
        seen_conflicts.update(conflicts)
        total_latency += effective_latency_ms(bundle, fixture.perturbations)
        if total_latency > budget_ms:
            return None
        total_gas += int(bundle.gas_used)
        total_value += effective_value_eth(bundle, fixture.perturbations)
    return (
        float(total_value),
        int(total_gas),
        int(total_latency),
        tuple(sorted(b.bundle_id for b in subset)),
    )


def _is_better(
    candidate: tuple[float, int, int, tuple[str, ...]],
    incumbent: tuple[float, int, int, tuple[str, ...]],
) -> bool:
    if candidate[0] != incumbent[0]:
        return candidate[0] > incumbent[0]
    if candidate[2] != incumbent[2]:
        return candidate[2] < incumbent[2]
    if candidate[1] != incumbent[1]:
        return candidate[1] < incumbent[1]
    return candidate[3] < incumbent[3]


def _beam_sort_key(
    state: tuple[CandidateBundle, ...],
    fixture: SlotFixture,
    budget_ms: int,
) -> tuple[float, int, int, tuple[str, ...]]:
    metrics = _eval_subset(state, fixture, budget_ms=budget_ms)
    if metrics is None:
        return (float("inf"), 0, 0, ())  # invalid states sink to bottom
    # Lower is better in sort; we want descending value -> negate.
    return (-metrics[0], metrics[2], metrics[1], metrics[3])


def _selection_to_policy_evaluation(
    *,
    fixture: SlotFixture,
    policy_name: str,
    subset: Iterable[CandidateBundle],
    budget_ms: int,
) -> PolicyEvaluation:
    selected = list(subset)
    metrics = _eval_subset(selected, fixture, budget_ms=budget_ms) if selected else (
        0.0,
        0,
        0,
        (),
    )
    if metrics is None:
        # subset evaluation returned None even though selection is non-empty;
        # treat as no valid selection
        metrics = (0.0, 0, 0, ())
        selected = []

    selected_ids = tuple(b.bundle_id for b in selected)
    total_txs = sum(int(b.tx_count) for b in selected)
    selected_set = {b.bundle_id for b in selected}
    rejected_ids = tuple(
        b.bundle_id for b in fixture.candidate_bundles if b.bundle_id not in selected_set
    )
    baseline_value = float(fixture.baseline_outcome.total_value_eth)
    reference_value = float(fixture.reference_outcome.total_value_eth or 0.0)
    capture_rate = (
        0.0 if reference_value <= 0.0 else float(metrics[0]) / reference_value
    )
    return PolicyEvaluation(
        policy_name=policy_name,
        selected_bundle_ids=selected_ids,
        selected_tx_count=int(total_txs),
        total_value_eth=float(metrics[0]),
        total_gas_used=int(metrics[1]),
        total_latency_ms=int(metrics[2]),
        conflicts_seen=0,
        conflicts_resolved=0,
        invalid_conflict_count=0,
        risk_cap_breaches=0,
        timeout_used=False,
        valid_block=True,
        considered_bundle_ids=tuple(b.bundle_id for b in fixture.candidate_bundles),
        rejected_bundle_ids=rejected_ids,
        mev_capture_rate=float(capture_rate),
        reward_delta_eth=float(metrics[0] - baseline_value),
    )


def measure_with_monotonic_clock(
    callback: Callable[[], _T],
    *,
    clock: Callable[[], float] = time.perf_counter,
) -> tuple[_T, int]:
    started_at = float(clock())
    result = callback()
    finished_at = float(clock())
    elapsed_ms = max(0.0, (finished_at - started_at) * 1000.0)
    return result, int(round(elapsed_ms))


__all__ = [
    "ExactSubsetBudgetExceeded",
    "KNOWN_POLICY_FAMILY_VALUES",
    "PolicyEvaluation",
    "PolicyFamily",
    "UnknownPolicyFamilyError",
    "evaluate_beam_search_policy",
    "evaluate_exact_subset_policy",
    "evaluate_greedy_policy",
    "evaluate_policy",
    "measure_with_monotonic_clock",
]
