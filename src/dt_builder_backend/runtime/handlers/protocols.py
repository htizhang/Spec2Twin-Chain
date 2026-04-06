"""Protocols node."""

from __future__ import annotations

from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(state: OrchestratorState, **_: Any) -> OrchestratorState:
    tvl = float(state.runtime.get("protocol_tvl", 0.0))
    fee_flow = float(state.runtime.get("core_fees_total", 0.0))
    growth = float(state.config.get("protocol_tvl_growth", 0.001))
    tvl = max(0.0, tvl + fee_flow * growth)
    state.runtime["protocol_tvl"] = tvl
    state.runtime["protocol_liquidations"] = int(
        max(0, round(float(state.config.get("protocol_liquidation_rate", 0.0))))
    )
    return state
