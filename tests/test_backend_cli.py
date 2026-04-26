from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from dt_builder_backend.app.cli import create_parser
from dt_builder_backend.app.commands import build as build_command
from dt_builder_backend.app.commands import optimize as optimize_command
from dt_builder_backend.app.commands import skeleton as skeleton_command
from dt_builder_backend.app.commands._command_common import (
    build_output_dir,
    fit_report_for_package,
    resolve_agentic_authoring_mode,
    resolved_verifier_worker_name,
)
from tests.conftest import make_minimal_skeleton_package


def test_backend_cli_parser_exposes_expected_commands() -> None:
    parser = create_parser()
    subcommands = {
        dest
        for action in parser._actions
        if getattr(action, "choices", None)
        for dest in action.choices.keys()
    }

    assert {"build", "skeleton", "optimize", "preflight", "validate"} <= subcommands


@pytest.mark.parametrize("command", ["build", "skeleton"])
def test_backend_request_native_defaults_agentic_authoring_enabled(command: str) -> None:
    parser = create_parser()
    args = parser.parse_args([command, "--request", "Design a twin"])

    assert args.enable_custom_runtime is True
    assert resolve_agentic_authoring_mode(args) == "admit"


@pytest.mark.parametrize("command", ["build", "skeleton"])
def test_backend_request_native_supports_custom_runtime_rollback_flag(
    command: str,
) -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            command,
            "--request",
            "Design a twin",
            "--disable-custom-runtime",
            "--agentic-authoring",
            "off",
        ]
    )

    assert args.enable_custom_runtime is False
    assert resolve_agentic_authoring_mode(args) == "off"


@pytest.mark.parametrize("command", ["build", "skeleton"])
def test_backend_request_native_disable_custom_runtime_defaults_agentic_authoring_off(
    command: str,
) -> None:
    parser = create_parser()
    args = parser.parse_args(
        [command, "--request", "Design a twin", "--disable-custom-runtime"]
    )

    assert args.enable_custom_runtime is False
    assert resolve_agentic_authoring_mode(args) == "off"


def test_resolved_verifier_worker_name_prefers_explicit_value() -> None:
    assert resolved_verifier_worker_name("codex", "claude") == "claude"
    assert resolved_verifier_worker_name("codex", None) == "codex"


def test_build_output_dir_uses_prefix_when_not_provided() -> None:
    path = build_output_dir(None, prefix="stage2_optimize")
    assert "stage2_optimize_" in str(path)


def test_fit_report_for_package_preserves_build_command_schema() -> None:
    compiled_package = type(
        "CompiledPackage",
        (),
        {"scoring_plan": {"objective_specs": [{"metric": "blocksim_fit_error"}]}},
    )()

    report = fit_report_for_package(
        compiled_package=compiled_package,
        baseline_kpis={"latency": 100.0},
        dt_kpis={"latency": 125.0},
    )

    assert report["artifact_kind"] == "fit_report"
    assert report["schema_version"] == "1.0"
    assert report["status"] == "ok"
    assert report["metrics"][0]["metric"] == "latency"


def test_custom_component_summary_preserves_expected_output_shape() -> None:
    component_object = type(
        "ComponentObject",
        (),
        {
            "name": "overlay_b",
            "component_spec": {"mode": "replace", "replaces": "execution"},
        },
    )()

    summary = skeleton_command._custom_component_summary(
        [
            {
                "name": "overlay_a",
                "component_spec": {"mode": "overlay"},
            },
            {
                "name": "overlay_b",
                "component_spec": {"mode": "replace", "replaces": "consensus"},
            },
            component_object,
        ]
    )

    assert summary == {
        "custom_component_names": ["overlay_a", "overlay_b"],
        "custom_component_count": 2,
        "replacement_nodes": ["consensus", "execution"],
        "replacement_component_count": 2,
    }


def test_request_native_failure_preserves_error_mapping() -> None:
    verifier_rejected = build_command._request_native_failure(
        "build",
        RuntimeError("stage0_verifier_rejected:missing-evidence"),
    )
    verifier_failed = skeleton_command._request_native_failure(
        "skeleton",
        RuntimeError("stage0_verifier_failed:transport-error"),
    )
    generic_failure = skeleton_command._request_native_failure(
        "skeleton",
        RuntimeError("unexpected failure"),
    )

    assert (
        str(verifier_rejected)
        == "build_request_native_failed:verification_outcome=rejected;detail=stage0_verifier_rejected:missing-evidence"
    )
    assert (
        str(verifier_failed)
        == "skeleton_request_native_failed:verification_outcome=worker_failed;detail=stage0_verifier_failed:transport-error"
    )
    assert (
        str(generic_failure)
        == "skeleton_request_native_failed:verification_outcome=not_run;detail=unexpected failure"
    )


def test_write_package_revisions_preserves_revision_output_layout(tmp_path: Path) -> None:
    package_v1 = make_minimal_skeleton_package()
    package_v2 = replace(package_v1, revision=2)

    build_command._write_package_revisions(
        revisions={1: package_v1, 2: package_v2},
        out_dir=tmp_path,
    )

    assert (tmp_path / "package_revisions" / "rev_1" / "skeleton_package.json").is_file()
    assert (
        tmp_path / "package_revisions" / "rev_2" / "compiled" / "compile_report.json"
    ).is_file()


def test_command_modules_use_shared_helper_sources() -> None:
    assert build_command._fit_report_for_package.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert optimize_command._fit_report_for_package.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert skeleton_command._runtime_summary.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert build_command._custom_component_summary.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert optimize_command._custom_component_summary.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert skeleton_command._custom_component_summary.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert build_command._request_native_failure.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert skeleton_command._request_native_failure.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert build_command._write_package_revisions.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )
    assert optimize_command._write_package_revisions.__module__ == (
        "dt_builder_backend.app.commands._command_common"
    )


def test_backend_build_rejects_agentic_authoring_without_custom_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        build_command,
        "resolve_request_mode_inputs",
        lambda args: SimpleNamespace(
            enabled=True,
            attachments=(),
            manifest_path=None,
            manifest_payload={},
            request_text="request",
        ),
    )
    args = SimpleNamespace(
        agent_mode="required",
        agentic_authoring="admit",
        enable_custom_runtime=False,
    )

    with pytest.raises(
        ValueError, match="agentic_authoring_requires_enable_custom_runtime"
    ):
        build_command._run_request_native(args)


def test_backend_skeleton_rejects_agentic_authoring_without_custom_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        skeleton_command,
        "resolve_request_mode_inputs",
        lambda args: SimpleNamespace(
            enabled=True,
            attachments=(),
            manifest_path=None,
            manifest_payload={},
            request_text="request",
        ),
    )
    args = SimpleNamespace(
        agent_mode="required",
        agentic_authoring="audit",
        enable_custom_runtime=False,
    )

    with pytest.raises(
        ValueError, match="agentic_authoring_requires_enable_custom_runtime"
    ):
        skeleton_command._run_request_native(args)


def test_command_modules_no_longer_define_removed_duplicate_helpers() -> None:
    files_and_forbidden = {
        Path(build_command.__file__): {
            "_custom_component_summary",
            "_request_native_failure",
            "_collect_package_revisions",
            "_write_package_revisions",
            "_records_payload",
            "_to_float",
            "_fit_report",
            "_fit_report_for_package",
            "_runtime_summary",
        },
        Path(optimize_command.__file__): {
            "_custom_component_summary",
            "_collect_package_revisions",
            "_write_package_revisions",
            "_records_payload",
            "_to_float",
            "_fit_report",
            "_fit_report_for_package",
            "_runtime_summary",
        },
        Path(skeleton_command.__file__): {
            "_custom_component_summary",
            "_request_native_failure",
            "_runtime_summary",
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
