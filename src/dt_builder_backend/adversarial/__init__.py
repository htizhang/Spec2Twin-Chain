"""Adversarial joint-system twin for the Phase 9 / 2.1b evaluation pack.

Public API
----------
- ``load_fixture_pack`` — load all adversarial attack scenarios from the committed fixture pack
- ``load_attack_scenario`` — load a single adversarial attack scenario fixture
- ``AdversaryPolicyEvaluator`` — deterministic adversary-policy evaluator / oracle
- ``AdversaryPolicyEvaluation`` — result dataclass returned by the evaluator
- ``DetectionOracle`` — pure-function detection oracle classifying attack scenarios
- ``DetectionOracleResult`` — result dataclass returned by the detection oracle
- ``JointSystemTelemetry`` — aggregated environment-side + adversary-side telemetry
- ``AttackScenario`` — immutable dataclass for a validated adversarial attack scenario
- ``AdversarialFixtureValidationError`` — raised on fixture schema violations
- ``ImpossibleAdversarialStateError`` — raised on structurally invalid attack vectors
"""

from .adversary_policy_evaluator import (
    AdversaryPolicyEvaluation,
    AdversaryPolicyEvaluator,
    ImpossibleAdversarialStateError,
)
from .detection_oracle import DetectionOracle, DetectionOracleResult
from .fixture_loader import (
    AdversarialFixtureValidationError,
    AttackScenario,
    load_attack_scenario,
    load_fixture_pack,
)
from .joint_system_telemetry import JointSystemTelemetry, build_joint_telemetry

__all__ = [
    "AdversarialFixtureValidationError",
    "AdversaryPolicyEvaluation",
    "AdversaryPolicyEvaluator",
    "AttackScenario",
    "DetectionOracle",
    "DetectionOracleResult",
    "ImpossibleAdversarialStateError",
    "JointSystemTelemetry",
    "build_joint_telemetry",
    "load_attack_scenario",
    "load_fixture_pack",
]
