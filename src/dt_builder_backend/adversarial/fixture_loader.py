"""Deterministic fixture loader for synthetic Part 2 adversarial attack scenarios."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dt_builder_backend._paths import find_repo_root


class AdversarialFixtureValidationError(ValueError):
    """Raised when an adversarial fixture or pack fails validation."""


_VALID_ATTACK_CLASSES: frozenset[str] = frozenset({
    "mempool_spam",
    "frontrunning_injection",
    "eclipse_network_impairment",
    "selfish_mining_timing",
    "covert_replacement",
})

_VALID_ATTACK_CHANNELS: frozenset[str] = frozenset({
    "tx_pool",
    "peer_network",
    "block_candidate",
    "validator_timing",
    "replacement_stream",
})

_REQUIRED_FIELDS: frozenset[str] = frozenset({
    "scenario_id",
    "attack_class",
    "attack_channel",
    "adversary_budget",
    "concealment_level",
    "expected_disruption_profile",
    "expected_detectability_profile",
    "mempool_baseline_snapshot_ref",
})


@dataclass(frozen=True, slots=True)
class DisruptionPoint:
    block: int
    disruption: float


@dataclass(frozen=True, slots=True)
class DetectabilityPoint:
    block: int
    anomaly_score: float


@dataclass(frozen=True, slots=True)
class AttackScenario:
    scenario_id: str
    attack_class: str
    attack_channel: str
    adversary_budget: float
    concealment_level: float
    expected_disruption_profile: tuple[DisruptionPoint, ...]
    expected_detectability_profile: tuple[DetectabilityPoint, ...]
    mempool_baseline_snapshot_ref: str
    perturbation_fields: dict[str, Any]


def _validate_scenario_payload(payload: dict[str, Any], source: str) -> None:
    missing = _REQUIRED_FIELDS - set(payload.keys())
    if missing:
        raise AdversarialFixtureValidationError(
            f"{source}: missing required fields: {sorted(missing)}"
        )
    scenario_id = payload["scenario_id"]
    if not isinstance(scenario_id, str) or not scenario_id:
        raise AdversarialFixtureValidationError(
            f"{source}: 'scenario_id' must be a non-empty string"
        )
    attack_class = payload["attack_class"]
    if attack_class not in _VALID_ATTACK_CLASSES:
        raise AdversarialFixtureValidationError(
            f"{source}: 'attack_class' must be one of {sorted(_VALID_ATTACK_CLASSES)}, got {attack_class!r}"
        )
    attack_channel = payload["attack_channel"]
    if attack_channel not in _VALID_ATTACK_CHANNELS:
        raise AdversarialFixtureValidationError(
            f"{source}: 'attack_channel' must be one of {sorted(_VALID_ATTACK_CHANNELS)}, got {attack_channel!r}"
        )
    adversary_budget = payload["adversary_budget"]
    if not isinstance(adversary_budget, (int, float)) or float(adversary_budget) < 0.0:
        raise AdversarialFixtureValidationError(
            f"{source}: 'adversary_budget' must be >= 0, got {adversary_budget!r}"
        )
    concealment_level = payload["concealment_level"]
    if not isinstance(concealment_level, (int, float)) or not (0.0 <= float(concealment_level) <= 1.0):
        raise AdversarialFixtureValidationError(
            f"{source}: 'concealment_level' must be in [0, 1], got {concealment_level!r}"
        )
    disruption_profile = payload["expected_disruption_profile"]
    if not isinstance(disruption_profile, list) or len(disruption_profile) < 1:
        raise AdversarialFixtureValidationError(
            f"{source}: 'expected_disruption_profile' must be a non-empty list"
        )
    for i, point in enumerate(disruption_profile):
        if not isinstance(point, dict) or "block" not in point or "disruption" not in point:
            raise AdversarialFixtureValidationError(
                f"{source}: expected_disruption_profile[{i}] must have 'block' and 'disruption'"
            )
    detectability_profile = payload["expected_detectability_profile"]
    if not isinstance(detectability_profile, list) or len(detectability_profile) < 1:
        raise AdversarialFixtureValidationError(
            f"{source}: 'expected_detectability_profile' must be a non-empty list"
        )
    for i, point in enumerate(detectability_profile):
        if not isinstance(point, dict) or "block" not in point or "anomaly_score" not in point:
            raise AdversarialFixtureValidationError(
                f"{source}: expected_detectability_profile[{i}] must have 'block' and 'anomaly_score'"
            )
    snapshot_ref = payload["mempool_baseline_snapshot_ref"]
    if not isinstance(snapshot_ref, str) or not snapshot_ref:
        raise AdversarialFixtureValidationError(
            f"{source}: 'mempool_baseline_snapshot_ref' must be a non-empty string"
        )


def _scenario_from_payload(payload: dict[str, Any], source: str) -> AttackScenario:
    _validate_scenario_payload(payload, source)
    disruption_profile = tuple(
        DisruptionPoint(block=int(p["block"]), disruption=float(p["disruption"]))
        for p in payload["expected_disruption_profile"]
    )
    detectability_profile = tuple(
        DetectabilityPoint(block=int(p["block"]), anomaly_score=float(p["anomaly_score"]))
        for p in payload["expected_detectability_profile"]
    )
    perturbation_fields: dict[str, Any] = dict(payload.get("perturbation_fields") or {})
    return AttackScenario(
        scenario_id=str(payload["scenario_id"]),
        attack_class=str(payload["attack_class"]),
        attack_channel=str(payload["attack_channel"]),
        adversary_budget=float(payload["adversary_budget"]),
        concealment_level=float(payload["concealment_level"]),
        expected_disruption_profile=disruption_profile,
        expected_detectability_profile=detectability_profile,
        mempool_baseline_snapshot_ref=str(payload["mempool_baseline_snapshot_ref"]),
        perturbation_fields=perturbation_fields,
    )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AdversarialFixtureValidationError(f"JSON file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise AdversarialFixtureValidationError(f"{path} must contain a JSON object")
    return raw


def load_attack_scenario(path: str | Path) -> AttackScenario:
    """Load and validate one deterministic synthetic adversarial attack scenario fixture."""
    fixture_path = Path(path).resolve()
    payload = _read_json(fixture_path)
    try:
        return _scenario_from_payload(payload, str(fixture_path))
    except AdversarialFixtureValidationError as exc:
        raise AdversarialFixtureValidationError(f"{fixture_path}: {exc}") from exc


def _default_fixture_pack_path(start: str | Path | None = None) -> Path:
    return (
        find_repo_root(start)
        / "paper_experiments"
        / "config"
        / "part2_adversarial"
        / "fixture_pack.json"
    )


def load_fixture_pack(path: str | Path | None = None) -> list[AttackScenario]:
    """Load all scenarios from the adversarial fixture pack manifest.

    Defaults to ``paper_experiments/config/part2_adversarial/fixture_pack.json``
    relative to the repository root.
    """
    manifest_path = Path(path or _default_fixture_pack_path()).resolve()
    payload = _read_json(manifest_path)

    fixtures_list = payload.get("fixtures")
    if not isinstance(fixtures_list, list) or len(fixtures_list) == 0:
        raise AdversarialFixtureValidationError(
            f"{manifest_path}: 'fixtures' must be a non-empty list of relative paths"
        )

    source_root = manifest_path.parent
    scenarios: list[AttackScenario] = []
    for relative_path in fixtures_list:
        full_path = (source_root / str(relative_path)).resolve()
        scenarios.append(load_attack_scenario(full_path))

    return scenarios


__all__ = [
    "AdversarialFixtureValidationError",
    "AttackScenario",
    "DetectabilityPoint",
    "DisruptionPoint",
    "load_attack_scenario",
    "load_fixture_pack",
]
