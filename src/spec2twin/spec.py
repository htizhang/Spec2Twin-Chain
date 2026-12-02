"""Finite structural specification, architecture validity, and Θ(d)."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

Number = int | float


@dataclass(frozen=True, slots=True)
class NumericRange:
    """Closed numeric range supplied by an experiment or proposer."""

    lower: Number
    upper: Number


@dataclass(frozen=True, slots=True)
class ParameterDefinition:
    """Code-owned type and hard limits for one runtime parameter."""

    kind: str
    hard_limits: NumericRange


@dataclass(frozen=True, slots=True)
class FamilyDefinition:
    """Required and optional modules for one supported chain family."""

    required_modules: frozenset[str]
    optional_modules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Architecture:
    """Architecture d: a family, module set, and proposed parameter bounds."""

    family: str
    modules: frozenset[str]
    bounds: Mapping[str, NumericRange]

    def __post_init__(self) -> None:
        object.__setattr__(self, "modules", frozenset(self.modules))
        object.__setattr__(
            self,
            "bounds",
            MappingProxyType(dict(self.bounds)),
        )


@dataclass(frozen=True, slots=True)
class Violation:
    """One measured failure of the architecture validity indicator I_ct."""

    code: str
    path: str
    detail: str


class InvalidArchitecture(ValueError):
    """Raised when Θ(d) is requested for an invalid architecture."""

    def __init__(self, violations: tuple[Violation, ...]) -> None:
        self.violations = violations
        summary = "; ".join(
            f"{item.code}:{item.path}:{item.detail}" for item in violations
        )
        super().__init__(summary)


FAMILIES: Mapping[str, FamilyDefinition] = MappingProxyType(
    {
        "bitcoin": FamilyDefinition(
            required_modules=frozenset(
                {
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "mining",
                    "telemetry",
                }
            ),
            optional_modules=("fee_market", "agents"),
        ),
        "evm_pos": FamilyDefinition(
            required_modules=frozenset(
                {
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "staking",
                    "telemetry",
                }
            ),
            optional_modules=(
                "fee_market",
                "mev_pbs",
                "oracles",
                "bridges",
                "l2",
                "protocols",
                "agents",
            ),
        ),
        "evm_pow": FamilyDefinition(
            required_modules=frozenset(
                {
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "mining",
                    "telemetry",
                }
            ),
            optional_modules=(
                "fee_market",
                "mev_pbs",
                "oracles",
                "bridges",
                "protocols",
                "agents",
            ),
        ),
        "solana": FamilyDefinition(
            required_modules=frozenset(
                {
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "staking",
                    "programs",
                    "telemetry",
                }
            ),
            optional_modules=("fee_market", "agents"),
        ),
        "tendermint": FamilyDefinition(
            required_modules=frozenset(
                {
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "staking",
                    "governance",
                    "ibc",
                    "telemetry",
                }
            ),
            optional_modules=("fee_market", "protocols", "agents"),
        ),
    }
)


PARAMETERS: Mapping[str, ParameterDefinition] = MappingProxyType(
    {
        "block_interval_sec": ParameterDefinition("real", NumericRange(0.1, 720.0)),
        "base_tx_per_tick": ParameterDefinition("real", NumericRange(1.0, 10_000.0)),
        "mempool_max_size": ParameterDefinition("integer", NumericRange(100, 100_000)),
        "block_gas_limit": ParameterDefinition(
            "integer", NumericRange(1_000_000, 100_000_000)
        ),
        "gas_per_tx": ParameterDefinition("integer", NumericRange(21_000, 500_000)),
        "network_latency_ms": ParameterDefinition("real", NumericRange(1.0, 20_000.0)),
        "block_size_bytes": ParameterDefinition(
            "integer", NumericRange(90_001, 30_000_000)
        ),
        "bytes_per_tx": ParameterDefinition("integer", NumericRange(100, 2_000)),
        "execution_tx_multiplier": ParameterDefinition("real", NumericRange(0.1, 5.0)),
        "execution_jitter": ParameterDefinition("real", NumericRange(0.0, 0.5)),
    }
)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _range_violation(
    name: str,
    value: object,
    *,
    path_prefix: str,
) -> Violation | None:
    path = f"{path_prefix}.{name}"
    if not isinstance(value, NumericRange):
        return Violation("range_shape", path, "expected NumericRange")
    if not _is_number(value.lower) or not _is_number(value.upper):
        return Violation("range_type", path, "endpoints must be numeric")
    if not math.isfinite(float(value.lower)) or not math.isfinite(float(value.upper)):
        return Violation("range_finite", path, "endpoints must be finite")
    if float(value.lower) > float(value.upper):
        return Violation(
            "range_order",
            path,
            f"lower {value.lower!r} exceeds upper {value.upper!r}",
        )

    definition = PARAMETERS[name]
    if definition.kind == "integer" and (
        not float(value.lower).is_integer() or not float(value.upper).is_integer()
    ):
        return Violation("range_type", path, "integer parameter needs integer bounds")
    hard = definition.hard_limits
    if float(value.lower) < float(hard.lower) or float(value.upper) > float(hard.upper):
        return Violation(
            "range_outside_hard_limits",
            path,
            f"{value!r} is outside {hard!r}",
        )
    return None


def check_architecture(
    architecture: Architecture,
    experiment_ranges: Mapping[str, NumericRange] | None = None,
) -> tuple[Violation, ...]:
    """Return all I_ct violations; an empty tuple means the design is valid."""

    family = FAMILIES.get(architecture.family)
    if family is None:
        return (
            Violation(
                "unknown_family",
                "family",
                f"unsupported family {architecture.family!r}",
            ),
        )

    violations: list[Violation] = []
    missing_modules = family.required_modules - architecture.modules
    allowed_modules = family.required_modules | frozenset(family.optional_modules)
    unknown_modules = architecture.modules - allowed_modules
    violations.extend(
        Violation("missing_required_module", f"modules.{name}", "module is required")
        for name in sorted(missing_modules)
    )
    violations.extend(
        Violation(
            "module_not_allowed",
            f"modules.{name}",
            f"module is not allowed for {architecture.family}",
        )
        for name in sorted(unknown_modules)
    )

    expected_parameters = set(PARAMETERS)
    proposed_parameters = set(architecture.bounds)
    violations.extend(
        Violation("missing_parameter", f"bounds.{name}", "parameter is required")
        for name in PARAMETERS
        if name not in proposed_parameters
    )
    violations.extend(
        Violation("unknown_parameter", f"bounds.{name}", "parameter is not consumed")
        for name in sorted(proposed_parameters - expected_parameters)
    )

    valid_proposal_ranges: set[str] = set()
    for name in PARAMETERS:
        if name not in architecture.bounds:
            continue
        violation = _range_violation(
            name,
            architecture.bounds[name],
            path_prefix="bounds",
        )
        if violation is None:
            valid_proposal_ranges.add(name)
        else:
            violations.append(violation)

    valid_experiment_ranges: set[str] = set()
    if experiment_ranges is not None:
        supplied = set(experiment_ranges)
        violations.extend(
            Violation(
                "missing_experiment_range",
                f"experiment_ranges.{name}",
                "experiment range is required",
            )
            for name in PARAMETERS
            if name not in supplied
        )
        violations.extend(
            Violation(
                "unknown_experiment_parameter",
                f"experiment_ranges.{name}",
                "parameter is not consumed",
            )
            for name in sorted(supplied - expected_parameters)
        )
        for name in PARAMETERS:
            if name not in experiment_ranges:
                continue
            violation = _range_violation(
                name,
                experiment_ranges[name],
                path_prefix="experiment_ranges",
            )
            if violation is None:
                valid_experiment_ranges.add(name)
            else:
                violations.append(violation)

        for name in PARAMETERS:
            if name not in valid_proposal_ranges or name not in valid_experiment_ranges:
                continue
            proposed = architecture.bounds[name]
            allowed = experiment_ranges[name]
            if float(proposed.lower) < float(allowed.lower) or float(
                proposed.upper
            ) > float(allowed.upper):
                violations.append(
                    Violation(
                        "proposal_outside_experiment_range",
                        f"bounds.{name}",
                        f"{proposed!r} is outside {allowed!r}",
                    )
                )

    return tuple(violations)


def parameter_space(
    architecture: Architecture,
    experiment_ranges: Mapping[str, NumericRange] | None = None,
) -> dict[str, NumericRange]:
    """Return Θ(d), raising with measured violations when d is invalid."""

    violations = check_architecture(architecture, experiment_ranges)
    if violations:
        raise InvalidArchitecture(violations)
    return dict(architecture.bounds)


def enumerate_architectures(
    family: str,
    bounds: Mapping[str, NumericRange],
) -> Iterator[Architecture]:
    """Enumerate the finite module subsets for one family in stable bit order."""

    definition = FAMILIES.get(family)
    if definition is None:
        raise ValueError(f"unknown_family:{family}")
    for mask in range(1 << len(definition.optional_modules)):
        selected = {
            module
            for index, module in enumerate(definition.optional_modules)
            if mask & (1 << index)
        }
        yield Architecture(
            family=family,
            modules=definition.required_modules | selected,
            bounds=bounds,
        )


__all__ = [
    "Architecture",
    "InvalidArchitecture",
    "NumericRange",
    "Violation",
    "check_architecture",
    "enumerate_architectures",
    "parameter_space",
]
