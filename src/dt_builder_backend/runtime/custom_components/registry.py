"""Runtime registry for validated custom orchestrator components."""

from __future__ import annotations

from threading import RLock
from typing import Any, Dict, Mapping, Sequence

from .contracts import CustomComponentSpec, NodeHandler

_LOCK = RLock()
_CUSTOM_COMPONENTS: Dict[str, CustomComponentSpec] = {}


def resolve_node_handlers_from_specs(
    base_handlers: Mapping[str, NodeHandler],
    specs: Sequence[CustomComponentSpec],
) -> Dict[str, NodeHandler]:
    """Return base handlers overlaid with explicit component specs."""
    handlers = dict(base_handlers)
    for spec in specs:
        handlers[spec.name] = spec.handler
    return handlers


def extend_timeline_with_component_specs(
    default_timeline: Sequence[str],
    specs: Sequence[CustomComponentSpec],
) -> list[str]:
    """Insert explicit custom components into a timeline."""
    timeline = list(default_timeline)
    for spec in specs:
        node_name = spec.name
        if node_name in timeline:
            continue
        anchor = str(spec.insert_after or "").strip()
        if anchor and anchor in timeline:
            index = max(
                idx for idx, candidate in enumerate(timeline) if candidate == anchor
            )
            timeline.insert(index + 1, node_name)
        else:
            timeline.append(node_name)
    return timeline


def register_custom_component(
    spec: CustomComponentSpec, *, overwrite: bool = False
) -> CustomComponentSpec:
    """Register a validated custom component."""
    name = str(spec.name).strip()
    if not name:
        raise ValueError("custom_component_name_required")
    if spec.component_spec is None:
        raise ValueError("custom_component_requires_component_spec")
    if spec.verifier_verdict is None or spec.verifier_verdict.verdict != "PASS":
        raise ValueError("custom_component_requires_pass_verifier_verdict")
    if spec.validation_report is None or not bool(spec.validation_report.valid):
        raise ValueError("custom_component_requires_valid_validation_report")
    if spec.validation_report.component_name != name:
        raise ValueError("custom_component_validation_report_name_mismatch")
    if spec.validation_report.runtime_prefix != str(spec.runtime_prefix):
        raise ValueError("custom_component_validation_report_prefix_mismatch")

    with _LOCK:
        if not overwrite and name in _CUSTOM_COMPONENTS:
            raise ValueError(f"custom_component_already_registered:{name}")
        _CUSTOM_COMPONENTS[name] = spec
    return spec


def unregister_custom_component(name: str) -> bool:
    """Remove a component from runtime registry."""
    key = str(name).strip()
    with _LOCK:
        return _CUSTOM_COMPONENTS.pop(key, None) is not None


def clear_custom_components() -> None:
    """Clear runtime custom component registry."""
    with _LOCK:
        _CUSTOM_COMPONENTS.clear()


def list_custom_component_specs() -> list[CustomComponentSpec]:
    """Return registered component specs in registration order."""
    with _LOCK:
        return list(_CUSTOM_COMPONENTS.values())


def list_custom_components() -> list[Dict[str, Any]]:
    """Return serializable metadata for registered components."""
    with _LOCK:
        return [
            {
                "name": spec.name,
                "runtime_prefix": spec.runtime_prefix,
                "insert_after": spec.insert_after,
                "mode": spec.mode,
                "replaces": spec.replaces,
                "allowed_state_reads": list(spec.allowed_state_reads),
                "allowed_state_writes": list(spec.allowed_state_writes),
                "required_runtime_keys": list(spec.required_runtime_keys),
                "provided_runtime_keys": list(spec.provided_runtime_keys),
                "metadata": dict(spec.metadata),
            }
            for spec in _CUSTOM_COMPONENTS.values()
        ]


def resolve_node_handlers(
    base_handlers: Mapping[str, NodeHandler],
) -> Dict[str, NodeHandler]:
    """Return base handlers overlaid with custom components."""
    with _LOCK:
        specs = list(_CUSTOM_COMPONENTS.values())
    return resolve_node_handlers_from_specs(base_handlers, specs)


def extend_timeline_with_custom_components(
    default_timeline: Sequence[str],
) -> list[str]:
    """Insert custom components into timeline after requested anchors."""
    with _LOCK:
        specs = list(_CUSTOM_COMPONENTS.values())
    return extend_timeline_with_component_specs(default_timeline, specs)
