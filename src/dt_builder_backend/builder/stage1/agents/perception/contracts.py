"""Typed output contracts for the perception role."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PerceptionOutput:
    """Validated envelope for perception output."""

    model: str = "unknown"
    chain_profile: Optional[str] = None
    trace_block_count: int = 0
    avg_block_time: Optional[float] = None
    baseline_tps: Optional[float] = None
    requested_modules: List[str] = field(default_factory=list)

    def validate(self) -> None:
        if not str(self.model).strip():
            raise ValueError("PerceptionOutput.model must not be empty.")
        if self.trace_block_count < 0:
            raise ValueError("PerceptionOutput.trace_block_count must be >= 0.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model": str(self.model),
            "chain_profile": self.chain_profile,
            "trace_block_count": int(self.trace_block_count),
            "avg_block_time": self.avg_block_time,
            "baseline_tps": self.baseline_tps,
            "requested_modules": [str(item) for item in self.requested_modules],
        }


__all__ = ["PerceptionOutput"]
