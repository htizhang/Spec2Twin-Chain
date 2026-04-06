"""
Digital Twin Contract - Core specification loading and validation.

This module implements the DT Contract system that governs all digital twin instances.
It provides schema validation, parameter bounds checking, and formal property verification.
"""

import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import jsonschema
from dt_builder_backend.catalog.chain_profiles import (
    available_chain_profiles,
    resolve_profile_path,
)
from dt_builder_backend.catalog.governance.compatibility import profile_lookup_keys
from dt_builder_backend.catalog.governance.policy import (
    apply_module_policy,
    build_profile_metadata,
)
from dt_builder_backend.catalog.governance.provenance import (
    build_config_metadata,
    compute_config_hash as compute_config_hash_provenance,
)
from dt_builder_backend.catalog.governance.versioning import load_spec_version


class ChainProfile(str, Enum):
    """Supported blockchain family profiles."""

    EVM_POS = "evm-pos"
    EVM_POW = "evm-pow"
    TENDERMINT = "tendermint"
    SOLANA = "solana"
    BITCOIN = "bitcoin"
    BITCOIN_REFERENCE = "bitcoin-reference"


@dataclass
class ComponentConfig:
    """Base class for component configurations."""

    component_type: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def validate_bounds(self, schema: Dict[str, Any]) -> List[str]:
        """Validate parameter values against schema bounds."""
        errors = []
        component_schema = (
            schema.get("properties", {})
            .get("components", {})
            .get("properties", {})
            .get(self.component_type, {})
        )
        param_props = component_schema.get("properties", {})

        for param_name, value in self.parameters.items():
            if param_name in param_props:
                prop = param_props[param_name]
                if "minimum" in prop and value < prop["minimum"]:
                    errors.append(
                        f"{self.component_type}.{param_name}: {value} < minimum {prop['minimum']}"
                    )
                if "maximum" in prop and value > prop["maximum"]:
                    errors.append(
                        f"{self.component_type}.{param_name}: {value} > maximum {prop['maximum']}"
                    )
                if "enum" in prop and value not in prop["enum"]:
                    errors.append(
                        f"{self.component_type}.{param_name}: {value} not in {prop['enum']}"
                    )

        return errors


class DTContract:
    """
    Digital Twin Contract - manages specification loading, validation, and enforcement.

    This class serves as the single source of truth for all DT configurations and ensures
    that all components operate within their specified bounds and constraints.
    """

    def __init__(self, spec_dir: Optional[Path] = None):
        """Initialize the DT Contract with specification directory."""
        if spec_dir is None:
            spec_dir = Path(__file__).parent

        self.spec_dir = Path(spec_dir)
        self.version = self._load_version()
        self.schema = self._load_schema()
        self.profiles = self._load_profiles()
        self._validator = jsonschema.Draft7Validator(self.schema)

    def _load_version(self) -> str:
        """Load the specification version."""
        return load_spec_version(self.spec_dir)

    def _load_schema(self) -> Dict[str, Any]:
        """Load the JSON schema."""
        schema_file = self.spec_dir / "schema.json"
        if not schema_file.exists():
            raise FileNotFoundError(f"Schema file not found: {schema_file}")

        with open(schema_file, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict):
            raise ValueError("Schema root must be a JSON object.")
        return payload

    def _load_profiles(self) -> Dict[str, Dict[str, Any]]:
        """Load chain-family profiles."""
        profiles: Dict[str, Dict[str, Any]] = {}
        for profile_name in available_chain_profiles():
            profile_file = resolve_profile_path(profile_name)
            with open(profile_file, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                raise ValueError(f"Profile {profile_name} must be a JSON object.")
            profiles[profile_name] = payload

        return profiles

    def create_config(
        self,
        chain_profile: str = "evm-pos",
        parameter_overrides: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Create a validated DT configuration.

        Args:
            chain_profile: Target blockchain family
            parameter_overrides: Component parameter overrides

        Returns:
            Validated configuration dictionary
        """
        # Start with schema defaults
        config = self._extract_defaults(self.schema)
        config["spec_version"] = self.version
        config["chain_profile"] = chain_profile

        # Apply profile defaults and module configuration
        profile_key = None
        for candidate in profile_lookup_keys(chain_profile):
            if candidate in self.profiles:
                profile_key = candidate
                break
        if profile_key is not None:
            config = self._apply_profile(config, self.profiles[profile_key])

        # Apply parameter overrides
        if parameter_overrides:
            config = self._merge_config(config, parameter_overrides)

        # Validate the final configuration
        self.validate_config(config)

        return config

    def validate_config(self, config: Dict[str, Any]) -> None:
        """
        Validate a configuration against the schema and constraints.

        Args:
            config: Configuration to validate

        Raises:
            ValidationError: If configuration is invalid
        """
        # JSON Schema validation
        errors = sorted(self._validator.iter_errors(config), key=lambda e: e.path)
        if errors:
            filtered_errors = []
            for error in errors:
                # Allow extra component parameters without failing validation.
                if (
                    error.validator == "additionalProperties"
                    and len(error.path) >= 2
                    and error.path[0] == "components"
                ):
                    continue
                filtered_errors.append(error)

            if filtered_errors:
                error_messages = [
                    f"{'.'.join(str(p) for p in error.path)}: {error.message}"
                    for error in filtered_errors
                ]
                raise ValueError(
                    "Schema validation failed:\n" + "\n".join(error_messages)
                )

        # Component bounds validation
        bound_errors = []
        components = config.get("components", {})
        for component_type, component_params in components.items():
            if isinstance(component_params, dict):
                comp_config = ComponentConfig(component_type, component_params)
                bound_errors.extend(comp_config.validate_bounds(self.schema))

        if bound_errors:
            raise ValueError(
                "Parameter bounds validation failed:\n" + "\n".join(bound_errors)
            )

        # Formal property validation
        self._validate_formal_properties(config)

    def _validate_formal_properties(self, config: Dict[str, Any]) -> None:
        """Validate formal properties and invariants."""
        components = config.get("components", {})

        # Cross-component consistency checks
        if "fee_market" in components and "mempool" in components:
            target_gas = components["fee_market"].get("target_gas", 15000000)
            max_gas = components["fee_market"].get("max_gas", 30000000)
            if target_gas >= max_gas:
                raise ValueError("fee_market.target_gas must be < fee_market.max_gas")

        if "consensus" in components:
            slot_duration = components["consensus"].get("slot_duration_sec", 12)
            epoch_length = components["consensus"].get("epoch_length", 32)
            if slot_duration * epoch_length > 86400:  # 1 day
                raise ValueError("consensus epoch duration too long (> 1 day)")

        if "staking" in components:
            min_balance = components["staking"].get("min_validator_balance", 32)
            max_balance = components["staking"].get("max_validator_balance", 2048)
            if min_balance >= max_balance:
                raise ValueError(
                    "staking.min_validator_balance must be < max_validator_balance"
                )

        # Protocol-specific invariants
        protocols = components.get("protocols", {})
        if "lending" in protocols:
            lending = protocols["lending"]
            liquidation_threshold = lending.get("liquidation_threshold_bps", 8500)
            liquidation_bonus = lending.get("liquidation_bonus_bps", 500)
            if liquidation_threshold <= liquidation_bonus:
                raise ValueError(
                    "lending liquidation_threshold must be > liquidation_bonus"
                )

        if "stablecoin" in protocols:
            stablecoin = protocols["stablecoin"]
            collateral_ratio = stablecoin.get("collateral_ratio_bps", 15000)
            liquidation_ratio = stablecoin.get("liquidation_ratio_bps", 13000)
            if collateral_ratio <= liquidation_ratio:
                raise ValueError(
                    "stablecoin collateral_ratio must be > liquidation_ratio"
                )

    def _extract_defaults(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Extract default values from schema."""
        defaults: Dict[str, Any] = {}

        def extract_from_properties(
            props: Dict[str, Any], target: Dict[str, Any]
        ) -> None:
            for key, value in props.items():
                if isinstance(value, dict):
                    if "default" in value:
                        target[key] = value["default"]
                    elif "properties" in value:
                        target[key] = {}
                        extract_from_properties(value["properties"], target[key])

        if "properties" in schema:
            extract_from_properties(schema["properties"], defaults)

        return defaults

    def _apply_profile(
        self, config: Dict[str, Any], profile: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Apply chain family profile with module enabling/disabling and parameter overrides.

        Per methodology Phase 9.1: merge profile defaults into user configs and
        enable/disable incompatible modules (e.g., PBS off on Bitcoin profile).
        """
        result = config.copy()

        # Apply parameter overrides
        if "parameter_overrides" in profile:
            if "components" not in result:
                result["components"] = {}
            result["components"] = self._merge_config(
                result["components"], profile["parameter_overrides"]
            )

        # Handle module enabling/disabling
        enabled_modules = profile.get("enabled_modules", [])
        disabled_modules = profile.get("disabled_modules", [])

        apply_module_policy(
            result,
            enabled_modules=enabled_modules,
            disabled_modules=disabled_modules,
        )
        result["profile_metadata"] = build_profile_metadata(profile)

        # Apply invariants if present
        if "invariants" in profile:
            if "invariants" not in result:
                result["invariants"] = {}
            result["invariants"] = self._merge_config(
                result["invariants"], profile["invariants"]
            )

        # Apply KPI targets if present
        if "kpi_targets" in profile:
            if "kpi_targets" not in result:
                result["kpi_targets"] = {}
            result["kpi_targets"] = self._merge_config(
                result["kpi_targets"], profile["kpi_targets"]
            )

        return result

    def _merge_config(
        self, base: Dict[str, Any], override: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Deep merge configuration dictionaries."""
        result = base.copy()

        for key, value in override.items():
            if (
                key in result
                and isinstance(result[key], dict)
                and isinstance(value, dict)
            ):
                result[key] = self._merge_config(result[key], value)
            else:
                result[key] = value

        return result

    def get_component_config(
        self, config: Dict[str, Any], component_type: str
    ) -> ComponentConfig:
        """Extract and validate configuration for a specific component."""
        components = config.get("components", {})
        if component_type not in components:
            raise ValueError(f"Component {component_type} not found in configuration")

        params = components[component_type]

        return ComponentConfig(
            component_type=component_type,
            parameters=params,
            enabled=True,
        )

    def compute_config_hash(self, config: Dict[str, Any]) -> str:
        """Compute a deterministic hash of the configuration."""
        return compute_config_hash_provenance(config)

    def is_module_enabled(self, config: Dict[str, Any], module_name: str) -> bool:
        """Check if a module is enabled in the configuration."""
        modules = config.get("modules", {})
        module_config = modules.get(module_name)
        if isinstance(module_config, dict):
            return bool(module_config.get("enabled", True))
        if module_config is None:
            return True
        return bool(module_config)

    def get_compatible_profiles(self, required_modules: List[str]) -> List[str]:
        """Get list of profiles that support all required modules."""
        compatible = []

        for profile_name, profile in self.profiles.items():
            enabled_modules = set(profile.get("enabled_modules", []))
            disabled_modules = set(profile.get("disabled_modules", []))

            # Check if all required modules are enabled and none are disabled
            if set(required_modules).issubset(enabled_modules) and not set(
                required_modules
            ).intersection(disabled_modules):
                compatible.append(profile_name)

        return compatible

    def get_profile_info(self, profile_name: str) -> Optional[Dict[str, Any]]:
        """Get detailed information about a specific profile."""
        if profile_name not in self.profiles:
            return None

        profile = self.profiles[profile_name]
        return {
            "name": profile.get("profile_name"),
            "description": profile.get("description"),
            "compatibility_version": profile.get("compatibility_version"),
            "enabled_modules": profile.get("enabled_modules", []),
            "disabled_modules": profile.get("disabled_modules", []),
            "parameter_count": len(profile.get("parameter_overrides", {})),
            "invariant_count": len(profile.get("invariants", {})),
            "kpi_targets": list(profile.get("kpi_targets", {}).keys()),
            "compatibility_notes": profile.get("compatibility_notes", {}),
        }

    def list_profiles(self) -> List[str]:
        """List all available chain family profiles."""
        return list(self.profiles.keys())

    def export_config(self, config: Dict[str, Any], output_path: Path) -> None:
        """Export a validated configuration to file."""
        self.validate_config(config)

        # Add metadata
        config_with_meta = config.copy()
        config_with_meta["_metadata"] = build_config_metadata(config, self.version)

        with open(output_path, "w") as f:
            json.dump(config_with_meta, f, indent=2)

    def load_config(self, config_path: Path) -> Dict[str, Any]:
        """Load and validate a configuration from file."""
        with open(config_path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict):
            raise ValueError(f"Config {config_path} must be a JSON object.")
        config = payload

        # Check spec version compatibility
        if config.get("spec_version") != self.version:
            print(
                f"Warning: Config spec version {config.get('spec_version')} != current {self.version}"
            )

        # Remove metadata for validation
        if "_metadata" in config:
            config = {k: v for k, v in config.items() if k != "_metadata"}

        self.validate_config(config)
        return config


# Global instance for easy access
DEFAULT_CONTRACT = DTContract()


def create_config(**kwargs: Any) -> Dict[str, Any]:
    """Convenience function to create a validated configuration."""
    return DEFAULT_CONTRACT.create_config(**kwargs)


def validate_config(config: Dict[str, Any]) -> None:
    """Convenience function to validate a configuration."""
    return DEFAULT_CONTRACT.validate_config(config)


def get_component_config(
    config: Dict[str, Any], component_type: str
) -> ComponentConfig:
    """Convenience function to get component configuration."""
    return DEFAULT_CONTRACT.get_component_config(config, component_type)
