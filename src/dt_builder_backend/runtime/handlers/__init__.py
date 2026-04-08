"""Orchestrator node handlers."""

from __future__ import annotations

from typing import Sequence

from dt_builder_backend.runtime.component_bindings import (
    build_default_runtime_timeline,
)
from dt_builder_backend.runtime.custom_components.contracts import CustomComponentSpec

from .consensus import run as run_consensus
from .da_bridges import run as run_da_bridges
from .decide import run as run_decide
from .execution import run as run_execution
from .governance import run as run_governance
from .ibc import run as run_ibc
from .invariants import run as run_invariants
from .l2 import run as run_l2
from .market_participants import run as run_market_participants
from .mempool import run as run_mempool
from .mev_pbs import run as run_mev_pbs
from .mining import run as run_mining
from .network import run as run_network
from .oracles import run as run_oracles
from .programs import run as run_programs
from .protocols import run as run_protocols
from .staking import run as run_staking
from .state_commit import run as run_state_commit
from .telemetry import run as run_telemetry

BASE_NODE_HANDLERS = {
    "network": run_network,
    "oracles": run_oracles,
    "market_participants": run_market_participants,
    "mempool": run_mempool,
    "mev_pbs": run_mev_pbs,
    "consensus": run_consensus,
    "staking": run_staking,
    "mining": run_mining,
    "execution": run_execution,
    "programs": run_programs,
    "protocols": run_protocols,
    "ibc": run_ibc,
    "l2": run_l2,
    "governance": run_governance,
    "state_commit": run_state_commit,
    "da_bridges": run_da_bridges,
    "telemetry": run_telemetry,
    "invariants": run_invariants,
    "decide": run_decide,
}

# Backward-compatible alias for existing imports/tests.
NODE_HANDLERS = BASE_NODE_HANDLERS


def handler_node_names() -> tuple[str, ...]:
    """Return the canonical set of registered handler node names."""
    return tuple(BASE_NODE_HANDLERS.keys())


def validate_handler_coverage(
    timeline: Sequence[str] | None = None,
) -> tuple[str, ...]:
    """Return any timeline nodes that are missing handlers."""
    active_timeline = tuple(timeline or build_default_runtime_timeline())
    return tuple(node for node in active_timeline if node not in BASE_NODE_HANDLERS)


# Fail fast if timeline declarations and handlers drift.
_MISSING_HANDLER_NODES = validate_handler_coverage()
if _MISSING_HANDLER_NODES:
    raise ValueError(
        "missing_runtime_handler_for_node:" + ",".join(_MISSING_HANDLER_NODES)
    )


def get_node_handlers(
    *,
    include_custom: bool = True,
    custom_component_specs: Sequence[CustomComponentSpec] | None = None,
):
    """Return node handlers with optional custom component overlay."""
    if custom_component_specs is not None:
        from dt_builder_backend.runtime.custom_components import (
            resolve_node_handlers_from_specs,
        )

        return resolve_node_handlers_from_specs(
            BASE_NODE_HANDLERS,
            list(custom_component_specs),
        )
    if not include_custom:
        return dict(BASE_NODE_HANDLERS)
    # Import lazily to avoid import cycle between engine -> handlers -> custom components.
    from dt_builder_backend.runtime.custom_components.registry import (
        resolve_node_handlers,
    )

    return resolve_node_handlers(BASE_NODE_HANDLERS)


__all__ = [
    "BASE_NODE_HANDLERS",
    "NODE_HANDLERS",
    "get_node_handlers",
    "handler_node_names",
    "run_network",
    "run_oracles",
    "run_market_participants",
    "run_mempool",
    "run_mev_pbs",
    "run_consensus",
    "run_staking",
    "run_mining",
    "run_execution",
    "run_programs",
    "run_protocols",
    "run_ibc",
    "run_l2",
    "run_governance",
    "run_state_commit",
    "run_da_bridges",
    "run_telemetry",
    "run_invariants",
    "run_decide",
    "validate_handler_coverage",
]
