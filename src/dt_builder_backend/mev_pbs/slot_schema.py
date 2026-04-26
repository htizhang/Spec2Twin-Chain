"""Schema + deterministic reference logic for synthetic Part 2 MEV/PBS fixtures."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations
from typing import Any, Iterable, Mapping, Sequence

from jsonschema import Draft7Validator

SCHEMA_VERSION = "1.0.0"
BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE = "single_bundle_best_value"
REFERENCE_POLICY_CONFLICT_AWARE_EXACT = "conflict_aware_exact_subset"
_ETH_QUANTUM = Decimal("0.000001")


class SlotFixtureValidationError(ValueError):
    """Raised when a synthetic slot fixture or manifest fails validation."""


@dataclass(frozen=True, slots=True)
class MempoolSummary:
    """High-level synthetic mempool state for a slot."""

    pending_tx_count: int
    private_tx_count: int
    total_gas_estimate: int
    total_expected_value_eth: float
    top_of_block_value_eth: float


@dataclass(frozen=True, slots=True)
class CandidateBundle:
    """A synthetic candidate bundle considered during the slot."""

    bundle_id: str
    tx_count: int
    gas_used: int
    gross_value_eth: float
    latency_ms: int
    conflict_keys: tuple[str, ...] = ()
    builder_id: str = ""


@dataclass(frozen=True, slots=True)
class SlotPerturbations:
    """Optional deterministic perturbations applied on top of base bundles."""

    latency_ms_by_bundle: dict[str, int] = field(default_factory=dict)
    additional_conflict_keys_by_bundle: dict[str, tuple[str, ...]] = field(
        default_factory=dict
    )
    risk_discount_bps_by_bundle: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SlotOutcome:
    """Expected bundle selection outcome under a deterministic policy."""

    policy: str
    selected_bundle_ids: tuple[str, ...]
    total_value_eth: float
    total_gas_used: int
    total_latency_ms: int


@dataclass(frozen=True, slots=True)
class SlotFixture:
    """Validated synthetic MEV/PBS slot fixture."""

    schema_version: str
    slot_id: str
    parent_block_id: str
    time_budget_ms: int
    mempool_summary: MempoolSummary
    candidate_bundles: tuple[CandidateBundle, ...]
    baseline_outcome: SlotOutcome
    reference_outcome: SlotOutcome
    perturbations: SlotPerturbations = field(default_factory=SlotPerturbations)

    def bundle_by_id(self) -> dict[str, CandidateBundle]:
        """Return a bundle lookup keyed by bundle id."""
        return {bundle.bundle_id: bundle for bundle in self.candidate_bundles}


def fixture_pack_json_schema() -> dict[str, Any]:
    """Return the fixture-pack schema used by the manifest loader."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["pack_id", "schema_version", "schemas", "fixtures"],
        "properties": {
            "pack_id": {"type": "string", "minLength": 1},
            "schema_version": {"type": "string", "const": SCHEMA_VERSION},
            "schemas": {
                "type": "object",
                "additionalProperties": False,
                "required": ["fixture_pack", "slot_fixture"],
                "properties": {
                    "fixture_pack": {"type": "string", "minLength": 1},
                    "slot_fixture": {"type": "string", "minLength": 1},
                },
            },
            "fixtures": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string", "minLength": 1},
            },
        },
    }


def slot_fixture_json_schema() -> dict[str, Any]:
    """Return the slot fixture schema used by deterministic loaders/tests."""
    non_empty_key = {"type": "string", "minLength": 1}
    outcome_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "policy",
            "selected_bundle_ids",
            "total_value_eth",
            "total_gas_used",
            "total_latency_ms",
        ],
        "properties": {
            "policy": {"type": "string", "minLength": 1},
            "selected_bundle_ids": {
                "type": "array",
                "items": non_empty_key,
                "uniqueItems": True,
            },
            "total_value_eth": {"type": "number", "minimum": 0},
            "total_gas_used": {"type": "integer", "minimum": 0},
            "total_latency_ms": {"type": "integer", "minimum": 0},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "slot_id",
            "parent_block_id",
            "time_budget_ms",
            "mempool_summary",
            "candidate_bundles",
            "baseline_outcome",
            "reference_outcome",
        ],
        "properties": {
            "schema_version": {"type": "string", "const": SCHEMA_VERSION},
            "slot_id": {
                "type": "string",
                "pattern": "^[A-Za-z0-9._:-]+$",
                "minLength": 1,
            },
            "parent_block_id": {"type": "string", "minLength": 1},
            "time_budget_ms": {"type": "integer", "minimum": 1},
            "mempool_summary": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "pending_tx_count",
                    "private_tx_count",
                    "total_gas_estimate",
                    "total_expected_value_eth",
                    "top_of_block_value_eth",
                ],
                "properties": {
                    "pending_tx_count": {"type": "integer", "minimum": 0},
                    "private_tx_count": {"type": "integer", "minimum": 0},
                    "total_gas_estimate": {"type": "integer", "minimum": 0},
                    "total_expected_value_eth": {"type": "number", "minimum": 0},
                    "top_of_block_value_eth": {"type": "number", "minimum": 0},
                },
            },
            "candidate_bundles": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "bundle_id",
                        "tx_count",
                        "gas_used",
                        "gross_value_eth",
                        "latency_ms",
                        "conflict_keys",
                    ],
                    "properties": {
                        "bundle_id": non_empty_key,
                        "builder_id": {"type": "string"},
                        "tx_count": {"type": "integer", "minimum": 1},
                        "gas_used": {"type": "integer", "minimum": 1},
                        "gross_value_eth": {"type": "number", "minimum": 0},
                        "latency_ms": {"type": "integer", "minimum": 0},
                        "conflict_keys": {
                            "type": "array",
                            "items": non_empty_key,
                            "uniqueItems": True,
                        },
                    },
                },
            },
            "baseline_outcome": outcome_schema,
            "reference_outcome": outcome_schema,
            "perturbations": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "latency_ms_by_bundle": {
                        "type": "object",
                        "propertyNames": non_empty_key,
                        "additionalProperties": {
                            "type": "integer",
                            "minimum": 0,
                        },
                    },
                    "additional_conflict_keys_by_bundle": {
                        "type": "object",
                        "propertyNames": non_empty_key,
                        "additionalProperties": {
                            "type": "array",
                            "items": non_empty_key,
                            "uniqueItems": True,
                        },
                    },
                    "risk_discount_bps_by_bundle": {
                        "type": "object",
                        "propertyNames": non_empty_key,
                        "additionalProperties": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 10000,
                        },
                    },
                },
            },
        },
    }


def validate_fixture_pack_payload(payload: Mapping[str, Any]) -> None:
    """Validate a manifest payload before any fixture files are loaded."""
    _validate_payload(payload, fixture_pack_json_schema())

    fixtures = list(payload.get("fixtures", []))
    if len(set(fixtures)) != len(fixtures):
        raise SlotFixtureValidationError("fixtures entries must be unique")


def slot_fixture_from_payload(payload: Mapping[str, Any]) -> SlotFixture:
    """Validate and normalize a slot fixture payload into a dataclass."""
    _validate_payload(payload, slot_fixture_json_schema())
    fixture = _build_fixture(payload)
    _validate_fixture_semantics(fixture)
    return fixture


def compute_baseline_outcome(fixture: SlotFixture) -> SlotOutcome:
    """Return the deterministic single-bundle baseline outcome."""
    best: _EvaluatedSelection | None = None
    for bundle in fixture.candidate_bundles:
        evaluated = _evaluate_selection((bundle,), fixture)
        if evaluated is None:
            continue
        if best is None or _is_better_selection(evaluated, best):
            best = evaluated
    return _selection_to_outcome(
        best,
        policy=BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE,
    )


def compute_reference_outcome(fixture: SlotFixture) -> SlotOutcome:
    """Return the deterministic exact-search conflict-aware reference outcome."""
    best: _EvaluatedSelection | None = None
    bundles = fixture.candidate_bundles
    for subset_size in range(1, len(bundles) + 1):
        for subset in combinations(bundles, subset_size):
            evaluated = _evaluate_selection(subset, fixture)
            if evaluated is None:
                continue
            if best is None or _is_better_selection(evaluated, best):
                best = evaluated
    return _selection_to_outcome(
        best,
        policy=REFERENCE_POLICY_CONFLICT_AWARE_EXACT,
    )


@dataclass(frozen=True, slots=True)
class _EvaluatedSelection:
    selected_bundle_ids: tuple[str, ...]
    total_value_eth: Decimal
    total_gas_used: int
    total_latency_ms: int


def _validate_payload(payload: Mapping[str, Any], schema: Mapping[str, Any]) -> None:
    validator = Draft7Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.path))
    if not errors:
        return

    first = errors[0]
    prefix = _json_path(first.absolute_path)
    message = first.message
    if prefix:
        raise SlotFixtureValidationError(f"{prefix}: {message}")
    raise SlotFixtureValidationError(message)


def _json_path(parts: Iterable[object]) -> str:
    tokens: list[str] = []
    for part in parts:
        if isinstance(part, int):
            if tokens:
                tokens[-1] = f"{tokens[-1]}[{part}]"
            else:
                tokens.append(f"[{part}]")
            continue
        tokens.append(str(part))
    return ".".join(tokens).replace(".[", "[")


def _build_fixture(payload: Mapping[str, Any]) -> SlotFixture:
    mempool_summary_raw = payload["mempool_summary"]
    assert isinstance(mempool_summary_raw, Mapping)
    perturbations_raw = payload.get("perturbations", {})
    assert isinstance(perturbations_raw, Mapping)

    candidate_bundles_raw = payload["candidate_bundles"]
    assert isinstance(candidate_bundles_raw, Sequence)
    candidate_bundles = tuple(
        _build_bundle(index, raw_bundle) for index, raw_bundle in enumerate(candidate_bundles_raw)
    )

    return SlotFixture(
        schema_version=str(payload["schema_version"]),
        slot_id=str(payload["slot_id"]),
        parent_block_id=str(payload["parent_block_id"]),
        time_budget_ms=int(payload["time_budget_ms"]),
        mempool_summary=MempoolSummary(
            pending_tx_count=int(mempool_summary_raw["pending_tx_count"]),
            private_tx_count=int(mempool_summary_raw["private_tx_count"]),
            total_gas_estimate=int(mempool_summary_raw["total_gas_estimate"]),
            total_expected_value_eth=float(
                mempool_summary_raw["total_expected_value_eth"]
            ),
            top_of_block_value_eth=float(mempool_summary_raw["top_of_block_value_eth"]),
        ),
        candidate_bundles=candidate_bundles,
        baseline_outcome=_build_outcome(payload["baseline_outcome"]),
        reference_outcome=_build_outcome(payload["reference_outcome"]),
        perturbations=SlotPerturbations(
            latency_ms_by_bundle={
                str(bundle_id): int(value)
                for bundle_id, value in dict(
                    perturbations_raw.get("latency_ms_by_bundle", {})
                ).items()
            },
            additional_conflict_keys_by_bundle={
                str(bundle_id): tuple(str(item) for item in value)
                for bundle_id, value in dict(
                    perturbations_raw.get("additional_conflict_keys_by_bundle", {})
                ).items()
            },
            risk_discount_bps_by_bundle={
                str(bundle_id): int(value)
                for bundle_id, value in dict(
                    perturbations_raw.get("risk_discount_bps_by_bundle", {})
                ).items()
            },
        ),
    )


def _build_bundle(index: int, raw_bundle: object) -> CandidateBundle:
    if not isinstance(raw_bundle, Mapping):
        raise SlotFixtureValidationError(
            f"candidate_bundles[{index}] must be an object"
        )
    return CandidateBundle(
        bundle_id=str(raw_bundle["bundle_id"]),
        tx_count=int(raw_bundle["tx_count"]),
        gas_used=int(raw_bundle["gas_used"]),
        gross_value_eth=float(raw_bundle["gross_value_eth"]),
        latency_ms=int(raw_bundle["latency_ms"]),
        conflict_keys=tuple(str(item) for item in raw_bundle.get("conflict_keys", ())),
        builder_id=str(raw_bundle.get("builder_id", "")),
    )


def _build_outcome(raw_outcome: object) -> SlotOutcome:
    if not isinstance(raw_outcome, Mapping):
        raise SlotFixtureValidationError("outcome entries must be objects")
    return SlotOutcome(
        policy=str(raw_outcome["policy"]),
        selected_bundle_ids=tuple(str(item) for item in raw_outcome["selected_bundle_ids"]),
        total_value_eth=float(raw_outcome["total_value_eth"]),
        total_gas_used=int(raw_outcome["total_gas_used"]),
        total_latency_ms=int(raw_outcome["total_latency_ms"]),
    )


def _validate_fixture_semantics(fixture: SlotFixture) -> None:
    bundle_ids = [bundle.bundle_id for bundle in fixture.candidate_bundles]
    if len(set(bundle_ids)) != len(bundle_ids):
        raise SlotFixtureValidationError("candidate bundle ids must be unique")

    bundle_index = fixture.bundle_by_id()
    for bundle in fixture.candidate_bundles:
        if len(set(bundle.conflict_keys)) != len(bundle.conflict_keys):
            raise SlotFixtureValidationError(
                f"bundle '{bundle.bundle_id}' contains duplicate conflict_keys"
            )

    _validate_perturbation_targets(fixture, bundle_index)
    _validate_outcome_bundle_refs("baseline_outcome", fixture.baseline_outcome, bundle_index)
    _validate_outcome_bundle_refs(
        "reference_outcome", fixture.reference_outcome, bundle_index
    )

    expected_baseline = compute_baseline_outcome(fixture)
    expected_reference = compute_reference_outcome(fixture)
    _assert_outcome_matches(
        "baseline_outcome",
        actual=fixture.baseline_outcome,
        expected=expected_baseline,
    )
    _assert_outcome_matches(
        "reference_outcome",
        actual=fixture.reference_outcome,
        expected=expected_reference,
    )


def _validate_perturbation_targets(
    fixture: SlotFixture, bundle_index: Mapping[str, CandidateBundle]
) -> None:
    known = set(bundle_index)
    perturbations = fixture.perturbations
    for label, mapping in (
        ("latency_ms_by_bundle", perturbations.latency_ms_by_bundle),
        (
            "additional_conflict_keys_by_bundle",
            perturbations.additional_conflict_keys_by_bundle,
        ),
        ("risk_discount_bps_by_bundle", perturbations.risk_discount_bps_by_bundle),
    ):
        unknown = sorted(set(mapping) - known)
        if unknown:
            joined = ", ".join(unknown)
            raise SlotFixtureValidationError(f"{label} references unknown bundle(s): {joined}")


def _validate_outcome_bundle_refs(
    label: str,
    outcome: SlotOutcome,
    bundle_index: Mapping[str, CandidateBundle],
) -> None:
    unknown = sorted(set(outcome.selected_bundle_ids) - set(bundle_index))
    if unknown:
        joined = ", ".join(unknown)
        raise SlotFixtureValidationError(f"{label} references unknown bundle(s): {joined}")


def _assert_outcome_matches(
    label: str,
    *,
    actual: SlotOutcome,
    expected: SlotOutcome,
) -> None:
    if actual.policy != expected.policy:
        raise SlotFixtureValidationError(
            f"{label}.policy must be '{expected.policy}', got '{actual.policy}'"
        )
    if actual.selected_bundle_ids != expected.selected_bundle_ids:
        raise SlotFixtureValidationError(
            f"{label}.selected_bundle_ids must equal {expected.selected_bundle_ids}, "
            f"got {actual.selected_bundle_ids}"
        )
    if abs(actual.total_value_eth - expected.total_value_eth) > 1e-9:
        raise SlotFixtureValidationError(
            f"{label}.total_value_eth must equal {expected.total_value_eth}, "
            f"got {actual.total_value_eth}"
        )
    if actual.total_gas_used != expected.total_gas_used:
        raise SlotFixtureValidationError(
            f"{label}.total_gas_used must equal {expected.total_gas_used}, "
            f"got {actual.total_gas_used}"
        )
    if actual.total_latency_ms != expected.total_latency_ms:
        raise SlotFixtureValidationError(
            f"{label}.total_latency_ms must equal {expected.total_latency_ms}, "
            f"got {actual.total_latency_ms}"
        )


def _evaluate_selection(
    bundles: Sequence[CandidateBundle], fixture: SlotFixture
) -> _EvaluatedSelection | None:
    total_latency = 0
    total_gas = 0
    total_value = Decimal("0")
    seen_conflicts: set[str] = set()

    for bundle in bundles:
        effective_conflicts = _effective_conflict_keys(bundle, fixture.perturbations)
        if seen_conflicts & effective_conflicts:
            return None
        seen_conflicts.update(effective_conflicts)

        total_latency += _effective_latency_ms(bundle, fixture.perturbations)
        if total_latency > fixture.time_budget_ms:
            return None

        total_gas += bundle.gas_used
        total_value += _effective_value_eth(bundle, fixture.perturbations)

    return _EvaluatedSelection(
        selected_bundle_ids=tuple(sorted(bundle.bundle_id for bundle in bundles)),
        total_value_eth=total_value.quantize(_ETH_QUANTUM, rounding=ROUND_HALF_UP),
        total_gas_used=total_gas,
        total_latency_ms=total_latency,
    )


def _is_better_selection(
    candidate: _EvaluatedSelection, incumbent: _EvaluatedSelection
) -> bool:
    if candidate.total_value_eth != incumbent.total_value_eth:
        return candidate.total_value_eth > incumbent.total_value_eth
    if candidate.total_latency_ms != incumbent.total_latency_ms:
        return candidate.total_latency_ms < incumbent.total_latency_ms
    if candidate.total_gas_used != incumbent.total_gas_used:
        return candidate.total_gas_used < incumbent.total_gas_used
    return candidate.selected_bundle_ids < incumbent.selected_bundle_ids


def _selection_to_outcome(
    selection: _EvaluatedSelection | None, *, policy: str
) -> SlotOutcome:
    if selection is None:
        return SlotOutcome(
            policy=policy,
            selected_bundle_ids=(),
            total_value_eth=0.0,
            total_gas_used=0,
            total_latency_ms=0,
        )
    return SlotOutcome(
        policy=policy,
        selected_bundle_ids=selection.selected_bundle_ids,
        total_value_eth=float(selection.total_value_eth),
        total_gas_used=selection.total_gas_used,
        total_latency_ms=selection.total_latency_ms,
    )


def _effective_latency_ms(
    bundle: CandidateBundle, perturbations: SlotPerturbations
) -> int:
    return bundle.latency_ms + perturbations.latency_ms_by_bundle.get(bundle.bundle_id, 0)


def _effective_conflict_keys(
    bundle: CandidateBundle, perturbations: SlotPerturbations
) -> set[str]:
    return set(bundle.conflict_keys) | set(
        perturbations.additional_conflict_keys_by_bundle.get(bundle.bundle_id, ())
    )


def _effective_value_eth(
    bundle: CandidateBundle, perturbations: SlotPerturbations
) -> Decimal:
    risk_discount_bps = perturbations.risk_discount_bps_by_bundle.get(bundle.bundle_id, 0)
    gross_value = Decimal(str(bundle.gross_value_eth))
    discount_multiplier = Decimal("1") - (
        Decimal(risk_discount_bps) / Decimal("10000")
    )
    return (gross_value * discount_multiplier).quantize(
        _ETH_QUANTUM,
        rounding=ROUND_HALF_UP,
    )


__all__ = [
    "BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE",
    "REFERENCE_POLICY_CONFLICT_AWARE_EXACT",
    "SCHEMA_VERSION",
    "CandidateBundle",
    "MempoolSummary",
    "SlotFixture",
    "SlotFixtureValidationError",
    "SlotOutcome",
    "SlotPerturbations",
    "compute_baseline_outcome",
    "compute_reference_outcome",
    "fixture_pack_json_schema",
    "slot_fixture_from_payload",
    "slot_fixture_json_schema",
    "validate_fixture_pack_payload",
]
