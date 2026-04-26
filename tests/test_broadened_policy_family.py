"""Phase 10 Wave 2 — broadened policy family tests."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from dt_builder_backend.mev_pbs import (
    ExactSubsetBudgetExceeded,
    PolicyEvaluation,
    PolicyFamily,
    UnknownPolicyFamilyError,
    evaluate_beam_search_policy,
    evaluate_exact_subset_policy,
    evaluate_greedy_policy,
    evaluate_policy,
    load_fixture_pack,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PARAMETER_REGISTRY_TEXT = (
    REPO_ROOT / "src" / "dt_builder_backend" / "catalog" / "parameter_registry.py"
).read_text(encoding="utf-8")
RUNTIME_HANDLER_TEXT = (
    REPO_ROOT
    / "src"
    / "dt_builder_backend"
    / "runtime"
    / "handlers"
    / "mev_pbs.py"
).read_text(encoding="utf-8")
CAPABILITY_SEED = json.loads(
    (REPO_ROOT / "app_bundle" / "seeds" / "capability-mev-pbs.json").read_text(
        encoding="utf-8"
    )
)


def _committed_fixture():
    return load_fixture_pack().fixtures[0]


def test_greedy_policy_remains_default_when_family_key_absent() -> None:
    fixture = _committed_fixture()
    explicit_greedy = evaluate_greedy_policy(fixture)
    dispatched = evaluate_policy(fixture)  # no family kwarg
    assert dispatched.policy_name == explicit_greedy.policy_name
    assert dispatched.selected_bundle_ids == explicit_greedy.selected_bundle_ids
    assert dispatched.total_value_eth == pytest.approx(explicit_greedy.total_value_eth)


def test_exact_subset_policy_selects_highest_value_non_conflicting_subset() -> None:
    fixture = _committed_fixture()
    result = evaluate_exact_subset_policy(fixture, max_n=8)
    assert isinstance(result, PolicyEvaluation)
    assert result.policy_name == PolicyFamily.EXACT_SUBSET.value
    assert result.valid_block is True
    # Must match or exceed greedy outcome value (exact search is at least as good)
    greedy = evaluate_greedy_policy(fixture)
    assert result.total_value_eth + 1e-9 >= greedy.total_value_eth


def test_exact_subset_policy_raises_budget_exceeded_when_n_exceeds_max_n() -> None:
    fixture = _committed_fixture()
    n_bundles = len(fixture.candidate_bundles)
    if n_bundles == 0:
        pytest.skip("fixture has no bundles; cannot test budget")
    with pytest.raises(ExactSubsetBudgetExceeded) as exc:
        evaluate_exact_subset_policy(fixture, max_n=n_bundles - 1 if n_bundles > 1 else 0)
    assert "max_n" in str(exc.value).lower() or "candidate_bundles" in str(exc.value).lower()


def test_exact_subset_policy_is_deterministic_across_runs() -> None:
    fixture = _committed_fixture()
    a = evaluate_exact_subset_policy(fixture, max_n=8)
    b = evaluate_exact_subset_policy(fixture, max_n=8)
    assert a.selected_bundle_ids == b.selected_bundle_ids
    assert a.total_value_eth == b.total_value_eth


def test_beam_search_policy_finds_valid_block_within_configured_beam_width() -> None:
    fixture = _committed_fixture()
    result = evaluate_beam_search_policy(fixture, beam_width=4, beam_depth=3)
    assert isinstance(result, PolicyEvaluation)
    assert result.policy_name == PolicyFamily.BEAM_SEARCH.value
    assert result.valid_block is True
    # Should find at least the greedy result (beam includes greedy's first pick)
    greedy = evaluate_greedy_policy(fixture)
    assert result.total_value_eth + 1e-9 >= greedy.total_value_eth - 1e-6


def test_beam_search_policy_is_deterministic_with_same_seed() -> None:
    """Beam search has no RNG; two runs at same width/depth produce identical output."""
    fixture = _committed_fixture()
    a = evaluate_beam_search_policy(fixture, beam_width=4, beam_depth=3)
    b = evaluate_beam_search_policy(fixture, beam_width=4, beam_depth=3)
    assert a.selected_bundle_ids == b.selected_bundle_ids
    assert a.total_value_eth == b.total_value_eth
    assert a.total_latency_ms == b.total_latency_ms


def test_beam_search_policy_respects_max_depth_limit() -> None:
    fixture = _committed_fixture()
    shallow = evaluate_beam_search_policy(fixture, beam_width=8, beam_depth=1)
    # depth=1 selects at most 1 bundle
    assert len(shallow.selected_bundle_ids) <= 1
    deep = evaluate_beam_search_policy(fixture, beam_width=8, beam_depth=3)
    assert len(deep.selected_bundle_ids) <= 3


def test_mev_beam_search_width_key_is_package_scoped_not_canonical() -> None:
    """mev_beam_search_width must NOT be in the canonical parameter_registry."""
    assert not re.search(r'"mev_beam_search_width"', PARAMETER_REGISTRY_TEXT)
    assert not re.search(r"'mev_beam_search_width'", PARAMETER_REGISTRY_TEXT)
    # And it MUST be in the package-scoped capability seed
    bounds = CAPABILITY_SEED["draft_seed"]["parameter_bounds"]
    assert "mev_beam_search_width" in bounds


def test_mev_exact_subset_max_n_key_is_package_scoped_not_canonical() -> None:
    assert not re.search(r'"mev_exact_subset_max_n"', PARAMETER_REGISTRY_TEXT)
    bounds = CAPABILITY_SEED["draft_seed"]["parameter_bounds"]
    assert "mev_exact_subset_max_n" in bounds
    # mev_beam_search_depth too
    assert not re.search(r'"mev_beam_search_depth"', PARAMETER_REGISTRY_TEXT)
    assert "mev_beam_search_depth" in bounds


def test_policy_family_selector_rejects_unknown_value() -> None:
    fixture = _committed_fixture()
    with pytest.raises(UnknownPolicyFamilyError):
        evaluate_policy(fixture, family="not_a_real_family")


def test_mev_beam_search_width_out_of_range_is_rejected() -> None:
    fixture = _committed_fixture()
    with pytest.raises(ValueError):
        evaluate_beam_search_policy(fixture, beam_width=0, beam_depth=1)
    with pytest.raises(ValueError):
        evaluate_beam_search_policy(fixture, beam_width=4, beam_depth=0)


def test_existing_phase6_greedy_evaluator_tests_still_pass() -> None:
    """Sanity guard: greedy evaluator output remains stable post-Wave-2."""
    fixture = _committed_fixture()
    result = evaluate_greedy_policy(fixture)
    assert result.policy_name in {"greedy_conflict_aware", "greedy_allow_conflicts"}
    assert result.valid_block is True


def test_mev_runtime_handler_policy_family_scope_is_explicit() -> None:
    """Wave 2 chose Option A: runtime handler is greedy-only by design.

    This test enforces that the runtime handler does NOT dispatch to
    exact_subset / beam_search; broadened families are harness-scope only.
    """
    # Runtime handler imports only `evaluate_greedy_policy`, not the broadened
    # family entry points.
    assert "evaluate_greedy_policy" in RUNTIME_HANDLER_TEXT
    assert "evaluate_exact_subset_policy" not in RUNTIME_HANDLER_TEXT
    assert "evaluate_beam_search_policy" not in RUNTIME_HANDLER_TEXT
    # And evaluate_policy dispatcher is not wired in either (word-boundary
    # check; evaluate_greedy_policy contains the substring "evaluate_policy"
    # only as a suffix, so guard against false positives).
    assert not re.search(r"\bevaluate_policy\b", RUNTIME_HANDLER_TEXT)
