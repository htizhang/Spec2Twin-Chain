"""Deterministic fixture loader for synthetic Part 2 inclusion policy scenarios."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dt_builder_backend._paths import find_repo_root


class InclusionFixtureValidationError(ValueError):
    """Raised when an inclusion fixture or pack fails validation."""


_REQUIRED_FIELDS: frozenset[str] = frozenset({
    "scenario_id",
    "scenario_class",
    "time_horizon_blocks",
    "base_fee_gwei_trace",
    "mempool_pressure_trace",
    "reference_inclusion_curve",
    "min_required_inclusion_prob",
    "fee_budget_cap_gwei",
})

_VALID_SCENARIO_CLASSES: frozenset[str] = frozenset({
    "low_congestion",
    "high_congestion",
    "fee_spike",
    "replacement",
    "target_horizon",
})


@dataclass(frozen=True, slots=True)
class ReplacementConfig:
    bump_pct: float
    retry_interval_ms: int
    max_retries: int


@dataclass(frozen=True, slots=True)
class FeeCurvePoint:
    fee_gwei: float
    inclusion_probability: float


@dataclass(frozen=True, slots=True)
class InclusionScenario:
    scenario_id: str
    scenario_class: str
    time_horizon_blocks: int
    base_fee_gwei_trace: tuple[float, ...]
    mempool_pressure_trace: tuple[float, ...]
    reference_inclusion_curve: tuple[FeeCurvePoint, ...]
    min_required_inclusion_prob: float
    fee_budget_cap_gwei: float
    replacement_config: ReplacementConfig | None


def _validate_scenario_payload(payload: dict[str, Any], source: str) -> None:
    missing = _REQUIRED_FIELDS - set(payload.keys())
    if missing:
        raise InclusionFixtureValidationError(
            f"{source}: missing required fields: {sorted(missing)}"
        )
    scenario_id = payload["scenario_id"]
    if not isinstance(scenario_id, str) or not scenario_id:
        raise InclusionFixtureValidationError(
            f"{source}: 'scenario_id' must be a non-empty string"
        )
    scenario_class = payload["scenario_class"]
    if scenario_class not in _VALID_SCENARIO_CLASSES:
        raise InclusionFixtureValidationError(
            f"{source}: 'scenario_class' must be one of {sorted(_VALID_SCENARIO_CLASSES)}, got {scenario_class!r}"
        )
    time_horizon = payload["time_horizon_blocks"]
    if not isinstance(time_horizon, int) or time_horizon < 1:
        raise InclusionFixtureValidationError(
            f"{source}: 'time_horizon_blocks' must be a positive integer, got {time_horizon!r}"
        )
    base_fee_trace = payload["base_fee_gwei_trace"]
    if not isinstance(base_fee_trace, list) or len(base_fee_trace) < 1:
        raise InclusionFixtureValidationError(
            f"{source}: 'base_fee_gwei_trace' must be a non-empty list"
        )
    mempool_trace = payload["mempool_pressure_trace"]
    if not isinstance(mempool_trace, list) or len(mempool_trace) < 1:
        raise InclusionFixtureValidationError(
            f"{source}: 'mempool_pressure_trace' must be a non-empty list"
        )
    min_prob = payload["min_required_inclusion_prob"]
    if not isinstance(min_prob, (int, float)) or not (0.0 <= float(min_prob) <= 1.0):
        raise InclusionFixtureValidationError(
            f"{source}: 'min_required_inclusion_prob' must be in [0, 1], got {min_prob!r}"
        )
    fee_cap = payload["fee_budget_cap_gwei"]
    if not isinstance(fee_cap, (int, float)) or float(fee_cap) < 0.0:
        raise InclusionFixtureValidationError(
            f"{source}: 'fee_budget_cap_gwei' must be >= 0, got {fee_cap!r}"
        )
    ref_curve = payload["reference_inclusion_curve"]
    if not isinstance(ref_curve, list) or len(ref_curve) < 1:
        raise InclusionFixtureValidationError(
            f"{source}: 'reference_inclusion_curve' must be a non-empty list"
        )
    for i, point in enumerate(ref_curve):
        if not isinstance(point, dict) or "fee_gwei" not in point or "inclusion_probability" not in point:
            raise InclusionFixtureValidationError(
                f"{source}: reference_inclusion_curve[{i}] must have 'fee_gwei' and 'inclusion_probability'"
            )


def _parse_replacement_config(raw: dict[str, Any], source: str) -> ReplacementConfig:
    for key in ("bump_pct", "retry_interval_ms", "max_retries"):
        if key not in raw:
            raise InclusionFixtureValidationError(
                f"{source}: replacement_config missing required field '{key}'"
            )
    return ReplacementConfig(
        bump_pct=float(raw["bump_pct"]),
        retry_interval_ms=int(raw["retry_interval_ms"]),
        max_retries=int(raw["max_retries"]),
    )


def _scenario_from_payload(payload: dict[str, Any], source: str) -> InclusionScenario:
    _validate_scenario_payload(payload, source)
    ref_curve = tuple(
        FeeCurvePoint(
            fee_gwei=float(p["fee_gwei"]),
            inclusion_probability=float(p["inclusion_probability"]),
        )
        for p in payload["reference_inclusion_curve"]
    )
    replacement_config: ReplacementConfig | None = None
    raw_replacement = payload.get("replacement_config")
    if raw_replacement is not None:
        replacement_config = _parse_replacement_config(raw_replacement, source)
    return InclusionScenario(
        scenario_id=str(payload["scenario_id"]),
        scenario_class=str(payload["scenario_class"]),
        time_horizon_blocks=int(payload["time_horizon_blocks"]),
        base_fee_gwei_trace=tuple(float(v) for v in payload["base_fee_gwei_trace"]),
        mempool_pressure_trace=tuple(float(v) for v in payload["mempool_pressure_trace"]),
        reference_inclusion_curve=ref_curve,
        min_required_inclusion_prob=float(payload["min_required_inclusion_prob"]),
        fee_budget_cap_gwei=float(payload["fee_budget_cap_gwei"]),
        replacement_config=replacement_config,
    )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise InclusionFixtureValidationError(f"JSON file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise InclusionFixtureValidationError(f"{path} must contain a JSON object")
    return raw


def load_scenario_fixture(path: str | Path) -> InclusionScenario:
    """Load and validate one deterministic synthetic inclusion scenario fixture."""
    fixture_path = Path(path).resolve()
    payload = _read_json(fixture_path)
    try:
        return _scenario_from_payload(payload, str(fixture_path))
    except InclusionFixtureValidationError as exc:
        raise InclusionFixtureValidationError(f"{fixture_path}: {exc}") from exc


def _default_fixture_pack_path(start: str | Path | None = None) -> Path:
    return (
        find_repo_root(start)
        / "paper_experiments"
        / "config"
        / "part2_inclusion"
        / "fixture_pack.json"
    )


def load_fixture_pack(path: str | Path | None = None) -> tuple[InclusionScenario, ...]:
    """Load all scenarios from the fixture pack manifest.

    Defaults to ``paper_experiments/config/part2_inclusion/fixture_pack.json``
    relative to the repository root.
    """
    manifest_path = Path(path or _default_fixture_pack_path()).resolve()
    payload = _read_json(manifest_path)

    fixtures_list = payload.get("fixtures")
    if not isinstance(fixtures_list, list) or len(fixtures_list) == 0:
        raise InclusionFixtureValidationError(
            f"{manifest_path}: 'fixtures' must be a non-empty list of relative paths"
        )

    source_root = manifest_path.parent
    scenarios: list[InclusionScenario] = []
    for relative_path in fixtures_list:
        full_path = (source_root / str(relative_path)).resolve()
        scenarios.append(load_scenario_fixture(full_path))

    return tuple(scenarios)


__all__ = [
    "FeeCurvePoint",
    "InclusionFixtureValidationError",
    "InclusionScenario",
    "ReplacementConfig",
    "load_fixture_pack",
    "load_scenario_fixture",
]
