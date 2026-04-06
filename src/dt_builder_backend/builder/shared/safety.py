"""Safety decision contracts shared by builder workflows."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Mapping


def _as_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, list) else []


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
            decision=str(payload.get("decision", "")).strip().upper(),
            reasoning=str(payload.get("reasoning", "")).strip(),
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
