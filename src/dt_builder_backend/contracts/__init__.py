"""Canonical engine contract package.

The supported package-root export is `SkeletonContract`, which remains the
package boundary used by authored/compiled package workflows. Stage-1 era
contracts still exist in concrete modules for legacy loaders, but they are no
longer part of the package-root public surface.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORT_MAP = {
    "SkeletonContract": "dt_builder_backend.contracts.skeleton_contract",
}

__all__ = list(_EXPORT_MAP.keys())


def __getattr__(name: str) -> Any:
    module_name = _EXPORT_MAP.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(module_name)
    value = getattr(module, name)
    globals()[name] = value
    return value
