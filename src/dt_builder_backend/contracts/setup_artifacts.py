"""Stage-1 setup artifact bundle."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from dt_builder_backend.catalog.spec.blocksim_spec import BlockSimSpec
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract


@dataclass
class SetupArtifacts:
    """Output bundle emitted by Stage-1 setup/compiler."""

    blocksim_spec: BlockSimSpec
    blocksim_spec_path: Optional[Path]
    requirements: Dict[str, Any]
    baseline_kpis: Dict[str, Any]
    duration_ticks: int
    calibration_overrides: Dict[str, Any] = field(default_factory=dict)
    calibration_summary: Dict[str, Any] = field(default_factory=dict)
    execution_context: Dict[str, Any] = field(default_factory=dict)
    skeleton_authoring_contract: Dict[str, Any] = field(default_factory=dict)
    skeleton_resolution_report: Dict[str, Any] = field(default_factory=dict)
    skeleton_contract: Optional[SkeletonContract] = None

    def validate(self) -> None:
        if self.duration_ticks <= 0:
            raise ValueError("duration_ticks must be positive.")
        if self.skeleton_contract is not None:
            self.skeleton_contract.validate()
