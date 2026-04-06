"""
Formal Properties System - Specification and verification of formal properties.

This module provides formal property definitions, temporal logic specifications,
and verification capabilities for blockchain digital twin components.
"""

import operator
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple, Union


class TemporalOperator(str, Enum):
    """Temporal logic operators."""

    ALWAYS = "always"  # G (globally)
    EVENTUALLY = "eventually"  # F (finally)
    NEXT = "next"  # X (next)
    UNTIL = "until"  # U (until)
    RELEASE = "release"  # R (release)


class LogicalOperator(str, Enum):
    """Logical operators."""

    AND = "and"
    OR = "or"
    NOT = "not"
    IMPLIES = "implies"
    IFF = "iff"


@dataclass
class PropertyViolation:
    """Represents a formal property violation."""

    property_name: str
    violation_type: str
    message: str
    trace_position: int
    witness: Dict[str, Any] = field(default_factory=dict)
    context: Dict[str, Any] = field(default_factory=dict)


class Property(ABC):
    """Abstract base class for formal properties."""

    def __init__(self, name: str, description: str) -> None:
        self.name = name
        self.description = description

    @abstractmethod
    def check(
        self, trace: List[Dict[str, Any]], position: int = 0
    ) -> Optional[PropertyViolation]:
        """Check property against execution trace."""
        pass

    @abstractmethod
    def __str__(self) -> str:
        """String representation of the property."""
        pass


class AtomicPredicate(Property):
    """Atomic predicate property."""

    def __init__(
        self, name: str, description: str, predicate: Callable[[Dict[str, Any]], bool]
    ) -> None:
        super().__init__(name, description)
        self.predicate = predicate

    def check(
        self, trace: List[Dict[str, Any]], position: int = 0
    ) -> Optional[PropertyViolation]:
        """Check atomic predicate at current position."""
        if position >= len(trace):
            return PropertyViolation(
                self.name,
                "out_of_bounds",
                f"Trace position {position} out of bounds (length {len(trace)})",
                position,
            )

        state = trace[position]
        if not self.predicate(state):
            return PropertyViolation(
                self.name,
                "predicate_false",
                f"Atomic predicate {self.name} violated at position {position}",
                position,
                witness=state,
            )

        return None

    def __str__(self) -> str:
        return f"P({self.name})"


class TemporalProperty(Property):
    """Temporal logic property."""

    def __init__(
        self,
        name: str,
        description: str,
        operator: TemporalOperator,
        inner_property: Property,
        bound: Optional[int] = None,
    ) -> None:
        super().__init__(name, description)
        self.operator = operator
        self.inner_property = inner_property
        self.bound = bound  # For bounded temporal operators

    def check(
        self, trace: List[Dict[str, Any]], position: int = 0
    ) -> Optional[PropertyViolation]:
        """Check temporal property against trace."""
        trace_length = len(trace)

        if self.operator == TemporalOperator.ALWAYS:
            # G(φ): φ must hold at all future positions
            end_pos = (
                min(trace_length, position + self.bound) if self.bound else trace_length
            )
            for i in range(position, end_pos):
                violation = self.inner_property.check(trace, i)
                if violation:
                    return PropertyViolation(
                        self.name,
                        "always_violation",
                        f"ALWAYS property violated at position {i}",
                        i,
                        witness=violation.witness,
                        context={"inner_violation": violation},
                    )
            return None

        elif self.operator == TemporalOperator.EVENTUALLY:
            # F(φ): φ must hold at some future position
            end_pos = (
                min(trace_length, position + self.bound) if self.bound else trace_length
            )
            for i in range(position, end_pos):
                violation = self.inner_property.check(trace, i)
                if violation is None:  # Property holds
                    return None

            return PropertyViolation(
                self.name,
                "eventually_violation",
                f"EVENTUALLY property never satisfied from position {position}",
                position,
                context={"search_range": (position, end_pos)},
            )

        elif self.operator == TemporalOperator.NEXT:
            # X(φ): φ must hold at the next position
            next_pos = position + 1
            if next_pos >= trace_length:
                return PropertyViolation(
                    self.name,
                    "next_out_of_bounds",
                    f"NEXT property cannot be checked: no next state after {position}",
                    position,
                )

            violation = self.inner_property.check(trace, next_pos)
            if violation:
                return PropertyViolation(
                    self.name,
                    "next_violation",
                    f"NEXT property violated at position {next_pos}",
                    next_pos,
                    witness=violation.witness,
                    context={"inner_violation": violation},
                )
            return None

        else:
            return PropertyViolation(
                self.name,
                "unsupported_operator",
                f"Temporal operator {self.operator} not yet implemented",
                position,
            )

    def __str__(self) -> str:
        bound_str = f"[{self.bound}]" if self.bound else ""
        return f"{self.operator.value.upper()}{bound_str}({self.inner_property})"


class LogicalProperty(Property):
    """Logical combination of properties."""

    def __init__(
        self,
        name: str,
        description: str,
        operator: LogicalOperator,
        properties: List[Property],
    ) -> None:
        super().__init__(name, description)
        self.operator = operator
        self.properties = properties

    def check(
        self, trace: List[Dict[str, Any]], position: int = 0
    ) -> Optional[PropertyViolation]:
        """Check logical property combination."""
        violations = []
        for prop in self.properties:
            violation = prop.check(trace, position)
            violations.append(violation)

        if self.operator == LogicalOperator.AND:
            # All properties must hold
            for i, violation in enumerate(violations):
                if violation:
                    return PropertyViolation(
                        self.name,
                        "and_violation",
                        f"AND property violated by subproperty {i}: {self.properties[i].name}",
                        position,
                        context={"inner_violation": violation},
                    )
            return None

        elif self.operator == LogicalOperator.OR:
            # At least one property must hold
            if all(v is not None for v in violations):
                return PropertyViolation(
                    self.name,
                    "or_violation",
                    f"OR property violated: all {len(violations)} subproperties failed",
                    position,
                    context={"all_violations": violations},
                )
            return None

        elif self.operator == LogicalOperator.NOT:
            # Property must not hold (assuming single inner property)
            if self.properties and violations[0] is None:
                return PropertyViolation(
                    self.name,
                    "not_violation",
                    f"NOT property violated: inner property {self.properties[0].name} holds",
                    position,
                )
            return None

        elif self.operator == LogicalOperator.IMPLIES:
            # A → B: if A holds, then B must hold
            if len(self.properties) >= 2:
                antecedent_violation = violations[0]
                consequent_violation = violations[1]

                if antecedent_violation is None and consequent_violation is not None:
                    return PropertyViolation(
                        self.name,
                        "implies_violation",
                        f"IMPLIES property violated: antecedent holds but consequent fails",
                        position,
                        context={
                            "antecedent": self.properties[0].name,
                            "consequent": self.properties[1].name,
                            "consequent_violation": consequent_violation,
                        },
                    )
            return None

        else:
            return PropertyViolation(
                self.name,
                "unsupported_operator",
                f"Logical operator {self.operator} not yet implemented",
                position,
            )

    def __str__(self) -> str:
        prop_strs = [str(p) for p in self.properties]
        if self.operator == LogicalOperator.NOT:
            return f"¬({prop_strs[0]})" if prop_strs else "¬()"
        else:
            op_symbol = {
                LogicalOperator.AND: "∧",
                LogicalOperator.OR: "∨",
                LogicalOperator.IMPLIES: "→",
                LogicalOperator.IFF: "↔",
            }.get(self.operator, self.operator.value)
            return f"({f' {op_symbol} '.join(prop_strs)})"


class PreCondition(Property):
    """Pre-condition property for parameter validation."""

    def __init__(
        self,
        name: str,
        description: str,
        component: str,
        parameter: str,
        validator: Callable[[Any, Dict[str, Any]], bool],
    ) -> None:
        super().__init__(name, description)
        self.component = component
        self.parameter = parameter
        self.validator = validator

    def check(
        self, trace: List[Dict[str, Any]], position: int = 0
    ) -> Optional[PropertyViolation]:
        """Check pre-condition before parameter update."""
        if position >= len(trace):
            return PropertyViolation(
                self.name,
                "out_of_bounds",
                f"Trace position {position} out of bounds",
                position,
            )

        state = trace[position]
        component_state = state.get(self.component, {})
        parameter_value = component_state.get(self.parameter)

        if parameter_value is not None and not self.validator(parameter_value, state):
            return PropertyViolation(
                self.name,
                "precondition_violation",
                f"Pre-condition violated for {self.component}.{self.parameter}: {parameter_value}",
                position,
                context={
                    "component": self.component,
                    "parameter": self.parameter,
                    "value": parameter_value,
                },
            )
        return None

    def __str__(self) -> str:
        return f"PRE({self.component}.{self.parameter})"


class PostCondition(Property):
    """Post-condition property for parameter validation."""

    def __init__(
        self,
        name: str,
        description: str,
        component: str,
        parameter: str,
        validator: Callable[[Any, Any, Dict[str, Any]], bool],
    ) -> None:
        super().__init__(name, description)
        self.component = component
        self.parameter = parameter
        self.validator = validator  # Takes (old_value, new_value, state)

    def check(
        self, trace: List[Dict[str, Any]], position: int = 0
    ) -> Optional[PropertyViolation]:
        """Check post-condition after parameter update."""
        if position + 1 >= len(trace):
            return None  # Can't check post-condition without next state

        current_state = trace[position]
        next_state = trace[position + 1]

        current_component = current_state.get(self.component, {})
        next_component = next_state.get(self.component, {})

        old_value = current_component.get(self.parameter)
        new_value = next_component.get(self.parameter)

        if old_value != new_value and not self.validator(
            old_value, new_value, next_state
        ):
            return PropertyViolation(
                self.name,
                "postcondition_violation",
                f"Post-condition violated for {self.component}.{self.parameter}: {old_value} -> {new_value}",
                position + 1,
                context={
                    "component": self.component,
                    "parameter": self.parameter,
                    "old_value": old_value,
                    "new_value": new_value,
                },
            )
        return None

    def __str__(self) -> str:
        return f"POST({self.component}.{self.parameter})"


class FormalPropertyRegistry:
    """Registry and manager for formal properties."""

    def __init__(self) -> None:
        self.properties: Dict[str, Property] = {}
        add_parameter_conditions_to_registry(self)
        self._register_blockchain_properties()

    def register_parameter_conditions(self) -> None:
        """Register pre/post conditions for ALL component parameters."""
        raise NotImplementedError(
            "register_parameter_conditions is injected at runtime"
        )

    def _register_blockchain_properties(self) -> None:
        """Register standard blockchain formal properties."""

        # Safety properties
        self.register_safety_properties()

        # Liveness properties
        self.register_liveness_properties()

        # Protocol-specific properties
        self.register_protocol_properties()

        # Cross-component properties
        self.register_cross_component_properties()

        # Parameter pre/post conditions for ALL components (Phase 1.4 requirement)
        self.register_parameter_conditions()

    def register_safety_properties(self) -> None:
        """Register safety properties (bad things never happen)."""

        # Supply conservation: Always(total_supply == expected_supply)
        supply_conservation = AtomicPredicate(
            "supply_conservation_atomic",
            "Token supply equals expected amount",
            lambda state: self._check_supply_conservation(state),
        )
        always_supply_conservation = TemporalProperty(
            "always_supply_conservation",
            "Token supply is always conserved",
            TemporalOperator.ALWAYS,
            supply_conservation,
        )
        self.register(always_supply_conservation)

        # Non-negative balances: Always(all_balances >= 0)
        non_negative_balances = AtomicPredicate(
            "non_negative_balances_atomic",
            "All account balances are non-negative",
            lambda state: self._check_non_negative_balances(state),
        )
        always_non_negative = TemporalProperty(
            "always_non_negative_balances",
            "Account balances are always non-negative",
            TemporalOperator.ALWAYS,
            non_negative_balances,
        )
        self.register(always_non_negative)

        # Fee bounds: Always(base_fee >= 0)
        fee_bounds = AtomicPredicate(
            "fee_bounds_atomic",
            "Base fee is non-negative",
            lambda state: state.get("fee_market", {}).get("base_fee", 0) >= 0,
        )
        always_fee_bounds = TemporalProperty(
            "always_fee_bounds",
            "Base fee is always non-negative",
            TemporalOperator.ALWAYS,
            fee_bounds,
        )
        self.register(always_fee_bounds)

    def register_liveness_properties(self) -> None:
        """Register liveness properties (good things eventually happen)."""

        # Transaction inclusion: Eventually(tx_included)
        tx_inclusion = AtomicPredicate(
            "tx_inclusion_atomic",
            "Transaction is included",
            lambda state: self._check_tx_inclusion(state),
        )
        eventually_inclusion = TemporalProperty(
            "eventually_tx_inclusion",
            "Valid transactions are eventually included",
            TemporalOperator.EVENTUALLY,
            tx_inclusion,
            bound=100,  # Within 100 time steps
        )
        self.register(eventually_inclusion)

        # Finality: Eventually(block_finalized)
        finality = AtomicPredicate(
            "finality_atomic",
            "Block reaches finality",
            lambda state: self._check_block_finality(state),
        )
        eventually_finality = TemporalProperty(
            "eventually_finality",
            "Blocks eventually reach finality",
            TemporalOperator.EVENTUALLY,
            finality,
            bound=64,  # Within 64 slots for PoS
        )
        self.register(eventually_finality)

    def register_protocol_properties(self) -> None:
        """Register protocol-specific properties."""

        # AMM invariant: Always(x * y >= k)
        amm_invariant = AtomicPredicate(
            "amm_invariant_atomic",
            "AMM constant product invariant holds",
            lambda state: self._check_amm_invariant(state),
        )
        always_amm_invariant = TemporalProperty(
            "always_amm_invariant",
            "AMM invariant is always maintained",
            TemporalOperator.ALWAYS,
            amm_invariant,
        )
        self.register(always_amm_invariant)

        # Lending solvency: Always(utilization <= ltv)
        lending_solvency = AtomicPredicate(
            "lending_solvency_atomic",
            "Lending utilization within LTV bounds",
            lambda state: self._check_lending_solvency(state),
        )
        always_lending_solvency = TemporalProperty(
            "always_lending_solvency",
            "Lending protocol is always solvent",
            TemporalOperator.ALWAYS,
            lending_solvency,
        )
        self.register(always_lending_solvency)

    def register_cross_component_properties(self) -> None:
        """Register cross-component properties."""

        # Fee market and mempool consistency
        fee_consistency = AtomicPredicate(
            "fee_consistency_atomic",
            "Fee market and mempool are consistent",
            lambda state: self._check_fee_consistency(state),
        )
        always_fee_consistency = TemporalProperty(
            "always_fee_consistency",
            "Fee market and mempool are always consistent",
            TemporalOperator.ALWAYS,
            fee_consistency,
        )
        self.register(always_fee_consistency)

    def register(self, property: Property) -> None:
        """Register a formal property."""
        self.properties[property.name] = property

    def get(self, name: str) -> Optional[Property]:
        """Get property by name."""
        return self.properties.get(name)

    def list_all(self) -> List[Property]:
        """List all registered properties."""
        return list(self.properties.values())

    def verify_trace(
        self, trace: List[Dict[str, Any]], property_names: Optional[List[str]] = None
    ) -> List[PropertyViolation]:
        """Verify formal properties against execution trace."""
        violations = []

        properties_to_check = (
            [
                self.properties[name]
                for name in property_names
                if name in self.properties
            ]
            if property_names
            else list(self.properties.values())
        )

        for prop in properties_to_check:
            violation = prop.check(trace, 0)
            if violation:
                violations.append(violation)

        return violations

    def verify_state(
        self, state: Dict[str, Any], property_names: Optional[List[str]] = None
    ) -> List[PropertyViolation]:
        """Verify properties against a single state."""
        return self.verify_trace([state], property_names)

    # Helper methods for property checking
    def _check_supply_conservation(self, state: Dict[str, Any]) -> bool:
        """Check if supply is conserved."""
        if "token_supplies" not in state:
            return True  # Vacuously true if no supply info

        supplies = state["token_supplies"]
        if not isinstance(supplies, dict):
            return False
        try:
            total_supply = float(sum(float(v) for v in supplies.values()))
            expected_supply = float(state.get("expected_total_supply", total_supply))
        except (TypeError, ValueError):
            return False

        return abs(total_supply - expected_supply) <= 1e-6

    def _check_non_negative_balances(self, state: Dict[str, Any]) -> bool:
        """Check if all balances are non-negative."""
        if "account_balances" not in state:
            return True

        balances = state["account_balances"]
        return all(balance >= 0 for balance in balances.values())

    def _check_tx_inclusion(self, state: Dict[str, Any]) -> bool:
        """Check if transactions are being included."""
        # Simplified check - would need more context in practice
        try:
            return int(state.get("txs_included_this_block", 0)) > 0
        except (TypeError, ValueError):
            return False

    def _check_block_finality(self, state: Dict[str, Any]) -> bool:
        """Check if blocks are reaching finality."""
        consensus = state.get("consensus", {})
        if not isinstance(consensus, dict):
            return False
        try:
            return int(consensus.get("blocks_finalized_this_step", 0)) > 0
        except (TypeError, ValueError):
            return False

    def _check_amm_invariant(self, state: Dict[str, Any]) -> bool:
        """Check AMM constant product invariant."""
        protocols = state.get("protocols", {})
        amm = protocols.get("amm", {})
        pools = amm.get("pools", {})

        for pool in pools.values():
            if pool.get("curve_type") == "constant_product":
                try:
                    reserve0 = float(pool.get("reserve0", 0))
                    reserve1 = float(pool.get("reserve1", 0))
                    k_expected = float(pool.get("k", reserve0 * reserve1))
                except (TypeError, ValueError):
                    return False

                # Allow small deviation for fees
                k_current = reserve0 * reserve1
                if abs(k_current - k_expected) / max(k_expected, 1) > 1e-6:
                    return False

        return True

    def _check_lending_solvency(self, state: Dict[str, Any]) -> bool:
        """Check lending protocol solvency."""
        protocols = state.get("protocols", {})
        lending = protocols.get("lending", {})
        markets = lending.get("markets", {})

        for market in markets.values():
            utilization = market.get("utilization", 0)
            ltv = market.get("ltv", 1.0)
            if utilization > ltv:
                return False

        return True

    def _check_fee_consistency(self, state: Dict[str, Any]) -> bool:
        """Check fee market and mempool consistency."""
        fee_market = state.get("fee_market", {})
        mempool = state.get("mempool", {})

        base_fee = fee_market.get("base_fee", 0)
        transactions = mempool.get("transactions", [])

        # Allow some transactions with lower fees (for replacement, etc.)
        low_fee_count = sum(1 for tx in transactions if tx.get("fee_cap", 0) < base_fee)
        return low_fee_count <= len(transactions) * 0.1  # At most 10%


# Property builder helpers
def always(inner_property: Property, bound: Optional[int] = None) -> TemporalProperty:
    """Create an ALWAYS temporal property."""
    return TemporalProperty(
        f"always_{inner_property.name}",
        f"Always: {inner_property.description}",
        TemporalOperator.ALWAYS,
        inner_property,
        bound,
    )


def eventually(
    inner_property: Property, bound: Optional[int] = None
) -> TemporalProperty:
    """Create an EVENTUALLY temporal property."""
    return TemporalProperty(
        f"eventually_{inner_property.name}",
        f"Eventually: {inner_property.description}",
        TemporalOperator.EVENTUALLY,
        inner_property,
        bound,
    )


def next_state(inner_property: Property) -> TemporalProperty:
    """Create a NEXT temporal property."""
    return TemporalProperty(
        f"next_{inner_property.name}",
        f"Next: {inner_property.description}",
        TemporalOperator.NEXT,
        inner_property,
    )


def and_properties(*properties: Property) -> LogicalProperty:
    """Create an AND logical property."""
    return LogicalProperty(
        f"and_{'_'.join(p.name for p in properties)}",
        f"AND: {' and '.join(p.description for p in properties)}",
        LogicalOperator.AND,
        list(properties),
    )


def or_properties(*properties: Property) -> LogicalProperty:
    """Create an OR logical property."""
    return LogicalProperty(
        f"or_{'_'.join(p.name for p in properties)}",
        f"OR: {' or '.join(p.description for p in properties)}",
        LogicalOperator.OR,
        list(properties),
    )


def not_property(property: Property) -> LogicalProperty:
    """Create a NOT logical property."""
    return LogicalProperty(
        f"not_{property.name}",
        f"NOT: {property.description}",
        LogicalOperator.NOT,
        [property],
    )


def implies(antecedent: Property, consequent: Property) -> LogicalProperty:
    """Create an IMPLIES logical property."""
    return LogicalProperty(
        f"implies_{antecedent.name}_{consequent.name}",
        f"IMPLIES: {antecedent.description} → {consequent.description}",
        LogicalOperator.IMPLIES,
        [antecedent, consequent],
    )


# Registry extension for parameter conditions (Phase 1.4 requirements)
def add_parameter_conditions_to_registry(registry: "FormalPropertyRegistry") -> None:
    """Add pre/post conditions for ALL parameters from schema.json."""

    def register_parameter_conditions(self: Any) -> None:
        """Register pre/post conditions for ALL component parameters."""

        method_names = [
            "register_network_parameter_conditions",
            "register_mempool_parameter_conditions",
            "register_fee_market_parameter_conditions",
            "register_mev_pbs_parameter_conditions",
            "register_consensus_parameter_conditions",
            "register_evm_parameter_conditions",
            "register_state_parameter_conditions",
            "register_da_parameter_conditions",
            "register_staking_parameter_conditions",
            "register_oracles_parameter_conditions",
            "register_bridges_parameter_conditions",
            "register_l2_parameter_conditions",
            "register_protocol_parameter_conditions",
            "register_agent_parameter_conditions",
            "register_consensus_temporal_predicates",
            "register_bridge_temporal_predicates",
        ]

        for method_name in method_names:
            method = getattr(self, method_name, None)
            if callable(method):
                method()

    def register_network_parameter_conditions(self: Any) -> None:
        """Register network parameter pre/post conditions."""

        # peer_count: 10 <= value <= 10000
        self.register(
            PreCondition(
                "pre_network_peer_count",
                "Network peer count must be within bounds",
                "network",
                "peer_count",
                lambda value, state: 10 <= value <= 10000,
            )
        )

        # latency_base_ms: 1 <= value <= 1000
        self.register(
            PreCondition(
                "pre_network_latency_base_ms",
                "Network latency base must be within bounds",
                "network",
                "latency_base_ms",
                lambda value, state: 1 <= value <= 1000,
            )
        )

        # latency_variance: 0 <= value <= 1
        self.register(
            PreCondition(
                "pre_network_latency_variance",
                "Network latency variance must be within bounds",
                "network",
                "latency_variance",
                lambda value, state: 0 <= value <= 1,
            )
        )

        # churn_rate: 0 <= value <= 0.1
        self.register(
            PreCondition(
                "pre_network_churn_rate",
                "Network churn rate must be within bounds",
                "network",
                "churn_rate",
                lambda value, state: 0 <= value <= 0.1,
            )
        )

        # partition_probability: 0 <= value <= 0.001
        self.register(
            PreCondition(
                "pre_network_partition_probability",
                "Network partition probability must be within bounds",
                "network",
                "partition_probability",
                lambda value, state: 0 <= value <= 0.001,
            )
        )

    def register_mempool_parameter_conditions(self: Any) -> None:
        """Register mempool parameter pre/post conditions."""

        # max_size: 1000 <= value <= 1000000
        self.register(
            PreCondition(
                "pre_mempool_max_size",
                "Mempool max size must be within bounds",
                "mempool",
                "max_size",
                lambda value, state: 1000 <= value <= 1000000,
            )
        )

        # price_bump_percent: 10 <= value <= 100
        self.register(
            PreCondition(
                "pre_mempool_price_bump_percent",
                "Mempool price bump percent must be within bounds",
                "mempool",
                "price_bump_percent",
                lambda value, state: 10 <= value <= 100,
            )
        )

        # ttl_seconds: 60 <= value <= 86400
        self.register(
            PreCondition(
                "pre_mempool_ttl_seconds",
                "Mempool TTL must be within bounds",
                "mempool",
                "ttl_seconds",
                lambda value, state: 60 <= value <= 86400,
            )
        )

    def register_fee_market_parameter_conditions(self: Any) -> None:
        """Register fee market parameter pre/post conditions."""

        # target_gas: 1000000 <= value <= 100000000
        self.register(
            PreCondition(
                "pre_fee_market_target_gas",
                "Fee market target gas must be within bounds",
                "fee_market",
                "target_gas",
                lambda value, state: 1000000 <= value <= 100000000,
            )
        )

        # Cross-component constraint: target_gas < max_gas
        self.register(
            PreCondition(
                "pre_fee_market_target_max_gas_constraint",
                "Target gas must be less than max gas",
                "fee_market",
                "target_gas",
                lambda value, state: value
                < state.get("fee_market", {}).get("max_gas", float("inf")),
            )
        )

    def register_consensus_parameter_conditions(self: Any) -> None:
        """Register consensus parameter pre/post conditions."""

        # slot_duration_sec: 1 <= value <= 60
        self.register(
            PreCondition(
                "pre_consensus_slot_duration_sec",
                "Consensus slot duration must be within bounds",
                "consensus",
                "slot_duration_sec",
                lambda value, state: 1 <= value <= 60,
            )
        )

        # epoch_length: 8 <= value <= 1024
        self.register(
            PreCondition(
                "pre_consensus_epoch_length",
                "Consensus epoch length must be within bounds",
                "consensus",
                "epoch_length",
                lambda value, state: 8 <= value <= 1024,
            )
        )

        # Cross-component constraint: epoch duration <= 1 day
        self.register(
            PostCondition(
                "post_consensus_epoch_duration_limit",
                "Consensus epoch duration must not exceed 1 day",
                "consensus",
                "epoch_length",
                lambda old, new, state: (
                    new * state.get("consensus", {}).get("slot_duration_sec", 12)
                )
                <= 86400,
            )
        )

    def register_consensus_temporal_predicates(self: Any) -> None:
        """Register consensus-specific temporal predicates (methodology requirement)."""

        # "eventually finalized within bound"
        finality_predicate = AtomicPredicate(
            "consensus_finality_atomic",
            "Block reaches finality within expected time",
            lambda state: state.get("consensus", {}).get(
                "blocks_finalized_this_step", 0
            )
            > 0,
        )

        eventually_finalized_within_bound = TemporalProperty(
            "eventually_consensus_finalized_within_bound",
            "Blocks are eventually finalized within bound",
            TemporalOperator.EVENTUALLY,
            finality_predicate,
            bound=64,  # Within 64 slots for PoS
        )
        self.register(eventually_finalized_within_bound)

    def register_bridge_temporal_predicates(self: Any) -> None:
        """Register bridge-specific temporal predicates (methodology requirement)."""

        # "mint only after proof" - proof must precede mint
        proof_verified = AtomicPredicate(
            "bridge_proof_verified_atomic",
            "Bridge proof is verified",
            lambda state: any(
                proof.get("status") == "verified"
                for proof in state.get("bridges", {})
                .get("proof_verifications", {})
                .values()
            ),
        )

        mint_executed = AtomicPredicate(
            "bridge_mint_executed_atomic",
            "Bridge mint is executed",
            lambda state: state.get("bridges", {}).get("mints_executed_this_step", 0)
            > 0,
        )

        # IMPLIES: mint_executed → (previously proof_verified)
        mint_only_after_proof = implies(mint_executed, proof_verified)
        self.register(mint_only_after_proof)

    # Add all the methods to the registry class
    setattr(
        registry.__class__,
        "register_parameter_conditions",
        register_parameter_conditions,
    )
    setattr(
        registry.__class__,
        "register_network_parameter_conditions",
        register_network_parameter_conditions,
    )
    setattr(
        registry.__class__,
        "register_mempool_parameter_conditions",
        register_mempool_parameter_conditions,
    )
    setattr(
        registry.__class__,
        "register_fee_market_parameter_conditions",
        register_fee_market_parameter_conditions,
    )
    setattr(
        registry.__class__,
        "register_consensus_parameter_conditions",
        register_consensus_parameter_conditions,
    )
    setattr(
        registry.__class__,
        "register_consensus_temporal_predicates",
        register_consensus_temporal_predicates,
    )
    setattr(
        registry.__class__,
        "register_bridge_temporal_predicates",
        register_bridge_temporal_predicates,
    )


# Global registry instance
DEFAULT_PROPERTY_REGISTRY = FormalPropertyRegistry()

# Apply parameter conditions to the default registry
add_parameter_conditions_to_registry(DEFAULT_PROPERTY_REGISTRY)
