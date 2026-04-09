from __future__ import annotations

import json
from pathlib import Path

import pytest

from dt_builder_research.cli import (
    _resolve_stage2_max_iterations,
    create_parser,
    _run_inspect,
)


def test_resolve_stage2_max_iterations_prefers_explicit_flag() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a twin",
            "--stage2-max-iterations",
            "3",
        ]
    )
    assert _resolve_stage2_max_iterations(args) == 3


def test_resolve_stage2_max_iterations_rejects_conflicting_alias() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a twin",
            "--stage2-max-iterations",
            "2",
            "--max-iterations",
            "3",
        ]
    )
    with pytest.raises(SystemExit):
        _resolve_stage2_max_iterations(args)


def test_inspect_run_prints_candidate_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "deliverables").mkdir()
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "best_candidate_index": 2,
                "best_candidate_dir": str(run_dir / "candidates" / "candidate_02"),
                "candidates": [
                    {"candidate_index": 1, "selected": False},
                    {"candidate_index": 2, "selected": True},
                ],
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "deliverables" / "manifest.json").write_text(
        json.dumps({"compiled_package": "ok"}),
        encoding="utf-8",
    )
    args = create_parser().parse_args(["inspect-run", str(run_dir)])
    assert _run_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["best_candidate_index"] == 2
    assert len(payload["candidates"]) == 2


def test_build_parser_supports_enable_custom_runtime_flag() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a twin",
            "--enable-custom-runtime",
        ]
    )
    assert args.enable_custom_runtime is True


def test_build_parser_supports_stage2_redesign_controls() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a twin",
            "--disable-stage2-redesign",
            "--stage2-redesign-worker",
            "codex_app_server",
            "--stage2-redesign-safety-worker",
            "codex_app_server",
        ]
    )
    assert args.disable_stage2_redesign is True
    assert args.stage2_redesign_worker == "codex_app_server"
    assert args.stage2_redesign_safety_worker == "codex_app_server"
