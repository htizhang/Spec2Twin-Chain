"""Canonical spec-layer exports."""

from dt_builder_backend.catalog.components import known_components, module_to_component
from dt_builder_backend.catalog.spec.blocksim_spec import BlockSimSpec
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.catalog.spec.dt_contract import DTContract
from dt_builder_backend.catalog.spec.schema import SchemaLoader

__all__ = [
    "BlockSimSpec",
    "DTContract",
    "DesignSpec",
    "SchemaLoader",
    "known_components",
    "module_to_component",
]
