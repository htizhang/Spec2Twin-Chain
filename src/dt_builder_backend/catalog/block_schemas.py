"""Block schema registry for KPI extraction compatibility.

Each schema declares the fields a replacement execution handler must produce
so that downstream KPI extraction does not silently degrade.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List


@dataclass(frozen=True)
class BlockSchema:
    """Declares the required shape of a block record in block_history."""

    schema_id: str
    required_fields: FrozenSet[str] = field(default_factory=frozenset)
    optional_fields: FrozenSet[str] = field(default_factory=frozenset)
    alias_fields: Dict[str, str] = field(default_factory=dict)
    numeric_fields: FrozenSet[str] = field(default_factory=frozenset)


# ── Concrete schemas ─────────────────────────────────────────────────────────

CORE_BLOCK_V1 = BlockSchema(
    schema_id="core_block_v1",
    required_fields=frozenset(
        {
            "tick",
            "executed_transactions",
            "size_bytes",
            "total_fees",
            "total_gas_used",
        }
    ),
    optional_fields=frozenset(
        {
            "block_timestamp",
            "transaction_count",
            "gas_used",
            "gas_limit",
            "rewards",
            "miner",
            "uncles",
            "skipped",
            "backend",
            "engine",
        }
    ),
    alias_fields={
        "tx_count": "transaction_count",
        "transaction_count": "executed_transactions",
    },
    numeric_fields=frozenset(
        {
            "tick",
            "executed_transactions",
            "transaction_count",
            "size_bytes",
            "total_fees",
            "total_gas_used",
            "gas_used",
            "gas_limit",
            "rewards",
            "block_timestamp",
        }
    ),
)

BTC_BLOCK_V1 = BlockSchema(
    schema_id="btc_block_v1",
    required_fields=CORE_BLOCK_V1.required_fields,
    optional_fields=CORE_BLOCK_V1.optional_fields.union(
        {
            "weight_units",
            "tx_fees_sats",
            "coinbase_reward",
            "merkle_root",
            "difficulty",
        }
    ),
    alias_fields=dict(CORE_BLOCK_V1.alias_fields),
    numeric_fields=CORE_BLOCK_V1.numeric_fields.union(
        {"weight_units", "tx_fees_sats", "coinbase_reward", "difficulty"}
    ),
)

EVM_POS_BLOCK_V1 = BlockSchema(
    schema_id="evm_pos_block_v1",
    required_fields=CORE_BLOCK_V1.required_fields,
    optional_fields=CORE_BLOCK_V1.optional_fields.union(
        {
            "base_fee_per_gas",
            "priority_fees",
            "validator_participation",
            "finality_delay",
        }
    ),
    alias_fields=dict(CORE_BLOCK_V1.alias_fields),
    numeric_fields=CORE_BLOCK_V1.numeric_fields.union(
        {
            "base_fee_per_gas",
            "priority_fees",
            "validator_participation",
            "finality_delay",
        }
    ),
)

EVM_POW_BLOCK_V1 = BlockSchema(
    schema_id="evm_pow_block_v1",
    required_fields=CORE_BLOCK_V1.required_fields,
    optional_fields=CORE_BLOCK_V1.optional_fields.union(
        {
            "uncle_count",
            "stale_probability",
            "difficulty",
            "hash_rate",
        }
    ),
    alias_fields=dict(CORE_BLOCK_V1.alias_fields),
    numeric_fields=CORE_BLOCK_V1.numeric_fields.union(
        {"uncle_count", "stale_probability", "difficulty", "hash_rate"}
    ),
)

SOLANA_BLOCK_V1 = BlockSchema(
    schema_id="solana_block_v1",
    required_fields=CORE_BLOCK_V1.required_fields.union({"slot"}),
    optional_fields=CORE_BLOCK_V1.optional_fields.union(
        {
            "compute_units_used",
            "program_invocations",
            "leader",
            "priority_fees",
        }
    ),
    alias_fields={
        **dict(CORE_BLOCK_V1.alias_fields),
        "slot": "tick",
    },
    numeric_fields=CORE_BLOCK_V1.numeric_fields.union(
        {"slot", "compute_units_used", "program_invocations", "priority_fees"}
    ),
)

TENDERMINT_BLOCK_V1 = BlockSchema(
    schema_id="tendermint_block_v1",
    required_fields=CORE_BLOCK_V1.required_fields,
    optional_fields=CORE_BLOCK_V1.optional_fields.union(
        {
            "round",
            "validator_power",
            "ibc_packets",
            "governance_votes",
        }
    ),
    alias_fields=dict(CORE_BLOCK_V1.alias_fields),
    numeric_fields=CORE_BLOCK_V1.numeric_fields.union(
        {"round", "validator_power", "ibc_packets", "governance_votes"}
    ),
)


_SCHEMA_REGISTRY: Dict[str, BlockSchema] = {
    CORE_BLOCK_V1.schema_id: CORE_BLOCK_V1,
    BTC_BLOCK_V1.schema_id: BTC_BLOCK_V1,
    EVM_POS_BLOCK_V1.schema_id: EVM_POS_BLOCK_V1,
    EVM_POW_BLOCK_V1.schema_id: EVM_POW_BLOCK_V1,
    SOLANA_BLOCK_V1.schema_id: SOLANA_BLOCK_V1,
    TENDERMINT_BLOCK_V1.schema_id: TENDERMINT_BLOCK_V1,
}


# ── Public API ───────────────────────────────────────────────────────────────


def get_block_schema(schema_id: str) -> BlockSchema | None:
    """Return the block schema for a given ID, or None if unknown."""
    return _SCHEMA_REGISTRY.get(str(schema_id).strip())


def _resolve_field_with_aliases(
    block: Dict[str, Any],
    field_name: str,
    alias_fields: Dict[str, str],
) -> bool:
    """Check if a field is present in the block, considering aliases."""
    if field_name in block:
        return True
    # Check if any alias maps to this field and the alias is present.
    for alias, target in alias_fields.items():
        if target == field_name and alias in block:
            return True
    return False


def validate_block_against_schema(
    block: Dict[str, Any],
    schema_id: str,
) -> List[str]:
    """Validate a block dict against a declared schema. Returns error strings."""
    schema = get_block_schema(schema_id)
    if schema is None:
        return [f"unknown_block_schema:{schema_id}"]

    errors: List[str] = []

    for required in sorted(schema.required_fields):
        if not _resolve_field_with_aliases(block, required, schema.alias_fields):
            errors.append(f"block_schema_missing_required_field:{required}")

    for numeric in sorted(schema.numeric_fields):
        if numeric in block and block[numeric] is not None:
            if not isinstance(block[numeric], (int, float)):
                errors.append(f"block_schema_non_numeric_field:{numeric}")

    return errors


def all_schema_ids() -> frozenset[str]:
    """Return all registered schema IDs."""
    return frozenset(_SCHEMA_REGISTRY.keys())


__all__ = [
    "BlockSchema",
    "BTC_BLOCK_V1",
    "CORE_BLOCK_V1",
    "EVM_POS_BLOCK_V1",
    "EVM_POW_BLOCK_V1",
    "SOLANA_BLOCK_V1",
    "TENDERMINT_BLOCK_V1",
    "all_schema_ids",
    "get_block_schema",
    "validate_block_against_schema",
]
