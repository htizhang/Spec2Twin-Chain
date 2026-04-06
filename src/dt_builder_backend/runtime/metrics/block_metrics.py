from __future__ import annotations

import statistics
from typing import Any, Dict, Iterable, List, Optional, Tuple

from dt_builder_backend.catalog.kpi_extractors import (
    extract_first_numeric,
    get_kpi_extractor,
)

_KPI_ALIASES: Dict[str, Tuple[str, ...]] = {
    "blocks": ("block_count", "consensus.blocks"),
    "tx_total": ("transactions_total", "execution.tx_total"),
    "tx_avg_per_block": ("avg_tx_per_block", "execution.tx_avg_per_block"),
    "tps": ("throughput_tps", "network.tps"),
    "finality_time": ("consensus.finality_time", "finality_time_sec"),
    "block_time_avg": (
        "inter_block_time_avg",
        "avg_block_time",
        "avg_block_time_sec",
        "consensus.block_time_avg",
    ),
    "block_time_p95": ("inter_block_time_p95", "consensus.block_time_p95"),
    "block_time_p99": ("inter_block_time_p99", "consensus.block_time_p99"),
    "size_bytes_avg": (
        "avg_block_size_bytes",
        "block_size_avg_bytes",
        "execution.block_size_bytes_avg",
    ),
    "total_fees": ("fees_total", "execution.total_fees"),
    "total_gas_used": ("gas_used_total", "execution.total_gas_used"),
    "base_fee_per_gas_avg": ("fee_market.base_fee_per_gas_avg",),
    "priority_fees_total": ("fee_market.priority_fees_total",),
    "priority_fees_avg": ("fee_market.priority_fees_avg",),
    "validator_participation_avg": ("staking.validator_participation_avg",),
    "validator_participation_stability": ("staking.validator_participation_stability",),
    "finality_delay_avg": ("consensus.finality_delay_avg",),
    "round_avg": ("consensus.round_avg",),
    "validator_power_avg": ("staking.validator_power_avg",),
    "validator_power_stability": ("staking.validator_power_stability",),
    "ibc_packets_total": ("ibc.ibc_packets_total",),
    "ibc_packets_avg": ("ibc.ibc_packets_avg",),
    "governance_votes_total": ("governance.governance_votes_total",),
    "governance_votes_avg": ("governance.governance_votes_avg",),
    "uncle_count_total": ("total_uncles", "mining.uncle_count_total"),
    "uncle_rate": ("mining.uncle_rate",),
    "stale_probability_avg": ("avg_stale_probability", "mining.stale_probability_avg"),
    "difficulty_avg": ("consensus.difficulty_avg", "mining.difficulty_avg"),
    "hash_rate_avg": ("mining.hash_rate_avg",),
    "hash_rate_stability": ("mining.hash_rate_stability",),
}

_DOTTED_KEYS: Dict[str, str] = {
    "consensus.block_count": "blocks",
    "execution.tx_total": "tx_total",
    "execution.tx_avg_per_block": "tx_avg_per_block",
    "network.tps": "tps",
    "consensus.finality_time": "finality_time",
    "consensus.block_time_avg": "block_time_avg",
    "consensus.block_time_p95": "block_time_p95",
    "consensus.block_time_p99": "block_time_p99",
    "execution.block_size_bytes_avg": "size_bytes_avg",
    "execution.total_fees": "total_fees",
    "execution.total_gas_used": "total_gas_used",
    "fee_market.base_fee_per_gas_avg": "base_fee_per_gas_avg",
    "fee_market.priority_fees_total": "priority_fees_total",
    "fee_market.priority_fees_avg": "priority_fees_avg",
    "staking.validator_participation_avg": "validator_participation_avg",
    "staking.validator_participation_stability": "validator_participation_stability",
    "consensus.finality_delay_avg": "finality_delay_avg",
    "consensus.round_avg": "round_avg",
    "staking.validator_power_avg": "validator_power_avg",
    "staking.validator_power_stability": "validator_power_stability",
    "ibc.ibc_packets_total": "ibc_packets_total",
    "ibc.ibc_packets_avg": "ibc_packets_avg",
    "governance.governance_votes_total": "governance_votes_total",
    "governance.governance_votes_avg": "governance_votes_avg",
    "mining.uncle_count_total": "uncle_count_total",
    "mining.uncle_rate": "uncle_rate",
    "mining.stale_probability_avg": "stale_probability_avg",
    "consensus.difficulty_avg": "difficulty_avg",
    "mining.difficulty_avg": "difficulty_avg",
    "mining.hash_rate_avg": "hash_rate_avg",
    "mining.hash_rate_stability": "hash_rate_stability",
}


def percentile(values: Iterable[float], quantile: float) -> float:
    vals = list(values)
    if not vals:
        return 0.0
    if quantile <= 0:
        return min(vals)
    if quantile >= 1:
        return max(vals)
    sorted_vals = sorted(vals)
    idx = quantile * (len(sorted_vals) - 1)
    lower = int(idx)
    upper = min(lower + 1, len(sorted_vals) - 1)
    weight = idx - lower
    return sorted_vals[lower] * (1 - weight) + sorted_vals[upper] * weight


def _mean(values: Iterable[float]) -> float | None:
    vals = list(values)
    if not vals:
        return None
    return sum(vals) / float(len(vals))


def _coefficient_of_variation(values: Iterable[float]) -> float | None:
    vals = [float(item) for item in values]
    if not vals:
        return None
    mean_value = _mean(vals)
    if mean_value is None or mean_value <= 0.0:
        return 0.0
    if len(vals) == 1:
        return 0.0
    return statistics.pstdev(vals) / mean_value


def _fallback_uncle_count(block: Dict[str, Any]) -> float | None:
    uncles = block.get("uncles")
    if isinstance(uncles, list):
        return float(len(uncles))
    return None


def _evm_pow_kpis(
    block_history: List[Dict[str, Any]],
    *,
    extractor: Any,
) -> Dict[str, float]:
    uncle_counts: List[float] = []
    stale_probabilities: List[float] = []
    difficulties: List[float] = []
    hash_rates: List[float] = []

    for block in block_history:
        uncle_count = extract_first_numeric(
            block,
            extractor.uncle_count_fields,
            schema_id=extractor.schema_id,
        )
        if uncle_count is None:
            uncle_count = _fallback_uncle_count(block)
        if uncle_count is not None:
            uncle_counts.append(float(uncle_count))

        stale_probability = extract_first_numeric(
            block,
            extractor.stale_probability_fields,
            schema_id=extractor.schema_id,
        )
        if stale_probability is not None:
            stale_probabilities.append(float(stale_probability))

        difficulty = extract_first_numeric(
            block,
            extractor.difficulty_fields,
            schema_id=extractor.schema_id,
        )
        if difficulty is not None:
            difficulties.append(float(difficulty))

        hash_rate = extract_first_numeric(
            block,
            extractor.hash_rate_fields,
            schema_id=extractor.schema_id,
        )
        if hash_rate is not None:
            hash_rates.append(float(hash_rate))

    kpis: Dict[str, float] = {}
    block_count = float(len(block_history))
    if uncle_counts:
        uncle_total = float(sum(uncle_counts))
        kpis["uncle_count_total"] = uncle_total
        if block_count > 0.0:
            kpis["uncle_rate"] = uncle_total / block_count

    stale_probability_avg = _mean(stale_probabilities)
    if stale_probability_avg is not None:
        kpis["stale_probability_avg"] = stale_probability_avg

    difficulty_avg = _mean(difficulties)
    if difficulty_avg is not None:
        kpis["difficulty_avg"] = difficulty_avg

    hash_rate_avg = _mean(hash_rates)
    if hash_rate_avg is not None:
        kpis["hash_rate_avg"] = hash_rate_avg

    hash_rate_stability = _coefficient_of_variation(hash_rates)
    if hash_rate_stability is not None:
        kpis["hash_rate_stability"] = hash_rate_stability

    return kpis


def _evm_pos_kpis(
    block_history: List[Dict[str, Any]],
    *,
    extractor: Any,
) -> Dict[str, float]:
    base_fees: List[float] = []
    priority_fees: List[float] = []
    validator_participation: List[float] = []
    finality_delays: List[float] = []

    for block in block_history:
        base_fee = extract_first_numeric(
            block,
            extractor.base_fee_fields,
            schema_id=extractor.schema_id,
        )
        if base_fee is not None:
            base_fees.append(float(base_fee))

        priority_fee = extract_first_numeric(
            block,
            extractor.priority_fee_fields,
            schema_id=extractor.schema_id,
        )
        if priority_fee is not None:
            priority_fees.append(float(priority_fee))

        participation = extract_first_numeric(
            block,
            extractor.validator_participation_fields,
            schema_id=extractor.schema_id,
        )
        if participation is not None:
            validator_participation.append(float(participation))

        finality_delay = extract_first_numeric(
            block,
            extractor.finality_delay_fields,
            schema_id=extractor.schema_id,
        )
        if finality_delay is not None:
            finality_delays.append(float(finality_delay))

    kpis: Dict[str, float] = {}
    base_fee_avg = _mean(base_fees)
    if base_fee_avg is not None:
        kpis["base_fee_per_gas_avg"] = base_fee_avg

    if priority_fees:
        priority_total = float(sum(priority_fees))
        kpis["priority_fees_total"] = priority_total
        kpis["priority_fees_avg"] = priority_total / float(len(priority_fees))

    participation_avg = _mean(validator_participation)
    if participation_avg is not None:
        kpis["validator_participation_avg"] = participation_avg

    participation_stability = _coefficient_of_variation(validator_participation)
    if participation_stability is not None:
        kpis["validator_participation_stability"] = participation_stability

    finality_delay_avg = _mean(finality_delays)
    if finality_delay_avg is not None:
        kpis["finality_delay_avg"] = finality_delay_avg

    return kpis


def _tendermint_kpis(
    block_history: List[Dict[str, Any]],
    *,
    extractor: Any,
) -> Dict[str, float]:
    rounds: List[float] = []
    validator_powers: List[float] = []
    ibc_packets: List[float] = []
    governance_votes: List[float] = []

    for block in block_history:
        round_value = extract_first_numeric(
            block,
            extractor.round_fields,
            schema_id=extractor.schema_id,
        )
        if round_value is not None:
            rounds.append(float(round_value))

        validator_power = extract_first_numeric(
            block,
            extractor.validator_power_fields,
            schema_id=extractor.schema_id,
        )
        if validator_power is not None:
            validator_powers.append(float(validator_power))

        ibc_packet_count = extract_first_numeric(
            block,
            extractor.ibc_packet_fields,
            schema_id=extractor.schema_id,
        )
        if ibc_packet_count is not None:
            ibc_packets.append(float(ibc_packet_count))

        governance_vote_count = extract_first_numeric(
            block,
            extractor.governance_vote_fields,
            schema_id=extractor.schema_id,
        )
        if governance_vote_count is not None:
            governance_votes.append(float(governance_vote_count))

    kpis: Dict[str, float] = {}
    round_avg = _mean(rounds)
    if round_avg is not None:
        kpis["round_avg"] = round_avg

    validator_power_avg = _mean(validator_powers)
    if validator_power_avg is not None:
        kpis["validator_power_avg"] = validator_power_avg

    validator_power_stability = _coefficient_of_variation(validator_powers)
    if validator_power_stability is not None:
        kpis["validator_power_stability"] = validator_power_stability

    if ibc_packets:
        ibc_packets_total = float(sum(ibc_packets))
        kpis["ibc_packets_total"] = ibc_packets_total
        kpis["ibc_packets_avg"] = ibc_packets_total / float(len(ibc_packets))

    if governance_votes:
        governance_votes_total = float(sum(governance_votes))
        kpis["governance_votes_total"] = governance_votes_total
        kpis["governance_votes_avg"] = governance_votes_total / float(
            len(governance_votes)
        )

    return kpis


def compute_block_stats(
    block_history: List[Dict[str, Any]],
    backend_metrics: Optional[Dict[str, Any]] = None,
    *,
    block_schema_id: str = "core_block_v1",
) -> Dict[str, Optional[float]]:
    if not block_history:
        return {
            "blocks": 0,
            "tx_total": 0,
            "tx_avg_per_block": None,
            "tps": None,
            "block_time_avg": None,
            "block_time_p95": None,
            "block_time_p99": None,
            "span_seconds": None,
            "size_bytes_avg": None,
        }

    blocks = len(block_history)
    extractor = get_kpi_extractor(block_schema_id)
    tx_counts: List[float] = []
    size_bytes: List[float] = []
    timestamps: List[float] = []

    for block in block_history:
        tx = extract_first_numeric(
            block,
            extractor.tx_count_fields,
            schema_id=extractor.schema_id,
        )
        tx_counts.append(float(tx or 0.0))

        block_size = extract_first_numeric(
            block,
            extractor.size_fields,
            schema_id=extractor.schema_id,
        )
        if block_size is not None:
            size_bytes.append(block_size)

        block_ts = extract_first_numeric(
            block,
            extractor.timestamp_fields,
            schema_id=extractor.schema_id,
        )
        if block_ts is not None:
            timestamps.append(block_ts)

    tx_total = sum(tx_counts)
    if not tx_total and backend_metrics:
        fallback = backend_metrics.get("total_transactions") or backend_metrics.get(
            "total_trades"
        )
        if fallback is not None:
            try:
                tx_total = float(fallback)
            except (TypeError, ValueError):
                tx_total = 0.0

    avg_tx = tx_total / blocks if blocks else None
    size_bytes_avg = (sum(size_bytes) / len(size_bytes)) if size_bytes else None

    tps = backend_metrics.get("tps") if backend_metrics else None
    block_time_avg = None
    block_time_p95 = None
    block_time_p99 = None
    span_seconds = None

    if len(timestamps) >= 2:
        timestamps_sorted = sorted(timestamps)
        diffs = [
            timestamps_sorted[i + 1] - timestamps_sorted[i]
            for i in range(len(timestamps_sorted) - 1)
            if timestamps_sorted[i + 1] >= timestamps_sorted[i]
        ]
        if diffs:
            block_time_avg = sum(diffs) / len(diffs)
            block_time_p95 = percentile(diffs, 0.95)
            block_time_p99 = percentile(diffs, 0.99)
        span_seconds = timestamps_sorted[-1] - timestamps_sorted[0]
        if span_seconds and tps is None:
            tps = tx_total / span_seconds if span_seconds > 0 else None

    return {
        "blocks": blocks,
        "tx_total": tx_total,
        "tx_avg_per_block": avg_tx,
        "tps": tps,
        "block_time_avg": block_time_avg,
        "block_time_p95": block_time_p95,
        "block_time_p99": block_time_p99,
        "span_seconds": span_seconds,
        "size_bytes_avg": size_bytes_avg,
    }


def compute_dt_kpis(
    block_history: List[Dict[str, Any]],
    backend_metrics: Optional[Dict[str, Any]] = None,
    *,
    block_schema_id: str = "core_block_v1",
) -> Dict[str, Any]:
    """Compute DT KPIs from block history and backend metrics with compatibility keys."""
    extractor = get_kpi_extractor(block_schema_id)
    kpis: Dict[str, Any] = dict(
        compute_block_stats(
            block_history,
            backend_metrics,
            block_schema_id=extractor.schema_id,
        )
    )

    total_fees = 0.0
    total_gas = 0.0
    blocks = int(kpis.get("blocks") or 0)
    for block in block_history or []:
        total_fees += float(
            extract_first_numeric(
                block,
                extractor.fee_fields,
                schema_id=extractor.schema_id,
            )
            or 0.0
        )
        total_gas += float(
            extract_first_numeric(
                block,
                extractor.gas_fields,
                schema_id=extractor.schema_id,
            )
            or 0.0
        )

    kpis["total_fees"] = total_fees
    kpis["total_gas_used"] = total_gas
    if blocks > 0:
        kpis["avg_fees_per_block"] = total_fees / blocks
        kpis["avg_gas_used_per_block"] = total_gas / blocks

    if extractor.schema_id == "evm_pow_block_v1":
        kpis.update(
            _evm_pow_kpis(
                block_history,
                extractor=extractor,
            )
        )
    elif extractor.schema_id == "evm_pos_block_v1":
        kpis.update(
            _evm_pos_kpis(
                block_history,
                extractor=extractor,
            )
        )
    elif extractor.schema_id == "tendermint_block_v1":
        kpis.update(
            _tendermint_kpis(
                block_history,
                extractor=extractor,
            )
        )

    normalized = normalize_kpi_keys(kpis)
    if normalized.get("finality_time") is None:
        backend_finality = None
        if backend_metrics:
            backend_finality = backend_metrics.get(
                "finality_time"
            ) or backend_metrics.get("finality_time_sec")
        if isinstance(backend_finality, (int, float)):
            normalized["finality_time"] = float(backend_finality)
        elif block_schema_id == "evm_pos_block_v1":
            block_time_avg = normalized.get("block_time_avg")
            finality_delay_avg = normalized.get("finality_delay_avg")
            if isinstance(block_time_avg, (int, float)) and isinstance(
                finality_delay_avg, (int, float)
            ):
                normalized["finality_time"] = float(block_time_avg) * float(
                    finality_delay_avg
                )
            elif isinstance(block_time_avg, (int, float)):
                normalized["finality_time"] = float(block_time_avg)
        elif block_schema_id == "tendermint_block_v1":
            block_time_avg = normalized.get("block_time_avg")
            round_avg = normalized.get("round_avg")
            if isinstance(block_time_avg, (int, float)) and isinstance(
                round_avg, (int, float)
            ):
                normalized["finality_time"] = float(block_time_avg) * max(
                    1.0, float(round_avg)
                )
            elif isinstance(block_time_avg, (int, float)):
                normalized["finality_time"] = float(block_time_avg)
    for dotted_key, flat_key in _DOTTED_KEYS.items():
        if normalized.get(dotted_key) is None and normalized.get(flat_key) is not None:
            normalized[dotted_key] = normalized[flat_key]
    return normalized


def normalize_kpi_keys(kpis: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize legacy KPI names while keeping legacy keys for compatibility."""
    normalized = dict(kpis) if kpis else {}

    for canonical, aliases in _KPI_ALIASES.items():
        if normalized.get(canonical) is None:
            for alias in aliases:
                if normalized.get(alias) is not None:
                    normalized[canonical] = normalized[alias]
                    break

    for dotted_key, flat_key in _DOTTED_KEYS.items():
        if normalized.get(flat_key) is None and normalized.get(dotted_key) is not None:
            normalized[flat_key] = normalized[dotted_key]

    return normalized


__all__ = [
    "percentile",
    "compute_block_stats",
    "compute_dt_kpis",
    "normalize_kpi_keys",
]
