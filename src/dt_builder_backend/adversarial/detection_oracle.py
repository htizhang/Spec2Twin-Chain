"""Deterministic detection oracle for the Phase 9 joint-system twin."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .fixture_loader import AttackScenario

# Known attack classes whose signatures are well-characterised in attack_reference.json.
_KNOWN_ATTACK_CLASSES: frozenset[str] = frozenset({
    "mempool_spam",
    "frontrunning_injection",
    "eclipse_network_impairment",
    "selfish_mining_timing",
    "covert_replacement",
})

# Covertness threshold above which an attack is classified as overt
# (anomaly_score >= _OVERT_THRESHOLD → fingerprint_match = True for known classes).
_OVERT_THRESHOLD: float = 0.30

# Concealment level below which detection is fast (latency = 0 or 1 block).
_LOW_CONCEALMENT_CEILING: float = 0.30

# Concealment level above which detection latency is maximised.
_HIGH_CONCEALMENT_FLOOR: float = 0.70


@dataclass(frozen=True, slots=True)
class DetectionOracleResult:
    """Result returned by ``DetectionOracle.classify()``."""

    anomaly_score: float
    fingerprint_match: bool
    covertness_estimate: float
    detection_latency_blocks: int
    detection_consistent: bool


@dataclass(frozen=True, slots=True)
class DetectionOracle:
    """Deterministic detection oracle.

    Pure function — NO network, NO filesystem beyond the loaded fixture,
    NO clock, NO random.  All outputs are derived solely from the scenario
    fixture data and the evaluator_state dict.
    """

    detection_sensitivity: float = 0.5

    def classify(
        self,
        scenario: AttackScenario,
        evaluator_state: dict[str, Any],
    ) -> DetectionOracleResult:
        """Classify *scenario* given *evaluator_state*.

        Parameters
        ----------
        scenario:
            A loaded ``AttackScenario`` from the fixture pack.
        evaluator_state:
            Dict of runtime metrics produced by ``AdversaryPolicyEvaluator.evaluate()``.
            Keys: ``detectability_anomaly_score``, ``disruption_magnitude``, etc.

        Returns
        -------
        DetectionOracleResult
        """
        # --- Anomaly score --------------------------------------------------
        # Use evaluator_state value when present; fall back to mean of fixture profile.
        anomaly_score_raw: float = float(
            evaluator_state.get(
                "detectability_anomaly_score",
                _mean_anomaly(scenario),
            )
        )
        anomaly_score = max(0.0, min(1.0, anomaly_score_raw))

        # --- Fingerprint match ----------------------------------------------
        # True iff attack_class is a known class AND anomaly_score exceeds overt threshold.
        fingerprint_match: bool = (
            scenario.attack_class in _KNOWN_ATTACK_CLASSES
            and anomaly_score >= _OVERT_THRESHOLD
        )

        # --- Covertness estimate --------------------------------------------
        # Derived directly from scenario.concealment_level, adjusted by anomaly complement.
        covertness_estimate = max(
            0.0,
            min(1.0, float(scenario.concealment_level) * (1.0 - anomaly_score)),
        )

        # --- Detection latency ----------------------------------------------
        # First block index in detectability profile where anomaly_score crosses
        # detection_sensitivity threshold.
        detection_latency_blocks = _compute_detection_latency(
            scenario, float(self.detection_sensitivity)
        )

        # --- Detection consistency ------------------------------------------
        # True for all deterministic (fixture-derived) scenarios.  The oracle is
        # a pure function, so repeated calls always produce identical results.
        detection_consistent: bool = True

        return DetectionOracleResult(
            anomaly_score=anomaly_score,
            fingerprint_match=fingerprint_match,
            covertness_estimate=covertness_estimate,
            detection_latency_blocks=detection_latency_blocks,
            detection_consistent=detection_consistent,
        )


def _mean_anomaly(scenario: AttackScenario) -> float:
    """Mean anomaly score across the scenario's detectability profile."""
    profile = scenario.expected_detectability_profile
    if not profile:
        return 0.0
    return sum(p.anomaly_score for p in profile) / len(profile)


def _compute_detection_latency(scenario: AttackScenario, threshold: float) -> int:
    """Return the first block index where anomaly_score >= threshold.

    Returns the length of the profile (i.e., never detected within the window)
    if the threshold is never crossed.
    """
    for point in scenario.expected_detectability_profile:
        if point.anomaly_score >= threshold:
            return int(point.block)
    return len(scenario.expected_detectability_profile)


__all__ = [
    "DetectionOracle",
    "DetectionOracleResult",
]
