"""Consensus node."""

from __future__ import annotations

import random
from typing import Any

from dt_builder_backend.runtime.engine.state import OrchestratorState


def run(
    state: OrchestratorState,
    *,
    rng: random.Random | None = None,
    **_: Any,
) -> OrchestratorState:
    technique = str(state.config.get("consensus_technique", "") or "").strip().lower()
    allow_block = not bool(state.runtime.get("network_partition", False))
    if rng is not None and not allow_block:
        # Degraded consensus during partitions. The technique choice now affects
        # how resilient the built-in consensus gate is under network stress.
        partition_survival = 0.25
        if technique in {"pos", "proof_of_stake"}:
            partition_survival = 0.5
        elif technique in {"bft", "tendermint"}:
            partition_survival = 0.75
        allow_block = rng.random() < partition_survival
    state.runtime["consensus_allows_block"] = allow_block
    return state
