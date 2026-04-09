"""Safety decision contracts shared by builder workflows."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Mapping


def _as_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, list) else []


def _coerce_decision(payload: Mapping[str, Any]) -> str:
    direct = payload.get("decision")
    if isinstance(direct, Mapping):
        if bool(direct.get("approved", False)):
            return "APPROVE"
        if bool(direct.get("approved_with_conditions", False)):
            return "MODIFY"
    text = str(direct or "").strip().upper()
    if text:
        return text
    status = str(payload.get("status", "")).strip().lower()
    blocking = _as_list(payload.get("blocking_issues"))
    verdict = str(payload.get("verdict", "")).strip().lower()
    if status in {"pass", "pass_with_minor_observations", "approved"} and not blocking:
        return "APPROVE"
    if verdict in {"pass", "approve", "approved"}:
        return "APPROVE"
    if status in {"modify", "needs_changes"}:
        return "MODIFY"
    if status in {"reject", "fail"}:
        return "REJECT"
    if verdict in {"modify", "needs_changes"}:
        return "MODIFY"
    if verdict in {"reject", "fail"}:
        return "REJECT"
    return ""


@dataclass
class SafetyDecision:
    """Validated envelope for safety decision output."""

    decision: str
    reasoning: str = ""
    required_fixes: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "SafetyDecision":
        return cls(
            decision=_coerce_decision(payload),
            reasoning=str(
                payload.get("reasoning")
                or payload.get("summary")
                or payload.get("rationale")
                or ""
            ).strip(),
            required_fixes=[
                str(item)
                for item in _as_list(payload.get("required_fixes"))
                if str(item)
            ],
            risk_flags=[
                str(item) for item in _as_list(payload.get("risk_flags")) if str(item)
            ],
        )

    def validate(self) -> None:
        if self.decision not in {"APPROVE", "MODIFY", "REJECT"}:
            raise ValueError(
                "SafetyDecision.decision must be one of APPROVE, MODIFY, REJECT."
            )
        if self.decision in {"MODIFY", "REJECT"} and not self.required_fixes:
            raise ValueError(
                "SafetyDecision.required_fixes must be non-empty for MODIFY/REJECT."
            )


__all__ = ["SafetyDecision"]
