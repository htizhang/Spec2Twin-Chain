"""Canonical blockchain catalog exports.

The schema-backed contract path under ``dt_builder_backend.catalog.spec`` is the
canonical surface. The profile loader remains available from
``dt_builder_backend.catalog.loader`` as a legacy convenience helper, but it is
not re-exported here as the primary public entrypoint.
"""

from .aliases import CHAIN_PROFILE_ALIASES, canonicalize_chain_profile
from .chain_profiles import (
    available_chain_profiles,
    default_profiles_dir,
    resolve_profile_path,
)
from .components import known_components, module_to_component, normalize_enabled_modules
from .defaults import (
    DEFAULT_CHAIN_PROFILE,
    default_enabled_modules,
    default_stage1_objectives,
    default_stage1_parameter_bounds,
)
from .execution_profiles import (
    DEFAULT_EXECUTION_PROFILE,
    canonical_execution_profile,
)
from .registry import (
    get_catalog_snapshot,
    load_component_manifests,
    validate_catalog_consistency,
    validate_manifest_coverage,
)
from .templates import DEFAULT_INTERACTION_TEMPLATE

__all__ = [
    "CHAIN_PROFILE_ALIASES",
    "DEFAULT_CHAIN_PROFILE",
    "DEFAULT_EXECUTION_PROFILE",
    "DEFAULT_INTERACTION_TEMPLATE",
    "available_chain_profiles",
    "canonicalize_chain_profile",
    "canonical_execution_profile",
    "default_profiles_dir",
    "default_enabled_modules",
    "default_stage1_objectives",
    "default_stage1_parameter_bounds",
    "get_catalog_snapshot",
    "known_components",
    "load_component_manifests",
    "module_to_component",
    "normalize_enabled_modules",
    "resolve_profile_path",
    "validate_catalog_consistency",
    "validate_manifest_coverage",
]
