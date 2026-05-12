from __future__ import annotations

from pathlib import Path

from dt_builder_backend.methodology import (
    numeric_bound_pair,
    numeric_parameter_bounds_from_requirements,
)


def test_numeric_bound_pair_normalizes_numeric_pairs() -> None:
    assert numeric_bound_pair([2, 1]) == [1.0, 2.0]
    assert numeric_bound_pair((1.5, 2)) == [1.5, 2.0]


def test_numeric_bound_pair_rejects_non_optimizer_bounds() -> None:
    assert numeric_bound_pair([1]) is None
    assert numeric_bound_pair([1, 2, 3]) is None
    assert numeric_bound_pair(["low", "high"]) is None
    assert numeric_bound_pair([True, 2]) is None


def test_runtime_and_harness_share_bounds_helper_source() -> None:
    runtime_source = Path("src/dt_builder_backend/methodology/runtime.py").read_text(
        encoding="utf-8"
    )
    harness_source = Path(
        "src/dt_builder_backend/methodology/experiment_harness.py"
    ).read_text(encoding="utf-8")

    assert "from .bounds import numeric_bound_pair" in runtime_source
    assert "from .bounds import numeric_parameter_bounds_from_requirements" in (
        harness_source
    )
    assert "def _numeric_bounds_payload" not in runtime_source
    assert "def _numeric_bound_pair" not in harness_source


def test_numeric_parameter_bounds_from_requirements_lives_outside_harness() -> None:
    harness_source = Path(
        "src/dt_builder_backend/methodology/experiment_harness.py"
    ).read_text(encoding="utf-8")

    surface = numeric_parameter_bounds_from_requirements(
        {"parameter_bounds": {"z": [1, 2], "bad": ["low", "high"], "a": [5, 3]}}
    )

    assert surface == {"parameter_bounds": {"a": [3.0, 5.0], "z": [1.0, 2.0]}}
    assert "def numeric_parameter_bounds_from_requirements" not in harness_source
