from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path
import subprocess
import sys

import pytest

from dt_builder_backend.app.cli import create_parser
from dt_builder_backend.app.commands import optimize as optimize_command
from dt_builder_backend.optimization._telemetry import (
    load_telemetry_events,
    summarize_telemetry_events,
)
from tests.conftest import make_minimal_skeleton_package


def test_backend_cli_parsers_accept_bench_output() -> None:
    parser = create_parser()

    build_args = parser.parse_args(
        ["build", "--request", "Design a twin", "--bench-output"]
    )
    assert build_args.bench_output == "__AUTO__"

    optimize_args = parser.parse_args(
        ["optimize", "--skeleton", "skeleton.json", "--bench-output", "bench"]
    )
    assert optimize_args.bench_output == "bench"


@pytest.mark.phase1_telemetry_flag_on
def test_optimize_command_writes_bench_telemetry(tmp_path: Path) -> None:
    package = make_minimal_skeleton_package()
    skeleton_path = tmp_path / "skeleton_contract.json"
    skeleton_path.write_text(
        json.dumps(package.skeleton_contract, indent=2),
        encoding="utf-8",
    )
    out_dir = tmp_path / "optimize-run"

    args = Namespace(
        skeleton=str(skeleton_path),
        package=None,
        baseline_kpis=None,
        requirements=None,
        max_iterations=1,
        seed=0,
        output_dir=str(out_dir),
        bench_output="__AUTO__",
        worker="codex",
        verifier_worker=None,
    )

    assert optimize_command.run(args) == 0

    events = load_telemetry_events(out_dir / "bench")
    kinds = [event["kind"] for event in events]
    assert kinds[0] == "optimize_started"
    assert "optimizer_started" in kinds
    assert "optimizer_completed" in kinds
    assert kinds[-1] == "optimize_completed"


@pytest.mark.phase1_telemetry_flag_on
def test_optimize_command_telemetry_summarizes_compile_cache_reuse(
    tmp_path: Path,
) -> None:
    package = make_minimal_skeleton_package()
    skeleton_path = tmp_path / "skeleton_contract.json"
    skeleton_path.write_text(
        json.dumps(package.skeleton_contract, indent=2),
        encoding="utf-8",
    )
    cache_dir = tmp_path / "compile-cache"
    requirements_first = tmp_path / "requirements_first.json"
    requirements_first.write_text(
        json.dumps(
            {
                "enable_compile_cache": True,
                "clear_compile_cache": True,
                "compile_cache_dir": str(cache_dir),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    requirements_second = tmp_path / "requirements_second.json"
    requirements_second.write_text(
        json.dumps(
            {
                "enable_compile_cache": True,
                "compile_cache_dir": str(cache_dir),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "optimize-run"

    first_args = Namespace(
        skeleton=str(skeleton_path),
        package=None,
        baseline_kpis=None,
        requirements=str(requirements_first),
        max_iterations=1,
        seed=0,
        output_dir=str(out_dir),
        bench_output="__AUTO__",
        worker="codex",
        verifier_worker=None,
    )
    second_args = Namespace(
        skeleton=str(skeleton_path),
        package=None,
        baseline_kpis=None,
        requirements=str(requirements_second),
        max_iterations=1,
        seed=0,
        output_dir=str(out_dir),
        bench_output="__AUTO__",
        worker="codex",
        verifier_worker=None,
    )

    assert optimize_command.run(first_args) == 0
    assert optimize_command.run(second_args) == 0

    events = load_telemetry_events(out_dir / "bench")
    summary = summarize_telemetry_events(events)

    assert summary["compile_cache"]["events"] == 2
    assert summary["compile_cache"]["misses"] >= 1
    assert summary["compile_cache"]["hits"] >= 1
    assert summary["compile_cache"]["clears"] >= 1

    replay_result = subprocess.run(
        [sys.executable, "bench/replay.py", str(out_dir / "bench")],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
        check=False,
    )
    assert replay_result.returncode == 0, replay_result.stderr
    replay_payload = json.loads(replay_result.stdout)
    assert replay_payload["compile_cache"]["hits"] >= 1


@pytest.mark.phase1_telemetry_flag_on
def test_optimize_command_telemetry_emits_warm_start_summary(tmp_path: Path) -> None:
    package = make_minimal_skeleton_package()
    skeleton_path = tmp_path / "skeleton_contract.json"
    skeleton_path.write_text(
        json.dumps(package.skeleton_contract, indent=2),
        encoding="utf-8",
    )
    requirements_path = tmp_path / "requirements.json"
    requirements_path.write_text(
        json.dumps(
            {
                "warm_start_fraction": 0.5,
                "structural_feedback_use_llm": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "optimize-run"

    args = Namespace(
        skeleton=str(skeleton_path),
        package=None,
        baseline_kpis=None,
        requirements=str(requirements_path),
        max_iterations=2,
        seed=0,
        output_dir=str(out_dir),
        bench_output="__AUTO__",
        worker="codex",
        verifier_worker=None,
    )

    assert optimize_command.run(args) == 0

    events = load_telemetry_events(out_dir / "bench")
    summary = summarize_telemetry_events(events)

    assert summary["warm_start"]["events"] == 1
    assert summary["warm_start"]["max_fraction"] == 0.5
    assert "previous_frontier" in summary["warm_start"]["sources"]
    assert summary["warm_start"]["total_requested_seed_count"] >= 0

    replay_result = subprocess.run(
        [sys.executable, "bench/replay.py", str(out_dir / "bench")],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
        check=False,
    )
    assert replay_result.returncode == 0, replay_result.stderr
    replay_payload = json.loads(replay_result.stdout)
    assert replay_payload["warm_start"]["max_fraction"] == 0.5
