from __future__ import annotations

from dt_builder_backend.packages.compiler import compile_skeleton_package
from dt_builder_backend.packages.runtime_capabilities import (
    build_runtime_capability_report,
    build_runtime_capability_summary,
    validate_runtime_capability_coherence,
)

from tests.conftest import make_minimal_skeleton_package


def test_build_runtime_capability_summary_reflects_compiled_requirements() -> None:
    package = make_minimal_skeleton_package()
    compiled = compile_skeleton_package(package).compiled_package

    summary = build_runtime_capability_summary(
        compiled_runtime_requirements=compiled.runtime_requirements,
    )

    assert summary["effective_backend"] == "core"
    assert summary["backend_resolution"] == "default_core"
    assert "execution" in summary["handler_nodes"]


def test_validate_runtime_capability_coherence_accepts_matching_report() -> None:
    package = make_minimal_skeleton_package()
    artifacts = compile_skeleton_package(package)

    report = build_runtime_capability_report(compiled_package=artifacts.compiled_package)
    mismatches = validate_runtime_capability_coherence(
        contract=package.runtime_capability_contract,
        compiled_report=report,
    )

    assert mismatches == []


def test_validate_runtime_capability_coherence_reports_mismatch() -> None:
    package = make_minimal_skeleton_package()
    artifacts = compile_skeleton_package(package)
    report = build_runtime_capability_report(compiled_package=artifacts.compiled_package)
    report["effective_backend"] = "alternate"

    mismatches = validate_runtime_capability_coherence(
        contract=package.runtime_capability_contract,
        compiled_report=report,
    )

    assert any(item.startswith("effective_backend:") for item in mismatches)
