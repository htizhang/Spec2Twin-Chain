"""Skeleton-designer role package."""

from .contracts import DesignOutput
from .node import design_node

__all__ = [
    "DesignOutput",
    "design_node",
]
