"""Compatibility re-export surface for legacy governance imports."""

from dt_builder_backend.catalog.governance.capability import (
    CapabilityReport,
    ComponentCapabilityRow,
    build_capability_report,
    capability_matrix,
    detect_layer_drift,
)
from dt_builder_backend.catalog.governance.compatibility import (
    is_version_compatible,
    profile_lookup_keys,
)
from dt_builder_backend.catalog.governance.policy import (
    apply_module_policy,
    build_profile_metadata,
)
from dt_builder_backend.catalog.governance.provenance import (
    build_config_metadata,
    compute_config_hash,
)
from dt_builder_backend.catalog.governance.safety import ComponentSafetyPolicy
from dt_builder_backend.catalog.governance.versioning import load_spec_version

__all__ = [
    "ComponentCapabilityRow",
    "CapabilityReport",
    "build_capability_report",
    "capability_matrix",
    "detect_layer_drift",
    "is_version_compatible",
    "profile_lookup_keys",
    "apply_module_policy",
    "build_profile_metadata",
    "build_config_metadata",
    "compute_config_hash",
    "ComponentSafetyPolicy",
    "load_spec_version",
]
