"""Compatibility re-export surface for legacy spec imports."""

from dt_builder_backend.catalog.components import (
    is_component_enabled,
    known_components,
    module_to_component,
    normalize_enabled_modules,
)
from dt_builder_backend.catalog.spec.blocksim_spec import (
    BlockSimSpec,
    infer_chain_profile,
    load_blocksim_spec,
    parse_inputs_config,
)
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.catalog.spec.dt_contract import (
    ChainProfile,
    ComponentConfig,
    DTContract,
)

__all__ = [
    "BlockSimSpec",
    "load_blocksim_spec",
    "parse_inputs_config",
    "infer_chain_profile",
    "DesignSpec",
    "DTContract",
    "ComponentConfig",
    "ChainProfile",
    "known_components",
    "module_to_component",
    "normalize_enabled_modules",
    "is_component_enabled",
]
