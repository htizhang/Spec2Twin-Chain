from __future__ import annotations

from dt_builder_backend.builder.shared.safety import SafetyDecision


def test_safety_decision_from_payload_accepts_nested_approval_shape() -> None:
    decision = SafetyDecision.from_payload(
        {
            "status": "pass_with_minor_observations",
            "summary": "Looks structurally safe.",
            "blocking_issues": [],
            "decision": {
                "approved": True,
                "approved_with_conditions": False,
            },
        }
    )

    decision.validate()

    assert decision.decision == "APPROVE"
    assert decision.reasoning == "Looks structurally safe."


def test_safety_decision_from_payload_accepts_status_and_verdict_aliases() -> None:
    decision = SafetyDecision.from_payload(
        {
            "verdict": "pass",
            "status": "approved",
            "summary": "Approved alias response.",
            "blocking_issues": [],
        }
    )

    decision.validate()

    assert decision.decision == "APPROVE"
    assert decision.reasoning == "Approved alias response."
