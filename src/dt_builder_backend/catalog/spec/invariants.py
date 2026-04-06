"""
Invariants System - Comprehensive constraint enforcement for digital twin components.

This module provides invariant checking across all blockchain digital twin components
to ensure system integrity, safety, and realistic behavior bounds.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import numpy as np


class InvariantLevel(str, Enum):
    """Severity levels for invariant violations."""

    CRITICAL = "critical"  # System-breaking violations
    ERROR = "error"  # Serious violations that invalidate results
    WARNING = "warning"  # Suspicious but potentially valid conditions
    INFO = "info"  # Informational checks


class InvariantScope(str, Enum):
    """Scope of invariant application."""

    COMPONENT = "component"  # Single component invariant
    CROSS_COMPONENT = "cross_component"  # Multi-component invariant
    TEMPORAL = "temporal"  # Time-series invariant
    GLOBAL = "global"  # System-wide invariant


@dataclass
class InvariantViolation:
    """Represents an invariant violation."""

    invariant_name: str
    level: InvariantLevel
    scope: InvariantScope
    message: str
    component: Optional[str] = None
    timestamp: Optional[float] = None
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class InvariantDefinition:
    """Definition of an invariant check."""

    name: str
    level: InvariantLevel
    scope: InvariantScope
    description: str
    check_function: Callable[[Dict[str, Any]], Optional["InvariantViolation"]]
    components: List[str] = field(default_factory=list)
    enabled: bool = True


class InvariantChecker:
    """
    Comprehensive invariant checking system for blockchain digital twins.

    Enforces safety properties, bounds checking, conservation laws,
    and cross-component consistency requirements.
    """

    def __init__(self) -> None:
        self.invariants: Dict[str, InvariantDefinition] = {}
        self.violation_history: List[InvariantViolation] = []
        self.logger = logging.getLogger(__name__)
        self._register_all_invariants()

    def _register_all_invariants(self) -> None:
        """Register all invariant definitions."""
        # Core system invariants
        self._register_core_invariants()

        # Component-specific invariants
        self._register_mempool_invariants()
        self._register_fee_market_invariants()
        self._register_mev_pbs_invariants()
        self._register_consensus_invariants()
        self._register_evm_invariants()
        self._register_state_invariants()
        self._register_staking_invariants()
        self._register_oracle_invariants()
        self._register_bridge_invariants()
        self._register_l2_invariants()
        self._register_protocol_invariants()
        self._register_coverage_floor_invariants()

        # Cross-component invariants
        self._register_cross_component_invariants()

    def _register_core_invariants(self) -> None:
        """Register core system invariants."""

        def check_supply_conservation(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify total token supply is conserved."""
            if "token_supplies" not in state:
                return None

            supplies = state["token_supplies"]
            total_supply = sum(supplies.values())
            expected_supply = state.get("expected_total_supply", total_supply)

            if abs(total_supply - expected_supply) > 1e-6:  # Allow for rounding errors
                return InvariantViolation(
                    "supply_conservation",
                    InvariantLevel.CRITICAL,
                    InvariantScope.GLOBAL,
                    f"Supply conservation violated: {total_supply} != {expected_supply}",
                    details={"actual": total_supply, "expected": expected_supply},
                )
            return None

        def check_non_negative_balances(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify all balances are non-negative."""
            if "account_balances" not in state:
                return None

            balances = state["account_balances"]
            negative_accounts = [
                addr for addr, balance in balances.items() if balance < 0
            ]

            if negative_accounts:
                return InvariantViolation(
                    "non_negative_balances",
                    InvariantLevel.CRITICAL,
                    InvariantScope.GLOBAL,
                    f"Negative balances detected: {negative_accounts[:5]}",
                    details={"negative_accounts": negative_accounts[:10]},
                )
            return None

        def check_numerical_stability(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Check for numerical instability indicators."""
            numeric_fields = ["prices", "reserves", "balances", "fees"]

            for field in numeric_fields:
                if field in state:
                    values = np.array(
                        list(state[field].values())
                        if isinstance(state[field], dict)
                        else state[field]
                    )
                    if len(values) > 0:
                        if np.any(np.isnan(values)) or np.any(np.isinf(values)):
                            return InvariantViolation(
                                "numerical_stability",
                                InvariantLevel.ERROR,
                                InvariantScope.GLOBAL,
                                f"NaN or Inf detected in {field}",
                                details={
                                    "field": field,
                                    "nan_count": np.sum(np.isnan(values)),
                                    "inf_count": np.sum(np.isinf(values)),
                                },
                            )
            return None

        self.register(
            InvariantDefinition(
                "supply_conservation",
                InvariantLevel.CRITICAL,
                InvariantScope.GLOBAL,
                "Total token supply must be conserved",
                check_supply_conservation,
            )
        )
        self.register(
            InvariantDefinition(
                "non_negative_balances",
                InvariantLevel.CRITICAL,
                InvariantScope.GLOBAL,
                "All account balances must be non-negative",
                check_non_negative_balances,
            )
        )
        self.register(
            InvariantDefinition(
                "numerical_stability",
                InvariantLevel.ERROR,
                InvariantScope.GLOBAL,
                "Numerical values must be stable (no NaN/Inf)",
                check_numerical_stability,
            )
        )

    def _register_mempool_invariants(self) -> None:
        """Register mempool-specific invariants."""

        def check_pool_size_bounds(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify mempool size is within bounds."""
            if "mempool" not in state:
                return None

            mempool = state["mempool"]
            current_size = mempool.get("size", 0)
            max_size = mempool.get("max_size", float("inf"))

            if current_size > max_size:
                return InvariantViolation(
                    "pool_size_bounds",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Mempool size exceeded: {current_size} > {max_size}",
                    component="mempool",
                    details={"current_size": current_size, "max_size": max_size},
                )
            return None

        def check_replacement_rule_compliance(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify transaction replacement follows rules."""
            if "mempool" not in state or "replacement_events" not in state["mempool"]:
                return None

            events = state["mempool"]["replacement_events"]
            bump_threshold = state["mempool"].get("price_bump_percent", 25) / 100

            violations = []
            for event in events:
                old_price = event.get("old_price", 0)
                new_price = event.get("new_price", 0)

                if new_price <= old_price * (1 + bump_threshold):
                    violations.append(event.get("tx_hash", "unknown"))

            if violations:
                return InvariantViolation(
                    "replacement_rule_compliance",
                    InvariantLevel.WARNING,
                    InvariantScope.COMPONENT,
                    f"Replacement rule violations: {len(violations)} transactions",
                    component="mempool",
                    details={
                        "violation_count": len(violations),
                        "sample_hashes": violations[:5],
                    },
                )
            return None

        self.register(
            InvariantDefinition(
                "pool_size_bounds",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Mempool size must not exceed maximum",
                check_pool_size_bounds,
                ["mempool"],
            )
        )
        self.register(
            InvariantDefinition(
                "replacement_rule_compliance",
                InvariantLevel.WARNING,
                InvariantScope.COMPONENT,
                "Transaction replacements must follow pricing rules",
                check_replacement_rule_compliance,
                ["mempool"],
            )
        )

    def _register_fee_market_invariants(self) -> None:
        """Register fee market invariants."""

        def check_fee_bounds(state: Dict[str, Any]) -> Optional[InvariantViolation]:
            """Verify fees are within reasonable bounds."""
            if "fee_market" not in state:
                return None

            fee_market = state["fee_market"]
            base_fee = fee_market.get("base_fee", 0)

            # Check for extremely high or low base fees
            if base_fee > 1000e9:  # 1000 gwei
                return InvariantViolation(
                    "fee_bounds",
                    InvariantLevel.WARNING,
                    InvariantScope.COMPONENT,
                    f"Base fee extremely high: {base_fee / 1e9:.2f} gwei",
                    component="fee_market",
                    details={"base_fee_gwei": base_fee / 1e9},
                )
            elif base_fee < 0:
                return InvariantViolation(
                    "fee_bounds",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Negative base fee: {base_fee}",
                    component="fee_market",
                    details={"base_fee": base_fee},
                )
            return None

        def check_inclusion_policy_consistency(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify inclusion policy is consistently applied."""
            if (
                "fee_market" not in state
                or "recent_inclusions" not in state["fee_market"]
            ):
                return None

            inclusions = state["fee_market"]["recent_inclusions"]
            base_fee = state["fee_market"].get("base_fee", 0)

            violations = []
            for tx in inclusions:
                fee_cap = tx.get("fee_cap", 0)
                if fee_cap < base_fee:
                    violations.append(tx.get("hash", "unknown"))

            if violations:
                return InvariantViolation(
                    "inclusion_policy_consistency",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Transactions included with insufficient fee: {len(violations)}",
                    component="fee_market",
                    details={"violation_count": len(violations), "base_fee": base_fee},
                )
            return None

        self.register(
            InvariantDefinition(
                "fee_bounds",
                InvariantLevel.WARNING,
                InvariantScope.COMPONENT,
                "Fees must be within reasonable bounds",
                check_fee_bounds,
                ["fee_market"],
            )
        )
        self.register(
            InvariantDefinition(
                "inclusion_policy_consistency",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Inclusion policy must be consistently applied",
                check_inclusion_policy_consistency,
                ["fee_market"],
            )
        )

    def _register_consensus_invariants(self) -> None:
        """Register consensus-specific invariants."""

        def check_finality_rules_respected(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify finality rules are respected."""
            if "consensus" not in state:
                return None

            consensus = state["consensus"]
            finalized_head = consensus.get("finalized_head")
            current_head = consensus.get("current_head")

            if finalized_head and current_head:
                # Finalized head should not be ahead of current head
                if finalized_head.get("number", 0) > current_head.get("number", 0):
                    return InvariantViolation(
                        "finality_rules_respected",
                        InvariantLevel.CRITICAL,
                        InvariantScope.COMPONENT,
                        "Finalized head ahead of current head",
                        component="consensus",
                        details={
                            "finalized_number": finalized_head.get("number"),
                            "current_number": current_head.get("number"),
                        },
                    )
            return None

        def check_fork_choice_sane(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify fork choice follows weight rules."""
            if "consensus" not in state or "fork_choice" not in state["consensus"]:
                return None

            fork_choice = state["consensus"]["fork_choice"]
            blocks = fork_choice.get("blocks", {})
            head = fork_choice.get("head")

            if not head or head not in blocks:
                return InvariantViolation(
                    "fork_choice_sane",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "Fork choice head not in known blocks",
                    component="consensus",
                    details={"head": head, "known_blocks": list(blocks.keys())[:10]},
                )

            # Check that head has maximum weight among competing blocks at same height
            head_block = blocks[head]
            head_height = head_block.get("height", 0)
            head_weight = head_block.get("weight", 0)

            for block_hash, block in blocks.items():
                if (
                    block.get("height", 0) == head_height
                    and block.get("weight", 0) > head_weight
                ):
                    return InvariantViolation(
                        "fork_choice_sane",
                        InvariantLevel.WARNING,
                        InvariantScope.COMPONENT,
                        f"Head {head} may not have maximum weight at height {head_height}",
                        component="consensus",
                        details={
                            "head_weight": head_weight,
                            "competing_weight": block.get("weight", 0),
                            "height": head_height,
                        },
                    )
            return None

        self.register(
            InvariantDefinition(
                "finality_rules_respected",
                InvariantLevel.CRITICAL,
                InvariantScope.COMPONENT,
                "Finality rules must be respected",
                check_finality_rules_respected,
                ["consensus"],
            )
        )
        self.register(
            InvariantDefinition(
                "fork_choice_sane",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Fork choice must follow weight rules",
                check_fork_choice_sane,
                ["consensus"],
            )
        )

    def _register_protocol_invariants(self) -> None:
        """Register protocol-specific invariants."""

        def check_amm_conservation(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify AMM pool invariants are maintained."""
            if "protocols" not in state or "amm" not in state["protocols"]:
                return None

            amm = state["protocols"]["amm"]
            pools = amm.get("pools", {})

            for pool_id, pool in pools.items():
                if pool.get("curve_type") == "constant_product":
                    reserve0 = pool.get("reserve0", 0)
                    reserve1 = pool.get("reserve1", 0)
                    k_current = reserve0 * reserve1
                    k_expected = pool.get("k", k_current)

                    # Allow small deviations for fees
                    tolerance = 1e-6
                    if abs(k_current - k_expected) / max(k_expected, 1) > tolerance:
                        return InvariantViolation(
                            "amm_conservation",
                            InvariantLevel.ERROR,
                            InvariantScope.COMPONENT,
                            f"AMM invariant violated in pool {pool_id}",
                            component="protocols",
                            details={
                                "pool_id": pool_id,
                                "k_current": k_current,
                                "k_expected": k_expected,
                                "relative_error": abs(k_current - k_expected)
                                / max(k_expected, 1),
                            },
                        )
            return None

        def check_lending_solvency(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify lending protocol solvency constraints."""
            if "protocols" not in state or "lending" not in state["protocols"]:
                return None

            lending = state["protocols"]["lending"]
            markets = lending.get("markets", {})

            for market_id, market in markets.items():
                utilization = market.get("utilization", 0)
                ltv = market.get("ltv", 1.0)

                if utilization > ltv:
                    return InvariantViolation(
                        "lending_solvency",
                        InvariantLevel.CRITICAL,
                        InvariantScope.COMPONENT,
                        f"Utilization exceeds LTV in market {market_id}",
                        component="protocols",
                        details={
                            "market_id": market_id,
                            "utilization": utilization,
                            "ltv": ltv,
                        },
                    )
            return None

        def check_stablecoin_collateralization(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify stablecoin collateralization requirements."""
            if "protocols" not in state or "stablecoin" not in state["protocols"]:
                return None

            stablecoin = state["protocols"]["stablecoin"]
            total_supply = stablecoin.get("total_supply", 0)
            collateral_value = stablecoin.get("collateral_value", 0)
            min_ratio = stablecoin.get("min_collateral_ratio", 1.5)

            if total_supply > 0:
                current_ratio = collateral_value / total_supply
                if current_ratio < min_ratio:
                    return InvariantViolation(
                        "stablecoin_collateralization",
                        InvariantLevel.CRITICAL,
                        InvariantScope.COMPONENT,
                        f"Stablecoin undercollateralized: {current_ratio:.3f} < {min_ratio}",
                        component="protocols",
                        details={
                            "current_ratio": current_ratio,
                            "min_ratio": min_ratio,
                            "total_supply": total_supply,
                            "collateral_value": collateral_value,
                        },
                    )
            return None

        self.register(
            InvariantDefinition(
                "amm_conservation",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "AMM pool invariants must be maintained",
                check_amm_conservation,
                ["protocols"],
            )
        )
        self.register(
            InvariantDefinition(
                "lending_solvency",
                InvariantLevel.CRITICAL,
                InvariantScope.COMPONENT,
                "Lending utilization must not exceed LTV",
                check_lending_solvency,
                ["protocols"],
            )
        )
        self.register(
            InvariantDefinition(
                "stablecoin_collateralization",
                InvariantLevel.CRITICAL,
                InvariantScope.COMPONENT,
                "Stablecoin must maintain minimum collateralization",
                check_stablecoin_collateralization,
                ["protocols"],
            )
        )

    def _register_evm_invariants(self) -> None:
        """Register EVM execution invariants."""

        def check_state_deltas_reversible(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify state deltas can be applied and reverted."""
            if "evm" not in state or "recent_deltas" not in state["evm"]:
                return None

            # This is a simplified check - in practice would verify actual reversibility
            recent_deltas = state["evm"]["recent_deltas"]
            for delta in recent_deltas:
                if "revert_info" not in delta:
                    return InvariantViolation(
                        "state_deltas_reversible",
                        InvariantLevel.WARNING,
                        InvariantScope.COMPONENT,
                        "State delta missing revert information",
                        component="evm",
                        details={"delta_id": delta.get("id", "unknown")},
                    )
            return None

        self.register(
            InvariantDefinition(
                "state_deltas_reversible",
                InvariantLevel.WARNING,
                InvariantScope.COMPONENT,
                "State deltas must be reversible",
                check_state_deltas_reversible,
                ["evm"],
            )
        )

    def _register_cross_component_invariants(self) -> None:
        """Register cross-component invariants."""

        def check_fee_market_mempool_consistency(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify fee market and mempool are consistent."""
            if "fee_market" not in state or "mempool" not in state:
                return None

            base_fee = state["fee_market"].get("base_fee", 0)
            mempool_txs = state["mempool"].get("transactions", [])

            # Check that mempool doesn't contain transactions with insufficient fees
            low_fee_count = 0
            for tx in mempool_txs:
                if tx.get("fee_cap", 0) < base_fee:
                    low_fee_count += 1

            if low_fee_count > len(mempool_txs) * 0.1:  # More than 10% with low fees
                return InvariantViolation(
                    "fee_market_mempool_consistency",
                    InvariantLevel.WARNING,
                    InvariantScope.CROSS_COMPONENT,
                    f"Many mempool transactions have insufficient fees: {low_fee_count}/{len(mempool_txs)}",
                    details={
                        "low_fee_count": low_fee_count,
                        "total_count": len(mempool_txs),
                        "base_fee": base_fee,
                    },
                )
            return None

        self.register(
            InvariantDefinition(
                "fee_market_mempool_consistency",
                InvariantLevel.WARNING,
                InvariantScope.CROSS_COMPONENT,
                "Fee market and mempool must be consistent",
                check_fee_market_mempool_consistency,
                ["fee_market", "mempool"],
            )
        )

    # Placeholder methods for other components
    def _register_mev_pbs_invariants(self) -> None:
        """Register MEV/PBS invariants."""

        def check_bundle_conflict_free(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify bundles are conflict-free."""
            if "mev_pbs" not in state or "bundles" not in state["mev_pbs"]:
                return None

            bundles = state["mev_pbs"]["bundles"]
            conflicts = []

            # Check for address conflicts between bundles
            for i, bundle1 in enumerate(bundles):
                for j, bundle2 in enumerate(bundles[i + 1 :], i + 1):
                    bundle1_addresses = set(
                        tx.get("from", "") for tx in bundle1.get("transactions", [])
                    )
                    bundle2_addresses = set(
                        tx.get("from", "") for tx in bundle2.get("transactions", [])
                    )

                    if bundle1_addresses & bundle2_addresses:
                        conflicts.append(f"bundles_{i}_{j}")

            if conflicts:
                return InvariantViolation(
                    "bundle_conflict_free",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Bundle conflicts detected: {len(conflicts)} pairs",
                    component="mev_pbs",
                    details={"conflicts": conflicts[:5]},
                )
            return None

        def check_gas_limit_respected(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify gas limits are respected in block building."""
            if "mev_pbs" not in state or "proposed_block" not in state["mev_pbs"]:
                return None

            proposed_block = state["mev_pbs"]["proposed_block"]
            total_gas = proposed_block.get("total_gas_used", 0)
            gas_limit = proposed_block.get("gas_limit", 30000000)

            if total_gas > gas_limit:
                return InvariantViolation(
                    "gas_limit_respected",
                    InvariantLevel.CRITICAL,
                    InvariantScope.COMPONENT,
                    f"Gas limit exceeded: {total_gas} > {gas_limit}",
                    component="mev_pbs",
                    details={"gas_used": total_gas, "gas_limit": gas_limit},
                )
            return None

        self.register(
            InvariantDefinition(
                "bundle_conflict_free",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Bundles must be conflict-free",
                check_bundle_conflict_free,
                ["mev_pbs"],
            )
        )
        self.register(
            InvariantDefinition(
                "gas_limit_respected",
                InvariantLevel.CRITICAL,
                InvariantScope.COMPONENT,
                "Gas limit must be respected",
                check_gas_limit_respected,
                ["mev_pbs"],
            )
        )

    def _register_state_invariants(self) -> None:
        """Register state management invariants."""

        def check_no_negative_balances(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify no account has negative balance."""
            if "state" not in state or "account_balances" not in state["state"]:
                return None

            balances = state["state"]["account_balances"]
            negative_accounts = [
                addr for addr, balance in balances.items() if balance < 0
            ]

            if negative_accounts:
                return InvariantViolation(
                    "no_negative_balances",
                    InvariantLevel.CRITICAL,
                    InvariantScope.COMPONENT,
                    f"Negative balances detected: {len(negative_accounts)} accounts",
                    component="state",
                    details={"negative_accounts": negative_accounts[:10]},
                )
            return None

        def check_nonce_monotonicity(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify nonces are monotonically increasing."""
            if "state" not in state or "nonce_updates" not in state["state"]:
                return None

            nonce_updates = state["state"]["nonce_updates"]
            violations = []

            for addr, update_history in nonce_updates.items():
                if len(update_history) < 2:
                    continue

                for i in range(1, len(update_history)):
                    prev_nonce = update_history[i - 1].get("nonce", 0)
                    curr_nonce = update_history[i].get("nonce", 0)

                    if curr_nonce <= prev_nonce:
                        violations.append(f"{addr}:{prev_nonce}->{curr_nonce}")

            if violations:
                return InvariantViolation(
                    "nonce_monotonicity",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Nonce monotonicity violations: {len(violations)}",
                    component="state",
                    details={"violations": violations[:5]},
                )
            return None

        self.register(
            InvariantDefinition(
                "no_negative_balances",
                InvariantLevel.CRITICAL,
                InvariantScope.COMPONENT,
                "Account balances must be non-negative",
                check_no_negative_balances,
                ["state"],
            )
        )
        self.register(
            InvariantDefinition(
                "nonce_monotonicity",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Nonces must be monotonically increasing",
                check_nonce_monotonicity,
                ["state"],
            )
        )

    def _register_staking_invariants(self) -> None:
        """Register staking and validator invariants."""

        def check_balances_nonnegative(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify validator balances are non-negative."""
            if "staking" not in state or "validator_balances" not in state["staking"]:
                return None

            balances = state["staking"]["validator_balances"]
            negative_validators = [
                vid for vid, balance in balances.items() if balance < 0
            ]

            if negative_validators:
                return InvariantViolation(
                    "balances_nonnegative",
                    InvariantLevel.CRITICAL,
                    InvariantScope.COMPONENT,
                    f"Negative validator balances: {len(negative_validators)} validators",
                    component="staking",
                    details={"negative_validators": negative_validators[:10]},
                )
            return None

        def check_slash_fraction_bounds(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify slashing fractions are within bounds."""
            if "staking" not in state or "slash_events" not in state["staking"]:
                return None

            slash_events = state["staking"]["slash_events"]
            violations = []

            for event in slash_events:
                slash_fraction = event.get("slash_fraction", 0)
                if slash_fraction < 0 or slash_fraction > 1.0:
                    violations.append(
                        f"validator_{event.get('validator_id')}:{slash_fraction}"
                    )

            if violations:
                return InvariantViolation(
                    "slash_fraction_bounds",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Invalid slash fractions: {len(violations)} events",
                    component="staking",
                    details={"violations": violations[:5]},
                )
            return None

        self.register(
            InvariantDefinition(
                "balances_nonnegative",
                InvariantLevel.CRITICAL,
                InvariantScope.COMPONENT,
                "Validator balances must be non-negative",
                check_balances_nonnegative,
                ["staking"],
            )
        )
        self.register(
            InvariantDefinition(
                "slash_fraction_bounds",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Slash fractions must be between 0 and 1",
                check_slash_fraction_bounds,
                ["staking"],
            )
        )

    def _register_oracle_invariants(self) -> None:
        """Register oracle and keeper invariants."""

        def check_quorum_satisfied(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify oracle quorum requirements are satisfied."""
            if "oracles" not in state or "price_updates" not in state["oracles"]:
                return None

            price_updates = state["oracles"]["price_updates"]
            min_sources = state["oracles"].get("min_sources", 5)
            violations = []

            for asset, update in price_updates.items():
                sources_count = len(update.get("sources", []))
                if sources_count < min_sources:
                    violations.append(f"{asset}:{sources_count}/{min_sources}")

            if violations:
                return InvariantViolation(
                    "quorum_satisfied",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Quorum not satisfied: {len(violations)} assets",
                    component="oracles",
                    details={"violations": violations[:5]},
                )
            return None

        def check_thresholds_respected(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify deviation and heartbeat thresholds are respected."""
            if "oracles" not in state or "threshold_events" not in state["oracles"]:
                return None

            threshold_events = state["oracles"]["threshold_events"]
            violations = []

            for event in threshold_events:
                deviation = event.get("price_deviation", 0)
                threshold = event.get("deviation_threshold", 0.005)  # 0.5%

                if deviation > threshold and not event.get("update_triggered", False):
                    violations.append(
                        f"asset_{event.get('asset')}:{deviation:.4f}>{threshold:.4f}"
                    )

            if violations:
                return InvariantViolation(
                    "thresholds_respected",
                    InvariantLevel.WARNING,
                    InvariantScope.COMPONENT,
                    f"Deviation thresholds not respected: {len(violations)} events",
                    component="oracles",
                    details={"violations": violations[:5]},
                )
            return None

        self.register(
            InvariantDefinition(
                "quorum_satisfied",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Oracle quorum requirements must be satisfied",
                check_quorum_satisfied,
                ["oracles"],
            )
        )
        self.register(
            InvariantDefinition(
                "thresholds_respected",
                InvariantLevel.WARNING,
                InvariantScope.COMPONENT,
                "Deviation and heartbeat thresholds must be respected",
                check_thresholds_respected,
                ["oracles"],
            )
        )

    def _register_bridge_invariants(self) -> None:
        """Register cross-chain bridge invariants."""

        def check_proof_verifies_or_rejects(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify proofs are properly verified or rejected."""
            if "bridges" not in state or "proof_verifications" not in state["bridges"]:
                return None

            verifications = state["bridges"]["proof_verifications"]
            invalid_proofs = []

            for proof_id, verification in verifications.items():
                status = verification.get("status")
                if status not in ["verified", "rejected", "pending"]:
                    invalid_proofs.append(f"{proof_id}:{status}")

                # Check that verified proofs have valid signatures
                if status == "verified" and not verification.get(
                    "signature_valid", False
                ):
                    invalid_proofs.append(f"{proof_id}:invalid_signature")

            if invalid_proofs:
                return InvariantViolation(
                    "proof_verifies_or_rejects",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Invalid proof verifications: {len(invalid_proofs)}",
                    component="bridges",
                    details={"invalid_proofs": invalid_proofs[:5]},
                )
            return None

        def check_rollback_consistency(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify rollback actions maintain consistency."""
            if "bridges" not in state or "rollback_events" not in state["bridges"]:
                return None

            rollback_events = state["bridges"]["rollback_events"]
            inconsistencies = []

            for event in rollback_events:
                source_reorg_depth = event.get("source_reorg_depth", 0)
                affected_transfers = event.get("affected_transfers", [])
                rollback_actions = event.get("rollback_actions", [])

                # Check that all affected transfers have corresponding rollback actions
                for transfer in affected_transfers:
                    transfer_id = transfer.get("id")
                    has_action = any(
                        action.get("transfer_id") == transfer_id
                        for action in rollback_actions
                    )
                    if not has_action:
                        inconsistencies.append(f"missing_action:{transfer_id}")

            if inconsistencies:
                return InvariantViolation(
                    "rollback_consistency",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Rollback inconsistencies: {len(inconsistencies)}",
                    component="bridges",
                    details={"inconsistencies": inconsistencies[:5]},
                )
            return None

        self.register(
            InvariantDefinition(
                "proof_verifies_or_rejects",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Proofs must be properly verified or rejected",
                check_proof_verifies_or_rejects,
                ["bridges"],
            )
        )
        self.register(
            InvariantDefinition(
                "rollback_consistency",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Rollback actions must maintain consistency",
                check_rollback_consistency,
                ["bridges"],
            )
        )

    def _register_l2_invariants(self) -> None:
        """Register L2 rollup invariants."""

        def check_challenge_window_respected(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify challenge windows are properly respected."""
            if "l2" not in state or "finalization_events" not in state["l2"]:
                return None

            finalization_events = state["l2"]["finalization_events"]
            violations = []

            for event in finalization_events:
                batch_timestamp = event.get("batch_timestamp", 0)
                finalization_timestamp = event.get("finalization_timestamp", 0)
                challenge_window = event.get(
                    "challenge_window_sec", 604800
                )  # 7 days default

                time_elapsed = finalization_timestamp - batch_timestamp
                if time_elapsed < challenge_window:
                    violations.append(
                        f"batch_{event.get('batch_id')}:{time_elapsed}<{challenge_window}"
                    )

            if violations:
                return InvariantViolation(
                    "challenge_window_respected",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"Challenge window violations: {len(violations)} batches",
                    component="l2",
                    details={"violations": violations[:5]},
                )
            return None

        def check_posting_within_limits(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            """Verify DA posting is within limits."""
            if "l2" not in state or "da_posts" not in state["l2"]:
                return None

            da_posts = state["l2"]["da_posts"]
            max_blobs_per_block = state["l2"].get("max_blobs_per_block", 6)
            violations = []

            for block_id, posts in da_posts.items():
                blob_count = len(posts.get("blobs", []))
                if blob_count > max_blobs_per_block:
                    violations.append(
                        f"block_{block_id}:{blob_count}>{max_blobs_per_block}"
                    )

            if violations:
                return InvariantViolation(
                    "posting_within_limits",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    f"DA posting limit violations: {len(violations)} blocks",
                    component="l2",
                    details={"violations": violations[:5]},
                )
            return None

        self.register(
            InvariantDefinition(
                "challenge_window_respected",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Challenge windows must be respected",
                check_challenge_window_respected,
                ["l2"],
            )
        )
        self.register(
            InvariantDefinition(
                "posting_within_limits",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "DA posting must be within limits",
                check_posting_within_limits,
                ["l2", "da"],
            )
        )

    def _register_coverage_floor_invariants(self) -> None:
        """Register lightweight invariants for coverage floor components."""

        def check_network_latency_non_negative(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            latency = state.get("network_latency_ms")
            if latency is None and isinstance(state.get("network"), dict):
                latency = state["network"].get("latency_ms")
            if latency is not None and float(latency) < 0:
                return InvariantViolation(
                    "network_latency_non_negative",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "Network latency must be non-negative",
                    component="network",
                )
            return None

        def check_agents_demand_non_negative(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            demand = state.get("tx_demand")
            if demand is None and isinstance(state.get("agents"), dict):
                demand = state["agents"].get("tx_demand")
            if demand is not None and int(demand) < 0:
                return InvariantViolation(
                    "agents_demand_non_negative",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "Agent transaction demand must be non-negative",
                    component="agents",
                )
            return None

        def check_mining_hash_rate_non_negative(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            hash_rate = state.get("pow_hash_rate")
            if hash_rate is None and isinstance(state.get("mining"), dict):
                hash_rate = state["mining"].get("hash_rate")
            if hash_rate is not None and float(hash_rate) < 0:
                return InvariantViolation(
                    "mining_hash_rate_non_negative",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "Mining hash rate must be non-negative",
                    component="mining",
                )
            return None

        def check_program_failure_non_negative(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            failures = state.get("program_failures")
            if failures is None and isinstance(state.get("programs"), dict):
                failures = state["programs"].get("failures")
            if failures is not None and int(failures) < 0:
                return InvariantViolation(
                    "program_failure_non_negative",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "Program failures must be non-negative",
                    component="programs",
                )
            return None

        def check_ibc_failure_bounds(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            failures = state.get("ibc_failures")
            messages = state.get("ibc_messages_sent")
            if failures is None and isinstance(state.get("ibc"), dict):
                failures = state["ibc"].get("failures")
                messages = state["ibc"].get("messages", messages)
            if failures is not None and int(failures) < 0:
                return InvariantViolation(
                    "ibc_failure_bounds",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "IBC failures must be non-negative",
                    component="ibc",
                )
            if (
                failures is not None
                and messages is not None
                and int(failures) > int(messages)
            ):
                return InvariantViolation(
                    "ibc_failure_bounds",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "IBC failures cannot exceed sent messages",
                    component="ibc",
                )
            return None

        def check_governance_participation_bounds(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            participation = state.get("governance_participation")
            if participation is None and isinstance(state.get("governance"), dict):
                participation = state["governance"].get("participation")
            if participation is None:
                return None
            value = float(participation)
            if value > 1.0:
                value = value / 100.0
            if value < 0.0 or value > 1.0:
                return InvariantViolation(
                    "governance_participation_bounds",
                    InvariantLevel.ERROR,
                    InvariantScope.COMPONENT,
                    "Governance participation must be within [0, 1]",
                    component="governance",
                )
            return None

        def check_telemetry_ticks_monotonic(
            state: Dict[str, Any],
        ) -> Optional[InvariantViolation]:
            telemetry = state.get("tick_telemetry")
            if not isinstance(telemetry, list) or not telemetry:
                return None
            ticks = [
                int(item.get("tick", idx))
                for idx, item in enumerate(telemetry)
                if isinstance(item, dict)
            ]
            if any(current < previous for previous, current in zip(ticks, ticks[1:])):
                return InvariantViolation(
                    "telemetry_ticks_monotonic",
                    InvariantLevel.WARNING,
                    InvariantScope.TEMPORAL,
                    "Telemetry ticks must be monotonic",
                    component="telemetry",
                )
            return None

        self.register(
            InvariantDefinition(
                "network_latency_non_negative",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Network latency must remain non-negative",
                check_network_latency_non_negative,
                ["network"],
            )
        )
        self.register(
            InvariantDefinition(
                "agents_demand_non_negative",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Agent demand must remain non-negative",
                check_agents_demand_non_negative,
                ["agents"],
            )
        )
        self.register(
            InvariantDefinition(
                "mining_hash_rate_non_negative",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Mining hash rate must remain non-negative",
                check_mining_hash_rate_non_negative,
                ["mining"],
            )
        )
        self.register(
            InvariantDefinition(
                "program_failure_non_negative",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Program failures must remain non-negative",
                check_program_failure_non_negative,
                ["programs"],
            )
        )
        self.register(
            InvariantDefinition(
                "ibc_failure_bounds",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "IBC failures must be bounded by message volume",
                check_ibc_failure_bounds,
                ["ibc"],
            )
        )
        self.register(
            InvariantDefinition(
                "governance_participation_bounds",
                InvariantLevel.ERROR,
                InvariantScope.COMPONENT,
                "Governance participation must remain bounded",
                check_governance_participation_bounds,
                ["governance"],
            )
        )
        self.register(
            InvariantDefinition(
                "telemetry_ticks_monotonic",
                InvariantLevel.WARNING,
                InvariantScope.TEMPORAL,
                "Telemetry tick index must be monotonic",
                check_telemetry_ticks_monotonic,
                ["telemetry"],
            )
        )

    def register(self, invariant: InvariantDefinition) -> None:
        """Register an invariant definition."""
        self.invariants[invariant.name] = invariant

    def check_all(
        self, state: Dict[str, Any], timestamp: Optional[float] = None
    ) -> List[InvariantViolation]:
        """Check all enabled invariants against current state."""
        violations = []

        for invariant_name, invariant in self.invariants.items():
            if not invariant.enabled:
                continue

            try:
                violation = invariant.check_function(state)
                if violation:
                    violation.timestamp = timestamp
                    violations.append(violation)
                    self.violation_history.append(violation)

                    # Log based on severity
                    if violation.level == InvariantLevel.CRITICAL:
                        self.logger.critical(
                            f"CRITICAL INVARIANT VIOLATION: {violation.message}"
                        )
                    elif violation.level == InvariantLevel.ERROR:
                        self.logger.error(f"Invariant violation: {violation.message}")
                    elif violation.level == InvariantLevel.WARNING:
                        self.logger.warning(f"Invariant warning: {violation.message}")

            except Exception as e:
                self.logger.error(f"Error checking invariant {invariant_name}: {e}")

        return violations

    def check_component(
        self, component: str, state: Dict[str, Any], timestamp: Optional[float] = None
    ) -> List[InvariantViolation]:
        """Check invariants for a specific component."""
        violations = []

        for invariant_name, invariant in self.invariants.items():
            if not invariant.enabled:
                continue

            # Check if this invariant applies to the component
            if (
                invariant.scope == InvariantScope.COMPONENT
                and component in invariant.components
            ):

                try:
                    violation = invariant.check_function(state)
                    if violation:
                        violation.timestamp = timestamp
                        violations.append(violation)
                        self.violation_history.append(violation)
                except Exception as e:
                    self.logger.error(f"Error checking invariant {invariant_name}: {e}")

        return violations

    def get_violation_summary(self, hours: int = 24) -> Dict[str, Any]:
        """Get summary of recent violations."""
        if not self.violation_history:
            return {"total_violations": 0, "by_level": {}, "by_component": {}}

        # Filter recent violations (simplified - would use actual timestamps)
        recent_violations = self.violation_history[-1000:]  # Last 1000 for demo

        by_level: Dict[str, int] = {}
        by_component: Dict[str, int] = {}

        for violation in recent_violations:
            # Count by level
            level = violation.level.value
            by_level[level] = by_level.get(level, 0) + 1

            # Count by component
            component = violation.component or "unknown"
            by_component[component] = by_component.get(component, 0) + 1

        return {
            "total_violations": len(recent_violations),
            "by_level": by_level,
            "by_component": by_component,
            "most_frequent": sorted(
                by_component.items(), key=lambda x: x[1], reverse=True
            )[:5],
        }

    def enable_invariant(self, name: str) -> None:
        """Enable an invariant."""
        if name in self.invariants:
            self.invariants[name].enabled = True

    def disable_invariant(self, name: str) -> None:
        """Disable an invariant."""
        if name in self.invariants:
            self.invariants[name].enabled = False

    def list_invariants(
        self, component: Optional[str] = None, level: Optional[InvariantLevel] = None
    ) -> List[InvariantDefinition]:
        """List invariants with optional filtering."""
        result = []

        for invariant in self.invariants.values():
            if component and component not in invariant.components:
                continue
            if level and invariant.level != level:
                continue
            result.append(invariant)

        return result


# Global invariant checker instance
DEFAULT_INVARIANT_CHECKER = InvariantChecker()
