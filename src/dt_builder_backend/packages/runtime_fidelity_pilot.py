"""Runtime fidelity pilots and portability suites for package-scoped replacements."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from dt_builder_backend.evaluation.runner import evaluate_configuration
from dt_builder_backend.interfaces import ComponentSpec
from dt_builder_backend.packages.authoring_contracts import (
    resolve_component_authoring_contract,
)
from dt_builder_backend.packages.components import compile_component_spec_from_source
from dt_builder_backend.runtime.custom_components.validator import (
    validate_component_handler_code,
)


@dataclass(frozen=True)
class VariantPlan:
    """One replacement combination to evaluate for a family."""

    title: str
    nodes: tuple[str, ...]


@dataclass(frozen=True)
class FamilyScenario:
    """Package-first runtime-fidelity scenario for one family/path."""

    family: str
    base_config: Mapping[str, Any]
    node_sources: Mapping[str, str]
    node_descriptions: Mapping[str, str]
    node_schemas: Mapping[str, str]
    variant_plans: tuple[VariantPlan, ...]


_EVM_POW_BASE_CONFIG: dict[str, Any] = {
    "chain_profile": "evm-pow",
    "base_tx_per_tick": 8,
    "mempool_max_size": 256,
    "block_interval_sec": 12.0,
    "block_gas_limit": 30000000,
    "fee_per_tx": 10000.0,
    "gas_per_tx": 25000.0,
    "pow_hash_rate": 1_000_000.0,
    "pow_difficulty": 1.0,
}

_EVM_POS_BASE_CONFIG: dict[str, Any] = {
    "chain_profile": "evm-pos",
    "base_tx_per_tick": 8,
    "mempool_max_size": 256,
    "block_interval_sec": 12.0,
    "block_gas_limit": 30000000,
    "fee_per_tx": 10000.0,
    "gas_per_tx": 25000.0,
    "validator_count": 256,
    "builder_efficiency": 0.97,
    "base_fee_per_gas": 30.0,
    "finality_delay": 2.0,
}
_TENDERMINT_BASE_CONFIG: dict[str, Any] = {
    "chain_profile": "tendermint",
    "base_tx_per_tick": 12,
    "mempool_max_size": 5000,
    "block_interval_sec": 6.0,
    "fee_per_tx": 500.0,
    "gas_per_tx": 18000.0,
    "validator_power": 120.0,
    "ibc_packets_per_tick": 4,
    "governance_votes_per_tick": 2,
    "consensus_round_base": 1.0,
}

_EVM_POW_EXECUTION_SOURCE = """
def run(state, *, rng=None, profile=None, **_):
    pending = int(state.runtime.get("pending_txs", 0))
    executed = min(pending, max(1, int(state.config.get("base_tx_per_tick", 8))))
    fee = float(state.config.get("fee_per_tx", 10000.0))
    gas = float(state.config.get("gas_per_tx", 25000))
    interval = float(state.config.get("block_interval_sec", 12.0))
    base_hash_rate = float(state.runtime.get("pow_hash_rate", state.config.get("pow_hash_rate", 1000000.0)))
    base_difficulty = float(state.runtime.get("pow_difficulty", state.config.get("pow_difficulty", 1.0)))
    hash_rate = max(0.0, base_hash_rate * (1.0 + (0.02 * float((state.tick % 3) - 1))))
    difficulty = max(1.0, base_difficulty * (1.0 + (0.03 * float((state.tick % 4) - 1))))
    queue_pressure = max(0.0, float(max(pending - executed, 0)) / float(max(1, int(state.config.get("mempool_max_size", 256)))))
    uncle_count = int(min(2, round(queue_pressure * 3.0) + (1 if state.tick % 3 == 0 else 0)))
    stale_probability = min(0.35, (0.04 * float(uncle_count)) + (0.08 * queue_pressure))
    block = {
        "tick": state.tick,
        "block_timestamp": float(state.tick) * interval,
        "executed_transactions": executed,
        "transaction_count": executed,
        "size_bytes": max(1000, executed * 260 + 90000),
        "total_fees": float(executed) * fee,
        "total_gas_used": float(executed) * gas,
        "gas_used": float(executed) * gas,
        "gas_limit": int(state.config.get("block_gas_limit", 30000000)),
        "rewards": 2.0 + float(executed) * fee,
        "miner": "pilot",
        "uncle_count": uncle_count,
        "stale_probability": stale_probability,
        "difficulty": difficulty,
        "hash_rate": hash_rate,
        "uncles": [],
    }
    if uncle_count > 0:
        block["uncles"] = [{"index": idx} for idx in range(uncle_count)]
    state.block_history.append(block)
    state.runtime["pending_txs"] = max(0, pending - executed)
    state.runtime["last_executed_txs"] = executed
    state.runtime["last_block_size_bytes"] = int(block["size_bytes"])
    state.runtime["core_blocks"] = int(state.runtime.get("core_blocks", 0)) + 1
    state.runtime["core_tx_total"] = int(state.runtime.get("core_tx_total", 0)) + executed
    state.runtime["core_fees_total"] = float(state.runtime.get("core_fees_total", 0.0)) + block["total_fees"]
    state.runtime["core_gas_total"] = float(state.runtime.get("core_gas_total", 0.0)) + block["total_gas_used"]
    state.runtime["execution_block_count"] = int(state.runtime.get("execution_block_count", 0)) + 1
    return state
""".strip()

_EVM_POS_EXECUTION_SOURCE = """
def run(state, *, rng=None, profile=None, **_):
    pending = int(state.runtime.get("pending_txs", 0))
    executed = min(pending, max(1, int(state.config.get("base_tx_per_tick", 8))))
    fee = float(state.config.get("fee_per_tx", 10000.0))
    gas = float(state.config.get("gas_per_tx", 25000.0))
    interval = float(state.config.get("block_interval_sec", 12.0))
    base_fee = max(1.0, float(state.config.get("base_fee_per_gas", 30.0)))
    builder_efficiency = min(1.0, max(0.5, float(state.config.get("builder_efficiency", 0.97))))
    max_mempool = max(1, int(state.config.get("mempool_max_size", 256)))
    queue_pressure = max(0.0, float(max(pending - executed, 0)) / float(max_mempool))
    base_participation = builder_efficiency - (0.01 * float(state.tick % 3))
    validator_participation = min(1.0, max(0.85, base_participation - (0.04 * queue_pressure)))
    finality_delay = max(
        1.0,
        float(state.config.get("finality_delay", 2.0))
        + (0.50 * queue_pressure)
        + (0.25 * float(state.tick % 2)),
    )
    dynamic_base_fee = max(
        1.0,
        base_fee * (1.0 + (0.12 * queue_pressure) + (0.03 * float((state.tick % 3) - 1))),
    )
    priority_fee_share = max(0.05, 0.15 + (0.05 * queue_pressure))
    priority_fees = float(executed) * fee * priority_fee_share
    block = {
        "tick": state.tick,
        "block_timestamp": float(state.tick) * interval,
        "executed_transactions": executed,
        "transaction_count": executed,
        "size_bytes": max(1000, executed * 260 + 90000),
        "total_fees": float(executed) * fee,
        "total_gas_used": float(executed) * gas,
        "gas_used": float(executed) * gas,
        "gas_limit": int(state.config.get("block_gas_limit", 30000000)),
        "rewards": 2.0 + float(executed) * fee,
        "miner": "pilot-validator",
        "base_fee_per_gas": dynamic_base_fee,
        "priority_fees": priority_fees,
        "validator_participation": validator_participation,
        "finality_delay": finality_delay,
        "uncles": [],
    }
    state.block_history.append(block)
    state.runtime["pending_txs"] = max(0, pending - executed)
    state.runtime["last_executed_txs"] = executed
    state.runtime["last_block_size_bytes"] = int(block["size_bytes"])
    state.runtime["core_blocks"] = int(state.runtime.get("core_blocks", 0)) + 1
    state.runtime["core_tx_total"] = int(state.runtime.get("core_tx_total", 0)) + executed
    state.runtime["core_fees_total"] = float(state.runtime.get("core_fees_total", 0.0)) + block["total_fees"]
    state.runtime["core_gas_total"] = float(state.runtime.get("core_gas_total", 0.0)) + block["total_gas_used"]
    state.runtime["execution_block_count"] = int(state.runtime.get("execution_block_count", 0)) + 1
    return state
""".strip()

_MEMPOOL_SOURCE = """
def run(state, *, rng=None, profile=None, **_):
    pending = int(state.runtime.get("pending_txs", 0))
    demand = int(state.runtime.get("tx_demand", max(1, int(state.config.get("base_tx_per_tick", 8)))))
    max_size = max(1, int(state.config.get("mempool_max_size", 256)))
    pending = min(max_size, pending + max(1, demand))
    state.runtime["pending_txs"] = pending
    state.runtime["mempool_utilization"] = min(1.0, float(pending) / float(max_size))
    state.runtime["mempool_private_pressure"] = float(state.tick) / float(max(state.max_ticks, 1))
    return state
""".strip()

_MINING_SOURCE = """
def run(state, *, rng=None, profile=None, **_):
    base_hash = float(state.config.get("pow_hash_rate", 1000000.0))
    difficulty = float(state.config.get("pow_difficulty", 1.0))
    mined = int(state.runtime.get("mined_blocks", 0)) + 1
    state.runtime["pow_hash_rate"] = base_hash
    state.runtime["pow_difficulty"] = difficulty
    state.runtime["mined_blocks"] = mined
    return state
""".strip()
_TENDERMINT_EXECUTION_SOURCE = """
def run(state, *, rng=None, profile=None, **_):
    pending = int(state.runtime.get("pending_txs", 0))
    can_execute = bool(state.runtime.get("consensus_allows_block", True))
    executed_capacity = min(pending, max(1, int(state.config.get("base_tx_per_tick", 12))))
    executed = executed_capacity if can_execute else 0
    fee = float(state.config.get("fee_per_tx", 500.0))
    gas = float(state.config.get("gas_per_tx", 18000.0))
    interval = float(state.config.get("block_interval_sec", 6.0))
    base_round = float(state.config.get("consensus_round_base", 1.0))
    queue_pressure = max(0.0, float(max(pending - executed, 0)) / float(max(1, int(state.config.get("mempool_max_size", 5000)))))
    round_value = max(
        1.0,
        base_round
        + (0.50 * queue_pressure)
        + (0.10 * float(state.tick % 3))
        + (0.75 if not can_execute else 0.0),
    )
    validator_power = max(
        1.0,
        float(state.config.get("validator_power", 120.0)) * (1.0 - (0.02 * queue_pressure)),
    )
    ibc_packets = max(
        0.0,
        float(state.config.get("ibc_packets_per_tick", 4.0)) + float(state.tick % 2),
    )
    governance_votes = max(
        0.0,
        float(state.config.get("governance_votes_per_tick", 2.0))
        + (1.0 if state.tick % 3 == 0 else 0.0),
    )
    block = {
        "tick": state.tick,
        "block_timestamp": float(state.tick) * interval,
        "executed_transactions": executed,
        "transaction_count": executed,
        "size_bytes": max(1000, executed * 180 + 64000),
        "total_fees": float(executed) * fee,
        "total_gas_used": float(executed) * gas,
        "gas_used": float(executed) * gas,
        "round": round_value,
        "validator_power": validator_power,
        "ibc_packets": ibc_packets,
        "governance_votes": governance_votes,
        "consensus_allows_block": can_execute,
        "skipped": not can_execute,
    }
    state.block_history.append(block)
    state.runtime["pending_txs"] = max(0, pending - executed)
    state.runtime["last_executed_txs"] = executed
    state.runtime["last_block_size_bytes"] = int(block["size_bytes"])
    state.runtime["core_blocks"] = int(state.runtime.get("core_blocks", 0)) + 1
    state.runtime["core_tx_total"] = int(state.runtime.get("core_tx_total", 0)) + executed
    state.runtime["core_fees_total"] = float(state.runtime.get("core_fees_total", 0.0)) + block["total_fees"]
    state.runtime["core_gas_total"] = float(state.runtime.get("core_gas_total", 0.0)) + block["total_gas_used"]
    state.runtime["execution_block_count"] = int(state.runtime.get("execution_block_count", 0)) + 1
    return state
""".strip()
_TENDERMINT_CONSENSUS_SOURCE = """
def run(state, *, rng=None, profile=None, **_):
    queue_pressure = float(state.runtime.get("mempool_utilization", 0.0))
    network_partition = bool(state.runtime.get("network_partition", False))
    allow_block = (not network_partition) and queue_pressure < 0.98
    if rng is not None and queue_pressure > 0.80:
        allow_block = allow_block and rng.random() >= min(0.60, 0.20 + (0.50 * queue_pressure))
    state.runtime["consensus_allows_block"] = allow_block
    return state
""".strip()

_SCENARIOS: dict[str, FamilyScenario] = {
    "evm_pow": FamilyScenario(
        family="evm_pow",
        base_config=_EVM_POW_BASE_CONFIG,
        node_sources={
            "execution": _EVM_POW_EXECUTION_SOURCE,
            "mempool": _MEMPOOL_SOURCE,
            "mining": _MINING_SOURCE,
        },
        node_descriptions={
            "execution": "Tier 13 execution replacement pilot.",
            "mempool": "Tier 13 mempool replacement pilot.",
            "mining": "Tier 13 mining replacement pilot.",
        },
        node_schemas={"execution": "evm_pow_block_v1"},
        variant_plans=(
            VariantPlan("execution_only", ("execution",)),
            VariantPlan("execution_plus_mempool", ("execution", "mempool")),
            VariantPlan(
                "execution_plus_mempool_plus_mining",
                ("execution", "mempool", "mining"),
            ),
        ),
    ),
    "evm_pos": FamilyScenario(
        family="evm_pos",
        base_config=_EVM_POS_BASE_CONFIG,
        node_sources={
            "execution": _EVM_POS_EXECUTION_SOURCE,
            "mempool": _MEMPOOL_SOURCE,
        },
        node_descriptions={
            "execution": "Tier 17 execution replacement portability pilot.",
            "mempool": "Tier 17 mempool replacement portability pilot.",
        },
        node_schemas={"execution": "evm_pos_block_v1"},
        variant_plans=(
            VariantPlan("execution_only", ("execution",)),
            VariantPlan("execution_plus_mempool", ("execution", "mempool")),
        ),
    ),
    "tendermint": FamilyScenario(
        family="tendermint",
        base_config=_TENDERMINT_BASE_CONFIG,
        node_sources={
            "execution": _TENDERMINT_EXECUTION_SOURCE,
            "consensus": _TENDERMINT_CONSENSUS_SOURCE,
            "mempool": _MEMPOOL_SOURCE,
        },
        node_descriptions={
            "execution": "Tier 18 Tendermint execution replacement portability pilot.",
            "consensus": "Tier 18 Tendermint consensus replacement portability pilot.",
            "mempool": "Tier 18 Tendermint mempool replacement portability pilot.",
        },
        node_schemas={"execution": "tendermint_block_v1"},
        variant_plans=(
            VariantPlan("execution_only", ("execution",)),
            VariantPlan("execution_plus_consensus", ("execution", "consensus")),
            VariantPlan(
                "execution_plus_consensus_plus_mempool",
                ("execution", "consensus", "mempool"),
            ),
        ),
    ),
}


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(payload), indent=2), encoding="utf-8")


def _numeric_keys(payload: Mapping[str, Any]) -> list[str]:
    return sorted(
        str(key)
        for key, value in dict(payload).items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    )


def _replacement_spec(
    node_name: str,
    *,
    scenario: FamilyScenario,
) -> ComponentSpec:
    intent = {
        "name": node_name,
        "description": str(scenario.node_descriptions[node_name]),
        "mode": "replace",
        "replaces": node_name,
        "insert_after": node_name,
    }
    produced_block_schema = str(scenario.node_schemas.get(node_name, "")).strip()
    if produced_block_schema:
        intent["produced_block_schema"] = produced_block_schema
    contract = resolve_component_authoring_contract(
        intent=intent,
        effective_parameter_keys=tuple(str(key) for key in scenario.base_config.keys()),
    )
    return compile_component_spec_from_source(
        intent=intent,
        source_code=str(scenario.node_sources[node_name]),
        authoring_contract=contract,
        generation_payload={},
    )


def _validated_manifest(
    *,
    node_name: str,
    scenario: FamilyScenario,
) -> dict[str, Any]:
    component_spec = _replacement_spec(node_name, scenario=scenario)
    source_code = str(scenario.node_sources[node_name])
    outcome = validate_component_handler_code(
        component_name=node_name,
        source_code=source_code,
        runtime_prefix=component_spec.runtime_prefix,
        dry_run_ticks=3,
        component_spec=component_spec,
        verifier_verdict={"verdict": "PASS"},
    )
    return {
        "name": node_name,
        "source_code": source_code,
        "component_spec": asdict(component_spec),
        "verifier_verdict": {"verdict": "PASS"},
        "validation_report": {
            "valid": bool(outcome.report.valid),
            "errors": list(outcome.report.errors),
            "warnings": list(outcome.report.warnings),
            "static_checks": dict(outcome.report.static_checks),
            "dynamic_checks": dict(outcome.report.dynamic_checks),
        },
    }


def _coherent(
    result: Mapping[str, Any], expected_nodes: set[str]
) -> tuple[bool, list[str]]:
    telemetry = dict(result.get("final_telemetry", {}) or {})
    checks = {
        "simulation_success": bool(result.get("success", False)),
        "replacement_nodes": set(telemetry.get("replacement_nodes", []) or [])
        == expected_nodes,
        "schema_warnings": list(telemetry.get("schema_warnings", []) or []) == [],
    }
    failures = [name for name, passed in checks.items() if not passed]
    return not failures, failures


def _scenario_result(
    *,
    scenario: FamilyScenario,
    title: str,
    baseline_kpis: Mapping[str, Any],
    manifests: list[dict[str, Any]] | None,
    expected_nodes: set[str],
) -> dict[str, Any]:
    validation_errors = [
        error
        for manifest in manifests or []
        for error in list(
            dict(manifest.get("validation_report", {}) or {}).get("errors", []) or []
        )
    ]
    if validation_errors:
        return {
            "title": title,
            "status": "validation_failed",
            "validation_errors": validation_errors,
            "success": False,
            "coherent": False,
            "coherence_failures": ["validation_errors"],
            "dt_kpis": {},
            "fit_error": None,
            "final_telemetry": {},
            "available_numeric_kpis": [],
        }
    result = evaluate_configuration(
        dict(scenario.base_config),
        baseline_kpis=baseline_kpis,
        duration_ticks=6,
        execution_profile="deterministic_opt",
        metadata={"reference_family": scenario.family},
        package_scoped_runtime=bool(manifests),
        compiled_custom_components=manifests or [],
    )
    coherent, failures = _coherent(result, expected_nodes)
    return {
        "title": title,
        "status": "ok" if coherent else "coherence_failed",
        "validation_errors": [],
        "success": bool(result.get("success", False)),
        "coherent": coherent,
        "coherence_failures": failures,
        "dt_kpis": dict(result.get("dt_kpis", {}) or {}),
        "fit_error": result.get("blocksim_fit_error"),
        "final_telemetry": dict(result.get("final_telemetry", {}) or {}),
        "available_numeric_kpis": _numeric_keys(result.get("dt_kpis", {}) or {}),
    }


def _family_report(
    *,
    scenario: FamilyScenario,
    report_root: Path,
) -> dict[str, Any]:
    report_root.mkdir(parents=True, exist_ok=True)

    base_result = evaluate_configuration(
        dict(scenario.base_config),
        baseline_kpis={},
        duration_ticks=6,
        execution_profile="deterministic_opt",
        metadata={"reference_family": scenario.family},
        package_scoped_runtime=False,
        compiled_custom_components=[],
    )
    baseline_kpis = dict(base_result.get("dt_kpis", {}) or {})
    baseline_numeric = _numeric_keys(baseline_kpis)

    manifests_by_node: dict[str, dict[str, Any]] = {}
    variant_results: dict[str, dict[str, Any]] = {}
    coherent_variant_title: str | None = None

    for index, plan in enumerate(scenario.variant_plans):
        if index > 0 and coherent_variant_title is not None:
            variant_results[plan.title] = {
                "title": plan.title,
                "status": "not_run",
                "reason": f"{coherent_variant_title}_coherent",
            }
            continue
        manifests = []
        for node_name in plan.nodes:
            manifests_by_node.setdefault(
                node_name,
                _validated_manifest(node_name=node_name, scenario=scenario),
            )
            manifests.append(dict(manifests_by_node[node_name]))
        result = _scenario_result(
            scenario=scenario,
            title=plan.title,
            baseline_kpis=baseline_kpis,
            manifests=manifests,
            expected_nodes=set(plan.nodes),
        )
        variant_results[plan.title] = result
        if coherent_variant_title is None and bool(result.get("coherent", False)):
            coherent_variant_title = plan.title

    executed_variants = [
        item for item in variant_results.values() if item.get("status") != "not_run"
    ]
    best_variant = next(
        (item for item in executed_variants if bool(item.get("coherent", False))),
        variant_results[scenario.variant_plans[0].title],
    )
    variant_numeric = set(best_variant.get("available_numeric_kpis", []) or [])
    baseline_numeric_set = set(baseline_numeric)
    new_numeric_metrics = sorted(variant_numeric - baseline_numeric_set)
    base_fit = base_result.get("blocksim_fit_error")
    variant_fit = best_variant.get("fit_error")
    fit_improved = bool(
        isinstance(base_fit, (int, float))
        and isinstance(variant_fit, (int, float))
        and float(base_fit) > 0.0
        and float(variant_fit) <= float(base_fit) * 0.9
    )
    package_first_replacement_sufficient = bool(
        len(new_numeric_metrics) >= 2 or fit_improved
    )
    blocking_layer = ""
    if not package_first_replacement_sufficient:
        if not bool(best_variant.get("coherent", False)):
            blocking_layer = "runtime_contracts"
        else:
            blocking_layer = "kpi_block_schema_surface"

    report = {
        "artifact_kind": "runtime_fidelity_decision_report",
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "family": scenario.family,
        "baseline": {
            "dt_kpis": baseline_kpis,
            "available_numeric_kpis": baseline_numeric,
            "fit_error": base_result.get("blocksim_fit_error"),
            "final_telemetry": dict(base_result.get("final_telemetry", {}) or {}),
        },
        "variants": variant_results,
        "decision_summary": {
            "new_numeric_metrics": new_numeric_metrics,
            "fit_improved_by_10_percent": fit_improved,
            "selected_variant": str(
                best_variant.get("title", scenario.variant_plans[0].title)
            ),
            "blocking_layer": blocking_layer,
        },
        "package_first_replacement_sufficient": package_first_replacement_sufficient,
    }

    _write_json(report_root / "runtime_fidelity_decision_report.json", report)
    return report


def run_tier13_runtime_fidelity_pilot(
    *,
    report_root: str | Path | None = None,
) -> dict[str, Any]:
    """Run the original `evm_pow` runtime-fidelity decision pilot."""

    root = (
        Path(report_root).resolve()
        if report_root is not None
        else (
            Path("experiments")
            / "reports"
            / f"tier13_runtime_fidelity_{_utc_timestamp()}"
        ).resolve()
    )
    return _family_report(
        scenario=_SCENARIOS["evm_pow"],
        report_root=root,
    )


def run_runtime_fidelity_portability_suite(
    *,
    report_root: str | Path | None = None,
    families: Sequence[str] = ("evm_pow", "evm_pos", "tendermint"),
) -> dict[str, Any]:
    """Run the package-first runtime-fidelity portability suite across families."""

    normalized_families = tuple(
        str(item).strip() for item in families if str(item).strip()
    )
    unknown = [family for family in normalized_families if family not in _SCENARIOS]
    if unknown:
        raise ValueError(
            f"unknown_runtime_fidelity_families:{','.join(sorted(unknown))}"
        )

    root = (
        Path(report_root).resolve()
        if report_root is not None
        else (
            Path("experiments")
            / "reports"
            / f"runtime_fidelity_portability_{_utc_timestamp()}"
        ).resolve()
    )
    root.mkdir(parents=True, exist_ok=True)

    family_reports: dict[str, dict[str, Any]] = {}
    for family in normalized_families:
        family_reports[family] = _family_report(
            scenario=_SCENARIOS[family],
            report_root=root / family,
        )

    sufficient_families = [
        family
        for family, report in family_reports.items()
        if bool(report.get("package_first_replacement_sufficient", False))
    ]
    second_family = normalized_families[1] if len(normalized_families) > 1 else ""
    portability_report = {
        "artifact_kind": "runtime_fidelity_portability_report",
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "families": family_reports,
        "portability_summary": {
            "evaluated_families": list(normalized_families),
            "baseline_family": normalized_families[0] if normalized_families else "",
            "second_family": second_family,
            "sufficient_families": sufficient_families,
            "selected_variants": {
                family: str(
                    report.get("decision_summary", {}).get("selected_variant", "")
                )
                for family, report in family_reports.items()
            },
            "portable_to_second_family": bool(
                second_family
                and family_reports.get(second_family, {}).get(
                    "package_first_replacement_sufficient",
                    False,
                )
            ),
        },
        "package_first_fidelity_portable": len(sufficient_families)
        == len(normalized_families),
    }
    _write_json(root / "runtime_fidelity_portability_report.json", portability_report)
    return portability_report


__all__ = [
    "run_runtime_fidelity_portability_suite",
    "run_tier13_runtime_fidelity_pilot",
]
