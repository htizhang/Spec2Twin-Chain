from __future__ import annotations

import inspect
from pathlib import Path

from dt_builder_backend.experiment_runner import (
    run_methodology_runtime as experiment_runner_methodology_runtime,
    run_request_native_methodology_iteration,
)
from dt_builder_backend.methodology import (
    MethodologyRuntimeConfig,
    run_methodology_runtime,
)
from dt_builder_backend.methodology import runtime as methodology_runtime


def test_methodology_runtime_does_not_load_methodology_as_mutable_config() -> None:
    assert MethodologyRuntimeConfig().algorithm_iterations == 1
    assert "METHODOLOGY.md" not in inspect.getsource(methodology_runtime)


def test_request_native_shell_remains_importable_or_has_explicit_deprecation() -> None:
    assert callable(run_request_native_methodology_iteration)
    assert callable(run_methodology_runtime)
    assert experiment_runner_methodology_runtime is run_methodology_runtime
    doc = inspect.getdoc(run_request_native_methodology_iteration) or ""
    assert "compatibility" in doc
    assert "packaged runtime" in doc


def test_backend_methodology_does_not_import_research_layer() -> None:
    root = Path("src/dt_builder_backend/methodology")
    assert root.exists()
    for path in root.rglob("*.py"):
        text = path.read_text()
        assert "dt_builder_research" not in text
