from __future__ import annotations

from dataclasses import replace

from dt_builder_backend.packages.authoring_contracts import (
    resolve_component_authoring_contract,
)
from dt_builder_backend.packages.components import compile_component_spec_from_source
from dt_builder_backend.runtime.custom_components.validator import (
    default_component_policy,
    validate_component_handler_code,
)


def _source_for(runtime_key: str, value_expr: str = "1.0") -> str:
    return (
        "def run(state, *, rng=None, profile=None, **_):\n"
        f"    state.runtime['{runtime_key}'] = {value_expr}\n"
        "    return state\n"
    )


def test_mev_policy_contract_declares_reads_writes_telemetry_and_invariants() -> None:
    contract = resolve_component_authoring_contract(
        intent={
            "name": "mev_policy",
            "mode": "overlay",
            "insert_after": "mempool",
            "role": "ordering_policy",
            "safe_fallback": "fall_back_to_greedy_ordering",
            "failure_modes": ["timeout", "empty_candidate_set"],
            "parameters": {
                "search_budget_ms": {
                    "bounds": [100.0, 12000.0],
                    "default": 2500.0,
                    "type": "float",
                    "units": "ms",
                    "runtime_config_key": "mev_policy.search_budget_ms",
                    "guardrail_relationship": "wall_clock_ms <= 12000",
                    "optimizer_visible": True,
                }
            },
        },
        effective_parameter_keys=("builder_efficiency",),
    )

    payload = contract.to_prompt_payload()

    assert payload["authoritative_component_spec"]["metadata"]["component_role"] == "ordering_policy"
    assert payload["authoritative_component_spec"]["metadata"]["safe_fallback"] == "fall_back_to_greedy_ordering"
    assert payload["component_parameter_contracts"][0]["effective_key"] == "mev_policy.search_budget_ms"
    assert payload["component_parameter_contracts"][0]["runtime_config_key"] == "mev_policy.search_budget_ms"
    assert payload["component_parameter_contracts"][0]["guardrail_relationship"] == "wall_clock_ms <= 12000"


def test_contract_rejects_unowned_runtime_write() -> None:
    intent = {"name": "mev_policy", "mode": "overlay", "insert_after": "mempool"}
    contract = resolve_component_authoring_contract(intent=intent)
    spec = compile_component_spec_from_source(
        intent=intent,
        source_code=_source_for("other_signal"),
        authoring_contract=contract,
    )
    outcome = validate_component_handler_code(
        "mev_policy",
        _source_for("other_signal"),
        component_spec=spec,
    )

    assert outcome.report.valid is False
    assert "runtime_scope_violation:other_signal" in outcome.report.errors


def test_contract_rejects_raw_transaction_collection_telemetry() -> None:
    intent = {"name": "mev_policy", "mode": "overlay", "insert_after": "mempool"}
    contract = resolve_component_authoring_contract(intent=intent)
    source = _source_for("mev_policy_transactions", "[1, 2, 3]")
    spec = compile_component_spec_from_source(
        intent=intent,
        source_code=source,
        authoring_contract=contract,
    )
    outcome = validate_component_handler_code(
        "mev_policy",
        source,
        component_spec=spec,
    )

    assert outcome.report.valid is False
    assert "raw_collection_telemetry_not_allowed:runtime.mev_policy_transactions" in outcome.report.errors


def test_contract_requires_safe_fallback_behavior() -> None:
    contract = resolve_component_authoring_contract(
        intent={
            "name": "mev_policy",
            "mode": "overlay",
            "insert_after": "mempool",
            "safe_fallback": "return_zero_candidates",
        }
    )

    assert contract.component_spec.metadata["safe_fallback"] == "return_zero_candidates"


def test_component_spec_parameters_feed_admission_surface() -> None:
    contract = resolve_component_authoring_contract(
        intent={
            "name": "mev_policy",
            "mode": "overlay",
            "insert_after": "mempool",
            "parameters": {
                "search_budget_ms": {
                    "bounds": [100.0, 12000.0],
                    "default": 500.0,
                    "type": "float",
                    "units": "ms",
                }
            },
        }
    )
    spec = compile_component_spec_from_source(
        intent={"name": "mev_policy", "mode": "overlay", "insert_after": "mempool"},
        source_code=_source_for("mev_policy_signal"),
        authoring_contract=contract,
    )

    assert "mev_policy.search_budget_ms" in spec.parameters
    assert spec.parameters["mev_policy.search_budget_ms"]["default"] == 500.0


def test_static_resource_limits_reject_unbounded_while_loop() -> None:
    source = (
        "def run(state, *, rng=None, profile=None, **_):\n"
        "    while True:\n"
        "        break\n"
        "    state.runtime['mev_policy_signal'] = 1.0\n"
        "    return state\n"
    )
    outcome = validate_component_handler_code(
        "mev_policy",
        source,
    )

    assert outcome.report.valid is False
    assert "while_loops_are_not_allowed" in outcome.report.errors


def test_static_resource_limits_reject_oversized_ast() -> None:
    assignments = "\n".join(
        f"    state.runtime['mev_policy_{idx}'] = {idx}" for idx in range(800)
    )
    source = (
        "def run(state, *, rng=None, profile=None, **_):\n"
        f"{assignments}\n"
        "    return state\n"
    )
    policy = replace(default_component_policy(), max_source_bytes=10_000_000)
    outcome = validate_component_handler_code("mev_policy", source, policy=policy)

    assert outcome.report.valid is False
    assert any(item.startswith("ast_node_count_exceeded:") for item in outcome.report.errors)


def test_static_resource_limits_reject_oversized_source_bytes() -> None:
    source = (
        "def run(state, *, rng=None, profile=None, **_):\n"
        + ("    # filler\n" * 3000)
        + "    return state\n"
    )
    policy = replace(default_component_policy(), max_source_bytes=64)
    outcome = validate_component_handler_code("mev_policy", source, policy=policy)

    assert outcome.report.valid is False
    assert any(item.startswith("source_bytes_exceeded:") for item in outcome.report.errors)


def test_dynamic_dry_run_rejects_elapsed_time_budget_violation() -> None:
    source = _source_for("mev_policy_signal")
    policy = replace(default_component_policy(), max_dry_run_elapsed_ms=0.0)
    outcome = validate_component_handler_code(
        "mev_policy",
        source,
        policy=policy,
    )

    assert outcome.report.valid is False
    assert any(
        item.startswith("dry_run_elapsed_budget_exceeded_tick_")
        for item in outcome.report.errors
    )


def test_dynamic_dry_run_rejects_call_count_budget_violation() -> None:
    source = _source_for("mev_policy_signal")
    policy = replace(default_component_policy(), max_dry_run_call_count=0)
    outcome = validate_component_handler_code(
        "mev_policy",
        source,
        policy=policy,
    )

    assert outcome.report.valid is False
    assert "dry_run_call_count_exceeded:1" in outcome.report.errors


def test_dynamic_dry_run_rejects_oversized_telemetry_payload() -> None:
    source = _source_for("mev_policy_metric_series", "[0, 1]")
    policy = replace(default_component_policy(), max_telemetry_collection_size=1)
    outcome = validate_component_handler_code(
        "mev_policy",
        source,
        policy=policy,
    )

    assert outcome.report.valid is False
    assert "telemetry_payload_too_large:mev_policy_metric_series" in outcome.report.errors
