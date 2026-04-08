"""Explicit runtime coverage declarations for blockchain components."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ComponentRuntimeBinding:
    """Runtime execution binding for one catalog component."""

    component: str
    executable: bool
    handler_nodes: Tuple[str, ...] = ()
    coverage_level: str = "none"
    maturity: str = "definition_only"
    non_executable_reason: Optional[str] = None


DEFAULT_RUNTIME_NODE_ORDER: Tuple[str, ...] = (
    "network",
    "oracles",
    "market_participants",
    "mempool",
    "mev_pbs",
    "consensus",
    "staking",
    "mining",
    "execution",
    "programs",
    "protocols",
    "ibc",
    "l2",
    "governance",
    "state_commit",
    "da_bridges",
    "telemetry",
    "invariants",
    "decide",
)


RUNTIME_COMPONENT_BINDINGS: Dict[str, ComponentRuntimeBinding] = {
    "agents": ComponentRuntimeBinding(
        component="agents",
        executable=True,
        handler_nodes=("market_participants",),
        coverage_level="partial",
        maturity="core",
    ),
    "bridges": ComponentRuntimeBinding(
        component="bridges",
        executable=True,
        handler_nodes=("da_bridges",),
        coverage_level="partial",
        maturity="core",
    ),
    "consensus": ComponentRuntimeBinding(
        component="consensus",
        executable=True,
        handler_nodes=("consensus",),
        coverage_level="partial",
        maturity="core",
    ),
    "da": ComponentRuntimeBinding(
        component="da",
        executable=True,
        handler_nodes=("da_bridges",),
        coverage_level="partial",
        maturity="core",
    ),
    "execution": ComponentRuntimeBinding(
        component="execution",
        executable=True,
        handler_nodes=("execution",),
        coverage_level="partial",
        maturity="core",
    ),
    "fee_market": ComponentRuntimeBinding(
        component="fee_market",
        executable=True,
        handler_nodes=("execution",),
        coverage_level="embedded",
        maturity="core",
    ),
    "governance": ComponentRuntimeBinding(
        component="governance",
        executable=True,
        handler_nodes=("governance",),
        coverage_level="partial",
        maturity="core",
    ),
    "ibc": ComponentRuntimeBinding(
        component="ibc",
        executable=True,
        handler_nodes=("ibc",),
        coverage_level="partial",
        maturity="core",
    ),
    "l2": ComponentRuntimeBinding(
        component="l2",
        executable=True,
        handler_nodes=("l2",),
        coverage_level="partial",
        maturity="core",
    ),
    "mempool": ComponentRuntimeBinding(
        component="mempool",
        executable=True,
        handler_nodes=("mempool",),
        coverage_level="partial",
        maturity="core",
    ),
    "mev_pbs": ComponentRuntimeBinding(
        component="mev_pbs",
        executable=True,
        handler_nodes=("mev_pbs",),
        coverage_level="partial",
        maturity="core",
    ),
    "mining": ComponentRuntimeBinding(
        component="mining",
        executable=True,
        handler_nodes=("mining",),
        coverage_level="partial",
        maturity="core",
    ),
    "network": ComponentRuntimeBinding(
        component="network",
        executable=True,
        handler_nodes=("network",),
        coverage_level="partial",
        maturity="core",
    ),
    "oracles": ComponentRuntimeBinding(
        component="oracles",
        executable=True,
        handler_nodes=("oracles",),
        coverage_level="partial",
        maturity="core",
    ),
    "programs": ComponentRuntimeBinding(
        component="programs",
        executable=True,
        handler_nodes=("programs",),
        coverage_level="partial",
        maturity="core",
    ),
    "protocols": ComponentRuntimeBinding(
        component="protocols",
        executable=True,
        handler_nodes=("protocols",),
        coverage_level="partial",
        maturity="core",
    ),
    "staking": ComponentRuntimeBinding(
        component="staking",
        executable=True,
        handler_nodes=("staking",),
        coverage_level="partial",
        maturity="core",
    ),
    "state": ComponentRuntimeBinding(
        component="state",
        executable=True,
        handler_nodes=("state_commit",),
        coverage_level="partial",
        maturity="core",
    ),
    "telemetry": ComponentRuntimeBinding(
        component="telemetry",
        executable=True,
        handler_nodes=("telemetry",),
        coverage_level="partial",
        maturity="core",
    ),
}


def get_component_bindings() -> Dict[str, ComponentRuntimeBinding]:
    """Return component runtime bindings."""
    return dict(RUNTIME_COMPONENT_BINDINGS)


def executable_components() -> List[str]:
    """Return components with executable runtime handlers."""
    return sorted(
        component
        for component, binding in RUNTIME_COMPONENT_BINDINGS.items()
        if binding.executable
    )


def non_executable_components() -> Dict[str, str]:
    """Return non-executable components and explicit reason."""
    output: Dict[str, str] = {}
    for component, binding in RUNTIME_COMPONENT_BINDINGS.items():
        if binding.executable:
            continue
        output[component] = binding.non_executable_reason or "unspecified"
    return output


def build_default_runtime_timeline() -> List[str]:
    """Return canonical per-tick runtime node order."""
    return list(DEFAULT_RUNTIME_NODE_ORDER)


def handler_node_names() -> Tuple[str, ...]:
    """Return canonical handler node names in timeline order."""
    return DEFAULT_RUNTIME_NODE_ORDER


def handler_nodes_for_component(component: str) -> Tuple[str, ...]:
    """Return runtime node names bound to one component."""
    binding = RUNTIME_COMPONENT_BINDINGS.get(str(component).strip().lower())
    if binding is None:
        return ()
    return tuple(binding.handler_nodes)


__all__ = [
    "ComponentRuntimeBinding",
    "DEFAULT_RUNTIME_NODE_ORDER",
    "RUNTIME_COMPONENT_BINDINGS",
    "build_default_runtime_timeline",
    "executable_components",
    "get_component_bindings",
    "handler_node_names",
    "handler_nodes_for_component",
    "non_executable_components",
]
