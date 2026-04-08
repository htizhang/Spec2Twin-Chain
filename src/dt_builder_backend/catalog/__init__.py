"""Canonical blockchain catalog exports."""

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
from .loader import ChainProfile, ProfileLoader, get_profile_loader
from .registry import (
    get_catalog_snapshot,
    load_component_manifests,
    validate_catalog_consistency,
    validate_manifest_coverage,
)
from .templates import DEFAULT_INTERACTION_TEMPLATE

__all__ = [
    "CHAIN_PROFILE_ALIASES",
    "ChainProfile",
    "DEFAULT_CHAIN_PROFILE",
    "DEFAULT_EXECUTION_PROFILE",
    "DEFAULT_INTERACTION_TEMPLATE",
    "ProfileLoader",
    "available_chain_profiles",
    "canonicalize_chain_profile",
    "canonical_execution_profile",
    "default_profiles_dir",
    "default_enabled_modules",
    "default_stage1_objectives",
    "default_stage1_parameter_bounds",
    "get_catalog_snapshot",
    "get_profile_loader",
    "known_components",
    "load_component_manifests",
    "module_to_component",
    "normalize_enabled_modules",
    "resolve_profile_path",
    "validate_catalog_consistency",
    "validate_manifest_coverage",
]
