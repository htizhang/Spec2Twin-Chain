from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from dt_builder_backend.builder.stage0 import IntakeArtifacts
from dt_builder_backend.packages.pipeline import run_request_native_stage1_pipeline

from tests.conftest import make_minimal_skeleton_package


def _fake_runtime(tmp_path: Path, name: str = "codex") -> SimpleNamespace:
    return SimpleNamespace(
        client=object(),
        worker_name=name,
        bundle_paths=(),
        bundle_manifest_path=None,
        runtime_root=str(tmp_path / f"{name}-runtime"),
    )


def _fake_intake_runner(**kwargs) -> IntakeArtifacts:
    package = make_minimal_skeleton_package(reference_family="evm_pow")
    return IntakeArtifacts(
        request_envelope=package.request_envelope,
        evidence_pack=package.evidence_pack,
        problem_formulation=package.problem_formulation,
        evaluation_contract=package.evaluation_contract,
        design_brief=package.design_brief,
    )


def test_backend_request_native_uses_same_admission_rules(
    tmp_path: Path,
) -> None:
    called = {"count": 0}

    def fake_component_synthesizer(**kwargs):
        called["count"] += 1
        return tuple()

    result = run_request_native_stage1_pipeline(
        request_text="Design an EVM PoW twin",
        attachments=(),
        manifest_path=None,
        worker_runtime=_fake_runtime(tmp_path),
        verifier_runtime=None,
        agentic_authoring_mode="admit",
        enable_custom_runtime=False,
        intake_runner=_fake_intake_runner,
        component_synthesizer=fake_component_synthesizer,
    )

    assert called["count"] == 0
    requirements = result.authored_package.metadata["stage1_requirements"]
    assert requirements["agentic_authoring_mode"] == "admit"
    assert requirements["enable_custom_runtime"] is False


def test_backend_request_native_enables_component_synthesis_when_custom_runtime_is_on(
    tmp_path: Path,
) -> None:
    called = {"count": 0}

    def fake_component_synthesizer(**kwargs):
        called["count"] += 1
        return tuple()

    run_request_native_stage1_pipeline(
        request_text="Design an EVM PoW twin",
        attachments=(),
        manifest_path=None,
        worker_runtime=_fake_runtime(tmp_path),
        verifier_runtime=None,
        agentic_authoring_mode="audit",
        enable_custom_runtime=True,
        intake_runner=_fake_intake_runner,
        component_synthesizer=fake_component_synthesizer,
    )

    assert called["count"] == 1


def test_backend_request_native_defaults_agentic_authoring_admit(
    tmp_path: Path,
) -> None:
    called = {"count": 0}

    def fake_component_synthesizer(**kwargs):
        called["count"] += 1
        return tuple()

    result = run_request_native_stage1_pipeline(
        request_text="Design an EVM PoW twin",
        attachments=(),
        manifest_path=None,
        worker_runtime=_fake_runtime(tmp_path),
        verifier_runtime=None,
        intake_runner=_fake_intake_runner,
        component_synthesizer=fake_component_synthesizer,
    )

    requirements = result.authored_package.metadata["stage1_requirements"]
    assert called["count"] == 1
    assert requirements["agentic_authoring_mode"] == "admit"
    assert requirements["enable_custom_runtime"] is True


def test_backend_request_native_disable_custom_runtime_defaults_agentic_authoring_off(
    tmp_path: Path,
) -> None:
    called = {"count": 0}

    def fake_component_synthesizer(**kwargs):
        called["count"] += 1
        return tuple()

    result = run_request_native_stage1_pipeline(
        request_text="Design an EVM PoW twin",
        attachments=(),
        manifest_path=None,
        worker_runtime=_fake_runtime(tmp_path),
        verifier_runtime=None,
        enable_custom_runtime=False,
        intake_runner=_fake_intake_runner,
        component_synthesizer=fake_component_synthesizer,
    )

    requirements = result.authored_package.metadata["stage1_requirements"]
    assert called["count"] == 0
    assert requirements["agentic_authoring_mode"] == "off"
    assert requirements["enable_custom_runtime"] is False
