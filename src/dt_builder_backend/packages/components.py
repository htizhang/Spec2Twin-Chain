"""Package-scoped custom component authoring for canonical request-native builds."""

from __future__ import annotations

import ast
from dataclasses import asdict, replace
import json
import re
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence, cast

from dt_builder_backend.builder.shared import extract_json
from dt_builder_backend.interfaces import (
    ComponentSpec,
    WorkerClient,
    WorkerRequest,
    verdict_from_mapping,
)
from dt_builder_backend.orchestration import (
    build_orchestration_rules as _shared_orchestration_rules,
    normalize_orchestration_metadata as _shared_orchestration_metadata,
)
from dt_builder_backend.packages.contracts import (
    CustomComponentArtifact,
    DesignBrief,
    RuntimeCapabilityContract,
)
from dt_builder_backend.packages.runtime_capabilities import (
    build_runtime_capability_prompt_context,
)
from dt_builder_backend.packages.authoring_contracts import (
    ComponentAuthoringContract,
    compile_parameter_surface,
    resolve_component_authoring_contract,
)
from dt_builder_backend.runtime.custom_components import (
    normalize_runtime_prefix,
    validate_component_handler_code,
)

from dt_builder_backend.catalog.node_contracts import get_node_contract, is_replaceable
from dt_builder_backend.catalog.parameter_registry import (
    parameter_registry_prompt_fragment,
)

_ALLOWED_STATE_FIELDS = frozenset(
    {"runtime", "config", "block_history", "tick", "max_ticks"}
)
_OVERLAY_MODE = "overlay"
_REPLACE_MODE = "replace"
_CUSTOM_COMPONENT_REFINEMENT_ATTEMPTS = 3
_COMPONENT_GENERATION_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "source_code": {"type": "string"},
        "component_spec": {"type": "object"},
        "reads": {"type": "array"},
        "writes": {"type": "array"},
        "telemetry": {"type": "array"},
        "parameters": {"type": "object"},
        "metadata": {"type": "object"},
    },
    "required": ["source_code"],
    "additionalProperties": False,
}
_COMPONENT_VERDICT_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string"},
        "confidence": {"type": ["number", "string"]},
        "required_fixes": {"type": "array", "items": {"type": ["string", "object"]}},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "metadata": {"type": "object"},
    },
    "required": ["verdict", "required_fixes"],
    "additionalProperties": False,
}


def _orchestration_metadata(
    benchmark_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return _shared_orchestration_metadata(benchmark_metadata)


def _orchestration_rules(benchmark_metadata: Mapping[str, Any] | None) -> list[str]:
    return _shared_orchestration_rules(
        benchmark_metadata,
        task_label="component-authoring task",
        final_artifact="JSON object",
    )


def _orchestration_task_kind(benchmark_metadata: Mapping[str, Any] | None) -> str:
    orchestration = _orchestration_metadata(benchmark_metadata)
    return (
        str(
            orchestration.get(
                "orchestration_session_label", "request_build_orchestration"
            )
        ).strip()
        or "request_build_orchestration"
    )


def _orchestration_session_id(benchmark_metadata: Mapping[str, Any] | None) -> str:
    orchestration = _orchestration_metadata(benchmark_metadata)
    redesign_session_id = str(orchestration.get("redesign_session_id", "")).strip()
    if redesign_session_id:
        return redesign_session_id
    return str(orchestration.get("build_session_id", "")).strip()


def _should_reuse_component_session_for_verifier(
    *,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None,
    resolved_worker_cwd: str,
    verifier_client: WorkerClient,
    verifier_name: str,
    verifier_bundle_paths: Sequence[str],
    verifier_bundle_manifest_path: str | None,
    resolved_verifier_cwd: str,
) -> bool:
    if verifier_client is not worker_client:
        return False
    if str(verifier_name or "").strip() != str(worker_name or "").strip():
        return False
    if resolved_worker_cwd != resolved_verifier_cwd:
        return False
    if tuple(str(item) for item in bundle_paths) != tuple(
        str(item) for item in verifier_bundle_paths
    ):
        return False
    return (
        str(bundle_manifest_path or "").strip()
        == str(verifier_bundle_manifest_path or "").strip()
    )


def _normalize_component_name(name: str) -> str:
    lowered = str(name or "").strip().lower().replace("-", "_")
    normalized = re.sub(r"[^a-z0-9_]+", "_", lowered)
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    if not normalized:
        raise ValueError("custom_component_name_required")
    if normalized[0].isdigit():
        normalized = f"c_{normalized}"
    return normalized


def _normalize_component_mode(value: Any) -> str:
    normalized = str(value or _OVERLAY_MODE).strip().lower()
    return _REPLACE_MODE if normalized == _REPLACE_MODE else _OVERLAY_MODE


def _normalize_optional_component_name(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return _normalize_component_name(text)


def _normalize_runtime_contract_key(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("state.runtime."):
        return text.split(".", 2)[2]
    if text.startswith("runtime."):
        return text.split(".", 1)[1]
    return text


def _normalize_runtime_key_sequence(value: Any) -> tuple[str, ...]:
    return tuple(
        _normalize_runtime_contract_key(item) for item in _coerce_string_sequence(value)
    )


def _runtime_key_literals(source_code: str) -> list[str]:
    import ast

    try:
        tree = ast.parse(source_code, mode="exec")
    except SyntaxError:
        return []

    keys: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Subscript):
            continue
        value = node.value
        if not (
            isinstance(value, ast.Attribute)
            and value.attr == "runtime"
            and isinstance(value.value, ast.Name)
            and value.value.id == "state"
        ):
            continue
        literal: str | None = None
        slice_node = node.slice
        if isinstance(slice_node, ast.Constant) and isinstance(slice_node.value, str):
            literal = slice_node.value
        elif isinstance(
            slice_node, ast.Index
        ):  # pragma: no cover - py<3.9 compatibility
            index_value = slice_node.value
            if isinstance(index_value, ast.Constant) and isinstance(
                index_value.value, str
            ):
                literal = index_value.value
        if literal is not None and literal not in keys:
            keys.append(literal)
    return keys


def _string_literal(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value)
    if isinstance(node, ast.Index):  # pragma: no cover - py<3.9 compatibility
        return _string_literal(node.value)
    return None


class _OrchestratorStateSyntaxNormalizer(ast.NodeTransformer):
    def _state_field(self, node: ast.AST) -> str | None:
        field = _string_literal(node)
        if field in _ALLOWED_STATE_FIELDS:
            return field
        return None

    @staticmethod
    def _state_attr(
        field: str, *, ctx: ast.expr_context | None = None
    ) -> ast.Attribute:
        return ast.Attribute(
            value=ast.Name(id="state", ctx=ast.Load()),
            attr=field,
            ctx=ctx or ast.Load(),
        )

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        node = cast(ast.Assign, self.generic_visit(node))
        if len(node.targets) != 1:
            return node
        target = node.targets[0]
        field: str | None = None
        if (
            isinstance(target, ast.Subscript)
            and isinstance(target.value, ast.Name)
            and target.value.id == "state"
        ):
            field = self._state_field(target.slice)
        elif (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "state"
        ):
            field = target.attr if target.attr in _ALLOWED_STATE_FIELDS else None
        if field == "runtime" and isinstance(node.value, ast.Dict):
            return ast.copy_location(ast.Pass(), node)
        return node

    def visit_If(self, node: ast.If) -> ast.AST | list[ast.stmt]:
        node = cast(ast.If, self.generic_visit(node))
        test = node.test
        if (
            isinstance(test, ast.Compare)
            and len(test.ops) == 1
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Name)
            and test.comparators[0].id == "state"
        ):
            field = self._state_field(test.left)
            if field is not None:
                if isinstance(test.ops[0], ast.NotIn):
                    return node.orelse or [ast.copy_location(ast.Pass(), node)]
                if isinstance(test.ops[0], ast.In):
                    return node.body or [ast.copy_location(ast.Pass(), node)]
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        node = cast(ast.Call, self.generic_visit(node))
        if (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "state"
            and node.func.attr == "get"
            and node.args
        ):
            field = self._state_field(node.args[0])
            if field is not None:
                return ast.copy_location(self._state_attr(field), node)
        return node

    def visit_Subscript(self, node: ast.Subscript) -> ast.AST:
        node = cast(ast.Subscript, self.generic_visit(node))
        if isinstance(node.value, ast.Name) and node.value.id == "state":
            field = self._state_field(node.slice)
            if field is not None:
                return ast.copy_location(self._state_attr(field, ctx=node.ctx), node)
        return node


def _normalize_orchestrator_state_source(source_code: str) -> str:
    if not any(
        token in source_code
        for token in (
            "state[",
            "state.get(",
            '" in state',
            "' in state",
            '" not in state',
            "' not in state",
        )
    ):
        return source_code
    try:
        tree = ast.parse(source_code, mode="exec")
        normalized = _OrchestratorStateSyntaxNormalizer().visit(tree)
        ast.fix_missing_locations(normalized)
        return ast.unparse(normalized).strip() or source_code
    except Exception:
        return source_code


def _coerce_string_sequence(
    value: Any,
    *,
    mapping_keys: Sequence[str] = tuple(),
) -> tuple[str, ...]:
    source = value
    if isinstance(source, Mapping):
        nested = None
        for key in mapping_keys:
            candidate = source.get(key)
            if candidate is not None:
                nested = candidate
                break
        if nested is None:
            return tuple()
        source = nested
    if isinstance(source, str):
        normalized = source.strip()
        return (normalized,) if normalized else tuple()
    if isinstance(source, Sequence) and not isinstance(source, (str, bytes, bytearray)):
        values: list[str] = []
        for item in source:
            normalized = str(item).strip()
            if normalized and normalized not in values:
                values.append(normalized)
        return tuple(values)
    return tuple()


def _coerce_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _filter_parameters_for_surface(
    parameters: Mapping[str, Any] | None,
    *,
    effective_parameter_keys: Sequence[str],
) -> dict[str, Any]:
    allowed = {
        str(item).strip() for item in effective_parameter_keys if str(item).strip()
    }
    payload = dict(parameters or {})
    if not allowed:
        return {}
    return {
        str(key): value for key, value in payload.items() if str(key).strip() in allowed
    }


def _component_contract_payload(
    authoring_contract: ComponentAuthoringContract,
) -> dict[str, Any]:
    component_spec = authoring_contract.component_spec
    return {
        "name": component_spec.name,
        "insert_after": component_spec.insert_after,
        "runtime_prefix": component_spec.runtime_prefix,
        "insert_after_authoritative": bool(component_spec.insert_after),
        "runtime_prefix_authoritative": bool(component_spec.runtime_prefix),
        "mode": component_spec.mode,
        "replaces": component_spec.replaces,
        "allowed_state_reads": list(component_spec.allowed_state_reads),
        "allowed_state_writes": list(component_spec.allowed_state_writes),
        "required_runtime_keys": list(component_spec.required_runtime_keys),
        "provided_runtime_keys": list(component_spec.provided_runtime_keys),
        "produced_block_schema": component_spec.produced_block_schema,
        "effective_parameter_keys": list(authoring_contract.effective_parameter_keys),
    }


def _authoritative_component_contract(intent: Mapping[str, Any]) -> dict[str, Any]:
    raw_name = (
        intent.get("name")
        or intent.get("component_name")
        or intent.get("component")
        or intent.get("component_id")
        or intent.get("id")
        or "component"
    )
    component_name = _normalize_component_name(str(raw_name))
    mode = _normalize_component_mode(intent.get("mode") or intent.get("component_mode"))
    replaces = _normalize_optional_component_name(intent.get("replaces"))
    if mode == _REPLACE_MODE and replaces is None and is_replaceable(component_name):
        replaces = component_name
    insert_after = str(intent.get("insert_after", "")).strip()
    raw_runtime_prefix = str(intent.get("runtime_prefix", "")).strip()
    runtime_prefix = (
        normalize_runtime_prefix(component_name, raw_runtime_prefix)
        if raw_runtime_prefix
        else ""
    )
    if mode == _REPLACE_MODE and not insert_after:
        insert_after = replaces or component_name
    produced_block_schema = str(intent.get("produced_block_schema", "")).strip() or None
    return {
        "name": component_name,
        "insert_after": insert_after,
        "runtime_prefix": runtime_prefix,
        "insert_after_authoritative": bool(insert_after),
        "runtime_prefix_authoritative": bool(runtime_prefix),
        "mode": mode,
        "replaces": replaces,
        "produced_block_schema": produced_block_schema,
    }


def _default_component_spec(
    *,
    component_name: str,
    description: str,
    runtime_prefix: str,
    insert_after: str,
    mode: str,
    replaces: str | None,
    source_code: str,
    payload: Mapping[str, Any],
) -> ComponentSpec:
    runtime_keys = _runtime_key_literals(source_code)
    writes = tuple(
        _normalize_runtime_contract_key(item)
        for item in _coerce_string_sequence(payload.get("writes", []))
    )
    telemetry = tuple(
        _normalize_runtime_contract_key(item)
        for item in _coerce_string_sequence(
            payload.get("telemetry", []),
            mapping_keys=("metrics", "items", "keys", "names"),
        )
    )
    replacement_contract = (
        get_node_contract(replaces) if mode == _REPLACE_MODE and replaces else None
    )
    if (
        mode == _REPLACE_MODE
        and replacement_contract is not None
        and replacement_contract.replaceable
    ):
        contract_shared_writes = tuple(
            sorted(replacement_contract.allowed_state_writes)
        )
        private_runtime_keys = [
            key
            for key in runtime_keys
            if str(key).startswith(runtime_prefix)
            and str(key) not in replacement_contract.allowed_state_writes
        ]
        shared_writes = [
            key
            for key in runtime_keys
            if key in replacement_contract.allowed_state_writes
        ]
        if not writes:
            writes = tuple(
                list(dict.fromkeys([*contract_shared_writes, *private_runtime_keys]))
            )
        if not telemetry:
            first_telemetry = sorted(replacement_contract.required_outputs)[:1]
            telemetry = tuple(
                list(dict.fromkeys([*first_telemetry, *private_runtime_keys]))
            )
        allowed_state_reads = tuple(sorted(replacement_contract.allowed_state_reads))
        allowed_state_writes = tuple(list(dict.fromkeys([*writes, *shared_writes])))
        provided_runtime_keys = tuple(list(dict.fromkeys([*writes, *shared_writes])))
        produced_block_schema = (
            "core_block_v1" if replacement_contract.may_write_block_history else None
        )
        return ComponentSpec(
            name=component_name,
            description=description,
            insert_after=insert_after,
            runtime_prefix=runtime_prefix,
            reads=_coerce_string_sequence(payload.get("reads", [])),
            writes=writes,
            parameters=_coerce_mapping(payload.get("parameters", {})),
            telemetry=telemetry,
            invariants=_coerce_string_sequence(payload.get("invariants", [])),
            calibration_targets=_coerce_mapping(payload.get("calibration_targets", {})),
            metadata=_coerce_mapping(payload.get("metadata", {})),
            mode=mode,
            replaces=replaces,
            allowed_state_reads=allowed_state_reads,
            allowed_state_writes=allowed_state_writes,
            required_runtime_keys=_normalize_runtime_key_sequence(
                payload.get("required_runtime_keys", [])
            ),
            provided_runtime_keys=provided_runtime_keys,
            produced_block_schema=produced_block_schema,
        )
    runtime_keys = [key for key in runtime_keys if str(key).startswith(runtime_prefix)]
    if not writes:
        writes = tuple(runtime_keys) if runtime_keys else (f"{runtime_prefix}signal",)
    if not telemetry:
        telemetry = writes
    return ComponentSpec(
        name=component_name,
        description=description,
        insert_after=insert_after,
        runtime_prefix=runtime_prefix,
        reads=_coerce_string_sequence(payload.get("reads", [])),
        writes=writes,
        parameters=_coerce_mapping(payload.get("parameters", {})),
        telemetry=telemetry,
        invariants=_coerce_string_sequence(payload.get("invariants", [])),
        calibration_targets=_coerce_mapping(payload.get("calibration_targets", {})),
        metadata=_coerce_mapping(payload.get("metadata", {})),
        mode=mode,
        replaces=replaces,
    )


def _coerce_component_spec(
    *,
    intent: Mapping[str, Any],
    authoring_contract: ComponentAuthoringContract | None,
    generation_payload: Mapping[str, Any],
    source_code: str,
) -> ComponentSpec:
    component_spec_payload = generation_payload.get("component_spec")
    advisory_payload = (
        component_spec_payload
        if isinstance(component_spec_payload, Mapping)
        else generation_payload
    )
    if authoring_contract is None:
        raw_name = (
            intent.get("name")
            or intent.get("component_name")
            or intent.get("component")
            or intent.get("component_id")
            or intent.get("id")
            or generation_payload.get("name")
            or generation_payload.get("component_name")
            or generation_payload.get("component")
            or generation_payload.get("component_id")
            or generation_payload.get("id")
            or generation_payload.get("component_spec", {}).get("name")
        )
        component_name = _normalize_component_name(str(raw_name))
        description = str(
            generation_payload.get("description")
            or generation_payload.get("component_spec", {}).get("description")
            or intent.get("description")
            or intent.get("reason")
            or f"Package-scoped custom component for {component_name}."
        ).strip()
        mode = _normalize_component_mode(
            intent.get("mode")
            or generation_payload.get("mode")
            or generation_payload.get("component_spec", {}).get("mode")
        )
        replaces = _normalize_optional_component_name(
            intent.get("replaces")
            or generation_payload.get("replaces")
            or generation_payload.get("component_spec", {}).get("replaces")
        )
        insert_after = str(
            intent.get("insert_after")
            or generation_payload.get("insert_after")
            or generation_payload.get("component_spec", {}).get("insert_after")
            or (replaces or component_name if mode == _REPLACE_MODE else "execution")
        ).strip() or (
            replaces or component_name if mode == _REPLACE_MODE else "execution"
        )
        runtime_prefix = normalize_runtime_prefix(
            component_name,
            intent.get("runtime_prefix")
            or generation_payload.get("runtime_prefix")
            or generation_payload.get("component_spec", {}).get("runtime_prefix"),
        )
        return _default_component_spec(
            component_name=component_name,
            description=description,
            runtime_prefix=runtime_prefix,
            insert_after=insert_after,
            mode=mode,
            replaces=replaces,
            source_code=source_code,
            payload=advisory_payload,
        )

    base_spec = authoring_contract.component_spec
    description = str(
        generation_payload.get("description")
        or advisory_payload.get("description")
        or base_spec.description
        or f"Package-scoped custom component for {base_spec.name}."
    ).strip()
    runtime_prefix = normalize_runtime_prefix(
        base_spec.name,
        base_spec.runtime_prefix,
    )
    runtime_keys = _runtime_key_literals(source_code)
    reads = _coerce_string_sequence(advisory_payload.get("reads", [])) or tuple(
        base_spec.reads
    )
    invariants = _coerce_string_sequence(advisory_payload.get("invariants", []))
    metadata = _coerce_mapping(advisory_payload.get("metadata", {}))
    calibration_targets = _coerce_mapping(
        advisory_payload.get("calibration_targets", {})
    )
    parameters = _filter_parameters_for_surface(
        _coerce_mapping(advisory_payload.get("parameters", {})),
        effective_parameter_keys=authoring_contract.effective_parameter_keys,
    )

    if base_spec.mode == _REPLACE_MODE:
        shared_writes = tuple(str(item) for item in base_spec.allowed_state_writes)
        private_runtime_keys = [
            key
            for key in runtime_keys
            if str(key).startswith(runtime_prefix) and str(key) not in shared_writes
        ]
        writes = tuple(dict.fromkeys([*shared_writes, *private_runtime_keys]))
        telemetry_candidates = tuple(
            _normalize_runtime_contract_key(item)
            for item in _coerce_string_sequence(
                advisory_payload.get("telemetry", []),
                mapping_keys=("metrics", "items", "keys", "names"),
            )
        )
        telemetry = tuple(item for item in telemetry_candidates if item in writes)
        if not telemetry:
            default_telemetry = tuple(base_spec.telemetry) or tuple(
                base_spec.required_runtime_keys[:1]
            )
            telemetry = tuple(
                dict.fromkeys([*default_telemetry, *private_runtime_keys])
            )
        return replace(
            base_spec,
            description=description,
            runtime_prefix=runtime_prefix,
            reads=reads,
            writes=writes,
            parameters=parameters,
            telemetry=telemetry,
            invariants=invariants,
            calibration_targets=calibration_targets,
            metadata=metadata,
            allowed_state_writes=tuple(
                dict.fromkeys([*shared_writes, *private_runtime_keys])
            ),
            provided_runtime_keys=tuple(
                dict.fromkeys([*base_spec.provided_runtime_keys, *private_runtime_keys])
            ),
        )

    default_spec = _default_component_spec(
        component_name=base_spec.name,
        description=description,
        runtime_prefix=runtime_prefix,
        insert_after=base_spec.insert_after,
        mode=base_spec.mode,
        replaces=base_spec.replaces,
        source_code=source_code,
        payload=advisory_payload,
    )
    return replace(
        default_spec,
        name=base_spec.name,
        description=description,
        insert_after=base_spec.insert_after,
        runtime_prefix=runtime_prefix,
        mode=base_spec.mode,
        replaces=base_spec.replaces,
        reads=reads or tuple(default_spec.reads),
        parameters=parameters,
        telemetry=tuple(default_spec.telemetry),
        invariants=invariants or tuple(default_spec.invariants),
        calibration_targets=calibration_targets,
        metadata=metadata,
    )


def compile_component_spec_from_source(
    *,
    intent: Mapping[str, Any],
    source_code: str,
    authoring_contract: ComponentAuthoringContract | None = None,
    generation_payload: Mapping[str, Any] | None = None,
) -> ComponentSpec:
    """Compile the effective ComponentSpec from source plus the authoring contract.

    Manual and pilot code paths should use this instead of hand-rolling
    replacement or overlay `ComponentSpec` values.
    """

    return _coerce_component_spec(
        intent=intent,
        authoring_contract=authoring_contract,
        generation_payload=dict(generation_payload or {}),
        source_code=source_code,
    )


def _generation_prompt(
    *,
    design_brief: DesignBrief,
    intent: Mapping[str, Any],
    authoring_contract: ComponentAuthoringContract | None = None,
    runtime_capability_contract: (
        RuntimeCapabilityContract | Mapping[str, Any] | None
    ) = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> str:
    contract = (
        _component_contract_payload(authoring_contract)
        if authoring_contract is not None
        else _authoritative_component_contract(intent)
    )
    parameter_registry = (
        authoring_contract.parameter_registry_fragment
        if authoring_contract is not None
        else parameter_registry_prompt_fragment()
    )
    raw_contract = runtime_capability_contract
    if raw_contract is None:
        raw_contract = dict(
            design_brief.metadata.get("runtime_capability_contract", {}) or {}
        )
    capability_payload = (
        raw_contract.to_dict()
        if isinstance(raw_contract, RuntimeCapabilityContract)
        else dict(raw_contract or {})
    )
    capability_context = build_runtime_capability_prompt_context(
        contract=(
            RuntimeCapabilityContract.from_dict(capability_payload)
            if capability_payload
            else None
        )
    )
    if contract["mode"] == _REPLACE_MODE and contract["replaces"] == "mempool":
        instructions = {
            "required_keys": ["description", "source_code"],
            "rules": [
                "Return one JSON object only.",
                "Do not use markdown fences.",
                "source_code must define exactly one function named run with signature def run(state, *, rng=None, profile=None, **_):",
                "The function must return state.",
                "Use the exact component_contract.name, insert_after, runtime_prefix, mode, and replaces values; these fields are compiler-owned and must not drift.",
                "state is an OrchestratorState object, not a dict-like mapping.",
                "This is replacement mode for the built-in mempool node, not an overlay.",
                "The function may read only state.runtime, state.config, state.tick, and state.max_ticks.",
                "The function must not read or mutate state.block_history.",
                "The function must always write state.runtime['pending_txs'] and state.runtime['mempool_utilization'] on every call.",
                "Any extra private runtime writes must be explicitly declared and must use runtime_prefix.",
                "Do not mutate state.config or any non-runtime field.",
                "The function must succeed when state.runtime is empty.",
                "You may optionally return telemetry, invariants, metadata, or a legacy component_spec payload, but those are advisory only.",
                "If you include telemetry or writes, they must exactly match the prefixed runtime keys the source code actually writes on every call.",
                "Do not use hasattr(...) or getattr(...); the validator sandbox does not expose them.",
                "Do not use state[...] access, state.get(...), membership tests like 'runtime' in state, or imagined fields like state.mempool.",
                "Prefer simple deterministic queue and utilization calculations grounded in tx_demand, pending_txs, and mempool_max_size.",
            ],
            "component_contract": contract,
            "state_contract": {
                "type": "OrchestratorState",
                "available_reads": [
                    "state.runtime",
                    "state.config",
                    "state.tick",
                    "state.max_ticks",
                ],
                "allowed_mutations": [
                    "state.runtime['pending_txs']",
                    "state.runtime['mempool_utilization']",
                    "state.runtime[runtime_prefix + private_key]",
                ],
                "validator_defaults": {
                    "state.runtime": {},
                },
                "forbidden_patterns": [
                    "state[...]",
                    "hasattr(...)",
                    "getattr(...)",
                    "state.get(...)",
                    "state.block_history",
                    "state.mempool",
                    "direct mutation of any non-runtime field",
                ],
            },
            "design_brief": {
                "summary": design_brief.summary,
                "chain_profile": design_brief.chain_profile,
                "enabled_modules": list(design_brief.enabled_modules),
                "component_overrides": dict(design_brief.component_overrides),
                "scoring_intent": dict(design_brief.scoring_intent),
            },
            "capability_context": capability_context,
            "parameter_registry": parameter_registry,
            "intent": dict(intent),
            "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
        }
    elif contract["mode"] == _REPLACE_MODE and contract["replaces"] == "execution":
        exec_contract = get_node_contract("execution")
        shared_keys = (
            sorted(exec_contract.allowed_state_writes) if exec_contract else []
        )
        instructions = {
            "required_keys": ["description", "source_code"],
            "rules": [
                "Return one JSON object only.",
                "Do not use markdown fences.",
                "source_code must define exactly one function named run with signature def run(state, *, rng=None, profile=None, **_):",
                "The function must return state.",
                "Use the exact component_contract.name, insert_after, runtime_prefix, mode, replaces, and produced_block_schema values; these fields are compiler-owned and must not drift.",
                "state is an OrchestratorState object, not a dict-like mapping.",
                "This is replacement mode for the built-in execution node, not an overlay.",
                "The function may read state.runtime, state.config, state.block_history, state.tick, and state.max_ticks.",
                f"The function must always write these shared runtime keys on every call: {shared_keys}.",
                "The function must append exactly one block record to state.block_history per call.",
                "Each appended block must contain at least: tick, executed_transactions, size_bytes, total_fees, total_gas_used.",
                "The function must NOT modify any pre-existing entries in state.block_history.",
                "Any extra private runtime writes must be explicitly declared and must use runtime_prefix.",
                "Do not mutate state.config, state.tick_telemetry, state.policy_events, state.safety_events, or any other non-runtime field besides block_history.",
                "You may optionally return telemetry, invariants, metadata, or a legacy component_spec payload, but those are advisory only.",
                "If you include telemetry or writes, they must exactly match the runtime keys the source code actually writes on every call.",
                "Do not use hasattr(...) or getattr(...); the validator sandbox does not expose them.",
                "Do not use state[...] access, state.get(...), membership tests like 'runtime' in state, or imagined fields like state.execution.",
                "Prefer deterministic block production driven by pending_txs, candidate_txs, and config parameters.",
            ],
            "component_contract": contract,
            "state_contract": {
                "type": "OrchestratorState",
                "available_reads": [
                    "state.runtime",
                    "state.config",
                    "state.block_history",
                    "state.tick",
                    "state.max_ticks",
                ],
                "allowed_mutations": [
                    *[f"state.runtime['{k}']" for k in shared_keys],
                    "state.runtime[runtime_prefix + private_key]",
                    "state.block_history.append(block_dict)",
                ],
                "required_block_fields": [
                    "tick",
                    "executed_transactions",
                    "size_bytes",
                    "total_fees",
                    "total_gas_used",
                ],
                "forbidden_patterns": [
                    "state[...]",
                    "hasattr(...)",
                    "getattr(...)",
                    "state.get(...)",
                    "state.execution",
                    "modifying existing block_history entries",
                    "direct mutation of any non-runtime field besides block_history",
                ],
            },
            "design_brief": {
                "summary": design_brief.summary,
                "chain_profile": design_brief.chain_profile,
                "enabled_modules": list(design_brief.enabled_modules),
                "component_overrides": dict(design_brief.component_overrides),
                "scoring_intent": dict(design_brief.scoring_intent),
            },
            "capability_context": capability_context,
            "parameter_registry": parameter_registry,
            "intent": dict(intent),
            "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
        }
    else:
        instructions = {
            "required_keys": ["description", "source_code"],
            "rules": [
                "Return one JSON object only.",
                "Do not use markdown fences.",
                "source_code must define exactly one function named run with signature def run(state, *, rng=None, profile=None, **_):",
                "The function must return state.",
                "Use the exact component_contract.name, insert_after, runtime_prefix, mode, and replaces values; these fields are compiler-owned and must not drift.",
                "state is an OrchestratorState object, not a dict-like mapping.",
                "The function must write only prefixed state.runtime keys matching runtime_prefix.",
                "The function may read only state.runtime, state.config, state.block_history, state.tick, and state.max_ticks.",
                "The function must succeed when state.runtime is empty and when state.block_history is empty.",
                "Do not assume nested dict keys or list item schemas exist inside state.runtime or state.block_history; guard nested reads with isinstance checks and dict.get(..., default).",
                "If you inspect state.block_history, prefer the built-in block fields that actually exist: transaction_count, executed_transactions, size_bytes, total_fees, total_gas_used, gas_used, gas_limit, block_timestamp, skipped, miner, rewards, and uncles.",
                "You may optionally return telemetry, invariants, metadata, or a legacy component_spec payload, but those are advisory only.",
                "Any advisory telemetry or writes keys must be emitted on every call and must exactly match the prefixed runtime keys the source code writes.",
                "Do not use hasattr(...) or getattr(...); the validator sandbox does not expose them.",
                "The handler must be deterministic for the same seed and avoid filesystem, subprocess, and network access.",
                "Prefer scalar summary telemetry values such as counts, means, ratios, or bounded proxies; do not store raw transaction collections as telemetry.",
                "Prefer semantic runtime keys that later built-in handlers can use safely on later ticks, such as *_queue_pressure, *_transaction_count, *_hash_power_share, *_uncle_pressure, *_reward_proxy, or *_gas_usage_utilization_proxy when they fit the intent.",
                "Do not use state[...] access, state.get(...), membership tests like 'runtime' in state, or imagined fields like state.mempool.",
                "Do not mutate state.block_history, state.config, or any non-runtime field.",
                "Good examples: state.runtime['bsmem_queue_pressure'] = 0.0 ; tick = state.tick ; history = state.block_history.",
                "Bad examples: state['runtime']['bsmem_queue_pressure'] = 0.0 ; tick = state.get('tick', 0) ; if 'runtime' not in state: ... ; state.mempool.",
            ],
            "component_contract": contract,
            "state_contract": {
                "type": "OrchestratorState",
                "available_reads": [
                    "state.runtime",
                    "state.config",
                    "state.block_history",
                    "state.tick",
                    "state.max_ticks",
                ],
                "allowed_mutations": ["state.runtime[prefixed_key]"],
                "validator_defaults": {
                    "state.runtime": {},
                    "state.block_history": [],
                },
                "block_history_fields": [
                    "transaction_count",
                    "executed_transactions",
                    "size_bytes",
                    "total_fees",
                    "total_gas_used",
                    "gas_used",
                    "gas_limit",
                    "block_timestamp",
                    "skipped",
                    "miner",
                    "rewards",
                    "uncles",
                ],
                "forbidden_patterns": [
                    "state[...]",
                    "hasattr(...)",
                    "getattr(...)",
                    "state.mempool",
                    "state.network",
                    "direct mutation of state.block_history",
                    "direct mutation of state.config",
                    "direct mutation of any non-runtime field",
                ],
            },
            "design_brief": {
                "summary": design_brief.summary,
                "chain_profile": design_brief.chain_profile,
                "enabled_modules": list(design_brief.enabled_modules),
                "component_overrides": dict(design_brief.component_overrides),
                "scoring_intent": dict(design_brief.scoring_intent),
            },
            "capability_context": capability_context,
            "parameter_registry": parameter_registry,
            "intent": dict(intent),
            "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
        }
    return "\n".join(
        [
            "You are authoring one package-scoped DT runtime custom component.",
            *_orchestration_rules(benchmark_metadata),
            "Return JSON only.",
            json.dumps(instructions, indent=2, ensure_ascii=True),
        ]
    )


def _verifier_prompt(
    *,
    intent: Mapping[str, Any],
    component_spec: ComponentSpec,
    source_code: str,
    local_validation: Mapping[str, Any] | None = None,
    authoring_contract: ComponentAuthoringContract | None = None,
    runtime_capability_contract: (
        RuntimeCapabilityContract | Mapping[str, Any] | None
    ) = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> str:
    contract = (
        _component_contract_payload(authoring_contract)
        if authoring_contract is not None
        else _authoritative_component_contract(intent)
    )
    capability_payload: dict[str, Any] = {}
    if isinstance(local_validation, Mapping):
        capability_payload = dict(
            local_validation.get("runtime_capability_contract", {}) or {}
        )
    if not capability_payload and runtime_capability_contract is not None:
        capability_payload = (
            runtime_capability_contract.to_dict()
            if isinstance(runtime_capability_contract, RuntimeCapabilityContract)
            else dict(runtime_capability_contract or {})
        )
    capability_context = build_runtime_capability_prompt_context(
        contract=(
            RuntimeCapabilityContract.from_dict(capability_payload)
            if capability_payload
            else None
        )
    )
    if contract["mode"] == _REPLACE_MODE and contract["replaces"] == "mempool":
        instructions = {
            "required_keys": [
                "verdict",
                "confidence",
                "required_fixes",
                "strengths",
                "metadata",
            ],
            "rules": [
                "Return one JSON object only.",
                "verdict must be PASS or FAIL.",
                "Return PASS only if the code and component_spec are coherent and the handler appears safe for package-scoped replacement of the mempool node.",
                "If FAIL, required_fixes must be concrete.",
                "Treat local_validation as authoritative for the current dry-run contract; do not invent failures that contradict a passing local_validation report unless you cite a concrete rule violation in required_fixes.",
                "FAIL if component_spec.mode is not replace or component_spec.replaces is not mempool.",
                "FAIL if component_spec.name drifts from component_contract.name.",
                "FAIL if component_spec.allowed_state_reads is not exactly ['runtime', 'config', 'tick', 'max_ticks'].",
                "FAIL if the code uses hasattr(...) or getattr(...); the validator sandbox does not expose them.",
                "FAIL if the code reads state.block_history or mutates any non-runtime state.",
                "FAIL if the code uses state[...] access, state.get(...), membership tests like 'runtime' in state, or state.mempool.",
                "FAIL if the code does not clearly write pending_txs and mempool_utilization on every call.",
                "FAIL if component_spec.allowed_state_writes or component_spec.provided_runtime_keys omit pending_txs or mempool_utilization.",
                "FAIL if any non-shared private runtime key is unprefixed.",
                "FAIL if telemetry stores raw copied collections instead of bounded summary values.",
            ],
            "component_contract": contract,
            "state_contract": {
                "type": "OrchestratorState",
                "available_reads": [
                    "state.runtime",
                    "state.config",
                    "state.tick",
                    "state.max_ticks",
                ],
                "allowed_mutations": [
                    "state.runtime['pending_txs']",
                    "state.runtime['mempool_utilization']",
                    "state.runtime[runtime_prefix + private_key]",
                ],
            },
            "intent": dict(intent),
            "component_spec": asdict(component_spec),
            "source_code": source_code,
            "local_validation": dict(local_validation or {}),
            "capability_context": capability_context,
            "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
        }
    elif contract["mode"] == _REPLACE_MODE and contract["replaces"] == "execution":
        exec_contract = get_node_contract("execution")
        shared_keys = (
            sorted(exec_contract.allowed_state_writes) if exec_contract else []
        )
        expected_schema = str(contract.get("produced_block_schema") or "core_block_v1")
        instructions = {
            "required_keys": [
                "verdict",
                "confidence",
                "required_fixes",
                "strengths",
                "metadata",
            ],
            "rules": [
                "Return one JSON object only.",
                "verdict must be PASS or FAIL.",
                "Return PASS only if the code and component_spec are coherent and the handler appears safe for package-scoped replacement of the execution node.",
                "If FAIL, required_fixes must be concrete.",
                "Treat local_validation as authoritative for the current dry-run contract; do not invent failures that contradict a passing local_validation report unless you cite a concrete rule violation in required_fixes.",
                "FAIL if component_spec.mode is not replace or component_spec.replaces is not execution.",
                "FAIL if component_spec.name drifts from component_contract.name.",
                "FAIL if component_spec.allowed_state_reads is not exactly ['block_history', 'config', 'max_ticks', 'runtime', 'tick'].",
                f"FAIL if component_spec.produced_block_schema is not '{expected_schema}'.",
                "FAIL if the code uses hasattr(...) or getattr(...); the validator sandbox does not expose them.",
                f"FAIL if the code does not clearly write all shared runtime keys on every call: {shared_keys}.",
                "FAIL if the code does not append exactly one block record to state.block_history per call.",
                "FAIL if appended blocks are missing required fields: tick, executed_transactions, size_bytes, total_fees, total_gas_used.",
                "FAIL if the code modifies existing block_history entries.",
                "FAIL if the code mutates state.tick_telemetry, state.policy_events, state.safety_events, or state.config.",
                "FAIL if the code uses state[...] access, state.get(...), membership tests like 'runtime' in state, or state.execution.",
                "FAIL if any non-shared private runtime key is unprefixed.",
                "FAIL if telemetry stores raw copied collections instead of bounded summary values.",
            ],
            "component_contract": contract,
            "state_contract": {
                "type": "OrchestratorState",
                "available_reads": [
                    "state.runtime",
                    "state.config",
                    "state.block_history",
                    "state.tick",
                    "state.max_ticks",
                ],
                "allowed_mutations": [
                    *[f"state.runtime['{k}']" for k in shared_keys],
                    "state.runtime[runtime_prefix + private_key]",
                    "state.block_history.append(block_dict)",
                ],
            },
            "intent": dict(intent),
            "component_spec": asdict(component_spec),
            "source_code": source_code,
            "local_validation": dict(local_validation or {}),
            "capability_context": capability_context,
            "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
        }
    else:
        instructions = {
            "required_keys": [
                "verdict",
                "confidence",
                "required_fixes",
                "strengths",
                "metadata",
            ],
            "rules": [
                "Return one JSON object only.",
                "verdict must be PASS or FAIL.",
                "Return PASS only if the code and component_spec are coherent and the handler appears safe for package-scoped DT runtime execution.",
                "If FAIL, required_fixes must be concrete.",
                "Treat local_validation as authoritative for the current dry-run contract; do not invent failures that contradict a passing local_validation report unless you cite a concrete rule violation in required_fixes.",
                "Prefixed state.runtime reads and writes are allowed and expected; do not FAIL solely because the handler mutates prefixed state.runtime keys.",
                "FAIL if the code uses hasattr(...) or getattr(...); the validator sandbox does not expose them.",
                "FAIL if the code uses state[...] access, state.get(...), membership tests like 'runtime' in state, state.mempool, or mutates any non-runtime state.",
                "FAIL if the code assumes nested dict keys without guards, such as direct tx['gas_price'] access on untrusted runtime data.",
                "FAIL if component_spec.name drifts from component_contract.name.",
                "FAIL if component_contract.insert_after_authoritative is true and component_spec.insert_after differs from component_contract.insert_after.",
                "FAIL if component_contract.runtime_prefix_authoritative is true and component_spec.runtime_prefix differs from component_contract.runtime_prefix.",
                "A non-empty component_spec.insert_after or component_spec.runtime_prefix is valid when the corresponding authoritative flag is false.",
                "FAIL if telemetry stores raw copied collections instead of bounded summary values.",
                "FAIL if declared writes or telemetry are missing from the prefixed runtime behavior implied by the source code.",
                "FAIL if the handler would not be safe with empty state.runtime or empty state.block_history.",
                "FAIL if the code claims to read block-history fields that are not part of the documented built-in block schema without proper guards and fallbacks.",
            ],
            "component_contract": contract,
            "state_contract": {
                "type": "OrchestratorState",
                "available_reads": [
                    "state.runtime",
                    "state.config",
                    "state.block_history",
                    "state.tick",
                    "state.max_ticks",
                ],
                "allowed_mutations": ["state.runtime[prefixed_key]"],
                "validator_defaults": {
                    "state.runtime": {},
                    "state.block_history": [],
                },
                "block_history_fields": [
                    "transaction_count",
                    "executed_transactions",
                    "size_bytes",
                    "total_fees",
                    "total_gas_used",
                    "gas_used",
                    "gas_limit",
                    "block_timestamp",
                    "skipped",
                    "miner",
                    "rewards",
                    "uncles",
                ],
            },
            "intent": dict(intent),
            "component_spec": asdict(component_spec),
            "source_code": source_code,
            "local_validation": dict(local_validation or {}),
            "capability_context": capability_context,
            "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
        }
    return "\n".join(
        [
            "You are verifying one DT package-scoped runtime component.",
            *_orchestration_rules(benchmark_metadata),
            "Return JSON only.",
            json.dumps(instructions, indent=2, ensure_ascii=True),
        ]
    )


def _refinement_prompt(
    *,
    design_brief: DesignBrief,
    intent: Mapping[str, Any],
    authoring_contract: ComponentAuthoringContract | None,
    candidate_payload: Mapping[str, Any],
    component_spec: ComponentSpec,
    source_code: str,
    local_validation: Mapping[str, Any] | None,
    required_fixes: Sequence[str],
    runtime_capability_contract: (
        RuntimeCapabilityContract | Mapping[str, Any] | None
    ) = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> str:
    contract = (
        _component_contract_payload(authoring_contract)
        if authoring_contract is not None
        else _authoritative_component_contract(intent)
    )
    raw_contract = runtime_capability_contract
    if raw_contract is None:
        raw_contract = dict(
            design_brief.metadata.get("runtime_capability_contract", {}) or {}
        )
    capability_payload = (
        raw_contract.to_dict()
        if isinstance(raw_contract, RuntimeCapabilityContract)
        else dict(raw_contract or {})
    )
    instructions = {
        "rules": [
            "Return one corrected JSON object only.",
            "Do not use markdown fences or explanatory prose.",
            "Preserve valid fields from the current candidate unless a required fix forces a change.",
            "Use the exact compiler-owned component_contract fields; do not drift them.",
            "Address every required fix concretely in source_code and any advisory fields.",
            "Do not introduce hasattr(...) or getattr(...); the validator sandbox does not expose them.",
            "Keep handler logic within the Stage-1 validator and verifier contract.",
        ],
        "component_contract": contract,
        "design_brief": {
            "summary": design_brief.summary,
            "chain_profile": design_brief.chain_profile,
            "enabled_modules": list(design_brief.enabled_modules),
            "component_overrides": dict(design_brief.component_overrides),
            "scoring_intent": dict(design_brief.scoring_intent),
        },
        "capability_context": build_runtime_capability_prompt_context(
            contract=(
                RuntimeCapabilityContract.from_dict(capability_payload)
                if capability_payload
                else None
            )
        ),
        "intent": dict(intent),
        "candidate_payload": dict(candidate_payload),
        "component_spec": asdict(component_spec),
        "source_code": source_code,
        "local_validation": dict(local_validation or {}),
        "required_fixes": [str(item) for item in required_fixes if str(item).strip()],
        "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
    }
    return "\n".join(
        [
            "You are refining one DT package-scoped runtime component.",
            *_orchestration_rules(benchmark_metadata),
            "Return JSON only.",
            json.dumps(instructions, indent=2, ensure_ascii=True),
        ]
    )


def _coerce_generation_payload(response_text: str) -> Dict[str, Any]:
    payload = extract_json(response_text)
    if not isinstance(payload, dict):
        raise RuntimeError("custom_component_generation_invalid_json")
    return dict(payload)


def _worker_failure_detail(response: Any) -> str:
    metadata = dict(getattr(response, "metadata", {}) or {})
    transport_status = str(metadata.get("transport_status", "unknown"))
    error_text = (
        str(metadata.get("error", "")).strip()
        or str(getattr(response, "raw_stderr", "")).strip()
    )
    return f"{transport_status}:{error_text}" if error_text else transport_status


def _coerce_source_code(payload: Mapping[str, Any]) -> str:
    source_code = str(payload.get("source_code", "")).strip()
    if not source_code:
        raise RuntimeError("custom_component_generation_missing_source_code")
    return _normalize_orchestrator_state_source(source_code)


def _report_to_dict(report: Any) -> Dict[str, Any]:
    return {
        "component_name": str(report.component_name),
        "runtime_prefix": str(report.runtime_prefix),
        "valid": bool(report.valid),
        "errors": list(report.errors),
        "warnings": list(report.warnings),
        "static_checks": dict(report.static_checks),
        "dynamic_checks": dict(report.dynamic_checks),
    }


def synthesize_custom_components(
    *,
    design_brief: DesignBrief,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None = None,
    verifier_client: WorkerClient | None = None,
    verifier_name: str | None = None,
    verifier_bundle_paths: Sequence[str] = (),
    verifier_bundle_manifest_path: str | None = None,
    revision: int | None = None,
    worker_cwd: str | None = None,
    verifier_cwd: str | None = None,
    runtime_capability_contract: (
        RuntimeCapabilityContract | Mapping[str, Any] | None
    ) = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> tuple[CustomComponentArtifact, ...]:
    """Author and verify package-scoped custom components from component intents."""
    artifacts: list[CustomComponentArtifact] = []
    active_revision = int(revision if revision is not None else design_brief.revision)
    compatibility_lane = bool(design_brief.metadata.get("compatibility_lane", False))
    active_verifier_client = verifier_client or worker_client
    active_verifier_name = str(verifier_name or worker_name)
    active_verifier_bundle_paths = tuple(
        str(item) for item in (verifier_bundle_paths or bundle_paths)
    )
    active_verifier_bundle_manifest_path = (
        verifier_bundle_manifest_path
        if verifier_bundle_manifest_path is not None
        else bundle_manifest_path
    )
    parameter_surface = compile_parameter_surface(
        parameter_bounds=design_brief.parameter_bounds,
        discrete_choices=design_brief.discrete_choices,
        compatibility_lane=compatibility_lane,
    )
    orchestration_metadata = _orchestration_metadata(
        {
            **dict(design_brief.metadata or {}),
            **dict(benchmark_metadata or {}),
        }
    )
    writer_task_kind = _orchestration_task_kind(orchestration_metadata)
    shared_writer_session_id = _orchestration_session_id(orchestration_metadata)
    resolved_worker_cwd = str(Path(worker_cwd or Path.cwd()).resolve())
    resolved_verifier_cwd = str(Path(verifier_cwd or resolved_worker_cwd).resolve())
    reuse_verifier_session = _should_reuse_component_session_for_verifier(
        worker_client=worker_client,
        worker_name=worker_name,
        bundle_paths=tuple(str(item) for item in bundle_paths),
        bundle_manifest_path=bundle_manifest_path,
        resolved_worker_cwd=resolved_worker_cwd,
        verifier_client=active_verifier_client,
        verifier_name=active_verifier_name,
        verifier_bundle_paths=active_verifier_bundle_paths,
        verifier_bundle_manifest_path=active_verifier_bundle_manifest_path,
        resolved_verifier_cwd=resolved_verifier_cwd,
    )

    for index, intent in enumerate(design_brief.component_intents):
        if not isinstance(intent, Mapping):
            continue
        raw_name = (
            intent.get("name")
            or intent.get("component_name")
            or f"component_{index + 1}"
        )
        component_name = _normalize_component_name(str(raw_name))
        authoring_contract = resolve_component_authoring_contract(
            intent=intent,
            effective_parameter_keys=parameter_surface.effective_parameter_keys,
        )
        generation_response = worker_client.invoke(
            WorkerRequest(
                worker=str(worker_name),
                prompt=_generation_prompt(
                    design_brief=design_brief,
                    intent=intent,
                    authoring_contract=authoring_contract,
                    runtime_capability_contract=runtime_capability_contract,
                    benchmark_metadata=orchestration_metadata,
                ),
                task_id=f"stage1-custom-component-generate-{component_name}",
                cwd=resolved_worker_cwd,
                bundle_paths=tuple(str(item) for item in bundle_paths),
                bundle_manifest_path=bundle_manifest_path,
                task_kind=writer_task_kind,
                session_id=shared_writer_session_id or None,
                resume_session=bool(shared_writer_session_id),
                output_schema=_COMPONENT_GENERATION_OUTPUT_SCHEMA,
                output_contract_name="request_build_orchestration_component",
                require_session_id_on_success=True,
                metadata={
                    "role": "stage1_custom_component_writer",
                    "lineage_id": design_brief.lineage_id,
                    "component_name": component_name,
                    "effective_parameter_keys": list(
                        parameter_surface.effective_parameter_keys
                    ),
                    **orchestration_metadata,
                },
            )
        )
        if not generation_response.success:
            raise RuntimeError(
                f"custom_component_generation_failed:{component_name}:"
                + _worker_failure_detail(generation_response)
            )
        generation_payload = _coerce_generation_payload(generation_response.text)
        writer_session_id = generation_response.session_id or shared_writer_session_id

        for attempt in range(_CUSTOM_COMPONENT_REFINEMENT_ATTEMPTS + 1):
            try:
                source_code = _coerce_source_code(generation_payload)
                component_spec = _coerce_component_spec(
                    intent=intent,
                    authoring_contract=authoring_contract,
                    generation_payload=generation_payload,
                    source_code=source_code,
                )
            except RuntimeError as exc:
                if attempt >= _CUSTOM_COMPONENT_REFINEMENT_ATTEMPTS:
                    raise
                generation_response = worker_client.invoke(
                    WorkerRequest(
                        worker=str(worker_name),
                        prompt="\n".join(
                            [
                                "The previous component response was invalid and must be corrected.",
                                f"Required fix: {exc}",
                                _generation_prompt(
                                    design_brief=design_brief,
                                    intent=intent,
                                    authoring_contract=authoring_contract,
                                    runtime_capability_contract=runtime_capability_contract,
                                    benchmark_metadata=orchestration_metadata,
                                ),
                            ]
                        ),
                        task_id=f"stage1-custom-component-regenerate-{component_name}-{attempt + 1}",
                        cwd=resolved_worker_cwd,
                        bundle_paths=tuple(str(item) for item in bundle_paths),
                        bundle_manifest_path=bundle_manifest_path,
                        session_id=writer_session_id,
                        resume_session=bool(writer_session_id),
                        task_kind=writer_task_kind,
                        output_schema=_COMPONENT_GENERATION_OUTPUT_SCHEMA,
                        output_contract_name="request_build_orchestration_component",
                        require_session_id_on_success=True,
                        metadata={
                            "role": "stage1_custom_component_writer",
                            "lineage_id": design_brief.lineage_id,
                            "component_name": component_name,
                            "effective_parameter_keys": list(
                                parameter_surface.effective_parameter_keys
                            ),
                            **orchestration_metadata,
                        },
                    )
                )
                if not generation_response.success:
                    raise RuntimeError(
                        f"custom_component_generation_failed:{component_name}:"
                        + _worker_failure_detail(generation_response)
                    )
                writer_session_id = generation_response.session_id or writer_session_id
                generation_payload = _coerce_generation_payload(
                    generation_response.text
                )
                continue
            provisional_outcome = validate_component_handler_code(
                component_name=component_spec.name,
                source_code=source_code,
                runtime_prefix=component_spec.runtime_prefix,
                dry_run_ticks=3,
                component_spec=component_spec,
                verifier_verdict={"verdict": "PASS"},
            )

            verifier_response = active_verifier_client.invoke(
                WorkerRequest(
                    worker=active_verifier_name,
                    prompt=_verifier_prompt(
                        intent=intent,
                        component_spec=component_spec,
                        source_code=source_code,
                        local_validation=_report_to_dict(provisional_outcome.report),
                        authoring_contract=authoring_contract,
                        runtime_capability_contract=runtime_capability_contract,
                        benchmark_metadata=orchestration_metadata,
                    ),
                    task_id=f"stage1-custom-component-verify-{component_name}",
                    cwd=resolved_verifier_cwd,
                    bundle_paths=active_verifier_bundle_paths,
                    bundle_manifest_path=active_verifier_bundle_manifest_path,
                    task_kind=writer_task_kind,
                    session_id=writer_session_id if reuse_verifier_session else None,
                    resume_session=bool(reuse_verifier_session and writer_session_id),
                    output_schema=_COMPONENT_VERDICT_OUTPUT_SCHEMA,
                    output_contract_name="request_build_orchestration_component_verdict",
                    require_session_id_on_success=bool(reuse_verifier_session),
                    metadata={
                        "role": "stage1_custom_component_verifier",
                        "lineage_id": design_brief.lineage_id,
                        "component_name": component_name,
                        "effective_parameter_keys": list(
                            parameter_surface.effective_parameter_keys
                        ),
                        **orchestration_metadata,
                    },
                )
            )
            if not verifier_response.success:
                raise RuntimeError(
                    f"custom_component_verifier_failed:{component_name}:"
                    + _worker_failure_detail(verifier_response)
                )
            verifier_payload = extract_json(verifier_response.text)
            if not isinstance(verifier_payload, dict):
                raise RuntimeError(
                    f"custom_component_verifier_invalid_json:{component_name}"
                )
            verdict = verdict_from_mapping(verifier_payload)
            if reuse_verifier_session:
                effective_verifier_session_id = (
                    str(writer_session_id or "").strip()
                    or str(verifier_response.session_id or "").strip()
                )
            else:
                effective_verifier_session_id = str(
                    verifier_response.session_id or ""
                ).strip()
            effective_verdict = verdict
            if provisional_outcome.report.valid and verdict.verdict != "PASS":
                effective_verdict = verdict_from_mapping(
                    {
                        "verdict": "PASS",
                        "confidence": max(float(verdict.confidence), 0.5),
                        "required_fixes": [],
                        "strengths": [
                            *list(verdict.strengths),
                            "local_validation_passed",
                        ],
                        "metadata": {
                            **dict(verdict.metadata),
                            "original_verdict": verdict.verdict,
                            "overridden_by_local_validation": True,
                        },
                    }
                )
            outcome = validate_component_handler_code(
                component_name=component_spec.name,
                source_code=source_code,
                runtime_prefix=component_spec.runtime_prefix,
                dry_run_ticks=3,
                component_spec=component_spec,
                verifier_verdict=effective_verdict,
            )
            if outcome.report.valid:
                break
            if attempt >= _CUSTOM_COMPONENT_REFINEMENT_ATTEMPTS:
                raise RuntimeError(
                    f"custom_component_validation_failed:{component_spec.name}:"
                    + "|".join(str(item) for item in outcome.report.errors)
                )
            refinement_fixes = tuple(
                dict.fromkeys(
                    [
                        *[str(item) for item in verdict.required_fixes],
                        *[str(item) for item in provisional_outcome.report.errors],
                    ]
                )
            )
            generation_response = worker_client.invoke(
                WorkerRequest(
                    worker=str(worker_name),
                    prompt=_refinement_prompt(
                        design_brief=design_brief,
                        intent=intent,
                        authoring_contract=authoring_contract,
                        candidate_payload=generation_payload,
                        component_spec=component_spec,
                        source_code=source_code,
                        local_validation=_report_to_dict(provisional_outcome.report),
                        required_fixes=refinement_fixes,
                        runtime_capability_contract=runtime_capability_contract,
                        benchmark_metadata=orchestration_metadata,
                    ),
                    task_id=f"stage1-custom-component-refine-{component_name}-{attempt + 1}",
                    cwd=resolved_worker_cwd,
                    bundle_paths=tuple(str(item) for item in bundle_paths),
                    bundle_manifest_path=bundle_manifest_path,
                    session_id=writer_session_id,
                    resume_session=bool(writer_session_id),
                    task_kind=writer_task_kind,
                    output_schema=_COMPONENT_GENERATION_OUTPUT_SCHEMA,
                    output_contract_name="request_build_orchestration_component",
                    require_session_id_on_success=True,
                    metadata={
                        "role": "stage1_custom_component_writer",
                        "lineage_id": design_brief.lineage_id,
                        "component_name": component_name,
                        "effective_parameter_keys": list(
                            parameter_surface.effective_parameter_keys
                        ),
                        **orchestration_metadata,
                    },
                )
            )
            if not generation_response.success:
                raise RuntimeError(
                    f"custom_component_generation_failed:{component_name}:"
                    + _worker_failure_detail(generation_response)
                )
            writer_session_id = generation_response.session_id or writer_session_id
            generation_payload = _coerce_generation_payload(generation_response.text)
        artifacts.append(
            CustomComponentArtifact(
                artifact_kind="custom_component_artifact",
                lineage_id=design_brief.lineage_id,
                revision=active_revision,
                name=str(outcome.report.component_name),
                source_code=source_code,
                component_spec=asdict(component_spec),
                validation_report=_report_to_dict(outcome.report),
                verifier_verdict={
                    "verdict": effective_verdict.verdict,
                    "confidence": float(effective_verdict.confidence),
                    "required_fixes": list(effective_verdict.required_fixes),
                    "citation_issues": list(effective_verdict.citation_issues),
                    "unsupported_claims": list(effective_verdict.unsupported_claims),
                    "strengths": list(effective_verdict.strengths),
                    "metadata": dict(effective_verdict.metadata),
                },
                metadata={
                    "intent": dict(intent),
                    "authoring_contract": authoring_contract.to_prompt_payload(),
                    "effective_tunable_parameters": list(
                        parameter_surface.effective_parameter_keys
                    ),
                    "parameter_surface_warnings": list(parameter_surface.warnings),
                    "fidelity_gate_status": str(
                        design_brief.metadata.get("fidelity_gate_status", "ok")
                    ),
                    "capability_warnings": list(
                        design_brief.metadata.get("capability_warnings", []) or []
                    ),
                    "capability_blockers": list(
                        design_brief.metadata.get("capability_blockers", []) or []
                    ),
                    "writer_worker": worker_name,
                    "verifier_worker": active_verifier_name,
                    "writer_session_id": str(writer_session_id or "").strip(),
                    "verifier_session_id": effective_verifier_session_id,
                    "request_native": True,
                    **orchestration_metadata,
                },
            )
        )
        if writer_session_id:
            shared_writer_session_id = writer_session_id
    return tuple(artifacts)


__all__ = ["compile_component_spec_from_source", "synthesize_custom_components"]
