from __future__ import annotations

from dataclasses import replace

import pytest

from dt_builder_backend.packages.compiler import compile_skeleton_package
from dt_builder_backend.packages.contracts import CustomComponentArtifact
from dt_builder_backend.packages.io import write_compiled_package

from tests.conftest import make_minimal_skeleton_package


def _custom_component_artifact(
    *,
    key: str = "mev_policy.search_budget_ms",
    verifier_verdict: str = "PASS",
    valid: bool = True,
) -> CustomComponentArtifact:
    return CustomComponentArtifact.from_dict(
        {
            "name": "mev_policy",
            "source_code": (
                "def run(state, *, rng=None, profile=None, **_):\n"
                "    state.runtime['mev_policy_signal'] = 1.0\n"
                "    return state\n"
            ),
            "component_spec": {
                "name": "mev_policy",
                "insert_after": "mempool",
                "runtime_prefix": "mev_policy_",
                "mode": "overlay",
                "parameters": {
                    key: {
                        "bounds": [100.0, 12000.0],
                        "default": 500.0,
                        "type": "float",
                        "units": "ms",
                    }
                },
            },
            "validation_report": {"valid": valid},
            "verifier_verdict": {"verdict": verifier_verdict},
        }
    )


def _package_with_mode(*, mode: str, enable_custom_runtime: bool, verifier_verdict: str = "PASS", valid: bool = True):
    package = make_minimal_skeleton_package(
        custom_components=(_custom_component_artifact(verifier_verdict=verifier_verdict, valid=valid),)
    )
    return replace(
        package,
        metadata={
            **dict(package.metadata),
            "agentic_authoring_mode": mode,
            "enable_custom_runtime": enable_custom_runtime,
            "stage1_requirements": {
                **dict(package.metadata.get("stage1_requirements", {}) or {}),
                "agentic_authoring_mode": mode,
                "enable_custom_runtime": enable_custom_runtime,
            },
        },
    )


def test_compile_skeleton_package_admits_component_owned_parameter_in_admit_mode() -> None:
    package = _package_with_mode(mode="admit", enable_custom_runtime=True)

    artifacts = compile_skeleton_package(package)

    assert "mev_policy.search_budget_ms" in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    report = artifacts.compile_report["parameter_admission_report"]
    admitted = next(
        item for item in report["records"] if item["raw_key"] == "mev_policy.search_budget_ms"
    )
    assert admitted["accepted"] is True


def test_compile_skeleton_package_audit_mode_writes_report_without_admission() -> None:
    package = _package_with_mode(mode="audit", enable_custom_runtime=True)

    artifacts = compile_skeleton_package(package)

    assert "mev_policy.search_budget_ms" not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    report = artifacts.compile_report["parameter_admission_report"]
    audited = next(
        item for item in report["records"] if item["raw_key"] == "mev_policy.search_budget_ms"
    )
    assert audited["accepted"] is False
    assert audited["reason"] == "component_parameters_require_admit_mode"


def test_compile_skeleton_package_admit_without_custom_runtime_warns_and_does_not_admit() -> None:
    package = _package_with_mode(mode="admit", enable_custom_runtime=False)

    artifacts = compile_skeleton_package(package)

    assert "mev_policy.search_budget_ms" not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    assert "agentic_authoring_admit_requires_enable_custom_runtime" in artifacts.compile_report["parameter_admission_report"]["warnings"]


def test_compile_skeleton_package_rejects_verifier_failed_component_parameter() -> None:
    package = _package_with_mode(
        mode="admit",
        enable_custom_runtime=True,
        verifier_verdict="FAIL",
        valid=False,
    )

    artifacts = compile_skeleton_package(package)

    assert "mev_policy.search_budget_ms" not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    report = artifacts.compile_report["parameter_admission_report"]
    rejected = next(
        item for item in report["records"] if item["raw_key"] == "mev_policy.search_budget_ms"
    )
    assert rejected["reason"] == "component_verifier_gate_not_pass"


def test_write_compiled_package_emits_parameter_admission_report(tmp_path) -> None:
    package = _package_with_mode(mode="admit", enable_custom_runtime=True)
    artifacts = compile_skeleton_package(package)

    destination = write_compiled_package(artifacts, tmp_path / "compiled")

    assert (destination / "compiled" / "parameter_admission_report.json").is_file()


@pytest.mark.parametrize(
    ("mode", "enable_custom_runtime", "expected_present"),
    [
        ("off", False, False),
        ("audit", False, False),
        ("admit", False, False),
        ("admit", True, True),
    ],
)
def test_agentic_authoring_mode_truth_table(
    mode: str, enable_custom_runtime: bool, expected_present: bool
) -> None:
    package = _package_with_mode(
        mode=mode, enable_custom_runtime=enable_custom_runtime
    )

    artifacts = compile_skeleton_package(package)

    assert (
        "mev_policy.search_budget_ms"
        in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    ) is expected_present
