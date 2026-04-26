"""Tests for the Wave 2 replacement model."""

from __future__ import annotations

import pytest

from dt_builder_backend.inclusion import ReplacementModel
from dt_builder_backend.inclusion.replacement_model import ReplacementAttempt, ReplacementConfig


# ---------------------------------------------------------------------------
# Minimal stubs
# ---------------------------------------------------------------------------

class _FakeScenario:
    def __init__(
        self,
        base_fee_trace: list[float],
        fee_cap: float = 200.0,
        replacement_config=None,
    ) -> None:
        self.base_fee_gwei_trace = base_fee_trace
        self.time_horizon_blocks = len(base_fee_trace)
        self.fee_budget_cap_gwei = fee_cap
        self.replacement_config = replacement_config


class _FakePolicy:
    def __init__(
        self,
        base_fee_multiplier: float = 1.1,
        replacement_bump_pct: float = 15.0,
    ) -> None:
        self.base_fee_multiplier = base_fee_multiplier
        self.replacement_bump_pct = replacement_bump_pct


# ---------------------------------------------------------------------------
# Named test functions required by the task spec
# ---------------------------------------------------------------------------

def test_replacement_respects_bump_pct_minimum() -> None:
    """A replacement with sufficient bump must be marked is_valid=True."""
    # Base fee rises in block 1 so replacement triggers
    scenario = _FakeScenario(base_fee_trace=[10.0, 20.0, 20.0])
    # bump_pct=10% means replacement must raise fee by >= 10%
    config = ReplacementConfig(bump_pct=10.0, retry_interval_ms=1000, max_retries=5)
    policy = _FakePolicy(base_fee_multiplier=1.1, replacement_bump_pct=15.0)  # 15% bump > 10% min
    model = ReplacementModel()
    attempts = model.apply(scenario, config, policy)
    valid_attempts = [a for a in attempts if a.is_valid]
    assert len(valid_attempts) >= 1, "Expected at least one valid replacement"
    for a in valid_attempts:
        assert a.bumped_pct >= config.bump_pct - 1e-9, (
            f"bumped_pct {a.bumped_pct:.2f} < required {config.bump_pct}"
        )


def test_replacement_rejects_below_min_bump() -> None:
    """A replacement whose bump percentage is below the minimum must be is_valid=False."""
    scenario = _FakeScenario(base_fee_trace=[10.0, 20.0, 20.0])
    # Require 20% bump but policy only offers 5%
    config = ReplacementConfig(bump_pct=20.0, retry_interval_ms=1000, max_retries=5)
    policy = _FakePolicy(base_fee_multiplier=1.1, replacement_bump_pct=5.0)
    model = ReplacementModel()
    attempts = model.apply(scenario, config, policy)
    invalid_attempts = [a for a in attempts if not a.is_valid]
    assert len(invalid_attempts) >= 1, "Expected at least one invalid replacement"


def test_replacement_halts_at_max_retries() -> None:
    """Replacement model must not exceed max_retries attempts."""
    # Many blocks with rising fee to encourage many replacements
    base_fees = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0]
    scenario = _FakeScenario(base_fee_trace=base_fees, fee_cap=1000.0)
    config = ReplacementConfig(bump_pct=5.0, retry_interval_ms=1000, max_retries=2)
    policy = _FakePolicy(base_fee_multiplier=1.1, replacement_bump_pct=10.0)
    model = ReplacementModel()
    attempts = model.apply(scenario, config, policy)
    assert len(attempts) <= config.max_retries, (
        f"Expected at most {config.max_retries} attempts, got {len(attempts)}"
    )


def test_replacement_is_deterministic() -> None:
    """Repeated calls with identical inputs must produce identical outputs."""
    scenario = _FakeScenario(base_fee_trace=[10.0, 15.0, 20.0, 18.0])
    config = ReplacementConfig(bump_pct=10.0, retry_interval_ms=2000, max_retries=3)
    policy = _FakePolicy(base_fee_multiplier=1.2, replacement_bump_pct=12.0)
    model = ReplacementModel()
    result_a = model.apply(scenario, config, policy)
    result_b = model.apply(scenario, config, policy)
    assert len(result_a) == len(result_b)
    for a, b in zip(result_a, result_b):
        assert a == b, f"Non-deterministic: {a} != {b}"
