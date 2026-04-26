"""Unified orchestrator engine."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

from dt_builder_backend.catalog.block_schemas import validate_block_against_schema
from dt_builder_backend.catalog.execution_profiles import (
    DEFAULT_EXECUTION_PROFILE,
)
from dt_builder_backend.packages.parameter_admission import (
    parameter_default_value,
)
from dt_builder_backend.catalog.node_contracts import get_node_contract
from dt_builder_backend.runtime.execution_profiles import (
    resolve_execution_profile,
)
from dt_builder_backend.runtime.configuration import canonicalize_contract_config
from dt_builder_backend.runtime.metrics.block_metrics import compute_dt_kpis
from dt_builder_backend.runtime.handlers import get_node_handlers
from dt_builder_backend.runtime.custom_components import load_compiled_component_specs
from dt_builder_backend.runtime.custom_components.registry import build_runtime_overlay
from dt_builder_backend.runtime.engine.state import OrchestratorState
from dt_builder_backend.runtime.timeline import build_timeline


@dataclass
class SimulationRequest:
    """Input payload for orchestrator execution."""

    episode_id: str
    contract_config: Dict[str, Any]
    metadata: Dict[str, Any] = field(default_factory=dict)
    duration_ticks: int = 100
    execution_profile: str = DEFAULT_EXECUTION_PROFILE
    seed: int = 0
    package_scoped_runtime: bool = False
    compiled_custom_components: Sequence[Mapping[str, Any]] = field(
        default_factory=tuple
    )


@dataclass
class SimulationResult:
    """Standardized simulation result payload."""

    success: bool
    dt_kpis: Dict[str, Any]
    episode_kpis: Dict[str, Any]
    dt_block_history: List[Dict[str, Any]]
    final_telemetry: Dict[str, Any]
    execution_profile: str
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "dt_kpis": dict(self.dt_kpis),
            "episode_kpis": dict(self.episode_kpis),
            "dt_block_history": list(self.dt_block_history),
            "final_telemetry": dict(self.final_telemetry),
            "execution_profile": self.execution_profile,
            "error": self.error,
        }


def _requested_backend_name(request: SimulationRequest) -> str | None:
    metadata = request.metadata or {}
    config = request.contract_config or {}

    candidates = [
        metadata.get("requested_backend"),
        metadata.get("backend"),
        config.get("backend"),
        config.get("execution_backend"),
    ]

    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip().lower()
    return None


def _resolve_seed(request: SimulationRequest, profile: Any) -> int:
    if getattr(profile, "fixed_seed_required", False):
        return int(request.seed)
    if int(request.seed) != 0:
        return int(request.seed)
    return random.SystemRandom().randint(1, 2**31 - 1)


def _merged_contract_config(request: SimulationRequest) -> Dict[str, Any]:
    merged = dict(request.contract_config or {})
    for item in request.compiled_custom_components or ():
        if not isinstance(item, Mapping):
            continue
        component_spec = item.get("component_spec", {})
        if not isinstance(component_spec, Mapping):
            continue
        parameters = component_spec.get("parameters", {})
        if not isinstance(parameters, Mapping):
            continue
        for key, value in parameters.items():
            merged.setdefault(str(key), parameter_default_value(value))
    return canonicalize_contract_config(merged)


def _replacement_specs(
    package_component_specs: Sequence[Any] | None,
) -> dict[str, Any]:
    replacements: dict[str, Any] = {}
    for spec in package_component_specs or []:
        replaces = str(getattr(spec, "replaces", "") or "").strip().lower()
        mode = str(getattr(spec, "mode", "overlay") or "").strip().lower()
        if mode == "replace" and replaces:
            replacements[replaces] = spec
    return replacements


def _resolve_runtime_execution(
    *,
    profile: Any,
    contract_config: Mapping[str, Any],
    package_component_specs: Sequence[Any] | None,
) -> tuple[list[str], dict[str, Any]]:
    if package_component_specs is not None:
        default_timeline = build_timeline(
            profile,
            config=contract_config,
            include_custom=False,
        )
        overlay = build_runtime_overlay(
            base_handlers=get_node_handlers(include_custom=False),
            default_timeline=default_timeline,
            specs=package_component_specs,
        )
        return list(overlay["timeline"]), dict(overlay["handlers"])
    timeline = build_timeline(
        profile,
        config=contract_config,
        include_custom=True,
    )
    return timeline, get_node_handlers(include_custom=True)


def _initial_runtime_state(
    *,
    timeline: Sequence[str],
    replacement_specs: Mapping[str, Any],
) -> dict[str, Any]:
    runtime: dict[str, Any] = {}
    for node_name in timeline:
        contract = get_node_contract(node_name)
        if contract is None:
            continue
        for key, value in contract.initial_runtime.items():
            runtime.setdefault(str(key), value)
    for node_name, spec in replacement_specs.items():
        contract = get_node_contract(node_name)
        required_outputs = tuple(
            str(item)
            for item in (
                getattr(spec, "required_runtime_keys", ())
                or ()
                or (tuple(contract.required_outputs) if contract is not None else ())
            )
        )
        for key in required_outputs:
            runtime.pop(key, None)
    return runtime


def _effective_block_schema(
    replacement_specs: Mapping[str, Any],
    metadata: Mapping[str, Any] | None = None,
) -> str:
    execution_spec = replacement_specs.get("execution")
    if execution_spec is not None:
        schema_id = str(
            getattr(execution_spec, "produced_block_schema", "") or ""
        ).strip()
        if schema_id:
            return schema_id
    fallback = str(dict(metadata or {}).get("effective_execution_schema", "")).strip()
    return fallback or "core_block_v1"


def _schema_warnings(
    *,
    block_history: Sequence[Mapping[str, Any]],
    schema_id: str,
) -> list[str]:
    warnings: list[str] = []
    for index, block in enumerate(block_history):
        errors = validate_block_against_schema(dict(block), schema_id)
        for error in errors:
            warnings.append(f"{error}:block_index={index}")
    return warnings


def _schema_validation_status(
    *,
    block_history: Sequence[Mapping[str, Any]],
    schema_id: str,
) -> dict[str, Any]:
    warnings = _schema_warnings(
        block_history=block_history,
        schema_id=schema_id,
    )
    return {
        "status": "invalid" if warnings else "valid",
        "warnings": warnings,
    }


class EngineOrchestrator:
    """Unified simulation orchestrator entrypoint."""

    async def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        if request.duration_ticks <= 0:
            return SimulationResult(
                success=False,
                dt_kpis={},
                episode_kpis={},
                dt_block_history=[],
                final_telemetry={},
                execution_profile=request.execution_profile,
                error="duration_ticks must be positive",
            )

        profile = resolve_execution_profile(request.execution_profile)
        effective_seed = _resolve_seed(request, profile)
        rng = random.Random(effective_seed)

        requested_backend = _requested_backend_name(request)
        package_component_specs = (
            load_compiled_component_specs(request.compiled_custom_components)
            if request.package_scoped_runtime
            else None
        )
        contract_config = _merged_contract_config(request)
        timeline, handlers = _resolve_runtime_execution(
            profile=profile,
            contract_config=contract_config,
            package_component_specs=package_component_specs,
        )
        replacement_specs = _replacement_specs(package_component_specs)
        replacement_nodes = sorted(replacement_specs.keys())
        effective_block_schema = _effective_block_schema(
            replacement_specs,
            metadata=request.metadata,
        )
        runtime_seed = _initial_runtime_state(
            timeline=timeline,
            replacement_specs=replacement_specs,
        )

        state = OrchestratorState(
            tick=0,
            max_ticks=int(request.duration_ticks),
            seed=effective_seed,
            profile_name=str(getattr(profile, "name", request.execution_profile)),
            profile_metadata=(
                profile.to_metadata() if hasattr(profile, "to_metadata") else {}
            ),
            config=contract_config,
            metadata=dict(request.metadata or {}),
            runtime=runtime_seed,
            backend_name="core",
        )
        error: Optional[str] = None
        try:
            while not state.simulation_completed and not state.simulation_failed:
                state.tick += 1
                for node_name in timeline:
                    handler = handlers.get(node_name)
                    if handler is None:
                        continue
                    state = handler(state, rng=rng, profile=profile)
                    if state.simulation_completed or state.simulation_failed:
                        break
                if state.tick >= state.max_ticks:
                    state.simulation_completed = True
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            state.mark_failed(f"runtime_error: {exc}")
            error = str(exc)

        block_interval = float(contract_config.get("block_interval_sec", 12.0))
        core_blocks = int(state.runtime.get("core_blocks", len(state.block_history)))
        core_tx_total = float(state.runtime.get("core_tx_total", 0.0))
        span_seconds = max(1.0, float(max(core_blocks, 1)) * max(0.1, block_interval))
        state.backend_metrics = {
            "engine": "core",
            "disabled_backends": True,
            "blocks": core_blocks,
            "tx_total": core_tx_total,
            "fees_total": float(state.runtime.get("core_fees_total", 0.0)),
            "gas_total": float(state.runtime.get("core_gas_total", 0.0)),
            "tps": core_tx_total / span_seconds,
        }

        schema_validation = _schema_validation_status(
            block_history=state.block_history,
            schema_id=effective_block_schema,
        )
        schema_warnings = list(schema_validation["warnings"])
        if schema_warnings and not state.simulation_failed:
            state.mark_failed(f"runtime_block_schema_invalid:{effective_block_schema}")
        dt_kpis = compute_dt_kpis(
            state.block_history,
            backend_metrics=state.backend_metrics,
            block_schema_id=effective_block_schema,
        )
        telemetry = {
            "episode_id": request.episode_id,
            "ticks": state.tick,
            "max_ticks": state.max_ticks,
            "seed": effective_seed,
            "execution_profile": state.profile_name,
            "profile_metadata": state.profile_metadata,
            "backend": {
                "name": state.backend_name,
                "requested": requested_backend,
                "adapters_enabled": False,
                "requested_backend_ignored": requested_backend is not None,
            },
            "package_scoped_runtime": bool(request.package_scoped_runtime),
            "custom_component_count": len(package_component_specs or []),
            "custom_component_names": [
                str(spec.name)
                for spec in package_component_specs or []
                if str(spec.name)
            ],
            "replacement_component_count": len(replacement_nodes),
            "replacement_nodes": replacement_nodes,
            "effective_block_schema": effective_block_schema,
            "reference_family": str(
                request.metadata.get("reference_family", "")
            ).strip(),
            "resolved_skill_set": list(
                request.metadata.get("resolved_skill_set", []) or []
            ),
            "replacement_block_schemas": sorted(
                {
                    str(spec.produced_block_schema).strip()
                    for spec in package_component_specs or []
                    if spec.produced_block_schema
                }
            ),
            "schema_validation_status": str(schema_validation["status"]),
            "schema_validation_errors": schema_warnings,
            "schema_warnings": schema_warnings,
            "result_quality": "degraded" if schema_warnings else "ok",
            "active_node_contracts": {
                node_name: {
                    "replaceable": bool(getattr(contract, "replaceable", False)),
                    "kernel_owned": bool(getattr(contract, "kernel_owned", False)),
                    "required_outputs": list(getattr(contract, "required_outputs", ())),
                    "consumed_config_keys": list(
                        getattr(contract, "consumed_config_keys", ())
                    ),
                }
                for node_name in timeline
                for contract in [get_node_contract(node_name)]
                if contract is not None
            },
            "policy_events": list(state.policy_events),
            "safety_events": list(state.safety_events),
            "invariant_violations": list(state.invariant_violations),
            "tick_telemetry": list(state.tick_telemetry),
            "backend_metrics": dict(state.backend_metrics),
        }

        return SimulationResult(
            success=not state.simulation_failed,
            dt_kpis=dt_kpis,
            episode_kpis=dict(dt_kpis),
            dt_block_history=list(state.block_history),
            final_telemetry=telemetry,
            execution_profile=state.profile_name,
            error=state.failure_reason or error,
        )

    async def shutdown(self) -> None:
        return None


def create_orchestrator() -> EngineOrchestrator:
    """Factory helper for simulation orchestrator."""
    return EngineOrchestrator()
