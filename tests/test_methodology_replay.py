from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.interfaces import WorkerRequest
from dt_builder_backend.methodology import (
    create_replay_worker_runtime,
    numeric_parameter_bounds_from_requirements,
)


def test_numeric_parameter_bounds_from_requirements_keeps_only_numeric_bounds() -> None:
    surface = numeric_parameter_bounds_from_requirements(
        {
            "parameter_bounds": {
                "ok": [1, 2],
                "reversed": [5, 3],
                "bad_string": ["low", "high"],
                "bad_length": [1, 2, 3],
            }
        }
    )

    assert surface == {"parameter_bounds": {"ok": [1.0, 2.0], "reversed": [3.0, 5.0]}}


def test_numeric_parameter_bounds_from_requirements_orders_keys_deterministically() -> (
    None
):
    surface = numeric_parameter_bounds_from_requirements(
        {"parameter_bounds": {"z": [0, 1], "a": (2, 3)}}
    )

    assert list(surface["parameter_bounds"]) == ["a", "z"]


def test_replay_worker_factory_uses_experiment_payload_builder(tmp_path) -> None:
    runtime = create_replay_worker_runtime(
        worker_payload_builder=lambda request: {
            "prompt": request.prompt,
            "role": request.metadata.get("role"),
        },
        runtime_root=tmp_path,
    )

    response = runtime.client.invoke(
        WorkerRequest(
            worker="methodology_replay",
            prompt="build",
            task_id="task",
            metadata={"role": "author"},
        )
    )

    assert response.success is True
    assert json.loads(response.text) == {"prompt": "build", "role": "author"}


def test_replay_worker_factory_exposes_invoke_worker_protocol(tmp_path) -> None:
    runtime = create_replay_worker_runtime(
        worker_payload_builder=lambda _request: {"ok": True}, runtime_root=tmp_path
    )

    assert callable(runtime.client.invoke)
    response = runtime.client.invoke(
        WorkerRequest(worker="methodology_replay", prompt="x", task_id="t")
    )
    assert json.loads(response.text) == {"ok": True}


def test_replay_module_has_no_paper_specific_imports() -> None:
    source = Path("src/dt_builder_backend/methodology/replay.py").read_text(
        encoding="utf-8"
    )

    assert "paper_experiments" not in source
    assert "BlockSim" not in source
    assert "uncle_rate" not in source
