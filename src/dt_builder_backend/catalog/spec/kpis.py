"""
KPI registry and calculator interface.

Re-exports KPI calculators from kpi_calculators.py and provides
unified registry interface for KPI management.
"""

from typing import Any, Dict, List, Optional

from dt_builder_backend.catalog.spec.kpi_calculators import (
    DEFAULT_CALCULATOR,
    KPICategory,
    KPIDefinition,
)
from dt_builder_backend.catalog.spec.kpi_calculators import KPIRegistry as _KPIRegistry

# Re-export for convenience
__all__ = [
    "KPIRegistry",
    "KPIDefinition",
    "KPICategory",
    "get_kpi_registry",
    "calculate_all_kpis",
]


class KPIRegistry(_KPIRegistry):
    """
    Extended KPI Registry with additional convenience methods.

    Wraps the base KPIRegistry from kpi_calculators.py with
    additional query and calculation utilities.
    """

    def get_kpi(self, name: str) -> Optional[KPIDefinition]:
        """Get KPI definition by name."""
        return self._kpis.get(name)

    def get_component_kpis(self, component: str) -> List[KPIDefinition]:
        """Get all KPIs for a component category."""
        # Map component names to categories
        category_map = {
            "network": KPICategory.NETWORK,
            "mempool": KPICategory.MEMPOOL,
            "fee_market": KPICategory.FEE_MARKET,
            "mev_pbs": KPICategory.MEV_PBS,
            "consensus": KPICategory.CONSENSUS,
            "evm": KPICategory.EVM,
            "execution": KPICategory.EVM,
            "state": KPICategory.STATE,
            "da": KPICategory.DA,
            "staking": KPICategory.STAKING,
            "oracles": KPICategory.ORACLES,
            "bridges": KPICategory.BRIDGES,
            "l2": KPICategory.L2,
            "ibc": KPICategory.IBC,
            "protocols": KPICategory.PROTOCOLS,
            "programs": KPICategory.PROGRAMS,
            "governance": KPICategory.GOVERNANCE,
            "mining": KPICategory.MINING,
            "agents": KPICategory.AGENTS,
            "telemetry": KPICategory.OVERALL,
        }

        category = category_map.get(component.lower())
        if category is None:
            return []

        return [kpi for kpi in self._kpis.values() if kpi.category == category]

    def get_all_kpis(self) -> List[KPIDefinition]:
        """Get all registered KPIs."""
        return list(self._kpis.values())

    def get_kpi_names(self) -> List[str]:
        """Get list of all KPI names."""
        return list(self._kpis.keys())

    def get_categories(self) -> List[KPICategory]:
        """Get list of all KPI categories."""
        return list(KPICategory)


# Singleton instance
_registry = None


def get_kpi_registry() -> KPIRegistry:
    """Get the global KPI registry (singleton)."""
    global _registry
    if _registry is None:
        _registry = KPIRegistry()
    return _registry


def calculate_all_kpis(telemetry: Dict[str, Any]) -> Dict[str, Any]:
    """
    Calculate all applicable KPIs from telemetry data.

    Args:
        telemetry: Dictionary of telemetry data from simulation

    Returns:
        Dictionary mapping KPI names to calculated values
    """
    telemetry = telemetry or {}
    results = DEFAULT_CALCULATOR.calculate_all_kpis(telemetry)

    # Preserve direct telemetry-provided KPI values for compatibility.
    registry = get_kpi_registry()
    for kpi_def in registry.get_all_kpis():
        dotted_key = f"{kpi_def.category.value}.{kpi_def.name}"
        if dotted_key in telemetry and kpi_def.name not in results:
            results[kpi_def.name] = telemetry[dotted_key]
        elif kpi_def.name in telemetry and kpi_def.name not in results:
            results[kpi_def.name] = telemetry[kpi_def.name]

    return results


def get_kpi_definition(kpi_name: str) -> Optional[KPIDefinition]:
    """
    Get the definition for a specific KPI.

    Args:
        kpi_name: Name of the KPI

    Returns:
        KPIDefinition if found, None otherwise
    """
    registry = get_kpi_registry()
    return registry.get_kpi(kpi_name)


def get_kpis_by_category(category: KPICategory) -> List[KPIDefinition]:
    """
    Get all KPIs for a specific category.

    Args:
        category: KPICategory enum value

    Returns:
        List of KPI definitions in that category
    """
    registry = get_kpi_registry()
    return [kpi for kpi in registry.get_all_kpis() if kpi.category == category]
