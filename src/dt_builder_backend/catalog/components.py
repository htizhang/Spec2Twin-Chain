"""Canonical component/module catalog."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

MODULE_COMPONENT_MAP: Dict[str, str] = {
    # Core components
    "network": "network",
    "mempool": "mempool",
    "fee_market": "fee_market",
    "mev_pbs": "mev_pbs",
    "consensus": "consensus",
    "consensus_pos": "consensus",
    "consensus_pow": "consensus",
    "consensus_bft": "consensus",
    "consensus_tendermint": "consensus",
    "consensus_tower": "consensus",
    "execution": "execution",
    "execution_evm": "execution",
    "execution_utxo": "execution",
    "execution_parallel": "execution",
    "execution_app": "execution",
    "execution_sealevel": "execution",
    "scripts": "execution",
    "evm": "execution",
    "validation": "consensus",
    "state": "state",
    "state_storage": "state",
    "accounts": "state",
    "da": "da",
    "staking": "staking",
    "distribution": "staking",
    "slashing": "staking",
    "mining": "mining",
    "reference_bitcoin": "mining",
    "oracles": "oracles",
    "bridges": "bridges",
    "ibc": "ibc",
    "l2": "l2",
    "l2_rollups": "l2",
    "governance": "governance",
    "protocols": "protocols",
    "protocols_defi": "protocols",
    "protocols_cosmos": "protocols",
    "programs": "programs",
    "agents": "agents",
    "telemetry": "telemetry",
}

COMPONENT_ALIASES: Dict[str, str] = {
    "evm": "execution",
}

DEFAULT_CORE_MODULES: tuple[str, ...] = (
    "network",
    "mempool",
    "consensus",
    "execution",
    "state",
)


def _normalize(name: str) -> str:
    return str(name).strip().lower()


def module_to_component(name: str) -> Optional[str]:
    """Map a module name to a known component."""
    normalized = _normalize(name)
    if normalized in COMPONENT_ALIASES:
        return COMPONENT_ALIASES[normalized]
    if normalized in MODULE_COMPONENT_MAP:
        return MODULE_COMPONENT_MAP[normalized]
    return None


def normalize_enabled_modules(modules: Iterable[str]) -> List[str]:
    """Normalize enabled modules into a sorted component set."""
    components: Set[str] = set()
    for module in modules:
        component = module_to_component(module)
        if component:
            components.add(component)
        else:
            components.add(_normalize(module))
    return sorted(components)


def known_components() -> List[str]:
    """Return known component names."""
    components = set(MODULE_COMPONENT_MAP.values())
    components.update(COMPONENT_ALIASES.values())
    return sorted(components)


def is_component_enabled(
    component: str,
    enabled_modules: Optional[Iterable[str]] = None,
    modules_config: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Decide if a component is enabled based on design spec and/or module config.

    Priority:
    1) Explicit enabled_modules list from a design spec.
    2) modules_config from DT config (modules.{name}.enabled).
    3) Default to enabled when no constraints exist.
    """
    component_normalized = _normalize(component)

    if enabled_modules:
        normalized_components = normalize_enabled_modules(enabled_modules)
        return component_normalized in normalized_components

    if modules_config:
        if component_normalized in modules_config:
            module_cfg = modules_config.get(component_normalized) or {}
            if isinstance(module_cfg, dict):
                return bool(module_cfg.get("enabled", True))
            return bool(module_cfg)

        mapped_found = False
        for module_name, module_cfg in modules_config.items():
            mapped = module_to_component(module_name)
            if mapped == component_normalized:
                mapped_found = True
                if isinstance(module_cfg, dict) and module_cfg.get("enabled", True):
                    return True
        return False if mapped_found else True

    return True
