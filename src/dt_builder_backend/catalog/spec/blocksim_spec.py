"""
BlockSim specification loader.

Provides a safe parser for JSON-based BlockSim specs and a lightweight
extractor for InputsConfig.py without executing arbitrary code.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

MODEL_MAP = {
    "1": "bitcoin",
    "2": "ethereum",
    "3": "other",
}


@dataclass
class BlockSimSpec:
    """Normalized BlockSim configuration summary."""

    model: str = "unknown"
    consensus: Dict[str, Any] = field(default_factory=dict)
    block_size_mb: Optional[float] = None
    block_weight_mwu: Optional[float] = None
    tx_model: Dict[str, Any] = field(default_factory=dict)
    sim_time_sec: Optional[int] = None
    runs: Optional[int] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model": self.model,
            "consensus": self.consensus,
            "block_size_mb": self.block_size_mb,
            "block_weight_mwu": self.block_weight_mwu,
            "tx_model": self.tx_model,
            "sim_time_sec": self.sim_time_sec,
            "runs": self.runs,
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BlockSimSpec":
        return cls(
            model=str(data.get("model", "unknown")),
            consensus=dict(data.get("consensus", {})),
            block_size_mb=data.get("block_size_mb"),
            block_weight_mwu=data.get("block_weight_mwu"),
            tx_model=dict(data.get("tx_model", {})),
            sim_time_sec=data.get("sim_time_sec"),
            runs=data.get("runs"),
            raw=dict(data.get("raw", {})),
        )


def load_blocksim_spec(path: Path) -> BlockSimSpec:
    """Load a BlockSim spec from a JSON file."""
    with path.open("r", encoding="utf-8-sig") as f:
        data = json.load(f)
    return BlockSimSpec.from_dict(data)


def parse_inputs_config(path: Path) -> BlockSimSpec:
    """
    Parse a BlockSim InputsConfig.py file without executing code.

    Extracts common fields (model, block interval, block size, tx model, simTime, Runs).
    Unknown fields are preserved in the raw map for inspection.
    """
    text = path.read_text(encoding="utf-8")
    raw: Dict[str, Any] = {}

    def _match(pattern: str) -> Optional[str]:
        match = re.search(pattern, text)
        if not match:
            return None
        return match.group(1)

    model_id = _match(r"\bmodel\s*=\s*(\d+)")
    model = MODEL_MAP.get(model_id or "", "unknown")
    raw["model_id"] = model_id

    binterval = _match(r"\bBinterval\s*=\s*([0-9]*\.?[0-9]+)")
    if binterval is not None:
        raw["Binterval"] = float(binterval)

    bsize = _match(r"\bBsize\s*=\s*([0-9]*\.?[0-9]+)")
    if bsize is not None:
        raw["Bsize"] = float(bsize)

    bweight = _match(r"\bBweight\s*=\s*([0-9]*\.?[0-9]+)")
    if bweight is not None:
        raw["Bweight"] = float(bweight)

    ttechnique = _match(r"\bTtechnique\s*=\s*[\"']([^\"']+)[\"']")
    if ttechnique:
        raw["Ttechnique"] = ttechnique

    tn = _match(r"\bTn\s*=\s*([0-9]*\.?[0-9]+)")
    if tn is not None:
        raw["Tn"] = float(tn)

    tfee = _match(r"\bTfee\s*=\s*([0-9]*\.?[0-9]+)")
    if tfee is not None:
        raw["Tfee"] = float(tfee)

    tsize = _match(r"\bTsize\s*=\s*([0-9]*\.?[0-9]+)")
    if tsize is not None:
        raw["Tsize"] = float(tsize)

    sim_time = _match(r"\bsimTime\s*=\s*([0-9]*\.?[0-9]+)")
    if sim_time is not None:
        raw["simTime"] = float(sim_time)

    runs = _match(r"\bRuns\s*=\s*(\d+)")
    if runs is not None:
        raw["Runs"] = int(runs)

    consensus: Dict[str, Any] = {}
    if binterval is not None:
        consensus["interval_sec"] = float(binterval)

    tx_model: Dict[str, Any] = {}
    if ttechnique:
        tx_model["technique"] = ttechnique
    if tn is not None:
        tx_model["rate"] = float(tn)
    if tfee is not None:
        tx_model["fee_btc"] = float(tfee)
    if tsize is not None:
        tx_model["size_mb"] = float(tsize)

    return BlockSimSpec(
        model=model,
        consensus=consensus,
        block_size_mb=float(bsize) if bsize is not None else None,
        block_weight_mwu=float(bweight) if bweight is not None else None,
        tx_model=tx_model,
        sim_time_sec=int(float(sim_time)) if sim_time is not None else None,
        runs=int(runs) if runs is not None else None,
        raw=raw,
    )


def infer_chain_profile(spec: BlockSimSpec) -> str:
    """Infer DT chain profile from BlockSim spec."""
    model = spec.model.lower()
    if model == "bitcoin":
        return "bitcoin"
    if model == "ethereum":
        return "evm-pow"
    return "evm-pos"
