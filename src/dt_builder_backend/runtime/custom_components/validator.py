"""Validation and restricted compilation for custom orchestrator components.

This module is a hardened research/runtime validation boundary, not a hardened
adversarial sandbox. It performs AST checks, restricted builtins, contract
validation, and dry-run execution, but validated handlers are still compiled and
executed in-process.
"""

from __future__ import annotations

import ast
import collections
import copy
import inspect
import math
import random
import re
import time
import typing
from typing import Any, Dict, Mapping

from dt_builder_backend.catalog.block_schemas import validate_block_against_schema
from dt_builder_backend.catalog.node_contracts import get_node_contract, is_replaceable
from dt_builder_backend.interfaces import (
    ComponentSpec,
    VerifierVerdict,
    verdict_from_mapping,
)
from dt_builder_backend.packages.parameter_admission import parameter_defaults_from_mapping
from dt_builder_backend.runtime.engine.state import OrchestratorState

from .contracts import (
    ComponentSafetyPolicy,
    ComponentValidationOutcome,
    ComponentValidationReport,
    CustomComponentSpec,
    NodeHandler,
)

_ALLOWED_STATE_FIELDS = frozenset(
    {"runtime", "config", "block_history", "tick", "max_ticks"}
)
_OVERLAY_MODE = "overlay"
_REPLACE_MODE = "replace"


class _TrackingRuntimeDict(dict[str, Any]):
    """Runtime mapping that records explicit key assignments during dry-run."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.assigned_keys: set[str] = set()

    def __setitem__(self, key: Any, value: Any) -> None:
        if isinstance(key, str):
            self.assigned_keys.add(key)
        super().__setitem__(key, value)

    def update(self, *args: Any, **kwargs: Any) -> None:
        updates: dict[Any, Any] = {}
        if args:
            if len(args) > 1:
                raise TypeError("update expected at most 1 positional argument")
            updates.update(dict(args[0]))
        if kwargs:
            updates.update(kwargs)
        for key, value in updates.items():
            self[key] = value

    def setdefault(self, key: Any, default: Any = None) -> Any:
        if key not in self:
            self[key] = default
            return default
        return self[key]


def _normalize_component_name(name: str) -> str:
    lowered = str(name or "").strip().lower().replace("-", "_")
    normalized = re.sub(r"[^a-z0-9_]+", "_", lowered)
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    if not normalized:
        raise ValueError(
            "component_name must contain at least one alphanumeric character"
        )
    if normalized[0].isdigit():
        normalized = f"c_{normalized}"
    return normalized


def normalize_runtime_prefix(
    component_name: str, runtime_prefix: str | None = None
) -> str:
    """Normalize a runtime prefix to `<name>_` form."""
    if runtime_prefix is not None and str(runtime_prefix).strip():
        prefix = str(runtime_prefix).strip()
    else:
        prefix = _normalize_component_name(component_name)
    prefix = prefix.replace("-", "_")
    if not prefix.endswith("_"):
        prefix = f"{prefix}_"
    return prefix


def default_component_policy() -> ComponentSafetyPolicy:
    """Return default safety policy for synthesized handlers."""
    return ComponentSafetyPolicy()


def _safe_builtins() -> Dict[str, Any]:
    return {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "float": float,
        "int": int,
        "isinstance": isinstance,
        "len": len,
        "list": list,
        "max": max,
        "min": min,
        "pow": pow,
        "range": range,
        "round": round,
        "set": set,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "Exception": Exception,
        "ValueError": ValueError,
        "TypeError": TypeError,
    }


def _attribute_root_name(node: ast.AST) -> str | None:
    current = node
    while isinstance(current, ast.Attribute):
        current = current.value
    if isinstance(current, ast.Name):
        return current.id
    return None


def _normalize_component_mode(value: Any) -> str:
    normalized = str(value or _OVERLAY_MODE).strip().lower()
    return _REPLACE_MODE if normalized == _REPLACE_MODE else _OVERLAY_MODE


def _normalize_optional_component_name(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return _normalize_component_name(text)


def _normalize_allowed_state_read(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("state."):
        text = text.split(".", 1)[1]
    return text


def _normalize_allowed_state_reads(
    component_spec: ComponentSpec | None,
) -> tuple[str, ...]:
    if component_spec is None:
        return tuple()
    values: list[str] = []
    for item in component_spec.allowed_state_reads:
        normalized = _normalize_allowed_state_read(item)
        if normalized and normalized not in values:
            values.append(normalized)
    return tuple(values)


def _normalize_declared_runtime_write(name: Any) -> str:
    key = str(name or "").strip()
    if key.startswith("state.runtime."):
        return key.split(".", 2)[2]
    if key.startswith("runtime."):
        return key.split(".", 1)[1]
    return key


def _normalize_declared_runtime_writes(
    component_spec: ComponentSpec | None,
) -> tuple[str, ...]:
    if component_spec is None:
        return tuple()
    values: list[str] = []
    for item in component_spec.allowed_state_writes:
        normalized = _normalize_declared_runtime_write(item)
        if normalized and normalized not in values:
            values.append(normalized)
    return tuple(values)


def _normalize_runtime_key_sequence(values: Any) -> tuple[str, ...]:
    normalized: list[str] = []
    for item in values or ():
        key = _normalize_declared_runtime_write(item)
        if key and key not in normalized:
            normalized.append(key)
    return tuple(normalized)


def _component_mode(component_spec: ComponentSpec | None) -> str:
    return _normalize_component_mode(
        component_spec.mode if component_spec is not None else None
    )


def _component_replacement_target(component_spec: ComponentSpec | None) -> str | None:
    if component_spec is None:
        return None
    return _normalize_optional_component_name(component_spec.replaces)


def _replacement_mode_enabled(component_spec: ComponentSpec | None) -> bool:
    return _component_mode(component_spec) == _REPLACE_MODE


def _replacement_mode_allowed_state_fields(
    component_spec: ComponentSpec | None,
) -> frozenset[str]:
    declared_reads = frozenset(_normalize_allowed_state_reads(component_spec))
    if declared_reads:
        return declared_reads
    replacement_target = _component_replacement_target(component_spec)
    if replacement_target is not None:
        contract = get_node_contract(replacement_target)
        if contract is not None and contract.replaceable:
            return contract.allowed_state_reads
    return _ALLOWED_STATE_FIELDS


def _check_ast_safety(
    tree: ast.AST,
    report: ComponentValidationReport,
    policy: ComponentSafetyPolicy,
    *,
    allowed_state_fields: frozenset[str],
) -> None:
    report.static_checks["ast_parsed"] = True
    imports_ok = True
    calls_ok = True
    globals_ok = True
    state_contract_ok = True
    ast_node_count_ok = True
    function_count_ok = True
    loop_policy_ok = True

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > int(policy.max_ast_nodes):
        ast_node_count_ok = False
        report.errors.append(f"ast_node_count_exceeded:{node_count}")

    function_defs = sum(
        1 for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    if function_defs > int(policy.max_function_defs):
        function_count_ok = False
        report.errors.append(f"function_definition_count_exceeded:{function_defs}")

    for node in ast.walk(tree):
        if policy.forbid_while_loops and isinstance(node, ast.While):
            loop_policy_ok = False
            report.errors.append("while_loops_are_not_allowed")
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            globals_ok = False
            report.errors.append("global_or_nonlocal_statements_are_not_allowed")
        elif isinstance(node, ast.Attribute):
            if (
                isinstance(node.value, ast.Name)
                and node.value.id == "state"
                and node.attr not in allowed_state_fields
            ):
                state_contract_ok = False
                report.errors.append(f"disallowed_state_attribute:{node.attr}")
        elif isinstance(node, ast.Subscript):
            if isinstance(node.value, ast.Name) and node.value.id == "state":
                state_contract_ok = False
                report.errors.append("state_mapping_access_not_allowed")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in policy.allowed_import_roots:
                    imports_ok = False
                    report.errors.append(f"disallowed_import:{alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").strip()
            root = module.split(".", 1)[0] if module else ""
            if root not in policy.allowed_import_roots:
                imports_ok = False
                report.errors.append(f"disallowed_import_from:{module}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in policy.forbidden_name_calls:
                    calls_ok = False
                    report.errors.append(f"disallowed_call:{node.func.id}")
            elif isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "state"
                    and node.func.attr == "get"
                ):
                    state_contract_ok = False
                    report.errors.append("state_mapping_get_not_allowed")
                root = _attribute_root_name(node.func)
                if root and root in policy.forbidden_attribute_roots:
                    calls_ok = False
                    report.errors.append(
                        f"disallowed_attribute_call:{root}.{node.func.attr}"
                    )
        elif isinstance(node, ast.Compare):
            if (
                len(node.ops) == 1
                and len(node.comparators) == 1
                and isinstance(node.comparators[0], ast.Name)
                and node.comparators[0].id == "state"
                and isinstance(node.ops[0], (ast.In, ast.NotIn))
            ):
                state_contract_ok = False
                report.errors.append("state_membership_check_not_allowed")

    report.static_checks["imports_allowlist"] = imports_ok
    report.static_checks["forbidden_calls"] = calls_ok
    report.static_checks["global_nonlocal"] = globals_ok
    report.static_checks["state_contract"] = state_contract_ok
    report.static_checks["ast_node_count"] = ast_node_count_ok
    report.static_checks["function_count"] = function_count_ok
    report.static_checks["loop_policy"] = loop_policy_ok


def _compile_handler(
    source_code: str, report: ComponentValidationReport
) -> NodeHandler | None:
    sandbox_globals: Dict[str, Any] = {
        "__builtins__": _safe_builtins(),
        "math": math,
        "random": random,
        "collections": collections,
        "typing": typing,
        "Any": typing.Any,
        "OrchestratorState": OrchestratorState,
    }
    sandbox_locals: Dict[str, Any] = {}
    try:
        compiled = compile(source_code, "<custom_component>", "exec")
        exec(compiled, sandbox_globals, sandbox_locals)  # noqa: S102
    except Exception as exc:
        report.static_checks["compile_exec"] = False
        report.errors.append(f"compile_or_exec_failed:{exc}")
        return None

    run_fn = sandbox_locals.get("run")
    if run_fn is None:
        run_fn = sandbox_globals.get("run")
    if not callable(run_fn):
        report.static_checks["run_callable"] = False
        report.errors.append("missing_callable_run_function")
        return None

    report.static_checks["compile_exec"] = True
    report.static_checks["run_callable"] = True
    return typing.cast(NodeHandler, run_fn)


def _validate_signature(run_fn: NodeHandler, report: ComponentValidationReport) -> None:
    signature_ok = True
    kwonly_ok = True
    var_kw_ok = True
    try:
        signature = inspect.signature(run_fn)
    except Exception as exc:
        report.static_checks["signature"] = False
        report.errors.append(f"signature_introspection_failed:{exc}")
        return

    params = list(signature.parameters.values())
    if not params:
        signature_ok = False
        report.errors.append("signature_missing_state_parameter")
    else:
        state_param = params[0]
        if state_param.name != "state":
            signature_ok = False
            report.errors.append("first_parameter_must_be_state")
        if state_param.kind not in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            signature_ok = False
            report.errors.append("state_parameter_must_be_positional")

    kwonly = {
        param.name: param
        for param in params
        if param.kind == inspect.Parameter.KEYWORD_ONLY
    }
    if "rng" not in kwonly or "profile" not in kwonly:
        kwonly_ok = False
        report.errors.append("signature_requires_kwonly_rng_and_profile")

    has_var_kw = any(param.kind == inspect.Parameter.VAR_KEYWORD for param in params)
    if not has_var_kw:
        var_kw_ok = False
        report.errors.append("signature_requires_var_keyword_parameter")

    report.static_checks["signature"] = signature_ok
    report.static_checks["kwonly_rng_profile"] = kwonly_ok
    report.static_checks["var_keyword"] = var_kw_ok


def _check_runtime_value(
    path: str,
    value: Any,
    *,
    policy: ComponentSafetyPolicy,
    report: ComponentValidationReport,
) -> None:
    lowered_path = path.lower()
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        for token in policy.enforce_nonnegative_for_tokens:
            if token in lowered_path and value < 0:
                report.errors.append(f"negative_value_not_allowed:{path}")
                return
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            report.errors.append(f"non_finite_numeric_value:{path}")
            return
        for token in policy.enforce_nonnegative_for_tokens:
            if token in lowered_path and value < 0.0:
                report.errors.append(f"negative_value_not_allowed:{path}")
                return
        return
    if value is None or isinstance(value, str):
        return
    if isinstance(value, (list, tuple, set)):
        if any(token in lowered_path for token in policy.forbidden_collection_tokens):
            report.errors.append(f"raw_collection_telemetry_not_allowed:{path}")
            return
        if path.startswith("runtime.") and len(value) > int(policy.max_telemetry_collection_size):
            report.errors.append(f"telemetry_payload_too_large:{path.split('.', 1)[1]}")
            return
        if len(value) > policy.max_collection_size:
            report.errors.append(f"collection_too_large:{path}")
            return
        for index, item in enumerate(value):
            _check_runtime_value(
                f"{path}[{index}]",
                item,
                policy=policy,
                report=report,
            )
        return
    if isinstance(value, dict):
        if any(token in lowered_path for token in policy.forbidden_collection_tokens):
            report.errors.append(f"raw_collection_telemetry_not_allowed:{path}")
            return
        if path.startswith("runtime.") and len(value) > int(policy.max_telemetry_collection_size):
            report.errors.append(f"telemetry_payload_too_large:{path.split('.', 1)[1]}")
            return
        if len(value) > policy.max_collection_size:
            report.errors.append(f"mapping_too_large:{path}")
            return
        for key, item in value.items():
            key_repr = str(key)
            _check_runtime_value(
                f"{path}.{key_repr}",
                item,
                policy=policy,
                report=report,
            )
        return
    report.errors.append(
        f"unsupported_runtime_value_type:{path}:{type(value).__name__}"
    )


def _non_runtime_scope_snapshot(state: OrchestratorState) -> Dict[str, Any]:
    return {
        "tick": state.tick,
        "max_ticks": state.max_ticks,
        "seed": state.seed,
        "profile_name": state.profile_name,
        "profile_metadata": copy.deepcopy(state.profile_metadata),
        "config": copy.deepcopy(state.config),
        "metadata": copy.deepcopy(state.metadata),
        "block_history": copy.deepcopy(state.block_history),
        "tick_telemetry": copy.deepcopy(state.tick_telemetry),
        "policy_events": copy.deepcopy(state.policy_events),
        "safety_events": copy.deepcopy(state.safety_events),
        "invariant_violations": copy.deepcopy(state.invariant_violations),
        "backend_name": state.backend_name,
        "backend_metrics": copy.deepcopy(state.backend_metrics),
        "simulation_completed": state.simulation_completed,
        "simulation_failed": state.simulation_failed,
        "failure_reason": state.failure_reason,
    }


def _replacement_contract_shared_writes(
    component_spec: ComponentSpec | None,
) -> frozenset[str]:
    """Return the shared (non-prefixed) write keys from the node contract."""
    replacement_target = _component_replacement_target(component_spec)
    if replacement_target is None:
        return frozenset()
    contract = get_node_contract(replacement_target)
    if contract is None or not contract.replaceable:
        return frozenset()
    return contract.allowed_state_writes


def _normalize_runtime_key_for_contract(
    key: str,
    *,
    runtime_prefix: str,
    component_spec: ComponentSpec | None,
) -> str:
    normalized = _normalize_declared_runtime_write(key)
    if _replacement_mode_enabled(component_spec):
        return normalized
    if normalized.startswith(runtime_prefix):
        return normalized
    if "." in normalized:
        return normalized
    return f"{runtime_prefix}{normalized}"


def _allowed_runtime_write_keys(
    *,
    runtime_prefix: str,
    component_spec: ComponentSpec | None,
) -> frozenset[str]:
    if not _replacement_mode_enabled(component_spec):
        return frozenset()
    shared = _replacement_contract_shared_writes(component_spec)
    declared = frozenset(
        _normalize_runtime_key_for_contract(
            key,
            runtime_prefix=runtime_prefix,
            component_spec=component_spec,
        )
        for key in _normalize_declared_runtime_writes(component_spec)
    )
    return shared | declared


def _runtime_key_allowed_for_component(
    key: str,
    *,
    runtime_prefix: str,
    component_spec: ComponentSpec | None,
) -> bool:
    if not _replacement_mode_enabled(component_spec):
        return key.startswith(runtime_prefix)
    allowed = _allowed_runtime_write_keys(
        runtime_prefix=runtime_prefix,
        component_spec=component_spec,
    )
    return key in allowed


def _run_handler_sequence(
    run_fn: NodeHandler,
    *,
    runtime_prefix: str,
    policy: ComponentSafetyPolicy,
    dry_run_ticks: int,
    seed: int,
    initial_config: Mapping[str, Any] | None = None,
    component_spec: ComponentSpec | None = None,
) -> tuple[Dict[str, Any] | None, list[str], Dict[str, bool]]:
    errors: list[str] = []
    checks = {
        "dry_run": True,
        "runtime_scope": True,
        "runtime_invariants": True,
        "elapsed_budget": True,
        "call_budget": True,
    }

    # Resolve replacement contract for dry-run seeding and block_history rules.
    replacement_target = _component_replacement_target(component_spec)
    contract = (
        get_node_contract(replacement_target)
        if replacement_target is not None and _replacement_mode_enabled(component_spec)
        else None
    )
    may_write_block_history = contract is not None and contract.may_write_block_history
    required_outputs = (
        contract.required_outputs if contract is not None else frozenset()
    )

    # Seed runtime from the node contract's initial_runtime for replacement dry-run.
    # Exclude the handler's own required outputs so that required-output
    # enforcement is not satisfied by the seed alone.
    initial_runtime: Dict[str, Any] = {}
    if contract is not None and contract.initial_runtime:
        for seed_key, seed_value in contract.initial_runtime.items():
            if seed_key not in required_outputs:
                initial_runtime[seed_key] = seed_value

    rng = random.Random(seed)
    state = OrchestratorState(
        tick=0,
        max_ticks=max(1, int(dry_run_ticks)),
        seed=seed,
        profile_name="deterministic_opt",
        profile_metadata={},
        config=dict(initial_config or {}),
        metadata={"validation_mode": True},
        runtime=dict(initial_runtime),
        backend_name="core",
    )

    runtime_snapshots: list[Dict[str, Any]] = []
    call_count = 0

    for tick in range(1, max(1, int(dry_run_ticks)) + 1):
        call_count += 1
        if call_count > int(policy.max_dry_run_call_count):
            checks["call_budget"] = False
            errors.append(f"dry_run_call_count_exceeded:{call_count}")
            break
        state.tick = tick
        state.runtime = _TrackingRuntimeDict(state.runtime)
        before_runtime = copy.deepcopy(dict(state.runtime))
        before_non_runtime_scope = _non_runtime_scope_snapshot(state)
        before_block_history_len = len(state.block_history)
        before_block_history_snapshot = (
            copy.deepcopy(state.block_history) if may_write_block_history else None
        )
        started_at = time.perf_counter()
        try:
            result = run_fn(state, rng=rng, profile=None)
        except Exception as exc:
            checks["dry_run"] = False
            errors.append(f"dry_run_exception_tick_{tick}:{exc}")
            break
        elapsed_ms = (time.perf_counter() - started_at) * 1000.0
        if elapsed_ms > float(policy.max_dry_run_elapsed_ms):
            checks["elapsed_budget"] = False
            errors.append(f"dry_run_elapsed_budget_exceeded_tick_{tick}:{elapsed_ms:.3f}")
            break
        if not isinstance(result, OrchestratorState):
            checks["dry_run"] = False
            errors.append(f"dry_run_invalid_return_type_tick_{tick}")
            break

        # -- Non-runtime scope immutability check --
        for field_name, before_value in before_non_runtime_scope.items():
            if may_write_block_history and field_name == "block_history":
                continue  # block_history is checked separately below
            after_value = copy.deepcopy(getattr(result, field_name))
            if before_value != after_value:
                checks["runtime_scope"] = False
                errors.append(f"state_scope_violation:{field_name}")

        # -- Block-history append-only enforcement --
        if may_write_block_history:
            after_len = len(result.block_history)
            appended = after_len - before_block_history_len
            if appended > 1:
                checks["runtime_scope"] = False
                errors.append("block_history_multi_append_per_tick")
            if appended < 0:
                checks["runtime_scope"] = False
                errors.append("block_history_entries_removed")
            # Verify pre-existing entries are unchanged.
            if before_block_history_snapshot is not None:
                for idx in range(min(before_block_history_len, after_len)):
                    if result.block_history[idx] != before_block_history_snapshot[idx]:
                        checks["runtime_scope"] = False
                        errors.append("block_history_mutation_not_append_only")
                        break
        else:
            # Overlay / non-block-history nodes: any block_history change is a violation.
            after_bh = copy.deepcopy(result.block_history)
            before_bh = before_non_runtime_scope.get("block_history", [])
            if after_bh != before_bh:
                checks["runtime_scope"] = False
                errors.append("state_scope_violation:block_history")

        # -- Runtime key mutation check --
        changed_keys = set()
        after_runtime = result.runtime
        assigned_keys = set(getattr(after_runtime, "assigned_keys", set()))
        all_keys = set(before_runtime.keys()) | set(after_runtime.keys())
        sentinel = object()
        for key in all_keys:
            before_value = before_runtime.get(key, sentinel)
            after_value = after_runtime.get(key, sentinel)
            if before_value != after_value:
                changed_keys.add(key)

        for key in changed_keys:
            if not isinstance(key, str):
                checks["runtime_scope"] = False
                errors.append(f"runtime_key_must_be_string:{key!r}")
                continue
            if not _runtime_key_allowed_for_component(
                key,
                runtime_prefix=runtime_prefix,
                component_spec=component_spec,
            ):
                checks["runtime_scope"] = False
                errors.append(f"runtime_scope_violation:{key}")

        # -- Block schema validation for newly appended blocks --
        declared_schema = (
            component_spec.produced_block_schema if component_spec is not None else None
        )
        if may_write_block_history and declared_schema:
            for block_idx in range(before_block_history_len, len(result.block_history)):
                schema_errors = validate_block_against_schema(
                    result.block_history[block_idx],
                    declared_schema,
                )
                for schema_err in schema_errors:
                    checks["runtime_scope"] = False
                    errors.append(schema_err)

        # -- Required-output enforcement --
        # Check that each required output key exists in state.runtime and was
        # explicitly assigned during this tick. The compile-time spec contract
        # already ensures the handler declares these keys; the dry-run check
        # catches handlers that crash or skip required writes.
        for required_key in required_outputs:
            if required_key not in result.runtime:
                checks["runtime_scope"] = False
                errors.append(f"missing_required_output:{required_key}")
                continue
            if required_key not in assigned_keys:
                checks["runtime_scope"] = False
                errors.append(f"missing_required_output_write:{required_key}")

        # -- Runtime value safety check --
        for key, value in result.runtime.items():
            report = ComponentValidationReport(
                component_name="runtime_probe",
                runtime_prefix=runtime_prefix,
                valid=False,
            )
            _check_runtime_value(
                f"runtime.{key}",
                value,
                policy=policy,
                report=report,
            )
            if report.errors:
                checks["runtime_invariants"] = False
                errors.extend(report.errors)

        if len(result.runtime) > int(policy.max_runtime_keys):
            checks["runtime_invariants"] = False
            errors.append(f"runtime_key_count_exceeded:{len(result.runtime)}")

        runtime_snapshots.append(copy.deepcopy(dict(result.runtime)))
        if errors:
            checks["runtime_invariants"] = False
            break

    summary = {
        "final_runtime": copy.deepcopy(dict(state.runtime)),
        "runtime_snapshots": runtime_snapshots,
        "policy_events": copy.deepcopy(state.policy_events),
        "safety_events": copy.deepcopy(state.safety_events),
        "invariant_violations": list(state.invariant_violations),
        "simulation_failed": state.simulation_failed,
        "failure_reason": state.failure_reason,
    }
    return summary, errors, checks


def _apply_sequence_report(
    *,
    report: ComponentValidationReport,
    errors: list[str],
    checks: Mapping[str, bool],
) -> None:
    for key, value in checks.items():
        report.dynamic_checks[key] = bool(value)
    report.errors.extend(errors)


def _normalize_declared_runtime_key(
    name: str,
    runtime_prefix: str,
    *,
    component_spec: ComponentSpec | None = None,
) -> str:
    return _normalize_runtime_key_for_contract(
        name,
        runtime_prefix=runtime_prefix,
        component_spec=component_spec,
    )


def _check_component_spec_contract(
    *,
    component_name: str,
    runtime_prefix: str,
    component_spec: ComponentSpec,
    report: ComponentValidationReport,
) -> None:
    if _normalize_component_name(component_spec.name) != component_name:
        report.errors.append("component_spec_name_mismatch")

    spec_prefix = normalize_runtime_prefix(
        component_spec.name,
        component_spec.runtime_prefix,
    )
    if spec_prefix != runtime_prefix:
        report.errors.append("component_spec_runtime_prefix_mismatch")

    if not component_spec.telemetry:
        report.errors.append("component_spec_requires_telemetry")

    if _replacement_mode_enabled(component_spec):
        replacement_target = _component_replacement_target(component_spec)
        if not is_replaceable(component_name):
            report.errors.append(
                f"replacement_mode_not_supported_for_node:{component_name}"
            )
        if replacement_target != component_name:
            report.errors.append(
                f"replacement_mode_requires_replaces_self:{component_name}"
            )
        contract = get_node_contract(component_name)
        if contract is None or not contract.replaceable:
            report.errors.append(f"no_replacement_contract_for_node:{component_name}")
        else:
            contract_reads = contract.allowed_state_reads
            declared_reads = frozenset(_normalize_allowed_state_reads(component_spec))
            if declared_reads != contract_reads:
                report.errors.append(
                    f"replacement_mode_requires_read_contract:{component_name}"
                )
            contract_shared_writes = contract.allowed_state_writes
            declared_allowed_writes = frozenset(
                _allowed_runtime_write_keys(
                    runtime_prefix=runtime_prefix,
                    component_spec=component_spec,
                )
            )
            if not contract_shared_writes.issubset(declared_allowed_writes):
                report.errors.append(
                    f"replacement_mode_requires_canonical_writes:{component_name}"
                )
            invalid_private_writes = {
                key
                for key in declared_allowed_writes
                if key not in contract_shared_writes
                and not key.startswith(runtime_prefix)
            }
            for key in sorted(invalid_private_writes):
                report.errors.append(
                    f"replacement_mode_private_write_requires_prefix:{key}"
                )
            provided_runtime_keys = frozenset(
                _normalize_runtime_key_sequence(component_spec.provided_runtime_keys)
            )
            if not contract_shared_writes.issubset(provided_runtime_keys):
                report.errors.append(
                    f"replacement_mode_requires_canonical_provided_runtime_keys:{component_name}"
                )
            if (
                contract.may_write_block_history
                and not component_spec.produced_block_schema
            ):
                report.errors.append(
                    f"replacement_execution_requires_produced_block_schema:{component_name}"
                )

    shared_writes = _replacement_contract_shared_writes(component_spec)
    for key in (*component_spec.writes, *component_spec.telemetry):
        normalized = _normalize_declared_runtime_key(
            str(key),
            runtime_prefix,
            component_spec=component_spec,
        )
        if _replacement_mode_enabled(component_spec):
            if normalized not in shared_writes and not normalized.startswith(
                runtime_prefix
            ):
                report.errors.append(f"component_spec_runtime_scope_violation:{key}")
        elif not normalized.startswith(runtime_prefix):
            report.errors.append(f"component_spec_runtime_scope_violation:{key}")


def _check_component_observability(
    *,
    runtime_prefix: str,
    component_spec: ComponentSpec,
    summary: Mapping[str, Any],
    policy: ComponentSafetyPolicy,
    report: ComponentValidationReport,
) -> None:
    observed_runtime = {
        str(key) for key in dict(summary.get("final_runtime") or {}).keys() if str(key)
    }

    missing_writes: list[str] = []
    for raw in component_spec.writes:
        normalized = _normalize_declared_runtime_key(
            str(raw),
            runtime_prefix,
            component_spec=component_spec,
        )
        if normalized not in observed_runtime:
            missing_writes.append(normalized)
    if missing_writes:
        report.warnings.extend(
            f"declared_write_not_observed:{name}" for name in missing_writes
        )
    report.dynamic_checks["declared_writes_observed"] = not missing_writes

    missing_telemetry: list[str] = []
    for raw in component_spec.telemetry:
        normalized = _normalize_declared_runtime_key(
            str(raw),
            runtime_prefix,
            component_spec=component_spec,
        )
        if normalized not in observed_runtime:
            missing_telemetry.append(normalized)
    if missing_telemetry:
        report.errors.extend(
            f"missing_required_telemetry:{name}" for name in missing_telemetry
        )
    report.dynamic_checks["telemetry_coverage"] = not missing_telemetry
    telemetry_budget_ok = True
    for raw in component_spec.telemetry:
        normalized = _normalize_declared_runtime_key(
            str(raw),
            runtime_prefix,
            component_spec=component_spec,
        )
        value = dict(summary.get("final_runtime") or {}).get(normalized)
        if isinstance(value, (list, tuple, set, dict)):
            size = len(value)
            if size > int(policy.max_telemetry_collection_size):
                telemetry_budget_ok = False
                report.errors.append(f"telemetry_payload_too_large:{normalized}")
    report.dynamic_checks["telemetry_payload_budget"] = telemetry_budget_ok

    relevant_violations = {
        str(item)
        for item in summary.get("invariant_violations", [])
        if str(item) in {str(name) for name in component_spec.invariants}
    }
    if relevant_violations:
        report.errors.extend(
            f"invariant_violation_detected:{name}"
            for name in sorted(relevant_violations)
        )
    report.dynamic_checks["invariant_pack"] = not relevant_violations


def _check_benchmark_fit(
    *,
    component_spec: ComponentSpec,
    benchmark_scores: Mapping[str, Any] | None,
    default_tolerance: float,
    report: ComponentValidationReport,
) -> None:
    if not component_spec.calibration_targets:
        report.dynamic_checks["benchmark_fit"] = True
        return

    if not benchmark_scores:
        report.errors.append("benchmark_scores_required_for_calibration_targets")
        report.dynamic_checks["benchmark_fit"] = False
        return

    ok = True
    for metric_name, raw_target in component_spec.calibration_targets.items():
        tolerance = float(default_tolerance)
        target_value = raw_target
        if isinstance(raw_target, Mapping):
            target_value = raw_target.get("target", raw_target.get("value"))
            if raw_target.get("tolerance") is not None:
                try:
                    tolerance = float(raw_target.get("tolerance"))
                except (TypeError, ValueError):
                    tolerance = float(default_tolerance)

        actual_value = benchmark_scores.get(metric_name)
        if not isinstance(target_value, (int, float)):
            report.warnings.append(f"non_numeric_calibration_target:{metric_name}")
            continue
        if not isinstance(actual_value, (int, float)):
            ok = False
            report.errors.append(f"missing_benchmark_score:{metric_name}")
            continue

        if abs(float(actual_value) - float(target_value)) > tolerance:
            ok = False
            report.errors.append(f"benchmark_fit_out_of_tolerance:{metric_name}")

    report.dynamic_checks["benchmark_fit"] = ok


def _check_determinism(
    run_fn: NodeHandler,
    *,
    runtime_prefix: str,
    policy: ComponentSafetyPolicy,
    dry_run_ticks: int,
    initial_config: Mapping[str, Any] | None,
    component_spec: ComponentSpec | None,
    report: ComponentValidationReport,
) -> None:
    first_summary, first_errors, first_checks = _run_handler_sequence(
        run_fn,
        runtime_prefix=runtime_prefix,
        policy=policy,
        dry_run_ticks=dry_run_ticks,
        seed=0,
        initial_config=initial_config,
        component_spec=component_spec,
    )
    second_summary, second_errors, second_checks = _run_handler_sequence(
        run_fn,
        runtime_prefix=runtime_prefix,
        policy=policy,
        dry_run_ticks=dry_run_ticks,
        seed=0,
        initial_config=initial_config,
        component_spec=component_spec,
    )

    if (
        first_errors
        or second_errors
        or not all(first_checks.values())
        or not all(second_checks.values())
    ):
        report.dynamic_checks["determinism"] = False
        report.errors.append("determinism_prerequisite_failed")
        return

    if first_summary != second_summary:
        report.dynamic_checks["determinism"] = False
        report.errors.append("non_deterministic_dry_run")
        return

    report.dynamic_checks["determinism"] = True


def _normalize_verifier_verdict(
    verifier_verdict: VerifierVerdict | Mapping[str, Any] | None,
) -> VerifierVerdict | None:
    if verifier_verdict is None:
        return None
    if isinstance(verifier_verdict, VerifierVerdict):
        return verifier_verdict
    return verdict_from_mapping(verifier_verdict)


def validate_component_handler_code(
    component_name: str,
    source_code: str,
    *,
    runtime_prefix: str | None = None,
    policy: ComponentSafetyPolicy | None = None,
    dry_run_ticks: int | None = None,
    component_spec: ComponentSpec | None = None,
    verifier_verdict: VerifierVerdict | Mapping[str, Any] | None = None,
    benchmark_scores: Mapping[str, Any] | None = None,
    benchmark_tolerance: float = 0.0,
) -> ComponentValidationOutcome:
    """Validate and compile a generated handler against safety constraints."""
    active_policy = policy or default_component_policy()
    normalized_name = _normalize_component_name(component_name)
    normalized_prefix = normalize_runtime_prefix(normalized_name, runtime_prefix)

    report = ComponentValidationReport(
        component_name=normalized_name,
        runtime_prefix=normalized_prefix,
        valid=False,
    )
    source_size = len(source_code.encode("utf-8"))
    if source_size > int(active_policy.max_source_bytes):
        report.static_checks["source_bytes"] = False
        report.errors.append(f"source_bytes_exceeded:{source_size}")
        return ComponentValidationOutcome(report=report, handler=None)
    report.static_checks["source_bytes"] = True

    try:
        tree = ast.parse(source_code, filename=f"{normalized_name}.py", mode="exec")
    except SyntaxError as exc:
        report.static_checks["ast_parsed"] = False
        report.errors.append(f"syntax_error:{exc}")
        return ComponentValidationOutcome(report=report, handler=None)

    _check_ast_safety(
        tree,
        report,
        active_policy,
        allowed_state_fields=_replacement_mode_allowed_state_fields(component_spec),
    )
    run_fn = _compile_handler(source_code, report)
    if run_fn is not None:
        _validate_signature(run_fn, report)

    if component_spec is not None:
        _check_component_spec_contract(
            component_name=normalized_name,
            runtime_prefix=normalized_prefix,
            component_spec=component_spec,
            report=report,
        )

    normalized_verdict = _normalize_verifier_verdict(verifier_verdict)
    if normalized_verdict is not None and normalized_verdict.verdict != "PASS":
        report.errors.append(f"verifier_verdict_not_pass:{normalized_verdict.verdict}")
        report.dynamic_checks["verifier_gate"] = False
    elif normalized_verdict is not None:
        report.dynamic_checks["verifier_gate"] = True

    if report.errors or run_fn is None:
        report.valid = False
        return ComponentValidationOutcome(report=report, handler=None)

    ticks = (
        max(1, int(dry_run_ticks))
        if dry_run_ticks is not None
        else max(1, int(active_policy.dry_run_ticks))
    )
    initial_config = (
        parameter_defaults_from_mapping(component_spec.parameters)
        if component_spec is not None
        else {}
    )
    summary, errors, checks = _run_handler_sequence(
        run_fn,
        runtime_prefix=normalized_prefix,
        policy=active_policy,
        dry_run_ticks=ticks,
        seed=0,
        initial_config=initial_config,
        component_spec=component_spec,
    )
    _apply_sequence_report(report=report, errors=errors, checks=checks)

    if summary is not None and component_spec is not None:
        _check_component_observability(
            runtime_prefix=normalized_prefix,
            component_spec=component_spec,
            summary=summary,
            policy=active_policy,
            report=report,
        )
        _check_benchmark_fit(
            component_spec=component_spec,
            benchmark_scores=benchmark_scores,
            default_tolerance=benchmark_tolerance,
            report=report,
        )

    if len(report.errors) == 0:
        _check_determinism(
            run_fn,
            runtime_prefix=normalized_prefix,
            policy=active_policy,
            dry_run_ticks=ticks,
            initial_config=initial_config,
            component_spec=component_spec,
            report=report,
        )

    if component_spec is not None and _replacement_mode_enabled(component_spec):
        report.dynamic_checks["replacement_contract"] = len(report.errors) == 0
    report.valid = len(report.errors) == 0
    return ComponentValidationOutcome(
        report=report, handler=run_fn if report.valid else None
    )


def materialize_custom_component_spec(
    *,
    component_spec: ComponentSpec,
    source_code: str,
    validation_outcome: ComponentValidationOutcome,
    verifier_verdict: VerifierVerdict | Mapping[str, Any],
    metadata: Mapping[str, Any] | None = None,
) -> CustomComponentSpec:
    """Create a runtime registration payload once all gates have passed."""
    verdict = _normalize_verifier_verdict(verifier_verdict)
    if verdict is None or verdict.verdict != "PASS":
        raise ValueError("custom_component_requires_pass_verifier_verdict")
    if not validation_outcome.report.valid or validation_outcome.handler is None:
        raise ValueError("custom_component_requires_valid_validation_report")

    normalized_name = _normalize_component_name(component_spec.name)
    runtime_prefix = normalize_runtime_prefix(
        component_spec.name,
        component_spec.runtime_prefix,
    )
    payload_metadata = dict(component_spec.metadata)
    payload_metadata.update(dict(metadata or {}))
    payload_metadata.setdefault("telemetry", list(component_spec.telemetry))
    payload_metadata.setdefault("invariants", list(component_spec.invariants))
    payload_metadata.setdefault(
        "calibration_targets", dict(component_spec.calibration_targets)
    )

    return CustomComponentSpec(
        name=normalized_name,
        runtime_prefix=runtime_prefix,
        source_code=source_code,
        handler=validation_outcome.handler,
        insert_after=component_spec.insert_after,
        mode=_component_mode(component_spec),
        replaces=_component_replacement_target(component_spec),
        allowed_state_reads=tuple(_normalize_allowed_state_reads(component_spec)),
        allowed_state_writes=tuple(_normalize_declared_runtime_writes(component_spec)),
        required_runtime_keys=tuple(
            _normalize_runtime_key_sequence(component_spec.required_runtime_keys)
        ),
        provided_runtime_keys=tuple(
            _normalize_runtime_key_sequence(component_spec.provided_runtime_keys)
        ),
        produced_block_schema=component_spec.produced_block_schema,
        component_spec=component_spec,
        verifier_verdict=verdict,
        validation_report=validation_outcome.report,
        metadata=payload_metadata,
    )


__all__ = [
    "default_component_policy",
    "materialize_custom_component_spec",
    "normalize_runtime_prefix",
    "validate_component_handler_code",
]
