"""Small shared types for the five bi-level task adapters."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeAlias

from spec2twin.nsga2 import RealVariable, Value, Variable
from spec2twin.spec import Architecture
from spec2twin.values import is_number

JsonValue: TypeAlias = (
    None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
)


@dataclass(frozen=True, slots=True)
class TaskEvaluation:
    """One explicit objective and guardrail evaluation."""

    objectives: dict[str, float]
    violations: tuple[str, ...]
    diagnostics: dict[str, JsonValue]


@dataclass(frozen=True, slots=True)
class BoundedArchitecture:
    """A finite policy family with proposal-supplied search bounds."""

    family: str
    bounds: dict[str, tuple[float, float]]


TaskArchitecture = Architecture | BoundedArchitecture


class Task(Protocol):
    objective_names: Sequence[str]
    space_description: Mapping[str, JsonValue]
    candidate_schema: Mapping[str, JsonValue]

    def finite_space(self) -> tuple[dict[str, JsonValue], ...]: ...

    def parse(
        self,
        raw: JsonValue,
    ) -> tuple[TaskArchitecture | None, tuple[str, ...]]: ...

    def variables(
        self,
        architecture: TaskArchitecture,
    ) -> tuple[Variable, ...]: ...

    def architecture_record(
        self,
        architecture: TaskArchitecture,
    ) -> dict[str, JsonValue]: ...

    def evaluate(
        self,
        architecture: TaskArchitecture,
        theta: Mapping[str, Value],
    ) -> TaskEvaluation: ...


class BoundedTask:
    """Shared finite-space mechanics for downstream evaluator adapters."""

    objective_names = ("J_fit", "J_stab", "J_cost")

    def __init__(
        self,
        families: Sequence[str],
        hard_limits: Mapping[str, tuple[float, float]],
        experiment_ranges: Mapping[str, tuple[float, float]],
    ) -> None:
        self._families = tuple(families)
        if not self._families or len(set(self._families)) != len(self._families):
            raise ValueError("task families must be unique and non-empty")
        self._experiment_ranges = validate_experiment_ranges(
            experiment_ranges,
            hard_limits,
        )

    @property
    def space_description(self) -> dict[str, object]:
        return task_space_description(self._families, self._experiment_ranges)

    @property
    def candidate_schema(self) -> dict[str, object]:
        return candidate_schema(self._families, tuple(self._experiment_ranges))

    def finite_space(self) -> tuple[dict[str, object], ...]:
        return finite_candidates(self._families, self._experiment_ranges)

    def parse(
        self,
        raw: object,
    ) -> tuple[BoundedArchitecture | None, tuple[str, ...]]:
        return parse_bounded_architecture(
            raw,
            self._families,
            self._experiment_ranges,
        )

    def variables(
        self,
        architecture: BoundedArchitecture,
    ) -> tuple[Variable, ...]:
        return bounded_variables(architecture)

    def architecture_record(
        self,
        architecture: BoundedArchitecture,
    ) -> dict[str, object]:
        return architecture_record(architecture)


def validate_experiment_ranges(
    experiment_ranges: Mapping[str, tuple[float, float]],
    hard_limits: Mapping[str, tuple[float, float]],
) -> dict[str, tuple[float, float]]:
    """Validate the required experiment search surface without clipping."""

    if set(experiment_ranges) != set(hard_limits):
        raise ValueError("experiment ranges must contain exactly the task parameters")
    validated: dict[str, tuple[float, float]] = {}
    for name, raw in experiment_ranges.items():
        if not isinstance(raw, (tuple, list)) or len(raw) != 2:
            raise ValueError(f"experiment range {name} must have two endpoints")
        lower, upper = raw
        if (
            not is_number(lower)
            or not is_number(upper)
            or not math.isfinite(float(lower))
            or not math.isfinite(float(upper))
            or float(lower) > float(upper)
        ):
            raise ValueError(f"experiment range {name} is invalid")
        hard_lower, hard_upper = hard_limits[name]
        if float(lower) < hard_lower or float(upper) > hard_upper:
            raise ValueError(f"experiment range {name} is outside hard limits")
        validated[name] = (float(lower), float(upper))
    return validated


def parse_bounded_architecture(
    raw: object,
    families: Sequence[str],
    experiment_ranges: Mapping[str, tuple[float, float]],
) -> tuple[BoundedArchitecture | None, tuple[str, ...]]:
    """Parse one downstream proposal and return measured violations."""

    if not isinstance(raw, Mapping):
        return None, ("candidate must be an object",)
    violations: list[str] = []
    unknown = set(raw) - {"family", "bounds"}
    missing = {"family", "bounds"} - set(raw)
    violations.extend(
        f"unknown candidate key: {name}" for name in sorted(unknown, key=str)
    )
    violations.extend(
        f"missing candidate key: {name}" for name in sorted(missing, key=str)
    )
    family = raw.get("family")
    if not isinstance(family, str) or family not in families:
        violations.append(f"unknown family: {family!r}")
    bounds = raw.get("bounds")
    if not isinstance(bounds, Mapping):
        violations.append("bounds must be an object")
        return None, tuple(violations)
    expected = set(experiment_ranges)
    violations.extend(
        f"missing bound: {name}" for name in sorted(expected - set(bounds), key=str)
    )
    violations.extend(
        f"unknown bound: {name}" for name in sorted(set(bounds) - expected, key=str)
    )
    parsed: dict[str, tuple[float, float]] = {}
    for name in experiment_ranges:
        if name not in bounds:
            continue
        value = bounds[name]
        if not isinstance(value, (tuple, list)) or len(value) != 2:
            violations.append(f"bound {name} must have two endpoints")
            continue
        lower, upper = value
        if (
            not is_number(lower)
            or not is_number(upper)
            or not math.isfinite(float(lower))
            or not math.isfinite(float(upper))
            or float(lower) > float(upper)
        ):
            violations.append(f"bound {name} is invalid")
            continue
        allowed_lower, allowed_upper = experiment_ranges[name]
        if float(lower) < allowed_lower or float(upper) > allowed_upper:
            violations.append(f"bound {name} is outside the experiment range")
            continue
        parsed[name] = (float(lower), float(upper))
    if violations:
        return None, tuple(violations)
    return BoundedArchitecture(str(family), parsed), ()


def bounded_variables(
    architecture: BoundedArchitecture,
) -> tuple[Variable, ...]:
    """Return Θ(d) for a validated downstream architecture."""

    return tuple(
        RealVariable(name, lower, upper)
        for name, (lower, upper) in architecture.bounds.items()
    )


def architecture_record(
    architecture: BoundedArchitecture,
) -> dict[str, object]:
    return {
        "family": architecture.family,
        "bounds": {
            name: [lower, upper] for name, (lower, upper) in architecture.bounds.items()
        },
    }


def finite_candidates(
    families: Sequence[str],
    experiment_ranges: Mapping[str, tuple[float, float]],
) -> tuple[dict[str, object], ...]:
    """Enumerate the finite family space with the experiment search ranges."""

    bounds = {
        name: [lower, upper] for name, (lower, upper) in experiment_ranges.items()
    }
    return tuple({"family": family, "bounds": bounds} for family in families)


def candidate_schema(
    families: Sequence[str],
    parameter_names: Sequence[str],
) -> dict[str, object]:
    bound_schema = {
        "type": "array",
        "prefixItems": [{"type": "number"}, {"type": "number"}],
        "minItems": 2,
        "maxItems": 2,
    }
    return {
        "type": "object",
        "properties": {
            "family": {"type": "string", "enum": list(families)},
            "bounds": {
                "type": "object",
                "properties": {name: bound_schema for name in parameter_names},
                "required": list(parameter_names),
                "additionalProperties": False,
            },
        },
        "required": ["family", "bounds"],
        "additionalProperties": False,
    }


def task_space_description(
    families: Sequence[str],
    experiment_ranges: Mapping[str, tuple[float, float]],
) -> dict[str, object]:
    return {
        "families": list(families),
        "experiment_ranges": {
            name: [lower, upper] for name, (lower, upper) in experiment_ranges.items()
        },
    }


__all__ = [
    "BoundedArchitecture",
    "BoundedTask",
    "JsonValue",
    "Task",
    "TaskArchitecture",
    "TaskEvaluation",
    "architecture_record",
    "bounded_variables",
    "candidate_schema",
    "finite_candidates",
    "parse_bounded_architecture",
    "task_space_description",
    "validate_experiment_ranges",
]
