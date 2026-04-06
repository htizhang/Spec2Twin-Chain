"""Canonical defaults for blockchain component selection and hints."""

from __future__ import annotations

from typing import Dict, List, Tuple

DEFAULT_CHAIN_PROFILE = "evm-pos"
DEFAULT_ENABLED_MODULES: Tuple[str, ...] = (
    "network",
    "mempool",
    "consensus",
    "execution",
)
DEFAULT_STAGE1_OBJECTIVES: Dict[str, float] = {"blocksim_fit_error": 1.0}
DEFAULT_STAGE1_PARAMETER_BOUNDS: Dict[str, Tuple[int, int]] = {
    "consensus.slot_duration_sec": (8, 16)
}


def default_enabled_modules() -> List[str]:
    """Return canonical default module set for Stage-1 design scaffolding."""
    return list(DEFAULT_ENABLED_MODULES)


def default_stage1_objectives() -> Dict[str, float]:
    """Return canonical default Stage-1 objective weights."""
    return dict(DEFAULT_STAGE1_OBJECTIVES)


def default_stage1_parameter_bounds() -> Dict[str, List[int]]:
    """Return canonical Stage-1 parameter-bound hint values."""
    return {
        key: [int(bounds[0]), int(bounds[1])]
        for key, bounds in DEFAULT_STAGE1_PARAMETER_BOUNDS.items()
    }
