from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from dt_builder_research.cli import (
    _resolve_stage2_max_iterations,
    _resolve_agentic_authoring_mode,
    create_parser,
    _run_inspect,
    _run_build,
)


def _parse_build_args(*extra_args: str) -> argparse.Namespace:
    return create_parser().parse_args(
        ["build", "--request", "Design a twin", *extra_args]
    )


def _write_inspect_run_fixture(tmp_path: Path, payload: dict[str, object]) -> Path:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "deliverables").mkdir()
    (run_dir / "run.json").write_text(json.dumps(payload), encoding="utf-8")
    (run_dir / "deliverables" / "manifest.json").write_text(
        json.dumps({"compiled_package": "ok"}),
        encoding="utf-8",
    )
    return run_dir


def test_resolve_stage2_max_iterations_prefers_explicit_flag() -> None:
    args = _parse_build_args("--stage2-max-iterations", "3")
    assert _resolve_stage2_max_iterations(args) == 3


def test_resolve_stage2_max_iterations_rejects_conflicting_alias() -> None:
    args = _parse_build_args(
        "--stage2-max-iterations",
        "2",
        "--max-iterations",
        "3",
    )
    with pytest.raises(SystemExit):
        _resolve_stage2_max_iterations(args)


def test_inspect_run_prints_candidate_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = _write_inspect_run_fixture(
        tmp_path,
        {
            "status": "completed",
            "best_candidate_index": 2,
            "best_candidate_dir": str(tmp_path / "run" / "candidates" / "candidate_02"),
            "candidates": [
                {"candidate_index": 1, "selected": False},
                {"candidate_index": 2, "selected": True},
            ],
        },
    )
    args = create_parser().parse_args(["inspect-run", str(run_dir)])
    assert _run_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["best_candidate_index"] == 2
    assert len(payload["candidates"]) == 2


def test_build_parser_supports_enable_custom_runtime_flag() -> None:
    args = _parse_build_args("--enable-custom-runtime")
    assert args.enable_custom_runtime is True


def test_build_parser_defaults_agentic_authoring_enabled() -> None:
    args = _parse_build_args()

    assert args.enable_custom_runtime is True
    assert _resolve_agentic_authoring_mode(args) == "admit"


def test_build_parser_supports_custom_runtime_rollback_flag() -> None:
    args = _parse_build_args("--disable-custom-runtime", "--agentic-authoring", "off")

    assert args.enable_custom_runtime is False
    assert _resolve_agentic_authoring_mode(args) == "off"


def test_build_parser_disable_custom_runtime_defaults_agentic_authoring_off() -> None:
    args = _parse_build_args("--disable-custom-runtime")

    assert args.enable_custom_runtime is False
    assert _resolve_agentic_authoring_mode(args) == "off"


def test_build_parser_supports_agentic_authoring_flag() -> None:
    args = _parse_build_args("--agentic-authoring", "audit")
    assert args.agentic_authoring == "audit"


def test_run_build_rejects_agentic_authoring_without_custom_runtime() -> None:
    args = _parse_build_args("--disable-custom-runtime", "--agentic-authoring", "admit")

    with pytest.raises(
        SystemExit, match="--agentic-authoring requires --enable-custom-runtime"
    ):
        _run_build(args)


def test_build_parser_supports_stage2_redesign_controls() -> None:
    args = _parse_build_args(
        "--disable-stage2-redesign",
        "--stage2-redesign-worker",
        "codex_app_server",
        "--stage2-redesign-safety-worker",
        "codex_app_server",
    )
    assert args.disable_stage2_redesign is True
    assert args.stage2_redesign_worker == "codex_app_server"
    assert args.stage2_redesign_safety_worker == "codex_app_server"


def test_build_parser_supports_archive_controls() -> None:
    args = _parse_build_args(
        "--enable-global-archive",
        "--archive-strategy",
        "top_k",
        "--committee-mode",
        "off",
        "--exemplar-top-k",
        "5",
    )
    assert args.enable_global_archive is True
    assert args.disable_global_archive is False
    assert args.archive_strategy == "top_k"
    assert args.exemplar_top_k == 5


def test_build_parser_phase5_defaults_reflect_graduated_no_flag_path() -> None:
    args = _parse_build_args()

    assert args.three_axis == "always"
    assert args.committee_mode == "advisory"
    assert args.enable_global_archive is False
    assert args.disable_global_archive is False


def test_build_parser_help_reflects_phase5_archive_rollback_semantics() -> None:
    parser = create_parser()
    build_parser = next(
        action.choices["build"]
        for action in parser._actions
        if getattr(action, "choices", None) and "build" in action.choices
    )
    help_text = build_parser.format_help()

    assert "requires --enable-global-archive" not in help_text
    assert "requires archive to be enabled" in help_text
    assert "incompatible with" in help_text
    assert "--disable-global-archive" in help_text


def test_build_parser_rejects_conflicting_archive_enable_disable_flags() -> None:
    parser = create_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(
            [
                "build",
                "--request",
                "Design a twin",
                "--enable-global-archive",
                "--disable-global-archive",
            ]
        )


def test_inspect_run_includes_archive_summary_when_present(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = _write_inspect_run_fixture(
        tmp_path,
        {
            "status": "completed",
            "best_candidate_index": 1,
            "best_candidate_dir": str(tmp_path / "run" / "candidates" / "candidate_01"),
            "candidates": [{"candidate_index": 1, "selected": True}],
            "metadata": {
                "archive": {
                    "enabled": True,
                    "strategy_requested": "top_k",
                    "strategy_effective": "legacy_rank",
                }
            },
        },
    )

    args = create_parser().parse_args(["inspect-run", str(run_dir)])
    assert _run_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["archive"]["enabled"] is True
    assert payload["archive"]["strategy_requested"] == "top_k"


def test_inspect_run_includes_resolved_methodology_modes_when_present(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = _write_inspect_run_fixture(
        tmp_path,
        {
            "status": "completed",
            "best_candidate_index": 1,
            "best_candidate_dir": str(tmp_path / "run" / "candidates" / "candidate_01"),
            "candidates": [{"candidate_index": 1, "selected": True}],
            "metadata": {
                "three_axis_mode": "always",
                "committee_mode": "advisory",
                "agentic_authoring_mode": "audit",
            },
        },
    )

    args = create_parser().parse_args(["inspect-run", str(run_dir)])
    assert _run_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["three_axis_mode"] == "always"
    assert payload["committee_mode"] == "advisory"
    assert payload["agentic_authoring_mode"] == "audit"


def test_run_build_rejects_archive_strategy_when_archive_is_explicitly_disabled() -> (
    None
):
    args = _parse_build_args(
        "--disable-global-archive",
        "--archive-strategy",
        "top_k",
    )
    with pytest.raises(SystemExit, match="requires archive to be enabled"):
        _run_build(args)


def test_run_build_rejects_exemplar_top_k_when_archive_is_explicitly_disabled() -> None:
    args = _parse_build_args("--disable-global-archive", "--exemplar-top-k", "2")
    with pytest.raises(SystemExit, match="requires archive to be enabled"):
        _run_build(args)
