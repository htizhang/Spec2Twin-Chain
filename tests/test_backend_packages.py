from __future__ import annotations

import ast
from dataclasses import replace
import json
from pathlib import Path

import dt_builder_backend.packages.compiler as compiler_module
import dt_builder_backend.packages.components as components_module
import dt_builder_backend.packages.evaluation as evaluation_module
import dt_builder_backend.packages.runtime_capabilities as runtime_capability_module
from dt_builder_backend.interfaces import WorkerResponse
from dt_builder_backend.packages.compiler import compile_skeleton_package
from dt_builder_backend.packages.contracts import CustomComponentArtifact
from dt_builder_backend.runtime.custom_components.contracts import (
    ComponentValidationOutcome,
    ComponentValidationReport,
)

from tests.conftest import make_minimal_skeleton_package


def test_compile_skeleton_package_builds_runtime_requirements() -> None:
    package = make_minimal_skeleton_package()

    artifacts = compile_skeleton_package(package)

    assert artifacts.compiled_package.runtime_requirements["package_scoped_runtime"] is True
    assert (
        artifacts.compiled_package.runtime_requirements["effective_execution_schema"]
        == "btc_block_v1"
    )
    assert artifacts.compile_report["effective_block_schema"] == "btc_block_v1"


def test_compile_skeleton_package_serializes_custom_component_manifests() -> None:
    component = CustomComponentArtifact(
        artifact_kind="custom_component_artifact",
        lineage_id="test-lineage",
        revision=1,
        name="mempool_overlay",
        source_code="def run(state, *, rng, profile, **kwargs):\n    return state\n",
        component_spec={"name": "mempool_overlay", "mode": "overlay"},
        validation_report={"valid": True},
        verifier_verdict={"verdict": "PASS"},
        metadata={},
    )
    package = make_minimal_skeleton_package(custom_components=(component,))

    artifacts = compile_skeleton_package(package)

    assert artifacts.compile_report["component_count"] == 1
    assert artifacts.compiled_package.custom_components[0]["name"] == "mempool_overlay"


def test_package_modules_use_extracted_helper_sources() -> None:
    assert compiler_module.file_sha256.__module__ == (
        "dt_builder_backend.packages._compiler_helpers"
    )
    assert evaluation_module._slug.__module__ == (
        "dt_builder_backend.packages._evaluation_helpers"
    )
    assert runtime_capability_module._requested_kpi_sets.__module__ == (
        "dt_builder_backend.packages._runtime_capability_helpers"
    )
    assert components_module._orchestration_task_kind.__module__ == (
        "dt_builder_backend.packages._component_session"
    )


def test_package_modules_no_longer_define_extracted_helper_bodies() -> None:
    files_and_forbidden = {
        Path(compiler_module.__file__): {
            "_artifact_with_metadata",
            "_coerce_rule_mapping",
            "_coerce_policy_mapping",
            "file_sha256",
        },
        Path(evaluation_module.__file__): {
            "_slug",
            "_normalize_direction",
            "_weight_from_value",
        },
        Path(runtime_capability_module.__file__): {
            "_effective_enabled_modules",
            "_effective_reference_family",
            "_requested_kpi_sets",
        },
        Path(components_module.__file__): {
            "_orchestration_metadata",
            "_orchestration_rules",
            "_orchestration_task_kind",
            "_orchestration_session_id",
            "_should_reuse_component_session_for_verifier",
        },
    }
    for path, forbidden in files_and_forbidden.items():
        module = ast.parse(path.read_text(encoding="utf-8"))
        defined = {
            node.name
            for node in module.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }
        assert forbidden.isdisjoint(defined)


def test_synthesize_custom_components_requires_pass_verifier_even_with_local_validation(
    monkeypatch,
) -> None:
    package = make_minimal_skeleton_package()
    design_brief = replace(
        package.design_brief,
        component_intents=(
            {
                "name": "custom_overlay",
                "intent": "Track custom telemetry",
                "mode": "overlay",
                "insert_after": "execution",
            },
        ),
        metadata={},
    )

    class _FakeWorkerClient:
        def invoke(self, request):
            if "generate" in request.task_id:
                return WorkerResponse(
                    worker=request.worker,
                    text=json.dumps(
                        {
                            "description": "Custom overlay",
                            "source_code": "def run(state, *, rng=None, profile=None, **kwargs):\\n    return state\\n",
                        }
                    ),
                    success=True,
                    session_id="writer-session",
                )
            if "verify" in request.task_id:
                return WorkerResponse(
                    worker=request.worker,
                    text=json.dumps(
                        {
                            "verdict": "FAIL",
                            "confidence": 0.9,
                            "required_fixes": ["verifier_detected_rule_violation"],
                            "strengths": [],
                            "metadata": {},
                        }
                    ),
                    success=True,
                    session_id="verifier-session",
                )
            raise AssertionError(f"unexpected task id: {request.task_id}")

    def _fake_validate_component_handler_code(**kwargs):
        verdict = kwargs.get("verifier_verdict", {}) or {}
        if hasattr(verdict, "verdict"):
            verdict_value = str(verdict.verdict)
        else:
            verdict_value = str(dict(verdict).get("verdict", "PASS"))
        valid = verdict_value == "PASS"
        return ComponentValidationOutcome(
            report=ComponentValidationReport(
                component_name="custom_overlay",
                runtime_prefix="custom_overlay_",
                valid=valid,
                errors=[] if valid else [f"verifier_verdict_not_pass:{verdict_value}"],
            ),
            handler=(lambda state, *, rng=None, profile=None, **kwargs: state)
            if valid
            else None,
        )

    monkeypatch.setattr(
        components_module,
        "validate_component_handler_code",
        _fake_validate_component_handler_code,
    )
    monkeypatch.setattr(
        components_module,
        "_CUSTOM_COMPONENT_REFINEMENT_ATTEMPTS",
        0,
    )

    try:
        components_module.synthesize_custom_components(
            design_brief=design_brief,
            worker_client=_FakeWorkerClient(),
            worker_name="codex",
            bundle_paths=(),
            runtime_capability_contract=package.runtime_capability_contract,
        )
    except RuntimeError as exc:
        assert "custom_component_validation_failed:custom_overlay" in str(exc)
    else:
        raise AssertionError("expected verifier failure to remain authoritative")
