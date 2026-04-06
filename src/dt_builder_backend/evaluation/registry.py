"""Registry for evaluation records."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class EvaluationRegistry:
    """In-memory registry for Stage-2 evaluation records."""

    records: List[Dict[str, Any]] = field(default_factory=list)

    def append(self, record: Dict[str, Any]) -> None:
        self.records.append(dict(record))

    def latest(self) -> Dict[str, Any] | None:
        if not self.records:
            return None
        return dict(self.records[-1])

    def best_by(
        self,
        objective: str = "blocksim_fit_error",
        *,
        direction: str = "min",
    ) -> Dict[str, Any] | None:
        if not self.records:
            return None

        def _key(record: Dict[str, Any]) -> float:
            objectives = record.get("best_objectives") or {}
            value = objectives.get(objective) if isinstance(objectives, dict) else None
            if isinstance(value, (int, float)):
                return float(value)
            return float("inf") if direction == "min" else float("-inf")

        if direction == "min":
            return dict(min(self.records, key=_key))
        return dict(max(self.records, key=_key))
