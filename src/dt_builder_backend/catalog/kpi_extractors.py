"""Schema-aware block KPI extraction registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Mapping

from .block_schemas import get_block_schema


@dataclass(frozen=True)
class KpiExtractor:
    """Declares how block-level KPIs are extracted for one block schema."""

    schema_id: str
    tx_count_fields: tuple[str, ...] = field(default_factory=tuple)
    timestamp_fields: tuple[str, ...] = field(default_factory=tuple)
    size_fields: tuple[str, ...] = field(default_factory=tuple)
    fee_fields: tuple[str, ...] = field(default_factory=tuple)
    gas_fields: tuple[str, ...] = field(default_factory=tuple)
    base_fee_fields: tuple[str, ...] = field(default_factory=tuple)
    priority_fee_fields: tuple[str, ...] = field(default_factory=tuple)
    validator_participation_fields: tuple[str, ...] = field(default_factory=tuple)
    finality_delay_fields: tuple[str, ...] = field(default_factory=tuple)
    round_fields: tuple[str, ...] = field(default_factory=tuple)
    validator_power_fields: tuple[str, ...] = field(default_factory=tuple)
    ibc_packet_fields: tuple[str, ...] = field(default_factory=tuple)
    governance_vote_fields: tuple[str, ...] = field(default_factory=tuple)
    uncle_count_fields: tuple[str, ...] = field(default_factory=tuple)
    stale_probability_fields: tuple[str, ...] = field(default_factory=tuple)
    difficulty_fields: tuple[str, ...] = field(default_factory=tuple)
    hash_rate_fields: tuple[str, ...] = field(default_factory=tuple)
    supported_kpis: frozenset[str] = field(default_factory=frozenset)
    kpi_support: Dict[str, str] = field(default_factory=dict)


def _alias_candidates(schema_id: str, field_name: str) -> tuple[str, ...]:
    schema = get_block_schema(schema_id)
    aliases = [field_name]
    if schema is None:
        return tuple(aliases)
    for alias, target in schema.alias_fields.items():
        if target == field_name and alias not in aliases:
            aliases.append(alias)
    return tuple(aliases)


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def extract_first_numeric(
    block: Mapping[str, Any],
    field_names: Iterable[str],
    *,
    schema_id: str,
) -> float | None:
    """Return the first numeric field value present on the block."""
    seen: set[str] = set()
    for field_name in field_names:
        for candidate in _alias_candidates(schema_id, str(field_name)):
            if candidate in seen:
                continue
            seen.add(candidate)
            numeric = _to_float(block.get(candidate))
            if numeric is not None:
                return numeric
    return None


CORE_BLOCK_EXTRACTOR = KpiExtractor(
    schema_id="core_block_v1",
    tx_count_fields=("executed_transactions", "transaction_count", "tx_count"),
    timestamp_fields=("block_timestamp", "tick"),
    size_fields=("size_bytes",),
    fee_fields=("total_fees",),
    gas_fields=("total_gas_used", "gas_used"),
    supported_kpis=frozenset(
        {
            "blocks",
            "tx_total",
            "tx_avg_per_block",
            "tps",
            "finality_time",
            "block_time_avg",
            "block_time_p95",
            "block_time_p99",
            "span_seconds",
            "size_bytes_avg",
            "total_fees",
            "total_gas_used",
            "avg_fees_per_block",
            "avg_gas_used_per_block",
        }
    ),
    kpi_support={
        "blocks": "exact",
        "tx_total": "exact",
        "tx_avg_per_block": "exact",
        "tps": "exact",
        "finality_time": "adapted",
        "block_time_avg": "exact",
        "block_time_p95": "exact",
        "block_time_p99": "exact",
        "span_seconds": "exact",
        "size_bytes_avg": "exact",
        "total_fees": "exact",
        "total_gas_used": "exact",
        "avg_fees_per_block": "exact",
        "avg_gas_used_per_block": "exact",
    },
)

BTC_BLOCK_EXTRACTOR = KpiExtractor(
    schema_id="btc_block_v1",
    tx_count_fields=("executed_transactions", "transaction_count", "tx_count"),
    timestamp_fields=("block_timestamp", "tick"),
    size_fields=("size_bytes", "weight_units"),
    fee_fields=("total_fees", "tx_fees_sats"),
    gas_fields=("total_gas_used",),
    supported_kpis=CORE_BLOCK_EXTRACTOR.supported_kpis,
    kpi_support={
        **dict(CORE_BLOCK_EXTRACTOR.kpi_support),
        "finality_time": "unsupported",
        "total_gas_used": "adapted",
        "avg_gas_used_per_block": "adapted",
    },
)

EVM_POS_BLOCK_EXTRACTOR = KpiExtractor(
    schema_id="evm_pos_block_v1",
    tx_count_fields=("executed_transactions", "transaction_count", "tx_count"),
    timestamp_fields=("block_timestamp", "tick"),
    size_fields=("size_bytes",),
    fee_fields=("total_fees", "priority_fees"),
    gas_fields=("total_gas_used", "gas_used"),
    base_fee_fields=("base_fee_per_gas",),
    priority_fee_fields=("priority_fees",),
    validator_participation_fields=("validator_participation",),
    finality_delay_fields=("finality_delay",),
    supported_kpis=CORE_BLOCK_EXTRACTOR.supported_kpis.union(
        {
            "base_fee_per_gas_avg",
            "priority_fees_total",
            "priority_fees_avg",
            "validator_participation_avg",
            "validator_participation_stability",
            "finality_delay_avg",
        }
    ),
    kpi_support={
        **dict(CORE_BLOCK_EXTRACTOR.kpi_support),
        "finality_time": "adapted",
        "base_fee_per_gas_avg": "exact",
        "priority_fees_total": "exact",
        "priority_fees_avg": "exact",
        "validator_participation_avg": "exact",
        "validator_participation_stability": "exact",
        "finality_delay_avg": "exact",
    },
)

EVM_POW_BLOCK_EXTRACTOR = KpiExtractor(
    schema_id="evm_pow_block_v1",
    tx_count_fields=("executed_transactions", "transaction_count", "tx_count"),
    timestamp_fields=("block_timestamp", "tick"),
    size_fields=("size_bytes",),
    fee_fields=("total_fees",),
    gas_fields=("total_gas_used", "gas_used"),
    uncle_count_fields=("uncle_count",),
    stale_probability_fields=("stale_probability",),
    difficulty_fields=("difficulty",),
    hash_rate_fields=("hash_rate",),
    supported_kpis=CORE_BLOCK_EXTRACTOR.supported_kpis.union(
        {
            "uncle_count_total",
            "uncle_rate",
            "stale_probability_avg",
            "difficulty_avg",
            "hash_rate_avg",
            "hash_rate_stability",
        }
    ),
    kpi_support={
        **dict(CORE_BLOCK_EXTRACTOR.kpi_support),
        "finality_time": "unsupported",
        "uncle_count_total": "exact",
        "uncle_rate": "exact",
        "stale_probability_avg": "exact",
        "difficulty_avg": "exact",
        "hash_rate_avg": "exact",
        "hash_rate_stability": "exact",
    },
)

SOLANA_BLOCK_EXTRACTOR = KpiExtractor(
    schema_id="solana_block_v1",
    tx_count_fields=("executed_transactions", "transaction_count", "tx_count"),
    timestamp_fields=("block_timestamp", "tick", "slot"),
    size_fields=("size_bytes",),
    fee_fields=("total_fees", "priority_fees"),
    gas_fields=("total_gas_used", "compute_units_used"),
    supported_kpis=CORE_BLOCK_EXTRACTOR.supported_kpis,
    kpi_support={
        **dict(CORE_BLOCK_EXTRACTOR.kpi_support),
        "finality_time": "adapted",
        "total_gas_used": "adapted",
        "avg_gas_used_per_block": "adapted",
    },
)

TENDERMINT_BLOCK_EXTRACTOR = KpiExtractor(
    schema_id="tendermint_block_v1",
    tx_count_fields=("executed_transactions", "transaction_count", "tx_count"),
    timestamp_fields=("block_timestamp", "tick"),
    size_fields=("size_bytes",),
    fee_fields=("total_fees",),
    gas_fields=("total_gas_used",),
    round_fields=("round",),
    validator_power_fields=("validator_power",),
    ibc_packet_fields=("ibc_packets",),
    governance_vote_fields=("governance_votes",),
    supported_kpis=CORE_BLOCK_EXTRACTOR.supported_kpis.union(
        {
            "round_avg",
            "validator_power_avg",
            "validator_power_stability",
            "ibc_packets_total",
            "ibc_packets_avg",
            "governance_votes_total",
            "governance_votes_avg",
        }
    ),
    kpi_support={
        **dict(CORE_BLOCK_EXTRACTOR.kpi_support),
        "finality_time": "adapted",
        "avg_gas_used_per_block": "adapted",
        "total_gas_used": "adapted",
        "round_avg": "exact",
        "validator_power_avg": "exact",
        "validator_power_stability": "exact",
        "ibc_packets_total": "exact",
        "ibc_packets_avg": "exact",
        "governance_votes_total": "exact",
        "governance_votes_avg": "exact",
    },
)

_REGISTRY: Dict[str, KpiExtractor] = {
    CORE_BLOCK_EXTRACTOR.schema_id: CORE_BLOCK_EXTRACTOR,
    BTC_BLOCK_EXTRACTOR.schema_id: BTC_BLOCK_EXTRACTOR,
    EVM_POS_BLOCK_EXTRACTOR.schema_id: EVM_POS_BLOCK_EXTRACTOR,
    EVM_POW_BLOCK_EXTRACTOR.schema_id: EVM_POW_BLOCK_EXTRACTOR,
    SOLANA_BLOCK_EXTRACTOR.schema_id: SOLANA_BLOCK_EXTRACTOR,
    TENDERMINT_BLOCK_EXTRACTOR.schema_id: TENDERMINT_BLOCK_EXTRACTOR,
}


def get_kpi_extractor(schema_id: str | None) -> KpiExtractor:
    """Return the registered extractor or fall back to the core schema."""
    if schema_id:
        extractor = _REGISTRY.get(str(schema_id).strip())
        if extractor is not None:
            return extractor
    return CORE_BLOCK_EXTRACTOR


def supported_kpi_names(schema_id: str | None) -> frozenset[str]:
    """Return KPI names supported by the schema's extractor."""
    return frozenset(get_kpi_extractor(schema_id).supported_kpis)


def kpi_support_level(schema_id: str | None, kpi_name: str) -> str:
    """Return exact/adapted/unsupported for a KPI under one schema."""
    extractor = get_kpi_extractor(schema_id)
    return str(dict(extractor.kpi_support).get(str(kpi_name), "unsupported"))


__all__ = [
    "BTC_BLOCK_EXTRACTOR",
    "EVM_POS_BLOCK_EXTRACTOR",
    "EVM_POW_BLOCK_EXTRACTOR",
    "KpiExtractor",
    "CORE_BLOCK_EXTRACTOR",
    "SOLANA_BLOCK_EXTRACTOR",
    "TENDERMINT_BLOCK_EXTRACTOR",
    "extract_first_numeric",
    "get_kpi_extractor",
    "kpi_support_level",
    "supported_kpi_names",
]
