"""BlockSim spec load result contract."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dt_builder_backend.catalog.spec.blocksim_spec import BlockSimSpec


@dataclass(frozen=True)
class SpecLoadResult:
    """Typed output of Stage-1 spec loading."""

    blocksim_spec: BlockSimSpec
    blocksim_spec_path: Optional[Path]
