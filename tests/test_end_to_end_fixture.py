from __future__ import annotations

import json
from pathlib import Path

import pytest

from dt_builder_backend.optimization._telemetry import load_telemetry_events
from dt_builder_research.pipeline import run_build

from tests.fixture_agent_support import FixtureAgent


FIXTURE_PATH = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "end_to_end_fixture"
    / "agent_payloads.json"
)


def test_deterministic_fixture_backed_build_produces_stable_manifests(
    tmp_path: Path,
) -> None:
    result = run_build(
        request_text="Design a Bitcoin digital twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        seed=1,
        repair_attempts=0,
        three_axis_mode="off",
        committee_mode="off",
        disable_global_archive=True,
        enable_stage2_redesign=False,
        agent=FixtureAgent.from_path(FIXTURE_PATH),
    )

    assert result.best_candidate_index == 1
    assert len(result.candidate_summaries) == 1
    summary = result.candidate_summaries[0]
    assert summary["status"] == "evaluated"
    assert summary["seed_names"] == [
        "family-bitcoin",
        "capability-mev-pbs",
        "evaluation-calibration",
    ]
    assert summary["skill_names"] == [
        "blockchain-component-catalog",
        "evaluation-normalization",
        "reference-family-bitcoin",
        "capability-mev-pbs",
        "blockchain-mev-pbs",
        "mev-policy-twin",
    ]
    assert summary["primary_progress_metric"] == "blocksim_fit_error"
    assert summary["primary_progress_direction"] == "min"
    assert summary["primary_progress_value"] == 0.0
    assert summary["acceptance_passed"] is True

    run_manifest = json.loads(
        Path(result.run_manifest_path).read_text(encoding="utf-8")
    )
    deliverables = json.loads(
        Path(result.deliverables_manifest_path).read_text(encoding="utf-8")
    )

    assert run_manifest["status"] == "completed"
    assert run_manifest["best_candidate_index"] == 1
    assert run_manifest["thread_id"] == "fixture-thread"
    assert run_manifest["selected_skills"] == [
        "blockchain-component-catalog",
        "evaluation-normalization",
        "reference-family-bitcoin",
    ]
    assert run_manifest["candidates"][0]["seed_names"] == [
        "family-bitcoin",
        "capability-mev-pbs",
        "evaluation-calibration",
    ]

    expected_deliverables = {
        "authored_package",
        "best_configuration",
        "best_simulation",
        "compile_report",
        "compiled_package",
        "compiled_skeleton",
        "design_brief",
        "optimization_summary",
        "request_pack",
        "run_manifest",
        "score_report",
        "skeleton_draft",
        "stage2_feedback_payload",
        "stage2_package_journal",
        "stage2_redesign",
        "stage2_skeleton_journal",
    }
    assert set(deliverables) == expected_deliverables
    for path in deliverables.values():
        assert Path(path).is_file()


@pytest.mark.phase1_telemetry_flag_on
def test_fixture_backed_build_writes_bench_telemetry_when_enabled(
    tmp_path: Path,
) -> None:
    result = run_build(
        request_text="Design a Bitcoin digital twin",
        output_dir=str(tmp_path / "run"),
        bench_output="__AUTO__",
        candidate_budget=1,
        stage2_max_iterations=1,
        seed=1,
        repair_attempts=0,
        three_axis_mode="off",
        committee_mode="off",
        disable_global_archive=True,
        enable_stage2_redesign=False,
        agent=FixtureAgent.from_path(FIXTURE_PATH),
    )

    events = load_telemetry_events(Path(result.run_dir) / "bench")
    kinds = [event["kind"] for event in events]
    assert kinds[0] == "research_build_started"
    assert "request_pack_completed" in kinds
    assert "candidate_completed" in kinds
    assert kinds[-1] == "research_build_completed"
    completed = events[-1]
    assert "archive_bucket_count" not in completed
    assert "archive_member_count" not in completed
    assert "strategy_requested" not in completed
    assert "strategy_effective" not in completed
    assert "exemplar_selection_count" not in completed
    assert "hypervolume_compute_time_ms" not in completed
