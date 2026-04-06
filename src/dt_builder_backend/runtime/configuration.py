"""Runtime configuration canonicalization helpers."""

from __future__ import annotations

import copy
from typing import Any, Mapping


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _get_path(source: Mapping[str, Any], dotted_key: str) -> Any:
    cursor: Any = source
    for part in dotted_key.split("."):
        if not isinstance(cursor, Mapping) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor


def _first_numeric(source: Mapping[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = _to_float(_get_path(source, key))
        if value is not None:
            return value
    return None


def _first_string(source: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = _get_path(source, key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def canonicalize_contract_config(config: Mapping[str, Any] | None) -> dict[str, Any]:
    """Fill canonical runtime keys from common request-native/search-space aliases."""
    payload = copy.deepcopy(dict(config or {}))

    if "block_interval_sec" not in payload:
        interval = _first_numeric(
            payload,
            "consensus.interval_sec",
            "consensus.slot_duration_sec",
            "interval_sec",
            "slot_duration_sec",
        )
        if interval is not None:
            payload["block_interval_sec"] = float(interval)

    if "network_latency_ms" not in payload:
        latency = _first_numeric(
            payload,
            "network.latency_ms",
            "latency_ms",
        )
        if latency is not None:
            payload["network_latency_ms"] = float(latency)

    if "pow_hash_rate" not in payload:
        hash_rate = _first_numeric(
            payload,
            "mining.hash_rate",
            "hash_rate",
        )
        if hash_rate is not None:
            payload["pow_hash_rate"] = float(hash_rate)

    if "pow_difficulty" not in payload:
        difficulty = _first_numeric(
            payload,
            "mining.difficulty",
            "consensus.difficulty",
            "difficulty",
        )
        if difficulty is not None:
            payload["pow_difficulty"] = float(difficulty)

    if "block_size_bytes" not in payload:
        block_size_mb = _first_numeric(payload, "block_size_mb")
        if block_size_mb is not None:
            payload["block_size_bytes"] = max(
                1, int(round(block_size_mb * 1024 * 1024))
            )

    if "bytes_per_tx" not in payload:
        tx_size_mb = _first_numeric(
            payload,
            "tx_model.size_mb",
            "size_mb",
        )
        if tx_size_mb is not None:
            payload["bytes_per_tx"] = max(1, int(round(tx_size_mb * 1024 * 1024)))

    if "gas_per_tx" not in payload:
        gas_per_tx = _first_numeric(
            payload,
            "tx_model.gas_per_tx",
            "gas_per_tx",
            "gas_used_per_tx",
        )
        if gas_per_tx is not None:
            payload["gas_per_tx"] = max(1, int(round(gas_per_tx)))

    if "fee_per_tx" not in payload:
        fee_per_tx = _first_numeric(
            payload,
            "tx_model.fee_per_tx",
            "tx_model.gas_price",
            "fee_per_tx",
            "gas_price",
        )
        if fee_per_tx is not None:
            payload["fee_per_tx"] = float(fee_per_tx)

    if "base_tx_per_tick" not in payload:
        tx_rate = _first_numeric(
            payload,
            "tx_model.rate",
            "rate",
            "tx_rate",
            "transactions_per_second",
        )
        if tx_rate is not None:
            block_interval = _to_float(payload.get("block_interval_sec")) or 12.0
            payload["base_tx_per_tick"] = max(
                1,
                int(round(float(tx_rate) * max(0.1, float(block_interval)))),
            )

    if "consensus_technique" not in payload:
        technique = _first_string(
            payload,
            "consensus.technique",
            "technique",
        )
        if technique:
            payload["consensus_technique"] = technique

    if "block_gas_limit" not in payload:
        block_gas_limit = _first_numeric(
            payload,
            "gas_limit",
            "execution.block_gas_limit",
            "block_gas_limit",
        )
        if block_gas_limit is not None:
            payload["block_gas_limit"] = max(1, int(round(block_gas_limit)))

    return payload


__all__ = ["canonicalize_contract_config"]
