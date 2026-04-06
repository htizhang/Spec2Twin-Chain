"""Canonical runtime timeline for blockchain component handlers."""

from __future__ import annotations

from typing import Any, List, Mapping, Sequence, Set

from dt_builder_backend.catalog.components import (
    module_to_component,
    normalize_enabled_modules,
)
from dt_builder_backend.runtime.component_bindings import (
    build_default_runtime_timeline,
    executable_components,
    handler_nodes_for_component,
)
from dt_builder_backend.runtime.custom_components import (
    CustomComponentSpec,
    extend_timeline_with_component_specs,
    extend_timeline_with_custom_components,
)

DEFAULT_NODE_ORDER = build_default_runtime_timeline()
_ALWAYS_ON_NODES = {"telemetry", "invariants", "decide"}


def _enabled_components_from_config(config: Mapping[str, Any] | None) -> Set[str]:
    if not isinstance(config, Mapping):
        return set(executable_components())

    selected: Set[str] = set()

    enabled_modules = config.get("enabled_modules")
    if isinstance(enabled_modules, list):
        selected.update(normalize_enabled_modules(enabled_modules))

    modules_cfg = config.get("modules")
    if isinstance(modules_cfg, Mapping):
        for module_name, module_cfg in modules_cfg.items():
            enabled = True
            if isinstance(module_cfg, Mapping):
                enabled = bool(module_cfg.get("enabled", True))
            elif isinstance(module_cfg, bool):
                enabled = module_cfg
            if not enabled:
                continue
            mapped = module_to_component(str(module_name))
            selected.add(mapped or str(module_name).strip().lower())

    components_cfg = config.get("components")
    if isinstance(components_cfg, Mapping):
        for component_name in components_cfg.keys():
            mapped = module_to_component(str(component_name))
            selected.add(mapped or str(component_name).strip().lower())

    selected = {name for name in selected if name in set(executable_components())}
    if not selected:
        return set(executable_components())
    return selected


def build_timeline(
    profile: Any,
    *,
    config: Mapping[str, Any] | None = None,
    include_custom: bool = True,
    custom_component_specs: Sequence[CustomComponentSpec] | None = None,
) -> List[str]:
    """Build per-tick node order for runtime execution."""
    _ = profile  # Timeline shape is driven by enabled components in config.
    enabled_components = _enabled_components_from_config(config)

    required_nodes: Set[str] = set(_ALWAYS_ON_NODES)
    for component in enabled_components:
        required_nodes.update(handler_nodes_for_component(component))

    timeline = [node for node in DEFAULT_NODE_ORDER if node in required_nodes]
    for node in sorted(required_nodes):
        if node not in timeline:
            timeline.append(node)

    if custom_component_specs is not None:
        timeline = extend_timeline_with_component_specs(
            timeline,
            list(custom_component_specs),
        )
    elif include_custom:
        timeline = extend_timeline_with_custom_components(timeline)
    return timeline


__all__ = ["DEFAULT_NODE_ORDER", "build_timeline"]
