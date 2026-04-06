"""Stage-1 input bundle contract."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union


@dataclass(frozen=True)
class InputBundle:
    """Canonical Stage-1 input bundle."""

    blocksim_spec_path: Optional[Path]
    inputs_config_path: Optional[Path]
    trace_path: Path
    requirements_path: Optional[Path]
    baseline_kpis_path: Optional[Path]
    duration: Union[str, int] = "auto"
    skip_calibration: bool = False
    use_llm: bool = False

    def validate(self) -> None:
        if self.blocksim_spec_path is None and self.inputs_config_path is None:
            raise ValueError(
                "One of blocksim_spec_path or inputs_config_path must be provided."
            )
        if not self.trace_path:
            raise ValueError("trace_path is required.")
