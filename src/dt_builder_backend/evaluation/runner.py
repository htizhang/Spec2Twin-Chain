"""Unified evaluation runner for Stage-2 optimization."""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Dict, Mapping, Sequence

from dt_builder_backend.catalog.execution_profiles import (
    DEFAULT_EXECUTION_PROFILE,
)
from dt_builder_backend.evaluation.scoring import score_against_baseline
from dt_builder_backend.runtime import SimulationRequest, create_orchestrator
from dt_builder_backend.runtime.backend_registry import (
    resolve_backend_request,
    unsupported_backend_failure,
)


def _run_async(awaitable: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)

    result_holder: Dict[str, Any] = {}
    error_holder: Dict[str, BaseException] = {}

    def _runner() -> None:
        try:
            result_holder["value"] = asyncio.run(awaitable)
        except BaseException as exc:  # pragma: no cover - defensive
            error_holder["error"] = exc

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in error_holder:
        raise error_holder["error"]
    return result_holder.get("value")


def _episode_id(
    config: Mapping[str, Any], execution_profile: str, metadata: Mapping[str, Any]
) -> str:
    seed = int(config.get("seed", metadata.get("seed", 0)) or 0)
    return f"stage2_eval_{seed}_{execution_profile}_core"


def _sanitize_simulation_config(config: Mapping[str, Any]) -> Dict[str, Any]:
    payload = dict(config)
    payload.pop("backend", None)
    payload.pop("execution_backend", None)
    return payload


def evaluate_configuration(
    config: Dict[str, Any],
    baseline_kpis: Mapping[str, Any],
    duration_ticks: int = 10,
    execution_profile: str = DEFAULT_EXECUTION_PROFILE,
    metadata: Mapping[str, Any] | None = None,
    package_scoped_runtime: bool = False,
    compiled_custom_components: Sequence[Mapping[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Evaluate one candidate configuration via unified orchestrator."""
    orchestrator = create_orchestrator()
    backend_resolution = resolve_backend_request(
        explicit_requirements=config,
        request_metadata=metadata or {},
    )
    backend_failure = unsupported_backend_failure(backend_resolution)
    if backend_failure is not None:
        raise ValueError(backend_failure)
    request_metadata = {
        key: value
        for key, value in dict(metadata or {}).items()
        if key not in {"backend", "execution_backend"}
    }
    if backend_resolution.requested_backend:
        request_metadata["requested_backend"] = backend_resolution.requested_backend
    request_metadata["effective_backend"] = backend_resolution.effective_backend
    request_metadata["backend_resolution"] = backend_resolution.backend_resolution
    request_metadata.setdefault("runtime_mode", "core_orchestrated")
    episode_id = _episode_id(config, execution_profile, request_metadata)
    clean_config = _sanitize_simulation_config(config)
    request = SimulationRequest(
        episode_id=episode_id,
        contract_config=clean_config,
        metadata=request_metadata,
        duration_ticks=max(1, int(duration_ticks)),
        execution_profile=execution_profile,
        seed=int(clean_config.get("seed", request_metadata.get("seed", 0)) or 0),
        package_scoped_runtime=bool(package_scoped_runtime),
        compiled_custom_components=tuple(
            dict(item) for item in compiled_custom_components or []
        ),
    )
    sim_result_obj = _run_async(orchestrator.run_simulation(request))
    sim_result = sim_result_obj.to_dict()
    score = score_against_baseline(sim_result, baseline_kpis)
    sim_result.update(score)
    return sim_result


__all__ = ["evaluate_configuration"]
