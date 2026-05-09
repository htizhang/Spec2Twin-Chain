from __future__ import annotations

from dataclasses import replace

import pytest

from dt_builder_backend.methodology.parameter_surface import (
    sanitize_parameter_surface_discovery_report,
)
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


def _package_with_mode(
    *,
    mode: str,
    enable_custom_runtime: bool,
    verifier_verdict: str = "PASS",
    valid: bool = True,
):
    package = make_minimal_skeleton_package(
        custom_components=(
            _custom_component_artifact(verifier_verdict=verifier_verdict, valid=valid),
        )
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


def test_compile_skeleton_package_admits_component_owned_parameter_in_admit_mode() -> (
    None
):
    package = _package_with_mode(mode="admit", enable_custom_runtime=True)

    artifacts = compile_skeleton_package(package)

    assert (
        "mev_policy.search_budget_ms"
        in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    )
    report = artifacts.compile_report["parameter_admission_report"]
    admitted = next(
        item
        for item in report["records"]
        if item["raw_key"] == "mev_policy.search_budget_ms"
    )
    assert admitted["accepted"] is True


def test_compile_skeleton_package_audit_mode_writes_report_without_admission() -> None:
    package = _package_with_mode(mode="audit", enable_custom_runtime=True)

    artifacts = compile_skeleton_package(package)

    assert (
        "mev_policy.search_budget_ms"
        not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    )
    report = artifacts.compile_report["parameter_admission_report"]
    audited = next(
        item
        for item in report["records"]
        if item["raw_key"] == "mev_policy.search_budget_ms"
    )
    assert audited["accepted"] is False
    assert audited["reason"] == "component_parameters_require_admit_mode"


def test_compile_skeleton_package_admit_without_custom_runtime_warns_and_does_not_admit() -> (
    None
):
    package = _package_with_mode(mode="admit", enable_custom_runtime=False)

    artifacts = compile_skeleton_package(package)

    assert (
        "mev_policy.search_budget_ms"
        not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    )
    assert (
        "agentic_authoring_admit_requires_enable_custom_runtime"
        in artifacts.compile_report["parameter_admission_report"]["warnings"]
    )


def test_compile_skeleton_package_rejects_verifier_failed_component_parameter() -> None:
    package = _package_with_mode(
        mode="admit",
        enable_custom_runtime=True,
        verifier_verdict="FAIL",
        valid=False,
    )

    artifacts = compile_skeleton_package(package)

    assert (
        "mev_policy.search_budget_ms"
        not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    )
    report = artifacts.compile_report["parameter_admission_report"]
    rejected = next(
        item
        for item in report["records"]
        if item["raw_key"] == "mev_policy.search_budget_ms"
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
    package = _package_with_mode(mode=mode, enable_custom_runtime=enable_custom_runtime)

    artifacts = compile_skeleton_package(package)

    assert (
        "mev_policy.search_budget_ms"
        in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    ) is expected_present


def test_compile_report_threads_discovery_report_without_admitting_discovered_keys(
    tmp_path,
) -> None:
    discovery_report = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "suggest",
        "selected_keys": ["congestion_queue_threshold", "inclusion_fee_cap_eth"],
        "suggested_canonical_bounds": {"congestion_queue_threshold": [100.0, 5000.0]},
        "selected_for_guidance_bounds": {"congestion_queue_threshold": [100.0, 5000.0]},
        "package_scoped_candidates": {
            "inclusion_fee_cap_eth": {"bounds": [0.001, 1.0]}
        },
        "candidate_records": [],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 1, "package_scoped": 1},
        "warnings": [],
        "provenance_summary": {},
    }
    package = make_minimal_skeleton_package()
    package = replace(
        package,
        metadata={
            **dict(package.metadata),
            "parameter_surface_discovery_report": discovery_report,
        },
    )

    artifacts = compile_skeleton_package(package)
    sanitized_report = sanitize_parameter_surface_discovery_report(discovery_report)
    assert sanitized_report is not None

    assert (
        "congestion_queue_threshold"
        not in artifacts.compiled_package.skeleton_contract["parameter_bounds"]
    )
    assert (
        artifacts.compile_report["parameter_surface_discovery_report"][
            "suggested_canonical_bounds"
        ]
        == sanitized_report["suggested_canonical_bounds"]
    )
    discovery_warnings = artifacts.compile_report[
        "parameter_surface_discovery_report"
    ]["warnings"]
    assert (
        artifacts.compiled_package.metadata["parameter_surface_discovery_report"]
        == artifacts.compile_report["parameter_surface_discovery_report"]
    )
    assert (
        "parameter_surface_discovery_report"
        not in artifacts.compiled_package.runtime_requirements
    )
    assert (
        "parameter_surface_discovery_warnings"
        not in artifacts.compiled_package.runtime_requirements
    )
    destination = write_compiled_package(artifacts, tmp_path / "compiled_out")
    assert (
        destination / "compiled" / "parameter_surface_discovery_report.json"
    ).is_file()
    assert (
        "discovered_not_admitted:congestion_queue_threshold"
        in artifacts.compile_report["warnings"]
    )
    assert (
        "discovered_not_admitted:inclusion_fee_cap_eth"
        in artifacts.compile_report["warnings"]
    )
    assert (
        "discovered_not_admitted:congestion_queue_threshold" in discovery_warnings
    )
    assert "discovered_not_admitted:inclusion_fee_cap_eth" in discovery_warnings


def test_compile_report_warns_when_admission_and_discovery_disagree() -> None:
    discovery_report = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "audit",
        "selected_keys": [],
        "suggested_canonical_bounds": {},
        "selected_for_guidance_bounds": {},
        "package_scoped_candidates": {},
        "candidate_records": [],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 0, "package_scoped": 0},
        "warnings": [],
        "provenance_summary": {},
    }
    package = _package_with_mode(mode="admit", enable_custom_runtime=True)
    package = replace(
        package,
        metadata={
            **dict(package.metadata),
            "parameter_surface_discovery_report": discovery_report,
        },
    )

    artifacts = compile_skeleton_package(package)

    assert (
        "admitted_without_discovery:mev_policy.search_budget_ms"
        in artifacts.compile_report["warnings"]
    )
    assert (
        "admitted_without_discovery:mev_policy.search_budget_ms"
        in artifacts.compile_report["parameter_surface_discovery_report"]["warnings"]
    )


def test_compile_report_warns_when_admitted_discovery_lacks_objective_links() -> None:
    discovery_report = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "audit",
        "selected_keys": ["mev_policy.search_budget_ms"],
        "suggested_canonical_bounds": {},
        "selected_for_guidance_bounds": {},
        "package_scoped_candidates": {
            "mev_policy.search_budget_ms": {"bounds": [100.0, 12000.0]}
        },
        "candidate_records": [
            {
                "raw_key": "mev_policy.search_budget_ms",
                "effective_key": "mev_policy.search_budget_ms",
                "source": "component_manifest",
                "classification": "package_scoped_candidate",
                "owner_component": "mev_policy",
                "objective_links": [],
                "runtime_metric_links": [],
                "guardrail_links": [],
            }
        ],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 0, "package_scoped": 1},
        "warnings": [],
        "provenance_summary": {},
    }
    package = _package_with_mode(mode="admit", enable_custom_runtime=True)
    package = replace(
        package,
        metadata={
            **dict(package.metadata),
            "parameter_surface_discovery_report": discovery_report,
        },
    )

    artifacts = compile_skeleton_package(package)

    assert (
        "admitted_objective_unlinked:mev_policy.search_budget_ms"
        in artifacts.compile_report["warnings"]
    )
    assert (
        "admitted_objective_unlinked:mev_policy.search_budget_ms"
        in artifacts.compile_report["parameter_surface_discovery_report"]["warnings"]
    )


def test_stage1_discovery_requirements_do_not_reach_compiled_runtime_requirements() -> (
    None
):
    discovery_report = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "audit",
        "selected_keys": [],
        "suggested_canonical_bounds": {},
        "selected_for_guidance_bounds": {},
        "package_scoped_candidates": {},
        "candidate_records": [],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 0, "package_scoped": 0},
        "warnings": [],
        "provenance_summary": {},
    }
    package = make_minimal_skeleton_package()
    package = replace(
        package,
        metadata={
            **dict(package.metadata),
            "stage1_requirements": {
                **dict(package.metadata.get("stage1_requirements", {}) or {}),
                "parameter_surface_discovery_enabled": True,
                "discovery_mode": "audit",
                "parameter_surface_discovery_report": discovery_report,
                "parameter_surface_discovery_hash": "audit-hash",
                "consumed_parameter_surface_discovery_hash": "audit-consumed-hash",
                "parameter_surface_discovery_warnings": ["audit-diagnostic"],
                "max_ticks": 33,
            },
        },
    )

    artifacts = compile_skeleton_package(package)

    assert (
        "parameter_surface_discovery_report"
        not in artifacts.compiled_package.runtime_requirements
    )
    assert "discovery_mode" not in artifacts.compiled_package.runtime_requirements
    assert (
        "parameter_surface_discovery_enabled"
        not in artifacts.compiled_package.runtime_requirements
    )
    assert (
        "parameter_surface_discovery_hash"
        not in artifacts.compiled_package.runtime_requirements
    )
    assert (
        "consumed_parameter_surface_discovery_hash"
        not in artifacts.compiled_package.runtime_requirements
    )
    assert (
        "parameter_surface_discovery_warnings"
        not in artifacts.compiled_package.runtime_requirements
    )
    assert artifacts.compiled_package.runtime_requirements["max_ticks"] == 33
