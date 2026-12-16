"""Part 1 calibration objective against an explicit evidence KPI vector."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from spec2twin.nsga2 import IntegerVariable, RealVariable, Value, Variable
from spec2twin.spec import (
    FAMILIES,
    PARAMETERS,
    Architecture,
    NumericRange,
    check_architecture,
    check_experiment_ranges,
    enumerate_architectures,
    parameter_space,
)
from spec2twin.tasks.interface import TaskEvaluation
from spec2twin.twin import KPIValue, Number, run_twin
from spec2twin.values import finite_number, is_number

_COMMON_KPIS = frozenset(
    {
        "blocks",
        "tx_total",
        "tx_avg_per_block",
        "tps",
        "block_time_avg",
        "block_time_p95",
        "block_time_p99",
        "total_gas_used",
    }
)
_UNCLE_KPIS = frozenset({"uncle_count_total", "uncle_rate"})


@dataclass(frozen=True, slots=True)
class FitResult:
    """Mean relative error and the measured per-KPI contributions."""

    error: float
    metrics_compared: int
    relative_errors: dict[str, float]


@dataclass(frozen=True, slots=True)
class CalibrationResult:
    """Twin KPIs and their fit to one evidence vector."""

    kpis: dict[str, KPIValue]
    fit: FitResult


def fit_kpis(
    evidence_kpis: Mapping[str, Number],
    twin_kpis: Mapping[str, KPIValue],
) -> FitResult:
    """Compute the reported mean relative error without silent omissions."""

    if not evidence_kpis:
        raise ValueError("evidence KPIs must not be empty")
    relative_errors: dict[str, float] = {}
    total = 0.0
    for name, raw_target in evidence_kpis.items():
        if name not in twin_kpis:
            raise ValueError(f"missing twin KPI: {name}")
        target = finite_number(raw_target, f"evidence KPI {name}")
        value = finite_number(twin_kpis[name], f"twin KPI {name}")
        absolute_error = abs(value - target)
        denominator = abs(target) if abs(target) > 1e-9 else 1.0
        relative_error = absolute_error / denominator
        relative_errors[name] = relative_error
        total += relative_error
    return FitResult(
        error=total / float(len(relative_errors)),
        metrics_compared=len(relative_errors),
        relative_errors=relative_errors,
    )


def evaluate_calibration(
    architecture: Architecture,
    theta: Mapping[str, Number],
    evidence_kpis: Mapping[str, Number],
    *,
    horizon: int,
    seed: int,
) -> CalibrationResult:
    """Evaluate recorded (d, θ) against any calibration or held-out evidence."""

    kpis = run_twin(
        architecture,
        theta,
        horizon=horizon,
        seed=seed,
    )
    return CalibrationResult(kpis=kpis, fit=fit_kpis(evidence_kpis, kpis))


# What each parameter and optional module does in twin.py, shown to the proposer
# with the evidence so it can bound the space (the paper's evidence pack).
PARAMETER_NOTES = {
    "block_interval_sec": "mean of the exponential inter-block time; also the TPS "
    "time base (tps = tx_total / (blocks x block_interval_sec))",
    "base_tx_per_tick": "transactions arriving per block",
    "mempool_max_size": "cap on pending transactions",
    "block_gas_limit": "gas capacity per block; with gas_per_tx sets the "
    "per-block transaction capacity",
    "gas_per_tx": "gas used per executed transaction",
    "network_latency_ms": "block propagation latency; higher values lower network "
    "stability (zero at 2,000 ms and above) and raise the uncle probability",
    "block_size_bytes": "block size cap (the first 90,000 bytes are reserved); "
    "with bytes_per_tx sets the size capacity",
    "bytes_per_tx": "bytes per transaction",
    "execution_tx_multiplier": "scales executed transactions relative to the "
    "demand-driven base",
    "execution_jitter": "amplitude of a uniform random perturbation of executed "
    "transactions per block; 0 disables the perturbation and its random draw",
}
MODULE_NOTES = {
    "agents": "per-block demand follows base_tx_per_tick scaled by the oracle "
    "price pressure",
    "oracles": "adds a random-walk oracle price (one random draw per block)",
    "mev_pbs": "the block builder targets 90% of the pending pool",
    "fee_market": "no effect in this twin",
    "bridges": "no effect in this twin",
    "protocols": "no effect in this twin",
}


class CalibrationTask:
    """Bi-level adapter for Part 1 architecture calibration."""

    objective_names = ("fit_error",)

    def __init__(
        self,
        evidence_kpis: Mapping[str, Number],
        experiment_ranges: Mapping[str, NumericRange],
        *,
        horizon: int,
        seed: int,
    ) -> None:
        if not evidence_kpis:
            raise ValueError("evidence KPIs must not be empty")
        self._evidence_kpis = dict(evidence_kpis)
        self._experiment_ranges = dict(experiment_ranges)
        representative = next(
            enumerate_architectures(next(iter(FAMILIES)), self._experiment_ranges)
        )
        violations = (
            *check_architecture(representative),
            *check_experiment_ranges(representative, self._experiment_ranges),
        )
        if violations:
            raise ValueError(
                "invalid experiment ranges: "
                + "; ".join(item.detail for item in violations)
            )
        if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 1:
            raise ValueError("horizon must be a positive integer")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError("seed must be an integer")
        self._horizon = horizon
        self._seed = seed

    @property
    def space_description(self) -> dict[str, object]:
        return {
            "families": {
                name: {
                    "required_modules": sorted(definition.required_modules),
                    "optional_modules": list(definition.optional_modules),
                }
                for name, definition in FAMILIES.items()
            },
            "experiment_ranges": {
                name: [value.lower, value.upper]
                for name, value in self._experiment_ranges.items()
            },
            "parameter_notes": PARAMETER_NOTES,
            "module_notes": MODULE_NOTES,
            "evidence": {
                "horizon_blocks": self._horizon,
                "kpis": dict(self._evidence_kpis),
            },
        }

    @property
    def candidate_schema(self) -> dict[str, object]:
        bound_schema = {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 2,
            "maxItems": 2,
        }
        return {
            "type": "object",
            "properties": {
                "family": {"type": "string", "enum": list(FAMILIES)},
                "modules": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "bounds": {
                    "type": "object",
                    "properties": {name: bound_schema for name in PARAMETERS},
                    "required": list(PARAMETERS),
                    "additionalProperties": False,
                },
            },
            "required": ["family", "modules", "bounds"],
            "additionalProperties": False,
        }

    def finite_space(self) -> tuple[dict[str, object], ...]:
        records: list[dict[str, object]] = []
        for family in FAMILIES:
            for architecture in enumerate_architectures(
                family,
                self._experiment_ranges,
            ):
                records.append(self.architecture_record(architecture))
        return tuple(records)

    def parse(
        self,
        raw: object,
    ) -> tuple[Architecture | None, tuple[str, ...]]:
        if not isinstance(raw, Mapping):
            return None, ("candidate must be an object",)
        violations: list[str] = []
        violations.extend(
            f"unknown candidate key: {name}"
            for name in sorted(
                set(raw) - {"family", "modules", "bounds"},
                key=str,
            )
        )
        violations.extend(
            f"missing candidate key: {name}"
            for name in sorted({"family", "modules", "bounds"} - set(raw))
        )
        family = raw.get("family")
        modules = raw.get("modules")
        raw_bounds = raw.get("bounds")
        if not isinstance(family, str):
            violations.append("family must be a string")
        if (
            not isinstance(modules, Sequence)
            or isinstance(modules, (str, bytes))
            or any(not isinstance(item, str) for item in modules)
        ):
            violations.append("modules must be an array of strings")
        elif len(set(modules)) != len(modules):
            violations.append("modules must not contain duplicates")
        bounds: dict[str, NumericRange] = {}
        if not isinstance(raw_bounds, Mapping):
            violations.append("bounds must be an object")
        else:
            for name, value in raw_bounds.items():
                if (
                    not isinstance(name, str)
                    or not isinstance(value, Sequence)
                    or isinstance(value, (str, bytes))
                    or len(value) != 2
                    or not is_number(value[0])
                    or not is_number(value[1])
                ):
                    violations.append(f"bound {name!r} must have two numeric endpoints")
                    continue
                bounds[name] = NumericRange(value[0], value[1])
        if violations:
            return None, tuple(violations)
        architecture = Architecture(str(family), frozenset(modules), bounds)
        measured = (
            *check_architecture(architecture),
            *check_experiment_ranges(architecture, self._experiment_ranges),
        )
        violations.extend(f"{item.code}:{item.path}:{item.detail}" for item in measured)
        supported_kpis = _COMMON_KPIS | (
            _UNCLE_KPIS if architecture.family == "evm_pow" else frozenset()
        )
        violations.extend(
            f"unsupported_evidence_kpi:{name}"
            for name in self._evidence_kpis
            if name not in supported_kpis
        )
        return (None, tuple(violations)) if violations else (architecture, ())

    def variables(self, architecture: Architecture) -> tuple[Variable, ...]:
        bounds = parameter_space(architecture)
        variables: list[Variable] = []
        for name, value in bounds.items():
            if PARAMETERS[name].kind == "integer":
                variables.append(
                    IntegerVariable(name, int(value.lower), int(value.upper))
                )
            else:
                variables.append(
                    RealVariable(name, float(value.lower), float(value.upper))
                )
        return tuple(variables)

    def architecture_record(self, architecture: Architecture) -> dict[str, object]:
        return {
            "family": architecture.family,
            "modules": sorted(architecture.modules),
            "bounds": {
                name: [value.lower, value.upper]
                for name, value in architecture.bounds.items()
            },
        }

    def evaluate(
        self,
        architecture: Architecture,
        theta: Mapping[str, Value],
    ) -> TaskEvaluation:
        result = evaluate_calibration(
            architecture,
            theta,
            self._evidence_kpis,
            horizon=self._horizon,
            seed=self._seed,
        )
        return TaskEvaluation(
            objectives={"fit_error": result.fit.error},
            violations=(),
            diagnostics=dict(result.fit.relative_errors),
        )


class GuidedCalibrationTask(CalibrationTask):
    """Calibration that switches to evidence-guided ranges at one iteration."""

    def __init__(
        self,
        evidence_kpis: Mapping[str, Number],
        experiment_ranges: Mapping[str, NumericRange],
        guided_experiment_ranges: Mapping[str, NumericRange],
        guided_from_iteration: int,
        *,
        horizon: int,
        seed: int,
    ) -> None:
        super().__init__(evidence_kpis, experiment_ranges, horizon=horizon, seed=seed)
        if (
            not isinstance(guided_from_iteration, int)
            or isinstance(guided_from_iteration, bool)
            or guided_from_iteration < 1
        ):
            raise ValueError("guided_from_iteration must be a positive integer")
        try:
            self._guided = CalibrationTask(
                evidence_kpis, guided_experiment_ranges, horizon=horizon, seed=seed
            )
        except ValueError as error:
            raise ValueError(f"guided_experiment_ranges: {error}") from None
        self._guided_from_iteration = guided_from_iteration

    def at_iteration(self, iteration: int) -> CalibrationTask:
        """Return the task whose ranges the bi-level loop uses in this iteration."""

        return self if iteration < self._guided_from_iteration else self._guided


__all__ = [
    "CalibrationTask",
    "CalibrationResult",
    "FitResult",
    "GuidedCalibrationTask",
    "evaluate_calibration",
    "fit_kpis",
]
