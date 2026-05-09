"""Parameter registry mapping config keys to consuming handlers.

Provides machine-readable metadata for prompt assembly, parameter-surface
validation, and Stage-2 tuning over keys that actually affect runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


@dataclass(frozen=True)
class ParameterEntry:
    """Metadata for one tunable or observable config key."""

    config_key: str
    canonical_name: str
    consuming_node: str
    expected_type: str
    units: str | None = None
    typical_range: tuple[float, float] | None = None
    tunable: bool = True
    canonical_key: str | None = None
    canonical_scale: float | None = None
    objective_families: tuple[str, ...] = ()
    runtime_metrics: tuple[str, ...] = ()
    guardrail_links: tuple[str, ...] = ()
    capability_tags: tuple[str, ...] = ()
    provenance: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class DiscreteChoiceEntry:
    """Metadata for one discrete/categorical config key."""

    config_key: str
    canonical_name: str
    consuming_node: str
    options: tuple[str, ...]
    tunable: bool = True
    canonical_key: str | None = None


def _entry(
    config_key: str,
    canonical_name: str,
    consuming_node: str,
    expected_type: str,
    *,
    units: str | None = None,
    typical_range: tuple[float, float] | None = None,
    tunable: bool = True,
    canonical_key: str | None = None,
    canonical_scale: float | None = None,
    objective_families: Sequence[str] = (),
    runtime_metrics: Sequence[str] = (),
    guardrail_links: Sequence[str] = (),
    capability_tags: Sequence[str] = (),
    provenance: Mapping[str, Any] | None = None,
) -> ParameterEntry:
    return ParameterEntry(
        config_key=config_key,
        canonical_name=canonical_name,
        consuming_node=consuming_node,
        expected_type=expected_type,
        units=units,
        typical_range=typical_range,
        tunable=tunable,
        canonical_key=canonical_key,
        canonical_scale=canonical_scale,
        objective_families=tuple(str(item) for item in objective_families),
        runtime_metrics=tuple(str(item) for item in runtime_metrics),
        guardrail_links=tuple(str(item) for item in guardrail_links),
        capability_tags=tuple(str(item) for item in capability_tags),
        provenance=dict(provenance or {}),
    )


def _aliases(
    keys: Iterable[str],
    canonical_name: str,
    consuming_node: str,
    expected_type: str,
    *,
    units: str | None = None,
    typical_range: tuple[float, float] | None = None,
    canonical_key: str | None = None,
    canonical_scale: float | None = None,
) -> list[ParameterEntry]:
    key_list = [str(key).strip() for key in keys if str(key).strip()]
    effective_canonical_key = canonical_key or (key_list[0] if key_list else None)
    return [
        _entry(
            key,
            canonical_name,
            consuming_node,
            expected_type,
            units=units,
            typical_range=typical_range,
            canonical_key=effective_canonical_key,
            canonical_scale=canonical_scale,
        )
        for key in key_list
    ]


def _choice_entry(
    config_key: str,
    canonical_name: str,
    consuming_node: str,
    options: Sequence[str],
    *,
    tunable: bool = True,
    canonical_key: str | None = None,
) -> DiscreteChoiceEntry:
    return DiscreteChoiceEntry(
        config_key=config_key,
        canonical_name=canonical_name,
        consuming_node=consuming_node,
        options=tuple(str(item).strip() for item in options if str(item).strip()),
        tunable=tunable,
        canonical_key=canonical_key,
    )


def _choice_aliases(
    keys: Iterable[str],
    canonical_name: str,
    consuming_node: str,
    options: Sequence[str],
    *,
    tunable: bool = True,
    canonical_key: str | None = None,
) -> list[DiscreteChoiceEntry]:
    key_list = [str(key).strip() for key in keys if str(key).strip()]
    effective_canonical_key = canonical_key or (key_list[0] if key_list else None)
    return [
        _choice_entry(
            key,
            canonical_name,
            consuming_node,
            options,
            tunable=tunable,
            canonical_key=effective_canonical_key,
        )
        for key in key_list
    ]


_PARAMETER_ENTRIES: list[ParameterEntry] = [
    # Execution and common request-native aliases.
    *_aliases(
        (
            "block_interval_sec",
            "consensus_interval_sec",
            "consensus.interval_sec",
            "consensus.block_interval_sec",
            "consensus.slot_duration_sec",
            "consensus.block_time_target_sec",
            "block_time_target_sec",
            "interval_sec",
            "slot_duration_sec",
        ),
        "Block Interval",
        "execution",
        "float",
        units="seconds",
        typical_range=(1.0, 60.0),
    ),
    *_aliases(
        ("bytes_per_tx",),
        "Bytes Per Transaction",
        "execution",
        "int",
        units="bytes",
        typical_range=(100, 2000),
    ),
    *_aliases(
        ("block_size_bytes",),
        "Block Size Limit",
        "execution",
        "int",
        units="bytes",
        typical_range=(90001, 30_000_000),
    ),
    *_aliases(
        ("block_size_mb", "block.block_size_mb"),
        "Block Size Limit",
        "execution",
        "float",
        units="megabytes",
        typical_range=(0.1, 30.0),
    ),
    *_aliases(
        ("tx_model.size_mb", "size_mb"),
        "Transaction Size",
        "execution",
        "float",
        units="megabytes",
        typical_range=(0.0001, 0.01),
    ),
    *_aliases(
        ("fee_per_tx", "tx_model.fee_per_tx", "tx_model.gas_price", "gas_price"),
        "Fee Per Transaction",
        "execution",
        "float",
        units="wei",
        typical_range=(1000.0, 1_000_000.0),
    ),
    *_aliases(
        ("gas_per_tx", "tx_model.gas_per_tx", "gas_used_per_tx"),
        "Gas Per Transaction",
        "execution",
        "int",
        units="gas",
        typical_range=(21_000, 500_000),
    ),
    *_aliases(
        (
            "block_gas_limit",
            "execution.block_gas_limit",
            "gas_limit",
            "gas_limit_per_block",
            "execution.gas_limit_per_block",
        ),
        "Block Gas Limit",
        "execution",
        "int",
        units="gas",
        typical_range=(1_000_000, 100_000_000),
    ),
    *_aliases(
        (
            "base_tx_per_tick",
            "tx_model.rate",
            "tx_model.rate_tps",
            "network.tx_arrival_rate_tps",
            "tx_arrival_rate_tps",
            "rate",
            "rate_tps",
            "transactions_per_second",
            "tx_rate",
            "throughput_tps",
        ),
        "Transaction Arrival Rate",
        "execution",
        "float",
        units="transactions_per_second",
        typical_range=(1.0, 10_000.0),
    ),
    _entry(
        "block_reward",
        "Block Reward",
        "execution",
        "float",
        units="native_token",
        typical_range=(0.0, 10.0),
    ),
    _entry(
        "execution_tx_multiplier",
        "Execution TX Multiplier",
        "execution",
        "float",
        typical_range=(0.1, 5.0),
    ),
    _entry(
        "execution_jitter",
        "Execution Jitter Amplitude",
        "execution",
        "float",
        typical_range=(0.0, 0.5),
    ),
    _entry(
        "safety_veto_prob",
        "Safety Veto Probability",
        "execution",
        "float",
        typical_range=(0.0, 0.2),
    ),
    # Mempool.
    _entry(
        "mempool_max_size",
        "Mempool Maximum Size",
        "mempool",
        "int",
        typical_range=(100, 100_000),
    ),
    # Network.
    *_aliases(
        ("network_latency_ms", "network.latency_ms", "latency_ms"),
        "Network Latency",
        "network",
        "float",
        units="milliseconds",
        typical_range=(1.0, 20000.0),
    ),
    _entry(
        "network_partition_prob",
        "Network Partition Probability",
        "network",
        "float",
        typical_range=(0.0, 0.3),
    ),
    _entry(
        "network.propagation_delay_sec",
        "Network Propagation Delay",
        "network",
        "float",
        units="seconds",
        typical_range=(0.001, 2.0),
        canonical_key="network_latency_ms",
        canonical_scale=1000.0,
    ),
    _entry(
        "propagation_delay_sec",
        "Network Propagation Delay",
        "network",
        "float",
        units="seconds",
        typical_range=(0.001, 2.0),
        canonical_key="network_latency_ms",
        canonical_scale=1000.0,
    ),
    # Oracles.
    _entry(
        "initial_oracle_price",
        "Initial Oracle Price",
        "oracles",
        "float",
        typical_range=(0.1, 100_000.0),
    ),
    # Market participants.
    _entry(
        "agent_count",
        "Agent Count",
        "market_participants",
        "int",
        typical_range=(1, 10_000),
    ),
    # MEV / PBS.
    _entry(
        "builder_efficiency",
        "Builder Efficiency",
        "mev_pbs",
        "float",
        typical_range=(0.1, 1.2),
    ),
    _entry(
        "mev_search_budget_ms",
        "MEV Search Budget",
        "mev_pbs",
        "float",
        units="ms",
        typical_range=(100, 12_000),
    ),
    _entry(
        "mev_candidate_bundle_limit",
        "MEV Candidate Bundle Limit",
        "mev_pbs",
        "int",
        typical_range=(1, 32),
    ),
    _entry(
        "mev_pruning_threshold",
        "MEV Pruning Threshold",
        "mev_pbs",
        "float",
        typical_range=(-10, 10),
    ),
    _entry(
        "mev_conflict_penalty",
        "MEV Conflict Penalty",
        "mev_pbs",
        "float",
        typical_range=(0, 10),
    ),
    _entry(
        "mev_surrogate_fee_weight",
        "MEV Value Weight",
        "mev_pbs",
        "float",
        typical_range=(0, 5),
    ),
    _entry(
        "mev_latency_penalty_weight",
        "MEV Latency Penalty Weight",
        "mev_pbs",
        "float",
        typical_range=(0, 5),
    ),
    _entry(
        "mev_timeout_reserve_ms",
        "MEV Timeout Reserve",
        "mev_pbs",
        "float",
        units="ms",
        typical_range=(0, 5_000),
    ),
    _entry(
        "mev_risk_cap",
        "MEV Risk Cap",
        "mev_pbs",
        "float",
        units="basis_points",
        typical_range=(0, 10_000),
    ),
    # Congestion-regime parameters.
    _entry(
        "congestion_traffic_rate_multiplier",
        "Congestion Traffic Rate Multiplier",
        "congestion",
        "float",
        typical_range=(0.5, 2.0),
        objective_families=("congestion_breakdown", "throughput"),
        runtime_metrics=("congestion_throughput_tps", "tx_arrival_rate"),
        guardrail_links=("throughput_floor",),
        capability_tags=("congestion", "mempool", "peak_load"),
        provenance={"source": "capability-congestion"},
    ),
    _entry(
        "congestion_queue_threshold",
        "Congestion Queue Threshold",
        "congestion",
        "float",
        units="transactions",
        typical_range=(100, 5_000),
        objective_families=("congestion_breakdown", "queue_depth_stability"),
        runtime_metrics=("congestion_queue_depth_txs", "mempool_queue_depth"),
        guardrail_links=("queue_depth_budget",),
        capability_tags=("congestion", "mempool", "queue_depth"),
        provenance={"source": "capability-congestion"},
    ),
    _entry(
        "congestion_backpressure_coeff",
        "Congestion Backpressure Coefficient",
        "congestion",
        "float",
        typical_range=(0.0, 1.0),
        objective_families=("congestion_breakdown", "stability"),
        runtime_metrics=("congestion_backpressure", "congestion_queue_depth_txs"),
        guardrail_links=("queue_depth_budget", "stability_floor"),
        capability_tags=("congestion", "backpressure"),
        provenance={"source": "capability-congestion"},
    ),
    _entry(
        "congestion_elasticity_exponent",
        "Congestion Elasticity Exponent",
        "congestion",
        "float",
        typical_range=(0.5, 3.0),
        objective_families=("congestion_breakdown", "latency_explosion"),
        runtime_metrics=("congestion_latency_ms", "breakdown_threshold_tps"),
        guardrail_links=("latency_budget",),
        capability_tags=("congestion", "breakdown_curve"),
        provenance={"source": "capability-congestion"},
    ),
    _entry(
        "congestion_latency_sensitivity",
        "Congestion Latency Sensitivity",
        "congestion",
        "float",
        typical_range=(0.1, 5.0),
        objective_families=("congestion_breakdown", "latency_explosion"),
        runtime_metrics=("congestion_latency_ms", "congestion_queue_depth_txs"),
        guardrail_links=("latency_budget", "queue_depth_budget"),
        capability_tags=("congestion", "latency"),
        provenance={"source": "capability-congestion"},
    ),
    # Staking.
    _entry(
        "staking_inflow_per_tick",
        "Staking Inflow Per Tick",
        "staking",
        "float",
        typical_range=(0.0, 1000.0),
    ),
    _entry(
        "staking_outflow_per_tick",
        "Staking Outflow Per Tick",
        "staking",
        "float",
        typical_range=(0.0, 1000.0),
    ),
    _entry(
        "validator_count",
        "Validator Count",
        "staking",
        "int",
        typical_range=(1, 1_000_000),
    ),
    # Mining / consensus aliases.
    *_aliases(
        ("pow_hash_rate", "mining.hash_rate", "hash_rate"),
        "PoW Hash Rate",
        "mining",
        "float",
        units="hashes_per_sec",
        typical_range=(1.0, 1e18),
    ),
    *_aliases(
        ("pow_difficulty", "mining.difficulty", "consensus.difficulty", "difficulty"),
        "PoW Difficulty",
        "mining",
        "float",
        typical_range=(1.0, 1e18),
    ),
    # Governance.
    _entry(
        "governance_proposal_cadence_ticks",
        "Governance Proposal Cadence",
        "governance",
        "int",
        typical_range=(1, 1000),
    ),
    _entry(
        "governance_participation_rate",
        "Governance Participation Rate",
        "governance",
        "float",
        typical_range=(0.0, 1.0),
    ),
    # Programs.
    _entry(
        "program_invocation_ratio",
        "Program Invocation Ratio",
        "programs",
        "float",
        typical_range=(0.0, 1.0),
    ),
    _entry(
        "program_failure_rate",
        "Program Failure Rate",
        "programs",
        "float",
        typical_range=(0.0, 0.5),
    ),
    # Protocols.
    _entry(
        "protocol_tvl_growth",
        "Protocol TVL Growth",
        "protocols",
        "float",
        typical_range=(0.0, 0.1),
    ),
    _entry(
        "protocol_liquidation_rate",
        "Protocol Liquidation Rate",
        "protocols",
        "float",
        typical_range=(0.0, 0.1),
    ),
    # IBC.
    _entry(
        "ibc_message_ratio",
        "IBC Message Ratio",
        "ibc",
        "float",
        typical_range=(0.0, 0.5),
    ),
    _entry(
        "ibc_failure_rate",
        "IBC Failure Rate",
        "ibc",
        "float",
        typical_range=(0.0, 0.5),
    ),
    # L2.
    _entry(
        "l2_batch_size",
        "L2 Batch Size",
        "l2",
        "int",
        typical_range=(1, 10_000),
    ),
]

_DISCRETE_CHOICE_ENTRIES: list[DiscreteChoiceEntry] = [
    *_choice_aliases(
        ("consensus_technique", "consensus.technique", "technique"),
        "Consensus Technique",
        "consensus",
        ("pow", "pos", "bft"),
        canonical_key="consensus_technique",
    ),
]

_INDEX_BY_KEY = {entry.config_key: entry for entry in _PARAMETER_ENTRIES}
_INDEX_BY_NODE: dict[str, list[ParameterEntry]] = {}
for _entry in _PARAMETER_ENTRIES:
    _INDEX_BY_NODE.setdefault(_entry.consuming_node, []).append(_entry)

_DISCRETE_INDEX_BY_KEY = {entry.config_key: entry for entry in _DISCRETE_CHOICE_ENTRIES}
_DISCRETE_INDEX_BY_NODE: dict[str, list[DiscreteChoiceEntry]] = {}
for _entry in _DISCRETE_CHOICE_ENTRIES:
    _DISCRETE_INDEX_BY_NODE.setdefault(_entry.consuming_node, []).append(_entry)


def get_parameter_entry(config_key: str) -> ParameterEntry | None:
    """Return the entry for a config key, or None if unknown."""
    return _INDEX_BY_KEY.get(str(config_key).strip())


def get_discrete_choice_entry(config_key: str) -> DiscreteChoiceEntry | None:
    """Return the discrete-choice entry for a config key, or None if unknown."""
    return _DISCRETE_INDEX_BY_KEY.get(str(config_key).strip())


def get_parameter_entries(node_name: str | None = None) -> list[ParameterEntry]:
    """Return parameter entries, optionally filtered by consuming node."""
    if node_name is not None:
        return list(_INDEX_BY_NODE.get(str(node_name).strip(), []))
    return list(_PARAMETER_ENTRIES)


def get_discrete_choice_entries(
    node_name: str | None = None,
) -> list[DiscreteChoiceEntry]:
    """Return discrete-choice entries, optionally filtered by consuming node."""
    if node_name is not None:
        return list(_DISCRETE_INDEX_BY_NODE.get(str(node_name).strip(), []))
    return list(_DISCRETE_CHOICE_ENTRIES)


def tunable_parameters() -> list[ParameterEntry]:
    """Return only tunable parameter entries."""
    return [entry for entry in _PARAMETER_ENTRIES if entry.tunable]


def all_config_keys() -> frozenset[str]:
    """Return all known config keys."""
    return frozenset(_INDEX_BY_KEY.keys())


def all_discrete_choice_keys() -> frozenset[str]:
    """Return all known discrete-choice config keys."""
    return frozenset(_DISCRETE_INDEX_BY_KEY.keys())


def parameter_registry_prompt_fragment(
    node_names: Sequence[str] | None = None,
) -> str:
    """Render parameter entries as structured text for LLM consumption."""
    entries = _PARAMETER_ENTRIES
    discrete_entries = _DISCRETE_CHOICE_ENTRIES
    if node_names is not None:
        node_set = {str(name).strip() for name in node_names}
        entries = [entry for entry in entries if entry.consuming_node in node_set]
        discrete_entries = [
            entry for entry in discrete_entries if entry.consuming_node in node_set
        ]

    lines = ["Available tunable parameters:"]
    for entry in entries:
        if not entry.tunable:
            continue
        range_str = ""
        if entry.typical_range is not None:
            range_str = f" range=[{entry.typical_range[0]}, {entry.typical_range[1]}]"
        units_str = f" ({entry.units})" if entry.units else ""
        lines.append(
            f"- {entry.config_key}: {entry.canonical_name}{units_str}"
            f" [{entry.expected_type}]{range_str}"
            f" -> consumed by {entry.consuming_node}"
        )
    if discrete_entries:
        lines.append("")
        lines.append("Available discrete config choices:")
        for entry in discrete_entries:
            if not entry.tunable:
                continue
            options = ", ".join(entry.options)
            lines.append(
                f"- {entry.config_key}: {entry.canonical_name}"
                f" [categorical: {options}] -> consumed by {entry.consuming_node}"
            )
    return "\n".join(lines)


__all__ = [
    "DiscreteChoiceEntry",
    "ParameterEntry",
    "all_discrete_choice_keys",
    "all_config_keys",
    "get_discrete_choice_entries",
    "get_discrete_choice_entry",
    "get_parameter_entries",
    "get_parameter_entry",
    "parameter_registry_prompt_fragment",
    "tunable_parameters",
]
