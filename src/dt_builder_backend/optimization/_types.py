"""Shared optimization types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DiscreteChoice:
    """Discrete choice configuration item."""

    component: str
    parameter: str
    options: tuple[Any, ...]


__all__ = ["DiscreteChoice"]
