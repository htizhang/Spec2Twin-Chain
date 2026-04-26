"""
KPI Calculators - Comprehensive metrics computation for all digital twin components.

This module provides standardized KPI calculation functions for all blockchain
digital twin components, with consistent interfaces and units.
"""

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

import numpy as np


class KPICategory(str, Enum):
    """KPI categories for organization."""

    NETWORK = "network"
    MEMPOOL = "mempool"
    FEE_MARKET = "fee_market"
    MEV_PBS = "mev_pbs"
    CONSENSUS = "consensus"
    EVM = "evm"
    STATE = "state"
    DA = "da"
    STAKING = "staking"
    ORACLES = "oracles"
    BRIDGES = "bridges"
    L2 = "l2"
    IBC = "ibc"
    PROTOCOLS = "protocols"
    PROGRAMS = "programs"
    GOVERNANCE = "governance"
    MINING = "mining"
    AGENTS = "agents"
    OVERALL = "overall"


@dataclass
class KPIDefinition:
    """Definition of a KPI with metadata."""

    name: str
    category: KPICategory
    description: str
    units: str
    target_range: Optional[tuple] = None
    higher_is_better: Optional[bool] = None
    formula: Optional[str] = None
    dependencies: List[str] = None

    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = []


class KPIRegistry:
    """Registry of all available KPIs with their definitions."""

    def __init__(self):
        self._kpis: Dict[str, KPIDefinition] = {}
        self._register_all_kpis()

    def _register_all_kpis(self) -> None:
        """Register all KPI definitions."""
        registration_plan: tuple[tuple[KPICategory, Callable[[], None]], ...] = (
            (KPICategory.NETWORK, self._register_network_kpis),
            (KPICategory.MEMPOOL, self._register_mempool_kpis),
            (KPICategory.FEE_MARKET, self._register_fee_market_kpis),
            (KPICategory.MEV_PBS, self._register_mev_pbs_kpis),
            (KPICategory.CONSENSUS, self._register_consensus_kpis),
            (KPICategory.EVM, self._register_evm_kpis),
            (KPICategory.STATE, self._register_state_kpis),
            (KPICategory.DA, self._register_da_kpis),
            (KPICategory.STAKING, self._register_staking_kpis),
            (KPICategory.ORACLES, self._register_oracle_kpis),
            (KPICategory.BRIDGES, self._register_bridge_kpis),
            (KPICategory.L2, self._register_l2_kpis),
            (KPICategory.MINING, self._register_mining_kpis),
            (KPICategory.IBC, self._register_ibc_kpis),
            (KPICategory.PROGRAMS, self._register_program_kpis),
            (KPICategory.GOVERNANCE, self._register_governance_kpis),
            (KPICategory.PROTOCOLS, self._register_protocol_amm_kpis),
            (KPICategory.OVERALL, self._register_overall_kpis),
            (KPICategory.PROTOCOLS, self._register_protocol_lending_kpis),
            (KPICategory.PROTOCOLS, self._register_protocol_stablecoin_kpis),
            (KPICategory.PROTOCOLS, self._register_protocol_perps_kpis),
            (KPICategory.AGENTS, self._register_agent_kpis),
        )

        for _, register_category_kpis in registration_plan:
            register_category_kpis()

    def _register_network_kpis(self) -> None:
        """Register network KPI definitions."""
        # Network KPIs
        self.register(
            KPIDefinition(
                "prop_delay_p50",
                KPICategory.NETWORK,
                "50th percentile message propagation delay",
                "milliseconds",
                target_range=(10, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "prop_delay_p95",
                KPICategory.NETWORK,
                "95th percentile message propagation delay",
                "milliseconds",
                target_range=(50, 500),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "orphan_rate",
                KPICategory.NETWORK,
                "Rate of orphaned blocks/messages",
                "ratio",
                target_range=(0, 0.05),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "ttf_inclusion_p50",
                KPICategory.NETWORK,
                "50th percentile time-to-finality for inclusion",
                "seconds",
                target_range=(10, 60),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "ttf_inclusion_p95",
                KPICategory.NETWORK,
                "95th percentile time-to-finality for inclusion",
                "seconds",
                target_range=(30, 180),
                higher_is_better=False,
            )
        )

    def _register_mempool_kpis(self) -> None:
        """Register mempool KPI definitions."""
        # Mempool KPIs
        self.register(
            KPIDefinition(
                "eviction_rate",
                KPICategory.MEMPOOL,
                "Rate of transaction evictions from mempool",
                "txs/second",
                target_range=(0, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "replacement_rate",
                KPICategory.MEMPOOL,
                "Rate of transaction replacements",
                "txs/second",
                target_range=(0, 50),
                higher_is_better=None,
            )
        )
        self.register(
            KPIDefinition(
                "latency_cdf_quantiles",
                KPICategory.MEMPOOL,
                "Inclusion latency distribution quantiles",
                "seconds",
                target_range=(1, 300),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "overpay_ratio",
                KPICategory.MEMPOOL,
                "Ratio of overpaid fees to actual cost",
                "ratio",
                target_range=(1, 2),
                higher_is_better=False,
            )
        )

    def _register_fee_market_kpis(self) -> None:
        """Register fee market KPI definitions."""
        # Fee Market KPIs
        self.register(
            KPIDefinition(
                "base_fee_volatility",
                KPICategory.FEE_MARKET,
                "Volatility of base fee changes",
                "coefficient_of_variation",
                target_range=(0, 1),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "tip_distribution_stats",
                KPICategory.FEE_MARKET,
                "Statistics of tip distribution",
                "gwei",
                target_range=(0, 100),
                higher_is_better=None,
            )
        )
        self.register(
            KPIDefinition(
                "revenue_per_block",
                KPICategory.FEE_MARKET,
                "Fee revenue per block",
                "eth",
                target_range=(0.1, 10),
                higher_is_better=True,
            )
        )

    def _register_mev_pbs_kpis(self) -> None:
        """Register MEV/PBS KPI definitions."""
        # MEV/PBS KPIs
        self.register(
            KPIDefinition(
                "mev_captured",
                KPICategory.MEV_PBS,
                "MEV value captured per block",
                "eth",
                target_range=(0, 50),
                higher_is_better=True,
            )
        )
        self.register(
            KPIDefinition(
                "user_slippage",
                KPICategory.MEV_PBS,
                "Average user slippage due to MEV",
                "basis_points",
                target_range=(0, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "builder_concentration_herfindahl",
                KPICategory.MEV_PBS,
                "Herfindahl index of builder concentration",
                "index",
                target_range=(0, 0.3),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "bundle_reject_rate",
                KPICategory.MEV_PBS,
                "Rate of bundle rejections",
                "ratio",
                target_range=(0, 0.2),
                higher_is_better=False,
            )
        )

    def _register_consensus_kpis(self) -> None:
        """Register consensus KPI definitions."""
        # Consensus KPIs
        self.register(
            KPIDefinition(
                "time_to_finality_p50",
                KPICategory.CONSENSUS,
                "50th percentile time to finality",
                "seconds",
                target_range=(64, 256),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "time_to_finality_p95",
                KPICategory.CONSENSUS,
                "95th percentile time to finality",
                "seconds",
                target_range=(128, 512),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "reorg_rate",
                KPICategory.CONSENSUS,
                "Rate of chain reorganizations",
                "reorgs/hour",
                target_range=(0, 1),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "missed_slots",
                KPICategory.CONSENSUS,
                "Percentage of missed slots",
                "percentage",
                target_range=(0, 5),
                higher_is_better=False,
            )
        )

    def _register_evm_kpis(self) -> None:
        """Register EVM KPI definitions."""
        # EVM KPIs
        self.register(
            KPIDefinition(
                "revert_rate",
                KPICategory.EVM,
                "Transaction revert rate",
                "percentage",
                target_range=(0, 15),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "gas_usage_hist",
                KPICategory.EVM,
                "Gas usage histogram statistics",
                "gas",
                target_range=(21000, 15000000),
                higher_is_better=None,
            )
        )
        self.register(
            KPIDefinition(
                "precompile_call_share",
                KPICategory.EVM,
                "Share of precompile calls",
                "percentage",
                target_range=(0, 50),
                higher_is_better=None,
            )
        )
        self.register(
            KPIDefinition(
                "external_call_depth_p95",
                KPICategory.EVM,
                "95th percentile external call depth",
                "calls",
                target_range=(1, 100),
                higher_is_better=None,
            )
        )

    def _register_state_kpis(self) -> None:
        """Register state KPI definitions."""
        # State KPIs
        self.register(
            KPIDefinition(
                "state_growth_bytes",
                KPICategory.STATE,
                "State size growth rate",
                "bytes/block",
                target_range=(0, 1000000),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "commit_latency",
                KPICategory.STATE,
                "State commit latency",
                "milliseconds",
                target_range=(1, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "hot_cold_access_ratio",
                KPICategory.STATE,
                "Ratio of hot to cold state accesses",
                "ratio",
                target_range=(5, 50),
                higher_is_better=True,
            )
        )

    def _register_da_kpis(self) -> None:
        """Register data availability KPI definitions."""
        # Data Availability KPIs
        self.register(
            KPIDefinition(
                "da_price",
                KPICategory.DA,
                "Data availability price per byte",
                "wei/byte",
                target_range=(1, 1000),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "da_backlog",
                KPICategory.DA,
                "Data availability posting backlog",
                "blobs",
                target_range=(0, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "post_latency",
                KPICategory.DA,
                "DA posting latency",
                "seconds",
                target_range=(12, 300),
                higher_is_better=False,
            )
        )

    def _register_staking_kpis(self) -> None:
        """Register staking KPI definitions."""
        # Staking KPIs
        self.register(
            KPIDefinition(
                "churn_rate",
                KPICategory.STAKING,
                "Validator churn rate",
                "validators/epoch",
                target_range=(0, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "reward_variance",
                KPICategory.STAKING,
                "Variance in validator rewards",
                "coefficient_of_variation",
                target_range=(0, 0.5),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "effective_stake_distribution_entropy",
                KPICategory.STAKING,
                "Entropy of effective stake distribution",
                "bits",
                target_range=(5, 15),
                higher_is_better=True,
            )
        )

    def _register_oracle_kpis(self) -> None:
        """Register oracle KPI definitions."""
        # Oracle KPIs
        self.register(
            KPIDefinition(
                "staleness_sec",
                KPICategory.ORACLES,
                "Average oracle data staleness",
                "seconds",
                target_range=(0, 3600),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "deviation_misses",
                KPICategory.ORACLES,
                "Rate of missed deviation thresholds",
                "percentage",
                target_range=(0, 5),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "quality_score",
                KPICategory.ORACLES,
                "Composite oracle quality score",
                "score",
                target_range=(0.8, 1.0),
                higher_is_better=True,
            )
        )

    def _register_bridge_kpis(self) -> None:
        """Register bridge KPI definitions."""
        # Bridge KPIs
        self.register(
            KPIDefinition(
                "xchain_latency",
                KPICategory.BRIDGES,
                "Cross-chain transfer latency",
                "minutes",
                target_range=(1, 60),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "failure_rate",
                KPICategory.BRIDGES,
                "Bridge transfer failure rate",
                "percentage",
                target_range=(0, 1),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "tvl_by_route",
                KPICategory.BRIDGES,
                "Total value locked by route",
                "usd",
                target_range=(1000000, 10000000000),
                higher_is_better=True,
            )
        )
        self.register(
            KPIDefinition(
                "notional_at_risk",
                KPICategory.BRIDGES,
                "Notional value at risk in challenges",
                "usd",
                target_range=(0, 100000000),
                higher_is_better=False,
            )
        )

    def _register_l2_kpis(self) -> None:
        """Register L2 KPI definitions."""
        # L2 KPIs
        self.register(
            KPIDefinition(
                "e2e_latency",
                KPICategory.L2,
                "End-to-end L2 transaction latency",
                "seconds",
                target_range=(1, 300),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "backlog_size",
                KPICategory.L2,
                "L2 transaction backlog size",
                "transactions",
                target_range=(0, 10000),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "proof_failure_rate",
                KPICategory.L2,
                "Proof generation failure rate",
                "percentage",
                target_range=(0, 1),
                higher_is_better=False,
            )
        )

    def _register_mining_kpis(self) -> None:
        """Register mining KPI definitions."""
        # Mining KPIs
        self.register(
            KPIDefinition(
                "hash_rate_stability",
                KPICategory.MINING,
                "Mining hash rate stability coefficient",
                "coefficient_of_variation",
                target_range=(0, 1),
                higher_is_better=False,
            )
        )

    def _register_ibc_kpis(self) -> None:
        """Register IBC KPI definitions."""
        # IBC KPIs
        self.register(
            KPIDefinition(
                "ibc_success_rate",
                KPICategory.IBC,
                "Cross-chain packet success rate",
                "percentage",
                target_range=(95, 100),
                higher_is_better=True,
            )
        )

    def _register_program_kpis(self) -> None:
        """Register program KPI definitions."""
        # Programs KPIs
        self.register(
            KPIDefinition(
                "program_failure_rate",
                KPICategory.PROGRAMS,
                "Program invocation failure rate",
                "percentage",
                target_range=(0, 5),
                higher_is_better=False,
            )
        )

    def _register_governance_kpis(self) -> None:
        """Register governance KPI definitions."""
        # Governance KPIs
        self.register(
            KPIDefinition(
                "governance_participation_rate",
                KPICategory.GOVERNANCE,
                "Governance participation rate",
                "percentage",
                target_range=(30, 100),
                higher_is_better=True,
            )
        )

    def _register_protocol_amm_kpis(self) -> None:
        """Register AMM protocol KPI definitions."""
        # Protocol KPIs - AMM
        self.register(
            KPIDefinition(
                "price_impact",
                KPICategory.PROTOCOLS,
                "Average price impact for trades",
                "basis_points",
                target_range=(1, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "fee_revenue",
                KPICategory.PROTOCOLS,
                "AMM fee revenue",
                "usd/day",
                target_range=(1000, 10000000),
                higher_is_better=True,
            )
        )

    def _register_overall_kpis(self) -> None:
        """Register overall KPI definitions."""
        # Overall / telemetry KPIs
        self.register(
            KPIDefinition(
                "telemetry_coverage_ratio",
                KPICategory.OVERALL,
                "Share of ticks containing telemetry snapshots",
                "ratio",
                target_range=(0.9, 1.0),
                higher_is_better=True,
            )
        )
        self.register(
            KPIDefinition(
                "lp_pnl",
                KPICategory.PROTOCOLS,
                "Liquidity provider PnL",
                "percentage",
                target_range=(-10, 50),
                higher_is_better=True,
            )
        )

    def _register_protocol_lending_kpis(self) -> None:
        """Register lending protocol KPI definitions."""
        # Protocol KPIs - Lending
        self.register(
            KPIDefinition(
                "liq_frequency",
                KPICategory.PROTOCOLS,
                "Liquidation frequency",
                "liquidations/day",
                target_range=(0, 1000),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "bad_debt",
                KPICategory.PROTOCOLS,
                "Bad debt accumulation",
                "usd",
                target_range=(0, 1000000),
                higher_is_better=False,
            )
        )

    def _register_protocol_stablecoin_kpis(self) -> None:
        """Register stablecoin protocol KPI definitions."""
        # Protocol KPIs - Stablecoin
        self.register(
            KPIDefinition(
                "peg_error_bps",
                KPICategory.PROTOCOLS,
                "Stablecoin peg error",
                "basis_points",
                target_range=(0, 100),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "recovery_time",
                KPICategory.PROTOCOLS,
                "Peg recovery time after shock",
                "hours",
                target_range=(0, 24),
                higher_is_better=False,
            )
        )

    def _register_protocol_perps_kpis(self) -> None:
        """Register perps protocol KPI definitions."""
        # Protocol KPIs - Perps
        self.register(
            KPIDefinition(
                "funding_variance",
                KPICategory.PROTOCOLS,
                "Funding rate variance",
                "coefficient_of_variation",
                target_range=(0, 2),
                higher_is_better=False,
            )
        )
        self.register(
            KPIDefinition(
                "insurance_util",
                KPICategory.PROTOCOLS,
                "Insurance fund utilization",
                "percentage",
                target_range=(0, 50),
                higher_is_better=False,
            )
        )

    def _register_agent_kpis(self) -> None:
        """Register agent KPI definitions."""
        # Agent KPIs
        self.register(
            KPIDefinition(
                "searcher_profit",
                KPICategory.AGENTS,
                "Average searcher profit per opportunity",
                "eth",
                target_range=(0.01, 10),
                higher_is_better=True,
            )
        )
        self.register(
            KPIDefinition(
                "participation_rates",
                KPICategory.AGENTS,
                "Agent participation rates by class",
                "percentage",
                target_range=(70, 100),
                higher_is_better=True,
            )
        )
        self.register(
            KPIDefinition(
                "welfare_index",
                KPICategory.AGENTS,
                "Aggregate welfare index",
                "score",
                target_range=(0.7, 1.0),
                higher_is_better=True,
            )
        )

    def register(self, kpi: KPIDefinition):
        """Register a KPI definition."""
        self._kpis[kpi.name] = kpi

    def get(self, name: str) -> Optional[KPIDefinition]:
        """Get KPI definition by name."""
        return self._kpis.get(name)

    def list_by_category(self, category: KPICategory) -> List[KPIDefinition]:
        """List all KPIs in a category."""
        return [kpi for kpi in self._kpis.values() if kpi.category == category]

    def get_all(self) -> Dict[str, KPIDefinition]:
        """Get all KPI definitions."""
        return self._kpis.copy()


class KPICalculator:
    """Main KPI calculation engine."""

    def __init__(self):
        self.registry = KPIRegistry()

    def calculate_network_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate network-related KPIs."""
        kpis = {}

        if "message_delays" in telemetry:
            delays = telemetry["message_delays"]
            kpis["prop_delay_p50"] = np.percentile(delays, 50)
            kpis["prop_delay_p95"] = np.percentile(delays, 95)

        if "orphaned_blocks" in telemetry and "total_blocks" in telemetry:
            kpis["orphan_rate"] = telemetry["orphaned_blocks"] / max(
                telemetry["total_blocks"], 1
            )

        if "inclusion_times" in telemetry:
            times = telemetry["inclusion_times"]
            kpis["ttf_inclusion_p50"] = np.percentile(times, 50)
            kpis["ttf_inclusion_p95"] = np.percentile(times, 95)

        return kpis

    def calculate_mempool_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate mempool-related KPIs."""
        kpis = {}

        if "evictions_per_second" in telemetry:
            kpis["eviction_rate"] = telemetry["evictions_per_second"]

        if "replacements_per_second" in telemetry:
            kpis["replacement_rate"] = telemetry["replacements_per_second"]

        if "inclusion_latencies" in telemetry:
            latencies = telemetry["inclusion_latencies"]
            kpis["latency_cdf_quantiles"] = {
                "p25": np.percentile(latencies, 25),
                "p50": np.percentile(latencies, 50),
                "p75": np.percentile(latencies, 75),
                "p95": np.percentile(latencies, 95),
            }

        if "fees_paid" in telemetry and "fees_required" in telemetry:
            paid = np.array(telemetry["fees_paid"])
            required = np.array(telemetry["fees_required"])
            kpis["overpay_ratio"] = np.mean(paid / np.maximum(required, 1))

        return kpis

    def calculate_fee_market_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate fee market KPIs."""
        kpis = {}

        if "base_fees" in telemetry:
            base_fees = np.array(telemetry["base_fees"])
            if len(base_fees) > 1:
                changes = np.diff(base_fees) / np.maximum(base_fees[:-1], 1)
                kpis["base_fee_volatility"] = np.std(changes) / np.maximum(
                    np.mean(base_fees), 1
                )

        if "tips" in telemetry:
            tips = np.array(telemetry["tips"])
            kpis["tip_distribution_stats"] = {
                "mean": np.mean(tips),
                "median": np.median(tips),
                "std": np.std(tips),
                "p95": np.percentile(tips, 95),
            }

        if "block_revenues" in telemetry:
            kpis["revenue_per_block"] = np.mean(telemetry["block_revenues"])

        return kpis

    def calculate_mev_pbs_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate MEV/PBS KPIs."""
        kpis = {}

        if "mev_values" in telemetry:
            kpis["mev_captured"] = np.mean(telemetry["mev_values"])

        if "user_slippages" in telemetry:
            slippages = np.array(telemetry["user_slippages"])
            kpis["user_slippage"] = np.mean(
                slippages * 10000
            )  # Convert to basis points

        if "builder_market_shares" in telemetry:
            shares = np.array(list(telemetry["builder_market_shares"].values()))
            kpis["builder_concentration_herfindahl"] = np.sum(shares**2)

        if "bundle_rejects" in telemetry and "bundle_submissions" in telemetry:
            kpis["bundle_reject_rate"] = telemetry["bundle_rejects"] / max(
                telemetry["bundle_submissions"], 1
            )

        return kpis

    def calculate_consensus_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate consensus KPIs."""
        kpis = {}

        if "finality_times" in telemetry:
            times = telemetry["finality_times"]
            kpis["time_to_finality_p50"] = np.percentile(times, 50)
            kpis["time_to_finality_p95"] = np.percentile(times, 95)

        if "reorgs_per_hour" in telemetry:
            kpis["reorg_rate"] = telemetry["reorgs_per_hour"]

        if "missed_slots" in telemetry and "total_slots" in telemetry:
            kpis["missed_slots"] = (
                telemetry["missed_slots"] / max(telemetry["total_slots"], 1) * 100
            )

        return kpis

    def calculate_evm_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate EVM execution KPIs."""
        kpis = {}

        if "reverted_txs" in telemetry and "total_txs" in telemetry:
            kpis["revert_rate"] = (
                telemetry["reverted_txs"] / max(telemetry["total_txs"], 1) * 100
            )

        if "gas_usage" in telemetry:
            usage = np.array(telemetry["gas_usage"])
            kpis["gas_usage_hist"] = {
                "mean": np.mean(usage),
                "p50": np.percentile(usage, 50),
                "p95": np.percentile(usage, 95),
                "max": np.max(usage),
            }

        if "precompile_calls" in telemetry and "total_calls" in telemetry:
            kpis["precompile_call_share"] = (
                telemetry["precompile_calls"] / max(telemetry["total_calls"], 1) * 100
            )

        if "call_depths" in telemetry:
            depths = telemetry["call_depths"]
            kpis["external_call_depth_p95"] = np.percentile(depths, 95)

        return kpis

    def calculate_state_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate state management KPIs."""
        kpis = {}

        if "state_size_changes" in telemetry:
            changes = np.array(telemetry["state_size_changes"])
            kpis["state_growth_bytes"] = np.mean(changes)

        if "commit_latencies" in telemetry:
            latencies = telemetry["commit_latencies"]
            kpis["commit_latency"] = np.mean(latencies)

        if "hot_accesses" in telemetry and "cold_accesses" in telemetry:
            hot = telemetry["hot_accesses"]
            cold = max(telemetry["cold_accesses"], 1)
            kpis["hot_cold_access_ratio"] = hot / cold

        return kpis

    def calculate_da_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate data availability KPIs."""
        kpis = {}

        if "da_price_per_byte" in telemetry:
            kpis["da_price"] = np.mean(telemetry["da_price_per_byte"])

        if "da_backlog_blobs" in telemetry:
            kpis["da_backlog"] = telemetry["da_backlog_blobs"]

        if "da_posting_latencies" in telemetry:
            latencies = telemetry["da_posting_latencies"]
            kpis["post_latency"] = np.mean(latencies)

        return kpis

    def calculate_staking_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate staking and validator KPIs."""
        kpis = {}

        if "validators_entered" in telemetry and "validators_exited" in telemetry:
            churn = telemetry["validators_entered"] + telemetry["validators_exited"]
            kpis["churn_rate"] = churn

        if "validator_rewards" in telemetry:
            rewards = np.array(telemetry["validator_rewards"])
            if len(rewards) > 0:
                kpis["reward_variance"] = np.std(rewards) / np.maximum(
                    np.mean(rewards), 1e-10
                )

        if "stake_distribution" in telemetry:
            distribution = np.array(list(telemetry["stake_distribution"].values()))
            # Normalize to probabilities
            probs = distribution / np.sum(distribution)
            probs = probs[probs > 0]  # Remove zeros
            kpis["effective_stake_distribution_entropy"] = -np.sum(
                probs * np.log2(probs)
            )

        return kpis

    def calculate_oracles_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate oracle and keeper KPIs."""
        kpis = {}

        if "oracle_staleness_times" in telemetry:
            staleness = telemetry["oracle_staleness_times"]
            kpis["staleness_sec"] = np.mean(staleness)

        if "deviation_threshold_misses" in telemetry and "total_updates" in telemetry:
            misses = telemetry["deviation_threshold_misses"]
            total = max(telemetry["total_updates"], 1)
            kpis["deviation_misses"] = (misses / total) * 100

        if "oracle_accuracy_scores" in telemetry:
            scores = telemetry["oracle_accuracy_scores"]
            kpis["quality_score"] = np.mean(scores)

        return kpis

    def calculate_bridges_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate cross-chain bridge KPIs."""
        kpis = {}

        if "xchain_transfer_times" in telemetry:
            times = np.array(telemetry["xchain_transfer_times"])
            kpis["xchain_latency"] = np.mean(times / 60)  # Convert to minutes

        if "bridge_failures" in telemetry and "bridge_attempts" in telemetry:
            failures = telemetry["bridge_failures"]
            attempts = max(telemetry["bridge_attempts"], 1)
            kpis["failure_rate"] = (failures / attempts) * 100

        if "tvl_by_route" in telemetry:
            kpis["tvl_by_route"] = telemetry["tvl_by_route"]

        if "challenge_amounts" in telemetry:
            amounts = telemetry["challenge_amounts"]
            kpis["notional_at_risk"] = np.sum(amounts)

        return kpis

    def calculate_l2_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate L2 rollup KPIs."""
        kpis = {}

        if "l2_tx_latencies" in telemetry:
            latencies = telemetry["l2_tx_latencies"]
            kpis["e2e_latency"] = np.mean(latencies)

        if "l2_backlog_size" in telemetry:
            kpis["backlog_size"] = telemetry["l2_backlog_size"]

        if "proof_failures" in telemetry and "proof_attempts" in telemetry:
            failures = telemetry["proof_failures"]
            attempts = max(telemetry["proof_attempts"], 1)
            kpis["proof_failure_rate"] = (failures / attempts) * 100

        return kpis

    def calculate_agents_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate agent ecosystem KPIs."""
        kpis = {}

        if "searcher_profits" in telemetry:
            profits = telemetry["searcher_profits"]
            kpis["searcher_profit"] = np.mean(profits)

        if "agent_participation_by_class" in telemetry:
            participation = telemetry["agent_participation_by_class"]
            kpis["participation_rates"] = participation

        if "welfare_scores" in telemetry:
            scores = telemetry["welfare_scores"]
            kpis["welfare_index"] = np.mean(scores)

        return kpis

    def calculate_protocol_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, float]:
        """Calculate protocol-specific KPIs."""
        kpis = {}

        # AMM KPIs
        if "trade_slippages" in telemetry:
            slippages = np.array(telemetry["trade_slippages"])
            kpis["price_impact"] = np.mean(slippages * 10000)  # basis points

        if "amm_fees_collected" in telemetry:
            kpis["fee_revenue"] = np.sum(telemetry["amm_fees_collected"])

        if "lp_returns" in telemetry:
            returns = np.array(telemetry["lp_returns"])
            kpis["lp_pnl"] = np.mean(returns * 100)  # percentage

        # Lending KPIs
        if "liquidations_per_day" in telemetry:
            kpis["liq_frequency"] = telemetry["liquidations_per_day"]

        if "bad_debt_usd" in telemetry:
            kpis["bad_debt"] = telemetry["bad_debt_usd"]

        # Stablecoin KPIs
        if "peg_errors" in telemetry:
            errors = np.array(telemetry["peg_errors"])
            kpis["peg_error_bps"] = np.mean(np.abs(errors) * 10000)

        if "recovery_times" in telemetry:
            kpis["recovery_time"] = np.mean(telemetry["recovery_times"])

        # Perps KPIs
        if "funding_rates" in telemetry:
            rates = np.array(telemetry["funding_rates"])
            if len(rates) > 0:
                kpis["funding_variance"] = np.std(rates) / np.maximum(
                    np.mean(rates), 1e-10
                )

        if "insurance_fund_usage" in telemetry and "insurance_fund_total" in telemetry:
            usage = telemetry["insurance_fund_usage"]
            total = max(telemetry["insurance_fund_total"], 1)
            kpis["insurance_util"] = (usage / total) * 100

        return kpis

    def calculate_all_kpis(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate all KPIs from telemetry data."""
        all_kpis = {}

        # Calculate KPIs by category - ALL components per methodology
        calculators = [
            ("network", self.calculate_network_kpis),
            ("mempool", self.calculate_mempool_kpis),
            ("fee_market", self.calculate_fee_market_kpis),
            ("mev_pbs", self.calculate_mev_pbs_kpis),
            ("consensus", self.calculate_consensus_kpis),
            ("evm", self.calculate_evm_kpis),
            ("state", self.calculate_state_kpis),
            ("da", self.calculate_da_kpis),
            ("staking", self.calculate_staking_kpis),
            ("oracles", self.calculate_oracles_kpis),
            ("bridges", self.calculate_bridges_kpis),
            ("l2", self.calculate_l2_kpis),
            ("agents", self.calculate_agents_kpis),
            ("protocol", self.calculate_protocol_kpis),
        ]

        for category, calc_func in calculators:
            try:
                category_kpis = calc_func(telemetry)
                all_kpis.update(category_kpis)
            except Exception as e:
                print(f"Warning: Failed to calculate {category} KPIs: {e}")

        return all_kpis

    def validate_kpi_bounds(self, kpis: Dict[str, Any]) -> Dict[str, List[str]]:
        """Validate KPIs against their target ranges."""
        violations = defaultdict(list)

        for kpi_name, value in kpis.items():
            kpi_def = self.registry.get(kpi_name)
            if kpi_def and kpi_def.target_range:
                min_val, max_val = kpi_def.target_range
                if isinstance(value, (int, float)):
                    if value < min_val:
                        violations[kpi_name].append(
                            f"Below minimum: {value} < {min_val}"
                        )
                    elif value > max_val:
                        violations[kpi_name].append(
                            f"Above maximum: {value} > {max_val}"
                        )

        return dict(violations)


# Global calculator instance
DEFAULT_CALCULATOR = KPICalculator()
