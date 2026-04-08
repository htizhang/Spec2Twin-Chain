"""Custom component synthesis utilities for the orchestrator."""

from .contracts import (
    ComponentSafetyPolicy,
    ComponentValidationOutcome,
    ComponentValidationReport,
    CustomComponentSpec,
    NodeHandler,
)
from .validator import (
    default_component_policy,
    materialize_custom_component_spec,
    normalize_runtime_prefix,
    validate_component_handler_code,
)
from .package_loader import (
    clear_compiled_component_spec_cache,
    load_compiled_component_specs,
)
from .registry import (
    build_runtime_overlay,
    clear_custom_components,
    extend_timeline_with_component_specs,
    extend_timeline_with_custom_components,
    list_custom_component_specs,
    list_custom_components,
    register_custom_component,
    resolve_node_handlers_from_specs,
    resolve_node_handlers,
    unregister_custom_component,
)

__all__ = [
    "NodeHandler",
    "CustomComponentSpec",
    "ComponentSafetyPolicy",
    "ComponentValidationReport",
    "ComponentValidationOutcome",
    "normalize_runtime_prefix",
    "default_component_policy",
    "materialize_custom_component_spec",
    "validate_component_handler_code",
    "clear_compiled_component_spec_cache",
    "load_compiled_component_specs",
    "build_runtime_overlay",
    "register_custom_component",
    "unregister_custom_component",
    "clear_custom_components",
    "list_custom_components",
    "list_custom_component_specs",
    "resolve_node_handlers_from_specs",
    "resolve_node_handlers",
    "extend_timeline_with_component_specs",
    "extend_timeline_with_custom_components",
]
