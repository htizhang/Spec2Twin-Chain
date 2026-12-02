"""Part 2.2a exact-subset MEV bundle evaluator."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations
from pathlib import Path

PARAMETER_LIMITS = {
    "mev_search_budget_ms": (1_000.0, 12_000.0),
    "mev_timeout_reserve_ms": (0.0, 3_000.0),
}

_ETH_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class Bundle:
    bundle_id: str
    tx_count: int
    gas_used: int
    gross_value_eth: float
    latency_ms: int
    conflict_keys: frozenset[str]


@dataclass(frozen=True, slots=True)
class MevScenario:
    slot_id: str
    time_budget_ms: int
    bundles: tuple[Bundle, ...]
    baseline_value_eth: float
    reference_value_eth: float
    reference_bundle_ids: tuple[str, ...]
    latency_adjustments_ms: dict[str, int]
    added_conflict_keys: dict[str, frozenset[str]]
    risk_discounts_bps: dict[str, int]


@dataclass(frozen=True, slots=True)
class MevResult:
    objectives: dict[str, float]
    runtime_metrics: dict[str, float | int | bool]
    conflict_report: dict[str, object]
    comparison: dict[str, float]
    violations: tuple[str, ...]

    @property
    def guardrails_satisfied(self) -> bool:
        return not self.violations


def _finite_number(value: object, label: str) -> float:
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(float(value))
    ):
        raise ValueError(f"{label} must be numeric and finite")
    return float(value)


def _positive_integer(value: object, label: str, *, allow_zero: bool) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{label} must be an integer")
    minimum = 0 if allow_zero else 1
    if value < minimum:
        raise ValueError(f"{label} must be at least {minimum}")
    return value


def _required(
    value: object,
    names: frozenset[str],
    label: str,
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    missing = names - set(value)
    if missing:
        raise ValueError(f"{label} missing keys: {', '.join(sorted(missing))}")
    return value


def _string_sequence(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    if any(not isinstance(item, str) or not item for item in value):
        raise ValueError(f"{label} entries must be non-empty strings")
    if len(set(value)) != len(value):
        raise ValueError(f"{label} entries must be unique")
    return tuple(value)


def _integer_map(value: object, label: str) -> dict[str, int]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    return {
        str(name): _positive_integer(raw, f"{label}.{name}", allow_zero=True)
        for name, raw in value.items()
    }


def _conflict_map(value: object, label: str) -> dict[str, frozenset[str]]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    return {
        str(name): frozenset(_string_sequence(raw, f"{label}.{name}"))
        for name, raw in value.items()
    }


def _load_scenario(path: Path) -> MevScenario:
    payload = _required(
        json.loads(path.read_text(encoding="utf-8")),
        frozenset(
            {
                "schema_version",
                "slot_id",
                "time_budget_ms",
                "candidate_bundles",
                "baseline_outcome",
                "reference_outcome",
                "perturbations",
            }
        ),
        str(path),
    )
    if payload["schema_version"] != "1.0.0":
        raise ValueError(f"{path} has unsupported schema_version")
    slot_id = payload["slot_id"]
    if not isinstance(slot_id, str) or not slot_id:
        raise ValueError(f"{path} slot_id must be a non-empty string")
    time_budget = _positive_integer(
        payload["time_budget_ms"], f"{path} time_budget_ms", allow_zero=False
    )
    raw_bundles = payload["candidate_bundles"]
    if not isinstance(raw_bundles, list) or not raw_bundles:
        raise ValueError(f"{path} candidate_bundles must be a non-empty array")
    bundles: list[Bundle] = []
    for index, raw in enumerate(raw_bundles):
        label = f"{path} candidate_bundles[{index}]"
        item = _required(
            raw,
            frozenset(
                {
                    "bundle_id",
                    "tx_count",
                    "gas_used",
                    "gross_value_eth",
                    "latency_ms",
                    "conflict_keys",
                }
            ),
            label,
        )
        bundle_id = item["bundle_id"]
        if not isinstance(bundle_id, str) or not bundle_id:
            raise ValueError(f"{label}.bundle_id must be a non-empty string")
        gross_value = _finite_number(
            item["gross_value_eth"], f"{label}.gross_value_eth"
        )
        if gross_value < 0.0:
            raise ValueError(f"{label}.gross_value_eth must be nonnegative")
        bundles.append(
            Bundle(
                bundle_id=bundle_id,
                tx_count=_positive_integer(
                    item["tx_count"], f"{label}.tx_count", allow_zero=False
                ),
                gas_used=_positive_integer(
                    item["gas_used"], f"{label}.gas_used", allow_zero=False
                ),
                gross_value_eth=gross_value,
                latency_ms=_positive_integer(
                    item["latency_ms"], f"{label}.latency_ms", allow_zero=True
                ),
                conflict_keys=frozenset(
                    _string_sequence(item["conflict_keys"], f"{label}.conflict_keys")
                ),
            )
        )
    bundle_ids = tuple(bundle.bundle_id for bundle in bundles)
    if len(set(bundle_ids)) != len(bundle_ids):
        raise ValueError(f"{path} bundle_id values must be unique")

    baseline = _required(
        payload["baseline_outcome"],
        frozenset({"total_value_eth"}),
        f"{path} baseline_outcome",
    )
    reference = _required(
        payload["reference_outcome"],
        frozenset({"selected_bundle_ids", "total_value_eth"}),
        f"{path} reference_outcome",
    )
    perturbations = _required(
        payload["perturbations"],
        frozenset(
            {
                "latency_ms_by_bundle",
                "additional_conflict_keys_by_bundle",
                "risk_discount_bps_by_bundle",
            }
        ),
        f"{path} perturbations",
    )
    return MevScenario(
        slot_id=slot_id,
        time_budget_ms=time_budget,
        bundles=tuple(bundles),
        baseline_value_eth=_finite_number(
            baseline["total_value_eth"], f"{path} baseline total value"
        ),
        reference_value_eth=_finite_number(
            reference["total_value_eth"], f"{path} reference total value"
        ),
        reference_bundle_ids=_string_sequence(
            reference["selected_bundle_ids"], f"{path} reference selected bundles"
        ),
        latency_adjustments_ms=_integer_map(
            perturbations["latency_ms_by_bundle"],
            f"{path} perturbations.latency_ms_by_bundle",
        ),
        added_conflict_keys=_conflict_map(
            perturbations["additional_conflict_keys_by_bundle"],
            f"{path} perturbations.additional_conflict_keys_by_bundle",
        ),
        risk_discounts_bps=_integer_map(
            perturbations["risk_discount_bps_by_bundle"],
            f"{path} perturbations.risk_discount_bps_by_bundle",
        ),
    )


def load_mev_scenarios(scenario_paths: Sequence[Path]) -> tuple[MevScenario, ...]:
    """Load slots in the explicit experiment-config order."""

    if not scenario_paths:
        raise ValueError("at least one scenario path is required")
    return tuple(_load_scenario(path) for path in scenario_paths)


def _parameters(parameters: Mapping[str, object]) -> dict[str, float]:
    missing = set(PARAMETER_LIMITS) - set(parameters)
    unknown = set(parameters) - set(PARAMETER_LIMITS)
    if missing:
        raise ValueError(f"missing parameter: {', '.join(sorted(missing))}")
    if unknown:
        raise ValueError(f"unknown parameter: {', '.join(sorted(unknown))}")
    values: dict[str, float] = {}
    for name, (lower, upper) in PARAMETER_LIMITS.items():
        value = _finite_number(parameters[name], name)
        if not lower <= value <= upper:
            raise ValueError(f"{name} is outside hard limits [{lower}, {upper}]")
        values[name] = value
    return values


def _effective_value(bundle: Bundle, scenario: MevScenario) -> float:
    discount = scenario.risk_discounts_bps.get(bundle.bundle_id, 0)
    gross = Decimal(str(bundle.gross_value_eth))
    multiplier = Decimal("1") - Decimal(discount) / Decimal("10000")
    return float((gross * multiplier).quantize(_ETH_QUANTUM, rounding=ROUND_HALF_UP))


def _effective_latency(bundle: Bundle, scenario: MevScenario) -> int:
    return bundle.latency_ms + scenario.latency_adjustments_ms.get(bundle.bundle_id, 0)


def _effective_conflicts(bundle: Bundle, scenario: MevScenario) -> frozenset[str]:
    return bundle.conflict_keys | scenario.added_conflict_keys.get(
        bundle.bundle_id, frozenset()
    )


def _subset_metrics(
    subset: Sequence[Bundle],
    scenario: MevScenario,
    budget_ms: int,
) -> tuple[float, int, int, tuple[str, ...]] | None:
    conflicts: set[str] = set()
    total_value = 0.0
    total_gas = 0
    total_latency = 0
    for bundle in subset:
        bundle_conflicts = _effective_conflicts(bundle, scenario)
        if conflicts & bundle_conflicts:
            return None
        conflicts.update(bundle_conflicts)
        total_latency += _effective_latency(bundle, scenario)
        if total_latency > budget_ms:
            return None
        total_value += _effective_value(bundle, scenario)
        total_gas += bundle.gas_used
    return (
        total_value,
        total_gas,
        total_latency,
        tuple(sorted(bundle.bundle_id for bundle in subset)),
    )


def _best_subset(
    scenario: MevScenario,
    budget_ms: int,
) -> tuple[tuple[Bundle, ...], tuple[float, int, int, tuple[str, ...]]]:
    best_subset: tuple[Bundle, ...] = ()
    best = (0.0, 0, 0, ())
    for size in range(1, len(scenario.bundles) + 1):
        for subset in combinations(scenario.bundles, size):
            metrics = _subset_metrics(subset, scenario, budget_ms)
            if metrics is None:
                continue
            candidate_key = (-metrics[0], metrics[2], metrics[1], metrics[3])
            best_key = (-best[0], best[2], best[1], best[3])
            if not best_subset or candidate_key < best_key:
                best_subset = subset
                best = metrics
    return best_subset, best


def _selected_conflicts(
    subset: Sequence[Bundle],
    scenario: MevScenario,
) -> int:
    count = 0
    for index, left in enumerate(subset):
        left_keys = _effective_conflicts(left, scenario)
        for right in subset[index + 1 :]:
            count += len(left_keys & _effective_conflicts(right, scenario))
    return count


def evaluate_mev(
    scenarios: Sequence[MevScenario],
    parameters: Mapping[str, object],
) -> MevResult:
    """Evaluate the exact-subset policy used for Part 2.2a."""

    values = _parameters(parameters)
    if not scenarios:
        raise ValueError("at least one scenario is required")
    if len(scenarios) != 1:
        raise ValueError("the MEV experiment requires exactly one slot scenario")
    scenario = scenarios[0]
    search_budget = int(round(values["mev_search_budget_ms"]))
    reserve = int(round(values["mev_timeout_reserve_ms"]))
    effective_budget = min(scenario.time_budget_ms, search_budget) - reserve
    selected, selected_metrics = _best_subset(scenario, effective_budget)
    available_subset, available_metrics = _best_subset(
        scenario, scenario.time_budget_ms
    )
    captured_value, _, selected_latency, _ = selected_metrics
    available_value = available_metrics[0]
    selected_ids = tuple(bundle.bundle_id for bundle in selected)
    selected_set = set(selected_ids)
    rejected_ids = tuple(
        bundle.bundle_id
        for bundle in scenario.bundles
        if bundle.bundle_id not in selected_set
    )
    invalid_conflicts = _selected_conflicts(selected, scenario)
    valid_block = invalid_conflicts == 0 and selected_latency <= effective_budget
    reward_delta = captured_value - scenario.baseline_value_eth
    capture_rate = captured_value / available_value if available_value > 0.0 else 0.0
    timeout_used = selected_ids != tuple(
        bundle.bundle_id for bundle in available_subset
    )
    violations: list[str] = []
    if not valid_block:
        violations.append("invalid_block")
    if selected_latency > 12_000:
        violations.append("latency_guardrail")
    if invalid_conflicts:
        violations.append("invalid_conflicts")
    if reward_delta <= 0.0:
        violations.append("nonpositive_reward_delta")

    runtime: dict[str, float | int | bool] = {
        "candidate_txs": sum(bundle.tx_count for bundle in selected),
        "mev_available_value": available_value,
        "mev_captured_value": captured_value,
        "mev_capture_rate": capture_rate,
        "mev_baseline_value": scenario.baseline_value_eth,
        "mev_reward_delta": reward_delta,
        "mev_selected_bundle_conflict_count": invalid_conflicts,
        "mev_invalid_conflict_count": invalid_conflicts,
        "mev_selected_bundle_latency_ms": selected_latency,
        "mev_timeout_used": timeout_used,
        "mev_valid_block": valid_block,
    }
    reference_delta = available_value - scenario.baseline_value_eth
    stability = invalid_conflicts * 1_000.0
    if not valid_block:
        stability += 1_000.0
    conflict_report: dict[str, object] = {
        "policy_family": "conflict_aware_exact_subset",
        "policy_name": "conflict_aware_exact_subset",
        "selected_bundle_ids": list(selected_ids),
        "rejected_bundle_ids": list(rejected_ids),
        "considered_bundle_ids": [bundle.bundle_id for bundle in scenario.bundles],
        "selected_bundle_conflict_count": invalid_conflicts,
        "invalid_conflict_count": invalid_conflicts,
        "valid_block": valid_block,
    }
    return MevResult(
        objectives={
            "J_fit": abs(reward_delta - reference_delta),
            "J_stab": stability,
            "J_cost": float(selected_latency),
        },
        runtime_metrics=runtime,
        conflict_report=conflict_report,
        comparison={
            "baseline_value_eth": scenario.baseline_value_eth,
            "captured_value_eth": captured_value,
            "reward_delta_eth": reward_delta,
            "capture_rate": capture_rate,
        },
        violations=tuple(violations),
    )


__all__ = [
    "MevResult",
    "MevScenario",
    "PARAMETER_LIMITS",
    "evaluate_mev",
    "load_mev_scenarios",
]
