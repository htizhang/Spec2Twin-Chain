"""Canonical node contracts for all runtime handler nodes.

Every node in DEFAULT_RUNTIME_NODE_ORDER has an explicit contract entry.
Replacement support is never inferred from a missing entry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet


@dataclass(frozen=True)
class NodeContract:
    """Declares the replacement contract for one runtime handler node."""

    node_name: str
    replaceable: bool = False
    kernel_owned: bool = False
    allowed_state_reads: FrozenSet[str] = field(default_factory=frozenset)
    allowed_state_writes: FrozenSet[str] = field(default_factory=frozenset)
    may_write_block_history: bool = False
    may_write_backend_metrics: bool = False
    required_outputs: FrozenSet[str] = field(default_factory=frozenset)
    consumed_config_keys: FrozenSet[str] = field(default_factory=frozenset)
    initial_runtime: Dict[str, Any] = field(default_factory=dict)
    downstream_consumers: FrozenSet[str] = field(default_factory=frozenset)


_STANDARD_READS = frozenset({"runtime", "config", "tick", "max_ticks"})
_EXECUTION_READS = frozenset(
    {"runtime", "config", "block_history", "tick", "max_ticks"}
)

_NODE_CONTRACTS: Dict[str, NodeContract] = {}


def _register(contract: NodeContract) -> None:
    _NODE_CONTRACTS[contract.node_name] = contract


# ── Replaceable nodes (4) ────────────────────────────────────────────────────

_register(
    NodeContract(
        node_name="mempool",
        replaceable=True,
        allowed_state_reads=_STANDARD_READS,
        allowed_state_writes=frozenset({"pending_txs", "mempool_utilization"}),
        required_outputs=frozenset({"pending_txs", "mempool_utilization"}),
        consumed_config_keys=frozenset({"mempool_max_size", "base_tx_per_tick"}),
        initial_runtime={"pending_txs": 0, "tx_demand": 8},
        downstream_consumers=frozenset(
            {"mev_pbs", "execution", "l2", "telemetry", "invariants"}
        ),
    )
)

_register(
    NodeContract(
        node_name="execution",
        replaceable=True,
        allowed_state_reads=_EXECUTION_READS,
        allowed_state_writes=frozenset(
            {
                "pending_txs",
                "last_executed_txs",
                "last_block_size_bytes",
                "core_blocks",
                "core_tx_total",
                "core_fees_total",
                "core_gas_total",
            }
        ),
        may_write_block_history=True,
        required_outputs=frozenset(
            {
                "pending_txs",
                "last_executed_txs",
                "last_block_size_bytes",
                "core_blocks",
                "core_tx_total",
                "core_fees_total",
                "core_gas_total",
            }
        ),
        consumed_config_keys=frozenset(
            {
                "block_interval_sec",
                "consensus_interval_sec",
                "bytes_per_tx",
                "fee_per_tx",
                "gas_per_tx",
                "block_size_bytes",
                "block_size_mb",
                "block_gas_limit",
                "base_tx_per_tick",
                "block_reward",
                "execution_tx_multiplier",
                "execution_jitter",
                "safety_veto_prob",
            }
        ),
        initial_runtime={
            "pending_txs": 0,
            "tx_demand": 8,
            "candidate_txs": 0,
            "consensus_allows_block": True,
            "network_latency_ms": 120.0,
            "oracle_price": 100.0,
            "committed_blocks": 0,
            "posted_da_bytes": 0,
        },
        downstream_consumers=frozenset(
            {
                "mempool",
                "da_bridges",
                "l2",
                "ibc",
                "telemetry",
                "invariants",
                "programs",
                "protocols",
                "mev_pbs",
            }
        ),
    )
)

_register(
    NodeContract(
        node_name="consensus",
        replaceable=True,
        allowed_state_reads=_STANDARD_READS,
        allowed_state_writes=frozenset({"consensus_allows_block"}),
        required_outputs=frozenset({"consensus_allows_block"}),
        consumed_config_keys=frozenset({"consensus_technique"}),
        initial_runtime={"network_partition": False},
        downstream_consumers=frozenset({"execution", "mining"}),
    )
)

_register(
    NodeContract(
        node_name="mining",
        replaceable=True,
        allowed_state_reads=_STANDARD_READS,
        allowed_state_writes=frozenset(
            {"pow_hash_rate", "pow_difficulty", "mined_blocks"}
        ),
        required_outputs=frozenset({"pow_hash_rate", "pow_difficulty", "mined_blocks"}),
        consumed_config_keys=frozenset({"pow_hash_rate", "pow_difficulty"}),
        initial_runtime={"consensus_allows_block": True, "mined_blocks": 0},
        downstream_consumers=frozenset(),
    )
)

# ── Kernel-owned nodes (3) ───────────────────────────────────────────────────

_register(
    NodeContract(
        node_name="telemetry",
        kernel_owned=True,
        consumed_config_keys=frozenset(),
        allowed_state_writes=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="invariants",
        kernel_owned=True,
        consumed_config_keys=frozenset(),
        allowed_state_writes=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="decide",
        kernel_owned=True,
        consumed_config_keys=frozenset(),
        allowed_state_writes=frozenset(),
    )
)

# ── Non-replaceable built-in nodes (12) ──────────────────────────────────────

_register(
    NodeContract(
        node_name="network",
        consumed_config_keys=frozenset(
            {"network_latency_ms", "network_partition_prob"}
        ),
        allowed_state_writes=frozenset(
            {"network_latency_ms", "network_partition", "network_stability"}
        ),
        downstream_consumers=frozenset({"consensus", "execution"}),
    )
)

_register(
    NodeContract(
        node_name="oracles",
        consumed_config_keys=frozenset({"initial_oracle_price"}),
        allowed_state_writes=frozenset({"oracle_price", "oracle_pressure"}),
        downstream_consumers=frozenset({"market_participants"}),
    )
)

_register(
    NodeContract(
        node_name="market_participants",
        consumed_config_keys=frozenset({"base_tx_per_tick", "agent_count"}),
        allowed_state_writes=frozenset({"tx_demand", "agent_count"}),
        downstream_consumers=frozenset({"mempool"}),
    )
)

_register(
    NodeContract(
        node_name="mev_pbs",
        consumed_config_keys=frozenset({"builder_efficiency"}),
        allowed_state_writes=frozenset({"candidate_txs", "builder_efficiency"}),
        downstream_consumers=frozenset({"execution"}),
    )
)

_register(
    NodeContract(
        node_name="staking",
        consumed_config_keys=frozenset(
            {
                "staking_inflow_per_tick",
                "staking_outflow_per_tick",
                "validator_count",
            }
        ),
        allowed_state_writes=frozenset({"staking_total", "validator_count"}),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="programs",
        consumed_config_keys=frozenset(
            {"program_invocation_ratio", "program_failure_rate"}
        ),
        allowed_state_writes=frozenset({"program_invocations", "program_failures"}),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="protocols",
        consumed_config_keys=frozenset(
            {"protocol_tvl_growth", "protocol_liquidation_rate"}
        ),
        allowed_state_writes=frozenset({"protocol_tvl", "protocol_liquidations"}),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="ibc",
        consumed_config_keys=frozenset({"ibc_message_ratio", "ibc_failure_rate"}),
        allowed_state_writes=frozenset({"ibc_messages_sent", "ibc_failures"}),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="l2",
        consumed_config_keys=frozenset({"l2_batch_size"}),
        allowed_state_writes=frozenset({"l2_batches", "l2_posted_bytes", "l2_backlog"}),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="governance",
        consumed_config_keys=frozenset(
            {
                "governance_proposal_cadence_ticks",
                "governance_participation_rate",
            }
        ),
        allowed_state_writes=frozenset(
            {"governance_proposals", "governance_participation"}
        ),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="state_commit",
        consumed_config_keys=frozenset(),
        allowed_state_writes=frozenset({"committed_blocks", "state_root"}),
        downstream_consumers=frozenset(),
    )
)

_register(
    NodeContract(
        node_name="da_bridges",
        consumed_config_keys=frozenset(),
        allowed_state_writes=frozenset({"posted_da_bytes"}),
        downstream_consumers=frozenset({"l2"}),
    )
)


# ── Public API ───────────────────────────────────────────────────────────────


def get_node_contract(node_name: str) -> NodeContract | None:
    """Return the contract for a runtime node, or None if unknown."""
    return _NODE_CONTRACTS.get(str(node_name).strip().lower())


def replaceable_node_names() -> frozenset[str]:
    """Return the set of node names that may be replaced."""
    return frozenset(
        name for name, contract in _NODE_CONTRACTS.items() if contract.replaceable
    )


def kernel_owned_node_names() -> frozenset[str]:
    """Return the set of kernel-owned node names."""
    return frozenset(
        name for name, contract in _NODE_CONTRACTS.items() if contract.kernel_owned
    )


def is_replaceable(node_name: str) -> bool:
    """Check whether a node may be replaced."""
    contract = get_node_contract(node_name)
    return contract is not None and contract.replaceable


def validate_replaceable_node_names(node_names: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """Return node names that are not currently declared replaceable."""
    return tuple(
        node_name
        for node_name in (str(item).strip().lower() for item in node_names)
        if node_name and not is_replaceable(node_name)
    )


def all_node_names() -> frozenset[str]:
    """Return all registered node names."""
    return frozenset(_NODE_CONTRACTS.keys())


__all__ = [
    "NodeContract",
    "all_node_names",
    "get_node_contract",
    "is_replaceable",
    "kernel_owned_node_names",
    "replaceable_node_names",
    "validate_replaceable_node_names",
]
