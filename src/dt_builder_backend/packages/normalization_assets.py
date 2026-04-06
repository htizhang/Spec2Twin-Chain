"""Compiler-owned normalization assets with provenance."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable

_ACTION_PREFIXES = (
    "maximize",
    "maximise",
    "minimize",
    "minimise",
    "optimize",
    "optimise",
    "improve",
    "reduce",
    "increase",
    "target",
)


@dataclass(frozen=True)
class NormalizationAsset:
    """One compiler-owned normalization rule with provenance."""

    asset_id: str
    asset_type: str
    canonical_value: str
    aliases: tuple[str, ...]
    provenance: tuple[str, ...]
    notes: str = ""


def _slug(text: Any) -> str:
    raw = str(text or "").strip().lower()
    raw = re.sub(r"[^a-z0-9_.\s-]+", "_", raw)
    raw = raw.replace(".", "_").replace("-", "_")
    raw = re.sub(r"\s+", "_", raw)
    raw = re.sub(r"_+", "_", raw).strip("_")
    while True:
        removed = False
        for prefix in _ACTION_PREFIXES:
            token = f"{prefix}_"
            if raw.startswith(token):
                raw = raw[len(token) :].strip("_")
                removed = True
        if not removed:
            break
    return raw


_ASSETS: tuple[NormalizationAsset, ...] = (
    NormalizationAsset(
        asset_id="evaluation.blocksim_fit_error",
        asset_type="evaluation",
        canonical_value="blocksim_fit_error",
        aliases=(
            "blocksim_fit_error",
            "fit_error",
            "simulation_fit_error",
            "blocksim_error",
            "blocksimerror",
            "minimize_blocksim_fit_error",
        ),
        provenance=("tier6_seeded_drift", "tier7_live_quality_corpus"),
        notes="Canonical fit objective used across request-native calibration cases.",
    ),
    NormalizationAsset(
        asset_id="evaluation.blocks",
        asset_type="evaluation",
        canonical_value="blocks",
        aliases=("blocks_processed", "processed_blocks", "block_count", "block_total"),
        provenance=("tier4_eval_normalization",),
    ),
    NormalizationAsset(
        asset_id="evaluation.block_time_avg",
        asset_type="evaluation",
        canonical_value="block_time_avg",
        aliases=("block_time", "latency"),
        provenance=("tier4_eval_normalization", "tier7_live_quality_corpus"),
    ),
    NormalizationAsset(
        asset_id="evaluation.tx_avg_per_block",
        asset_type="evaluation",
        canonical_value="tx_avg_per_block",
        aliases=(
            "average_transaction_per_block",
            "average_transactions_per_block",
            "avg_transaction_per_block",
            "avg_transactions_per_block",
            "average_tx_per_block",
            "transactions_per_block",
            "tx_per_block",
        ),
        provenance=("tier4_eval_normalization",),
    ),
    NormalizationAsset(
        asset_id="evaluation.total_gas_used",
        asset_type="evaluation",
        canonical_value="total_gas_used",
        aliases=("gas_used",),
        provenance=("tier4_eval_normalization",),
    ),
    NormalizationAsset(
        asset_id="evaluation.tps",
        asset_type="evaluation",
        canonical_value="tps",
        aliases=(
            "throughput",
            "tx_throughput",
            "transactions_per_second",
            "tps_tracking",
            "tracked_tps",
            "track_tps",
        ),
        provenance=(
            "tier4_eval_normalization",
            "tier5_live_cli_drift",
            "tier7_live_quality_corpus",
        ),
        notes="Live Codex/Claude drift often phrases throughput tracking as TPS tracking.",
    ),
    NormalizationAsset(
        asset_id="evaluation.finality_time",
        asset_type="evaluation",
        canonical_value="finality_time",
        aliases=("finality", "finality_delay"),
        provenance=("tier3_family_kpi_adaptation",),
    ),
    NormalizationAsset(
        asset_id="parameter.block_size_mb",
        asset_type="parameter",
        canonical_value="block_size_mb",
        aliases=("block_size_mb", "block.block_size_mb"),
        provenance=("tier4_request_native_aliases", "tier7_live_quality_corpus"),
    ),
    NormalizationAsset(
        asset_id="parameter.consensus_technique",
        asset_type="parameter",
        canonical_value="consensus_technique",
        aliases=("consensus_technique", "technique", "consensus.technique"),
        provenance=("tier3_parameter_surface_fix",),
    ),
    NormalizationAsset(
        asset_id="redesign.metric_plateau",
        asset_type="redesign",
        canonical_value="metric_plateau",
        aliases=("metric_plateau", "plateau", "stalled_progress", "no_progress"),
        provenance=("tier5_redesign_contracts",),
    ),
    NormalizationAsset(
        asset_id="redesign.stage2_redesign",
        asset_type="redesign",
        canonical_value="stage2_redesign",
        aliases=("stage2_redesign", "redesign", "package_redesign"),
        provenance=("tier5_redesign_contracts",),
    ),
    NormalizationAsset(
        asset_id="redesign.throughput_shortfall",
        asset_type="redesign",
        canonical_value="throughput_shortfall",
        aliases=("throughput_shortfall", "tps_shortfall", "throughput_gap"),
        provenance=("tier7_live_quality_corpus",),
    ),
)


def list_normalization_assets(
    *, asset_type: str | None = None
) -> tuple[NormalizationAsset, ...]:
    if asset_type is None:
        return _ASSETS
    normalized_type = str(asset_type).strip().lower()
    return tuple(asset for asset in _ASSETS if asset.asset_type == normalized_type)


def resolve_normalization_asset(
    value: Any,
    *,
    asset_type: str,
) -> NormalizationAsset | None:
    normalized_value = _slug(value)
    if not normalized_value:
        return None
    normalized_type = str(asset_type).strip().lower()
    for asset in _ASSETS:
        if asset.asset_type != normalized_type:
            continue
        if normalized_value == asset.canonical_value:
            return asset
        if normalized_value in asset.aliases:
            return asset
    return None


def normalization_asset_hit(
    *,
    asset: NormalizationAsset,
    observed_value: Any,
) -> dict[str, Any]:
    return {
        "asset_id": asset.asset_id,
        "asset_type": asset.asset_type,
        "canonical_value": asset.canonical_value,
        "observed_value": str(observed_value),
        "provenance": list(asset.provenance),
        "notes": asset.notes,
    }


def registry_report(*, used_hits: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    assets = list(_ASSETS)
    hits = [dict(item) for item in used_hits]
    return {
        "artifact_kind": "normalization_asset_report",
        "schema_version": "1.0",
        "asset_count": len(assets),
        "used_asset_count": len(
            {
                str(item.get("asset_id", "")).strip()
                for item in hits
                if str(item.get("asset_id", "")).strip()
            }
        ),
        "assets": [
            {
                "asset_id": asset.asset_id,
                "asset_type": asset.asset_type,
                "canonical_value": asset.canonical_value,
                "aliases": list(asset.aliases),
                "provenance": list(asset.provenance),
                "notes": asset.notes,
            }
            for asset in assets
        ],
        "used_hits": hits,
    }


__all__ = [
    "NormalizationAsset",
    "list_normalization_assets",
    "normalization_asset_hit",
    "registry_report",
    "resolve_normalization_asset",
]
