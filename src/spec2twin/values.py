"""Shared validation for explicit numeric inputs and mappings."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

Number = int | float
ParameterLimits = Mapping[str, tuple[float, float]]


def is_number(value: object) -> bool:
    """Return whether value is a non-boolean integer or float."""

    return isinstance(value, (int, float)) and not isinstance(value, bool)


def finite_number(value: object, label: str) -> float:
    """Return a finite float or raise with the caller's input label."""

    if not is_number(value) or not math.isfinite(float(value)):
        raise ValueError(f"{label} must be numeric and finite")
    return float(value)


def required_mapping(
    value: object,
    required: frozenset[str],
    label: str,
) -> Mapping[str, object]:
    """Return an object after checking all required keys are present."""

    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    missing = required - set(value)
    if missing:
        raise ValueError(f"{label} missing keys: {', '.join(sorted(missing))}")
    return value


def check_parameters(
    parameters: Mapping[str, object],
    limits: ParameterLimits,
) -> dict[str, float]:
    """Validate a complete parameter vector against code-owned hard limits."""

    missing = set(limits) - set(parameters)
    unknown = set(parameters) - set(limits)
    if missing:
        raise ValueError(f"missing parameter: {', '.join(sorted(missing))}")
    if unknown:
        raise ValueError(f"unknown parameter: {', '.join(sorted(unknown))}")
    values: dict[str, float] = {}
    for name, (lower, upper) in limits.items():
        value = finite_number(parameters[name], name)
        if not lower <= value <= upper:
            raise ValueError(f"{name} is outside hard limits [{lower}, {upper}]")
        values[name] = value
    return values


def mean(values: Sequence[float]) -> float:
    """Return the left-to-right arithmetic mean of a non-empty sequence."""

    if not values:
        raise ValueError("mean requires at least one value")
    return sum(values) / len(values)


__all__ = [
    "Number",
    "check_parameters",
    "finite_number",
    "is_number",
    "mean",
    "required_mapping",
]
