"""MEV/PBS node."""

from __future__ import annotations

import random
from typing import Any

from dt_builder_backend.mev_pbs import (
    evaluation_runtime_updates,
    evaluate_greedy_policy,
    load_slot_fixture,
)
from dt_builder_backend.runtime.handlers._utils import _profile_flag, _runtime_int
from dt_builder_backend.runtime.engine.state import OrchestratorState


def _config_float(config: dict[str, Any], *keys: str, default: float) -> float:
    for key in keys:
        value = config.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return float(default)


def _config_int(config: dict[str, Any], *keys: str, default: int | None) -> int | None:
    for key in keys:
        value = config.get(key)
        if isinstance(value, (int, float)):
            return int(value)
    return default


def _config_bool(config: dict[str, Any], *keys: str, default: bool) -> bool:
    for key in keys:
        value = config.get(key)
        if isinstance(value, bool):
            return value
    return bool(default)


def run(
    state: OrchestratorState,
    *,
    rng: random.Random | None = None,
    profile: Any = None,
    **_: Any,
) -> OrchestratorState:
    pending = _runtime_int(state, "pending_txs", 0)
    efficiency = float(state.config.get("builder_efficiency", 0.9))
    if rng is not None and _profile_flag(profile, "enable_policy_mutation", False):
        efficiency += rng.uniform(-0.05, 0.05)
    efficiency = max(0.1, min(1.2, efficiency))

    fixture_path = str(state.config.get("mev_fixture_path", "") or "").strip()
    if not fixture_path:
        candidate = max(0, int(round(pending * efficiency)))
        state.runtime["candidate_txs"] = candidate
        state.runtime["builder_efficiency"] = efficiency
        return state

    try:
        fixture = load_slot_fixture(fixture_path)
    except Exception as exc:
        state.policy_events.append(
            {"type": "mev_fixture_load_failed", "detail": str(exc)}
        )
        candidate = max(0, int(round(pending * efficiency)))
        state.runtime["candidate_txs"] = candidate
        state.runtime["builder_efficiency"] = efficiency
        return state

    evaluation = evaluate_greedy_policy(
        fixture,
        candidate_bundle_limit=_config_int(
            state.config,
            "mev_candidate_bundle_limit",
            "mev_policy.candidate_bundle_limit",
            default=None,
        ),
        search_budget_ms=_config_int(
            state.config,
            "mev_search_budget_ms",
            "mev_policy.search_budget_ms",
            default=fixture.time_budget_ms,
        ),
        timeout_reserve_ms=_config_int(
            state.config,
            "mev_timeout_reserve_ms",
            "mev_policy.timeout_reserve_ms",
            default=0,
        )
        or 0,
        value_weight=_config_float(
            state.config,
            "mev_surrogate_fee_weight",
            "mev_policy.bundle_value_weight",
            default=1.0,
        ),
        latency_penalty_weight=_config_float(
            state.config,
            "mev_latency_penalty_weight",
            "mev_policy.latency_penalty_weight",
            default=0.0,
        ),
        conflict_penalty=_config_float(
            state.config,
            "mev_conflict_penalty",
            "mev_policy.conflict_penalty",
            default=0.0,
        ),
        risk_cap_bps=_config_int(
            state.config,
            "mev_risk_cap",
            "mev_policy.risk_cap",
            default=None,
        ),
        pruning_threshold=_config_float(
            state.config,
            "mev_pruning_threshold",
            "mev_policy.pruning_threshold",
            default=float("-inf"),
        ),
        allow_conflicting_bundles=_config_bool(
            state.config,
            "mev_allow_conflicting_bundles",
            default=False,
        ),
    )
    updates = evaluation_runtime_updates(evaluation, builder_efficiency=efficiency)
    for key, value in updates.items():
        state.runtime[key] = value
        if isinstance(value, (int, float)) and key != "candidate_txs":
            state.backend_metrics[key] = float(value)
    state.backend_metrics["mev_selected_bundle_count"] = float(
        len(evaluation.selected_bundle_ids)
    )
    if not evaluation.valid_block:
        state.safety_events.append("mev_invalid_block")
    return state
