"""Catalog-backed chain profile loader."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dt_builder_backend.catalog.governance.provenance import (
    build_pack_provenance,
)
from dt_builder_backend.catalog.governance.versioning import (
    compatibility_diagnostics,
    load_spec_version,
    normalize_semver,
    parse_compatibility_window,
)

from .aliases import canonicalize_chain_profile
from .chain_profiles import (
    available_chain_profiles,
    default_profiles_dir,
    resolve_profile_path,
)
from .components import normalize_enabled_modules


@dataclass
class ChainProfile:
    """Represents a chain-specific profile."""

    name: str
    consensus_type: str
    execution_model: str
    component_defaults: Dict[str, Any]
    component_overrides: Dict[str, Any]
    disabled_components: List[str]
    enabled_components: List[str]
    description: str
    profile_version: str = "1.0.0"
    compatibility_window: Dict[str, str] = field(default_factory=dict)
    provenance: Dict[str, Any] = field(default_factory=dict)
    diagnostics: List[str] = field(default_factory=list)

    def get_component_config(
        self, component_name: str, base_config: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Get configuration for component with profile-specific overrides."""
        config = base_config.copy() if base_config else {}

        if component_name in self.component_defaults:
            defaults = self.component_defaults[component_name]
            if isinstance(defaults, dict):
                config.update(defaults)

        if component_name in self.component_overrides:
            overrides = self.component_overrides[component_name]
            if isinstance(overrides, dict):
                config.update(overrides)

        return config

    def is_component_enabled(self, component_name: str) -> bool:
        """Check if component is enabled in this profile."""
        if component_name in self.disabled_components:
            return False
        if self.enabled_components and component_name not in self.enabled_components:
            return False
        return True


class ProfileLoader:
    """Convenience loader for shipped chain-profile presets.

    The canonical schema/contract path still lives under ``catalog.spec``; this
    loader exists to read shipped profile JSON and expose compatibility-oriented
    profile metadata without acting as the canonical config-construction path.
    """

    def __init__(self, profiles_dir: Optional[Path] = None) -> None:
        self.profiles_dir = profiles_dir or default_profiles_dir()
        self._profile_cache: Dict[str, ChainProfile] = {}
        spec_dir = Path(__file__).resolve().parents[1] / "spec"
        self.spec_version = load_spec_version(spec_dir)

    @property
    def valid_profiles(self) -> List[str]:
        return available_chain_profiles()

    def load_profile(self, profile_name: str) -> ChainProfile:
        """Load a chain profile by name."""
        canonical_name = canonicalize_chain_profile(profile_name)
        valid = set(self.valid_profiles)
        if canonical_name not in valid:
            raise ValueError(f"Unknown profile: {profile_name}. Valid: {sorted(valid)}")

        if canonical_name in self._profile_cache:
            return self._profile_cache[canonical_name]

        profile_path = resolve_profile_path(canonical_name, self.profiles_dir)
        if not profile_path.exists():
            raise FileNotFoundError(f"Profile file not found: {profile_path}")

        with open(profile_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError(f"Profile {canonical_name} must be a JSON object.")

        profile = self._parse_profile(canonical_name, payload, profile_path)
        self._profile_cache[canonical_name] = profile
        return profile

    def merge_profile_with_config(
        self, profile_name: str, user_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Raise a clear error for the deprecated merge helper.

        The loader remains available for compatibility profile inspection, but
        canonical config construction must flow through the schema-backed
        contract path under ``dt_builder_backend.catalog.spec``.
        """
        raise NotImplementedError(
            "profile_loader_merge_helper_removed_use_canonical_dt_contract_path"
        )

    def get_available_profiles(self) -> List[str]:
        """Get list of available profile names."""
        return list(self.valid_profiles)

    def get_profile_diagnostics(self, profile_name: str) -> List[str]:
        """Return compatibility/provenance diagnostics for a profile."""
        profile = self.load_profile(profile_name)
        return list(profile.diagnostics or [])

    def validate_profile_compatibility(
        self, profile_name: str, component_list: List[str]
    ) -> Tuple[bool, List[str]]:
        """Validate that components are compatible with profile."""
        profile = self.load_profile(profile_name)
        incompatibilities = []
        for component in component_list:
            if not profile.is_component_enabled(component):
                incompatibilities.append(
                    f"Component '{component}' is disabled in profile '{profile.name}'"
                )
        return len(incompatibilities) == 0, incompatibilities

    def _parse_profile(
        self, profile_name: str, profile_data: Dict[str, Any], profile_path: Path
    ) -> ChainProfile:
        """Parse profile JSON data into ChainProfile object."""
        metadata = profile_data.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}

        raw_profile_version = (
            metadata.get("profile_version")
            or profile_data.get("profile_version")
            or profile_data.get("compatibility_version")
            or "1.0.0"
        )
        profile_version, version_diagnostics = normalize_semver(
            raw_profile_version, default="1.0.0"
        )
        compatibility_window, window_diagnostics = parse_compatibility_window(
            profile_data, default_version=profile_version
        )
        compatibility_notes = compatibility_diagnostics(
            artifact_label=f"profile:{profile_name}",
            artifact_version=profile_version,
            spec_version=self.spec_version,
            window=compatibility_window,
        )
        diagnostics = version_diagnostics + window_diagnostics + compatibility_notes
        provenance = build_pack_provenance(
            payload=profile_data,
            source_path=str(profile_path),
            artifact_type="profile",
            artifact_version=profile_version,
            compatibility_window=compatibility_window,
        )

        raw_component_defaults = profile_data.get("component_defaults", {}) or {}
        component_defaults = (
            dict(raw_component_defaults) if isinstance(raw_component_defaults, dict) else {}
        )
        raw_component_overrides = (
            profile_data.get("component_overrides")
            or profile_data.get("parameter_overrides")
            or {}
        )
        component_overrides = (
            dict(raw_component_overrides)
            if isinstance(raw_component_overrides, dict)
            else {}
        )
        raw_disabled = profile_data.get(
            "disabled_components", profile_data.get("disabled_modules", [])
        )
        raw_enabled = profile_data.get(
            "enabled_components", profile_data.get("enabled_modules", [])
        )
        disabled_components = (
            [str(item).strip().lower() for item in raw_disabled if str(item).strip()]
            if isinstance(raw_disabled, list)
            else []
        )
        enabled_components = (
            normalize_enabled_modules(raw_enabled)
            if isinstance(raw_enabled, list)
            else []
        )
        return ChainProfile(
            name=profile_name,
            consensus_type=profile_data.get("consensus_type", "unknown"),
            execution_model=profile_data.get("execution_model", "unknown"),
            component_defaults=component_defaults,
            component_overrides=component_overrides,
            disabled_components=disabled_components,
            enabled_components=enabled_components,
            description=profile_data.get("description", ""),
            profile_version=profile_version,
            compatibility_window=compatibility_window,
            provenance=provenance,
            diagnostics=diagnostics,
        )


_loader_instance: ProfileLoader | None = None


def get_profile_loader() -> ProfileLoader:
    """Get global profile loader (singleton)."""
    global _loader_instance
    if _loader_instance is None:
        _loader_instance = ProfileLoader()
    return _loader_instance


def load_profile(profile_name: str) -> ChainProfile:
    """Load a chain profile."""
    return get_profile_loader().load_profile(profile_name)


def merge_profile_with_config(
    profile_name: str, user_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Raise a clear error for the deprecated module-level merge helper."""
    raise NotImplementedError(
        "profile_loader_merge_helper_removed_use_canonical_dt_contract_path"
    )
