"""MEV/PBS research helpers for deterministic synthetic slot fixtures.

Phase 10 adds an opt-in :mod:`.dataset` submodule for relay-archive ingestion
and historical comparison; importing it does not change Phase 6 deterministic
behavior.
"""

from . import dataset
from .conflict_graph import build_conflict_graph, selection_is_conflict_free
from .fixture_loader import (
    FixturePack,
    SlotFixtureValidationError,
    default_fixture_pack_manifest,
    default_fixture_pack_root,
    load_fixture_pack,
    load_slot_fixture,
)
from .policy_evaluator import (
    KNOWN_POLICY_FAMILY_VALUES,
    ExactSubsetBudgetExceeded,
    PolicyEvaluation,
    PolicyFamily,
    UnknownPolicyFamilyError,
    evaluate_beam_search_policy,
    evaluate_exact_subset_policy,
    evaluate_greedy_policy,
    evaluate_policy,
    measure_with_monotonic_clock,
)
from .slot_schema import (
    BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE,
    REFERENCE_POLICY_CONFLICT_AWARE_EXACT,
    SCHEMA_VERSION,
    CandidateBundle,
    MempoolSummary,
    SlotFixture,
    SlotOutcome,
    SlotPerturbations,
    compute_baseline_outcome,
    compute_reference_outcome,
    fixture_pack_json_schema,
    slot_fixture_json_schema,
)
from .telemetry import evaluation_runtime_updates

__all__ = [
    "BASELINE_POLICY_SINGLE_BUNDLE_BEST_VALUE",
    "ExactSubsetBudgetExceeded",
    "KNOWN_POLICY_FAMILY_VALUES",
    "PolicyFamily",
    "REFERENCE_POLICY_CONFLICT_AWARE_EXACT",
    "SCHEMA_VERSION",
    "UnknownPolicyFamilyError",
    "CandidateBundle",
    "FixturePack",
    "dataset",
    "evaluate_beam_search_policy",
    "evaluate_exact_subset_policy",
    "evaluate_policy",
    "MempoolSummary",
    "PolicyEvaluation",
    "SlotFixture",
    "SlotFixtureValidationError",
    "SlotOutcome",
    "SlotPerturbations",
    "build_conflict_graph",
    "compute_baseline_outcome",
    "compute_reference_outcome",
    "default_fixture_pack_manifest",
    "default_fixture_pack_root",
    "evaluate_greedy_policy",
    "evaluation_runtime_updates",
    "fixture_pack_json_schema",
    "load_fixture_pack",
    "load_slot_fixture",
    "measure_with_monotonic_clock",
    "selection_is_conflict_free",
    "slot_fixture_json_schema",
]
