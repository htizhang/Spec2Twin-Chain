"""Inclusion policy pack for the Phase 8 / 2.2b sender-side fee policy oracle.

Public API
----------
- ``load_fixture_pack`` — load all inclusion scenarios from the committed fixture pack
- ``load_scenario_fixture`` — load a single inclusion scenario fixture
- ``SenderPolicyEvaluator`` — deterministic sender-policy evaluator / oracle
- ``SenderPolicyEvaluation`` — result dataclass returned by the evaluator
- ``FeeCurveScorer`` — KS-distance and deviation scorer for fee-vs-inclusion curves
- ``ReplacementModel`` — deterministic EIP-1559-compatible replacement/resubmission model
- ``InclusionScenario`` — immutable dataclass for a validated inclusion scenario
"""

from .fee_curve_scorer import FeeCurveScore, FeeCurveScorer
from .fixture_loader import (
    InclusionFixtureValidationError,
    InclusionScenario,
    load_fixture_pack,
    load_scenario_fixture,
)
from .replacement_model import ReplacementAttempt, ReplacementConfig, ReplacementModel
from .sender_policy_evaluator import SenderPolicyEvaluation, SenderPolicyEvaluator

__all__ = [
    "FeeCurveScore",
    "FeeCurveScorer",
    "InclusionFixtureValidationError",
    "InclusionScenario",
    "ReplacementAttempt",
    "ReplacementConfig",
    "ReplacementModel",
    "SenderPolicyEvaluation",
    "SenderPolicyEvaluator",
    "load_fixture_pack",
    "load_scenario_fixture",
]
