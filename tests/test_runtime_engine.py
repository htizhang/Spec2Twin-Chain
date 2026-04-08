from __future__ import annotations

import asyncio

import dt_builder_backend.runtime.engine.engine as engine_module
from dt_builder_backend.runtime.engine.engine import EngineOrchestrator, SimulationRequest
from dt_builder_backend.runtime.handlers import validate_handler_coverage


def test_validate_handler_coverage_has_no_missing_nodes() -> None:
    assert validate_handler_coverage() == ()


def test_engine_orchestrator_runs_basic_simulation() -> None:
    async def _run() -> None:
        engine = EngineOrchestrator()
        result = await engine.run_simulation(
            SimulationRequest(
                episode_id="episode-1",
                contract_config={
                    "enabled_modules": [
                        "network",
                        "mempool",
                        "consensus",
                        "execution",
                        "state",
                        "telemetry",
                    ]
                },
                duration_ticks=2,
                execution_profile="deterministic_opt",
            )
        )
        assert result.success is True
        assert result.execution_profile == "deterministic_opt"
        assert isinstance(result.dt_kpis, dict)

    asyncio.run(_run())


def test_engine_orchestrator_uses_runtime_overlay_for_package_scoped_runtime(
    monkeypatch,
) -> None:
    used = {"overlay": False, "loader": False}

    class _Spec:
        name = "decide"
        replaces = None
        mode = "overlay"
        produced_block_schema = None

    def _decide_handler(state, rng, profile):
        state.simulation_completed = True
        return state

    monkeypatch.setattr(
        engine_module,
        "load_compiled_component_specs",
        lambda manifests: used.__setitem__("loader", True) or [_Spec()],
    )
    monkeypatch.setattr(
        engine_module,
        "build_runtime_overlay",
        lambda **kwargs: used.__setitem__("overlay", True)
        or {"timeline": ["decide"], "handlers": {"decide": _decide_handler}},
    )

    async def _run() -> None:
        engine = EngineOrchestrator()
        result = await engine.run_simulation(
            SimulationRequest(
                episode_id="episode-2",
                contract_config={"enabled_modules": ["execution", "telemetry"]},
                duration_ticks=1,
                execution_profile="deterministic_opt",
                package_scoped_runtime=True,
                compiled_custom_components=[{"name": "noop"}],
            )
        )
        assert result.success is True

    asyncio.run(_run())
    assert used["loader"] is True
    assert used["overlay"] is True
