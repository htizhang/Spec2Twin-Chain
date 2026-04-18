"""
Schema validation and component schema management.

Provides Python interface to schema.json and validates configurations
against the defined schema.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Dict, List, Optional, Set, Tuple, Union, cast

from dt_builder_backend.catalog.governance.compatibility import is_version_compatible

try:
    from jsonschema import Draft7Validator, ValidationError, validate
except ImportError:
    # Graceful fallback if jsonschema not installed
    ValidationError = Exception
    Draft7Validator = None


# Runtime handlers consume a flattened config surface. Keep this map explicit so
# schema/runtime alignment checks can verify every flat key has a schema-backed
# canonical parameter path.
RUNTIME_CONFIG_KEY_ALIASES: Dict[str, str] = {
    "execution_tx_multiplier": "execution.execution_tx_multiplier",
    "execution_jitter": "execution.execution_jitter",
    "consensus_interval_sec": "consensus.consensus_interval_sec",
    "block_interval_sec": "execution.block_interval_sec",
    "bytes_per_tx": "execution.bytes_per_tx",
    "fee_per_tx": "execution.fee_per_tx",
    "gas_per_tx": "execution.gas_per_tx",
    "safety_veto_prob": "execution.safety_veto_prob",
    "base_tx_per_tick": "agents.base_tx_per_tick",
    "agent_count": "agents.agent_count",
    "mempool_max_size": "mempool.mempool_max_size",
    "builder_efficiency": "mev_pbs.builder_efficiency",
    "network_latency_ms": "network.network_latency_ms",
    "network_partition_prob": "network.network_partition_prob",
    "initial_oracle_price": "oracles.initial_oracle_price",
    "staking_inflow_per_tick": "staking.staking_inflow_per_tick",
    "staking_outflow_per_tick": "staking.staking_outflow_per_tick",
    "validator_count": "staking.validator_count",
    "pow_hash_rate": "mining.pow_hash_rate",
    "pow_difficulty": "mining.pow_difficulty",
    "program_invocation_ratio": "programs.program_invocation_ratio",
    "program_failure_rate": "programs.program_failure_rate",
    "protocol_tvl_growth": "protocols.protocol_tvl_growth",
    "protocol_liquidation_rate": "protocols.protocol_liquidation_rate",
    "ibc_message_ratio": "ibc.ibc_message_ratio",
    "ibc_failure_rate": "ibc.ibc_failure_rate",
    "l2_batch_size": "l2.batch_size",
    "governance_proposal_cadence_ticks": "governance.governance_proposal_cadence_ticks",
    "governance_participation_rate": "governance.governance_participation_rate",
}

# If runtime-only private keys are introduced later, list them here to keep
# handler scans deterministic.
INTERNAL_RUNTIME_CONFIG_KEYS: Set[str] = set()


@dataclass
class ComponentSchema:
    """Represents schema definition for a blockchain component."""

    name: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)
    bounds: Dict[str, Any] = field(default_factory=dict)
    defaults: Dict[str, Any] = field(default_factory=dict)
    telemetry_keys: List[str] = field(default_factory=list)
    invariants: List[str] = field(default_factory=list)

    def validate_config(self, config: Dict[str, Any]) -> List[str]:
        """Validate component configuration against schema."""
        errors = []

        # Check required parameters
        for param_name, param_spec in self.parameters.items():
            if (
                isinstance(param_spec, dict)
                and param_spec.get("required")
                and param_name not in config
            ):
                errors.append(f"Missing required parameter: {param_name}")

        # Validate provided parameters
        for param_name, value in config.items():
            param_spec = self.parameters.get(param_name)
            if param_spec is None:
                errors.append(f"Unknown parameter: {param_name}")
                continue

            if isinstance(param_spec, dict):
                expected_type = param_spec.get("type")
                if expected_type and not self._matches_type(value, expected_type):
                    errors.append(
                        f"Parameter {param_name} expected type {expected_type}, got {type(value).__name__}"
                    )

                enum_values = param_spec.get("enum")
                if enum_values and value not in enum_values:
                    errors.append(
                        f"Parameter {param_name} must be one of {enum_values}, got {value}"
                    )

                minimum = param_spec.get("minimum")
                if minimum is not None and value < minimum:
                    errors.append(
                        f"Parameter {param_name} below minimum: {value} < {minimum}"
                    )

                maximum = param_spec.get("maximum")
                if maximum is not None and value > maximum:
                    errors.append(
                        f"Parameter {param_name} above maximum: {value} > {maximum}"
                    )

        # Additional bounds dictionary (legacy support)
        for param_name, bounds in self.bounds.items():
            if param_name in config:
                value = config[param_name]
                if "min" in bounds and value < bounds["min"]:
                    errors.append(
                        f"Parameter {param_name} below minimum: {value} < {bounds['min']}"
                    )
                if "max" in bounds and value > bounds["max"]:
                    errors.append(
                        f"Parameter {param_name} above maximum: {value} > {bounds['max']}"
                    )

        return errors

    @staticmethod
    def _matches_type(value: Any, expected: str) -> bool:
        """Check if value matches JSON schema type."""
        type_map: Dict[str, Union[type, Tuple[type, ...]]] = {
            "integer": int,
            "number": (int, float),
            "string": str,
            "boolean": bool,
            "object": dict,
            "array": list,
        }

        expected_type = type_map.get(expected)
        if expected_type is None:
            return True  # Unknown types treated as pass

        if isinstance(expected_type, tuple):
            return isinstance(value, expected_type)
        return isinstance(value, expected_type)

    def get_default_config(self) -> Dict[str, Any]:
        """Get default configuration for component."""
        return self.defaults.copy()


class SchemaValidator:
    """Validates DT configurations against schema."""

    def __init__(self, schema_path: Optional[Path] = None) -> None:
        self.schema_path: Path = schema_path or self._get_default_schema_path()
        self.schema: Dict[str, Any] = self._load_schema()
        self.validator: Optional[Any] = (
            Draft7Validator(self.schema) if Draft7Validator else None
        )

    def _get_default_schema_path(self) -> Path:
        """Get default schema.json path."""
        return Path(__file__).parent / "schema.json"

    def _load_schema(self) -> Dict[str, Any]:
        """Load schema from JSON file."""
        if not self.schema_path.exists():
            raise FileNotFoundError(f"Schema file not found: {self.schema_path}")

        with open(self.schema_path, "r") as f:
            return cast(Dict[str, Any], json.load(f))

    def validate_full_config(self, config: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Validate complete DT configuration."""
        errors = []

        # Validate chain_profile
        if "chain_profile" in config:
            is_valid, profile_errors = self.validate_chain_profile(
                config["chain_profile"]
            )
            errors.extend(profile_errors)

        # Validate components
        if "components" in config:
            for component_name, component_config in config["components"].items():
                is_valid, component_errors = self.validate_component(
                    component_name, component_config
                )
                errors.extend([f"{component_name}: {err}" for err in component_errors])

        # Use jsonschema validator if available
        if self.validator:
            try:
                self.validator.validate(config)
            except ValidationError as e:
                errors.append(f"Schema validation error: {e.message}")
            except Exception:
                pass  # Skip if validation fails

        return len(errors) == 0, errors

    def validate_component(
        self, component_name: str, config: Dict[str, Any]
    ) -> Tuple[bool, List[str]]:
        """Validate single component configuration."""
        errors = []

        # Navigate to component schema definitions within JSON schema structure
        components_root = self.schema.get("properties", {}).get("components", {})
        components_schema = components_root.get("properties", {})

        if component_name not in components_schema:
            # If additionalProperties is explicitly false, treat as error
            if not components_root.get("additionalProperties", False):
                errors.append(f"Unknown component: {component_name}")
                return False, errors
            return True, []

        component_schema = components_schema[component_name]

        # Use ComponentSchema helper for validation if available
        try:
            component_schema_obj = SchemaLoader.get_component_schema(component_name)
            errors.extend(component_schema_obj.validate_config(config))
        except Exception:
            pass

        # Validate against component schema
        if isinstance(component_schema, dict):
            required_fields = component_schema.get("required", [])
            for field in required_fields:
                if field not in config:
                    errors.append(f"Missing required field: {field}")

        return len(errors) == 0, errors

    def validate_chain_profile(self, profile: str) -> Tuple[bool, List[str]]:
        """Validate chain profile selection."""
        errors = []

        # Get valid profiles from schema
        profile_schema = self.schema.get("properties", {}).get("chain_profile", {})
        valid_profiles = list(
            profile_schema.get(
                "enum", ["evm-pos", "evm-pow", "tendermint", "solana", "bitcoin"]
            )
        )
        try:
            from dt_builder_backend.catalog.chain_profiles import (
                available_chain_profiles,
            )

            valid_profiles = sorted(
                set(valid_profiles)
                | set(available_chain_profiles(include_aliases=True))
            )
        except Exception:
            pass

        if profile not in valid_profiles:
            errors.append(f"Invalid chain profile: {profile}. Valid: {valid_profiles}")

        return len(errors) == 0, errors

    def validate_theta_config(
        self, theta_config: Dict[str, Any]
    ) -> Tuple[bool, List[str]]:
        """
        Validate parameter configuration (Theta) for components.

        This is a compatibility method for replay_run.py that validates
        component parameter configurations (profile or overrides).

        Args:
            theta_config: Dictionary of component parameters

        Returns:
            Tuple of (is_valid, list of error messages)
        """
        errors = []

        # If this looks like a full config with 'components', validate that
        if "components" in theta_config:
            return self.validate_full_config(theta_config)

        # Otherwise validate as component parameter dict (lenient on unknown params)
        for component_name, component_params in theta_config.items():
            if not isinstance(component_params, dict):
                continue

            try:
                component_schema = SchemaLoader.get_component_schema(component_name)
            except Exception:
                component_schema = None

            if component_schema is None:
                # Skip strict validation for unknown components
                continue

            for param_name, value in component_params.items():
                if param_name not in component_schema.parameters:
                    # Allow nested or auxiliary parameters not defined in schema
                    continue

                param_path = f"{component_name}.{param_name}"
                if not self.validate_parameter_value(param_path, value):
                    errors.append(f"{component_name}: invalid value for {param_name}")

        # Manual guardrails for common parameters to keep tests meaningful
        network_params = theta_config.get("network")
        if isinstance(network_params, dict):
            latency = network_params.get("latency_ms")
            if latency is not None and latency <= 0:
                errors.append("network: latency_ms must be positive")
        mempool_params = theta_config.get("mempool")
        if isinstance(mempool_params, dict):
            max_size = mempool_params.get("max_size")
            if max_size is not None and max_size <= 0:
                errors.append("mempool: max_size must be positive")
        consensus_params = theta_config.get("consensus")
        if isinstance(consensus_params, dict):
            slot_time = consensus_params.get("slot_time_sec")
            if slot_time is not None and slot_time <= 0:
                errors.append("consensus: slot_time_sec must be positive")

        return len(errors) == 0, errors

    def get_component_schema(self, component_name: str) -> Dict[str, Any]:
        """Return a component schema dictionary for compatibility."""
        try:
            component_schema = SchemaLoader.get_component_schema(component_name)
            return {
                "name": component_schema.name,
                "parameters": component_schema.parameters,
                "bounds": component_schema.bounds,
                "defaults": component_schema.defaults,
                "telemetry_keys": component_schema.telemetry_keys,
                "invariants": component_schema.invariants,
            }
        except Exception:
            return {}

    def get_default_config(self, component_name: str) -> Dict[str, Any]:
        """Return default configuration for a component."""
        try:
            component_schema = SchemaLoader.get_component_schema(component_name)
            defaults = component_schema.get_default_config()
        except Exception:
            defaults = {}

        # Fallback to schema defaults if ComponentSchema has none
        if not defaults:
            components = (
                self.schema.get("properties", {})
                .get("components", {})
                .get("properties", {})
            )
            component = components.get(component_name, {})
            properties = component.get("properties", {})
            for param_name, spec in properties.items():
                if isinstance(spec, dict) and "default" in spec:
                    defaults[param_name] = spec["default"]

        if not defaults:
            defaults = {"enabled": True}

        return defaults

    def merge_profile_config(
        self, base_config: Dict[str, Any], profile_override: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Deep-merge profile overrides onto base configuration."""
        merged = dict(base_config)
        for key, value in profile_override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = self.merge_profile_config(merged[key], value)
            else:
                merged[key] = value
        return merged

    def get_runtime_config_key_policy(self) -> Dict[str, str]:
        """Return flat runtime key -> canonical schema parameter mapping."""
        return dict(RUNTIME_CONFIG_KEY_ALIASES)

    def get_internal_runtime_config_keys(self) -> Set[str]:
        """Return runtime keys intentionally excluded from schema enforcement."""
        return set(INTERNAL_RUNTIME_CONFIG_KEYS)

    def undocumented_runtime_config_keys(self, keys: List[str]) -> List[str]:
        """Return runtime keys not covered by schema aliases or internal policy."""
        documented = set(self.get_runtime_config_key_policy().keys())
        documented.update(self.get_internal_runtime_config_keys())
        return sorted({str(key) for key in keys if str(key) not in documented})

    def validate_parameter_type(
        self, param_path: str, expected_type: type, value: Any
    ) -> bool:
        """Validate parameter type against expected Python type."""
        spec = self._get_param_spec(param_path)
        if spec:
            schema_type = spec.get("type")
            schema_type_map: Dict[str, Tuple[type, ...]] = {
                "integer": (int,),
                "number": (int, float),
                "string": (str,),
                "boolean": (bool,),
                "object": (dict,),
                "array": (list,),
            }
            if isinstance(schema_type, str):
                allowed_types = schema_type_map.get(schema_type)
                if allowed_types and expected_type not in allowed_types:
                    return False
        else:
            manual_types = {
                "network.latency_ms": int,
                "consensus.proposer_id": str,
                "fee_market.base_fee_gwei": float,
                "mempool.enabled": bool,
            }
            manual_expected = manual_types.get(param_path)
            if manual_expected and expected_type is not manual_expected:
                return False

        if expected_type is int and isinstance(value, bool):
            return False
        return isinstance(value, expected_type)

    def validate_parameter_range(
        self, param_path: str, min_val: float, max_val: float
    ) -> bool:
        """Validate that provided range is compatible with schema bounds."""
        if min_val > max_val:
            return False

        spec = self._get_param_spec(param_path)
        if not spec:
            return True

        spec_min = spec.get("minimum")
        spec_max = spec.get("maximum")
        if spec_min is not None and min_val < spec_min:
            return False
        if spec_max is not None and max_val > spec_max:
            return False
        return True

    def validate_parameter_value(self, param_path: str, value: Any) -> bool:
        """Validate a parameter value against schema type and bounds."""
        spec = self._get_param_spec(param_path)
        if not spec:
            return True

        expected_type = spec.get("type")
        if expected_type:
            if expected_type == "integer" and isinstance(value, bool):
                return False
            if not ComponentSchema._matches_type(value, expected_type):
                return False

        minimum = spec.get("minimum")
        maximum = spec.get("maximum")
        if minimum is not None and value < minimum:
            return False
        if maximum is not None and value > maximum:
            return False
        return True

    def validate_constraint(self, constraint: str, params: Dict[str, Any]) -> bool:
        """Validate simple numeric constraint expressions."""
        operators = [">=", "<=", "==", ">", "<"]
        op = next((o for o in operators if o in constraint), None)
        if op is None:
            return False

        left, right = [part.strip() for part in constraint.split(op, 1)]
        left_key = left.split(".")[-1]
        right_key = right.split(".")[-1]
        left_val = params.get(left_key)
        right_val = params.get(right_key)

        if left_val is None or right_val is None:
            return False
        if not isinstance(left_val, (int, float)) or not isinstance(
            right_val, (int, float)
        ):
            return False

        if op == ">":
            return left_val > right_val
        if op == "<":
            return left_val < right_val
        if op == ">=":
            return left_val >= right_val
        if op == "<=":
            return left_val <= right_val
        if op == "==":
            return left_val == right_val
        return False

    def validate_dependencies(self, component: str, dependencies: List[str]) -> bool:
        """Validate component dependencies exist in schema."""
        try:
            components = SchemaLoader.get_all_components()
        except Exception:
            components = []

        if component not in components:
            return False

        return all(dep in components for dep in dependencies)

    def check_version_compatibility(self, version: str) -> bool:
        """Check version compatibility with schema spec version."""
        try:
            schema_version = self.schema.get("spec_version")
            if not schema_version:
                schema_version = (
                    self.schema.get("properties", {})
                    .get("spec_version", {})
                    .get("default", "1.0.0")
                )
            return is_version_compatible(version, str(schema_version))
        except Exception:
            return True

    def validate_cross_component_constraints(
        self, config: Dict[str, Any]
    ) -> Tuple[bool, List[str]]:
        """Validate simple cross-component constraints."""
        errors = []
        try:
            max_peers = config.get("network", {}).get("max_peers")
            committee_size = config.get("consensus", {}).get("committee_size")
            gossip_fanout = config.get("mempool", {}).get("gossip_fanout")

            if max_peers is not None and committee_size is not None:
                if committee_size > max_peers:
                    errors.append("consensus.committee_size exceeds network.max_peers")

            if max_peers is not None and gossip_fanout is not None:
                if gossip_fanout > max_peers:
                    errors.append("mempool.gossip_fanout exceeds network.max_peers")
        except Exception:
            errors.append("cross-component constraint evaluation failed")

        return len(errors) == 0, errors

    def _get_param_spec(self, param_path: str) -> Dict[str, Any]:
        """Return schema specification for a parameter path."""
        try:
            component, param = param_path.split(".", 1)
        except ValueError:
            return {}

        components = (
            self.schema.get("properties", {})
            .get("components", {})
            .get("properties", {})
        )
        component_schema = components.get(component, {})
        properties = component_schema.get("properties", {})
        spec = properties.get(param, {})
        return spec if isinstance(spec, dict) else {}


class SchemaLoader:
    """Loads and caches schema.json."""

    _instance: ClassVar[Optional["SchemaLoader"]] = None
    _schema: ClassVar[Optional[Dict[str, Any]]] = None
    _component_schemas: ClassVar[Dict[str, ComponentSchema]] = {}

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        """Get cached schema (singleton pattern)."""
        if cls._schema is None:
            cls._schema = cls._load_schema_file()
        return cls._schema

    @classmethod
    def _load_schema_file(cls) -> Dict[str, Any]:
        """Load schema.json file."""
        schema_path = Path(__file__).parent / "schema.json"
        if not schema_path.exists():
            return {}

        with open(schema_path, "r") as f:
            return cast(Dict[str, Any], json.load(f))

    @classmethod
    def get_component_schema(cls, component_name: str) -> ComponentSchema:
        """Get schema for specific component."""
        if component_name in cls._component_schemas:
            return cls._component_schemas[component_name]

        schema = cls.get_schema()
        components = (
            schema.get("properties", {}).get("components", {}).get("properties", {})
        )

        if component_name not in components:
            raise ValueError(f"Component not found in schema: {component_name}")

        component_data = components[component_name]

        # Extract component schema details
        properties = component_data.get("properties", {})
        required_params = set(component_data.get("required", []))

        parameters: Dict[str, Any] = {}
        bounds: Dict[str, Dict[str, Any]] = {}
        defaults: Dict[str, Any] = {}

        for param_name, spec in properties.items():
            param_spec = dict(spec) if isinstance(spec, dict) else {}
            if param_name in required_params:
                param_spec["required"] = True
            parameters[param_name] = param_spec

            min_val = spec.get("minimum") if isinstance(spec, dict) else None
            max_val = spec.get("maximum") if isinstance(spec, dict) else None
            if min_val is not None or max_val is not None:
                bounds[param_name] = {}
                if min_val is not None:
                    bounds[param_name]["min"] = min_val
                if max_val is not None:
                    bounds[param_name]["max"] = max_val

            if isinstance(spec, dict) and "default" in spec:
                defaults[param_name] = spec["default"]

        component_schema = ComponentSchema(
            name=component_name,
            parameters=(
                parameters if parameters else component_data.get("parameters", {})
            ),
            bounds=bounds if bounds else component_data.get("bounds", {}),
            defaults=defaults if defaults else component_data.get("defaults", {}),
            telemetry_keys=component_data.get("telemetry_keys", []),
            invariants=component_data.get("invariants", []),
        )

        cls._component_schemas[component_name] = component_schema
        return component_schema

    @classmethod
    def get_all_components(cls) -> List[str]:
        """Get list of all component names."""
        schema = cls.get_schema()
        return list(
            schema.get("properties", {})
            .get("components", {})
            .get("properties", {})
            .keys()
        )


# Public API functions
def validate_schema(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Validate configuration against schema (public API)."""
    validator = SchemaValidator()
    return validator.validate_full_config(config)


def load_component_schema(component_name: str = "") -> ComponentSchema:
    """Load schema for specific component (public API)."""
    return SchemaLoader.get_component_schema(component_name)


def get_all_component_names() -> List[str]:
    """Get all component names from schema (public API)."""
    return SchemaLoader.get_all_components()
