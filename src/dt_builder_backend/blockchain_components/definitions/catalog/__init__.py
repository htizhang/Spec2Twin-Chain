"""Compatibility re-export surface for legacy catalog imports.

The canonical catalog entrypoint lives under ``dt_builder_backend.catalog`` and
the schema-backed contract path lives under ``dt_builder_backend.catalog.spec``.
Legacy loader helpers are intentionally not re-exported from this compatibility
surface.
"""

from dt_builder_backend.catalog.aliases import (
    CHAIN_PROFILE_ALIASES,
    canonicalize_chain_profile,
)
from dt_builder_backend.catalog.chain_profiles import (
    available_chain_profiles,
    default_profiles_dir,
    resolve_profile_path,
)
from dt_builder_backend.catalog.components import (
    COMPONENT_ALIASES,
    MODULE_COMPONENT_MAP,
    is_component_enabled,
    known_components,
    module_to_component,
    normalize_enabled_modules,
)
from dt_builder_backend.catalog.defaults import (
    DEFAULT_CHAIN_PROFILE,
    DEFAULT_ENABLED_MODULES,
    DEFAULT_STAGE1_OBJECTIVES,
    DEFAULT_STAGE1_PARAMETER_BOUNDS,
    default_enabled_modules,
    default_stage1_objectives,
    default_stage1_parameter_bounds,
)
from dt_builder_backend.catalog.execution_profiles import (
    DETERMINISTIC_OPT_PROFILE,
    DEFAULT_EXECUTION_PROFILE,
    EXECUTION_PROFILE_ALIASES,
    PRODUCTION_REALISTIC_PROFILE,
    canonical_execution_profile,
)
from dt_builder_backend.catalog.models import (
    CatalogSnapshot,
    ComponentManifest,
    RuntimeBindingDescriptor,
)
from dt_builder_backend.catalog.registry import (
    component_manifests_dir,
    get_catalog_snapshot,
    load_component_manifests,
    validate_manifest_coverage,
)
from dt_builder_backend.catalog.templates import (
    DEFAULT_INTERACTION_TEMPLATE,
    KNOWN_INTERACTION_TEMPLATES,
)

__all__ = [
    "CHAIN_PROFILE_ALIASES",
    "canonicalize_chain_profile",
    "available_chain_profiles",
    "default_profiles_dir",
    "resolve_profile_path",
    "COMPONENT_ALIASES",
    "MODULE_COMPONENT_MAP",
    "is_component_enabled",
    "known_components",
    "module_to_component",
    "normalize_enabled_modules",
    "CatalogSnapshot",
    "ComponentManifest",
    "RuntimeBindingDescriptor",
    "component_manifests_dir",
    "get_catalog_snapshot",
    "load_component_manifests",
    "validate_manifest_coverage",
    "DETERMINISTIC_OPT_PROFILE",
    "DEFAULT_EXECUTION_PROFILE",
    "EXECUTION_PROFILE_ALIASES",
    "PRODUCTION_REALISTIC_PROFILE",
    "canonical_execution_profile",
    "DEFAULT_CHAIN_PROFILE",
    "DEFAULT_ENABLED_MODULES",
    "DEFAULT_STAGE1_OBJECTIVES",
    "DEFAULT_STAGE1_PARAMETER_BOUNDS",
    "default_enabled_modules",
    "default_stage1_objectives",
    "default_stage1_parameter_bounds",
    "DEFAULT_INTERACTION_TEMPLATE",
    "KNOWN_INTERACTION_TEMPLATES",
]
