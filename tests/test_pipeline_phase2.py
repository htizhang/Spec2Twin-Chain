from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from dt_builder_backend.optimization._telemetry import load_telemetry_events
from dt_builder_research.pipeline import run_build
from dt_builder_research.contracts import SkeletonCandidateRecord, Stage2ScoreSummary
from dt_builder_research.pareto_archive import merge_archive_state, new_archive_state
from dt_builder_research.pipeline_ranking import _select_best_candidate_with_reasoning

from tests.test_pareto_archive import _member
from tests.test_pipeline import _FakeAgent, _FakeArtifact, _FakeCompiledPackage


def _record(
    *,
    candidate_index: int,
    primary_progress_value: float,
    acceptance_passed: bool = True,
    constraint_ratio: float = 1.0,
) -> SkeletonCandidateRecord:
    return SkeletonCandidateRecord(
        candidate_index=candidate_index,
        candidate_dir=f"candidate_{candidate_index:02d}",
        status="evaluated",
        score_summary=Stage2ScoreSummary(
            primary_progress_metric="fit",
            primary_progress_direction="max",
            primary_progress_value=primary_progress_value,
            acceptance_passed=acceptance_passed,
            constraint_ratio=constraint_ratio,
        ),
    )


def test_select_best_candidate_keeps_legacy_rank_by_default() -> None:
    winner, reasoning = _select_best_candidate_with_reasoning(
        [
            _record(candidate_index=1, primary_progress_value=0.3),
            _record(candidate_index=2, primary_progress_value=0.9),
        ]
    )

    assert winner is not None
    assert winner.candidate_index == 2
    assert reasoning["strategy_requested"] == "legacy_rank"
    assert reasoning["strategy_effective"] == "legacy_rank"


def test_select_best_candidate_top_k_uses_archive_bucket_utility() -> None:
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    archive_state = merge_archive_state(
        archive_state,
        (
            _member(
                candidate_index=1,
                objective_values={"fit": 0.4, "risk": 0.8},
            ),
            _member(
                candidate_index=2,
                objective_values={"fit": 0.9, "risk": 0.9},
            ),
        ),
    )

    winner, reasoning = _select_best_candidate_with_reasoning(
        [
            _record(candidate_index=1, primary_progress_value=0.4),
            _record(candidate_index=2, primary_progress_value=0.9),
        ],
        archive_state=archive_state,
        strategy_requested="top_k",
    )

    assert winner is not None
    assert winner.candidate_index == 2
    assert reasoning["strategy_effective"] == "top_k"
    assert reasoning["fallback_reason"] is None


def test_select_best_candidate_top_k_falls_back_on_incompatible_signatures() -> None:
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    archive_state = merge_archive_state(
        archive_state,
        (
            _member(candidate_index=1, signature=(("fit", "max"),)),
            _member(candidate_index=2, signature=(("latency", "min"),)),
        ),
    )

    winner, reasoning = _select_best_candidate_with_reasoning(
        [
            _record(candidate_index=1, primary_progress_value=0.2),
            _record(candidate_index=2, primary_progress_value=0.7),
        ],
        archive_state=archive_state,
        strategy_requested="top_k",
    )

    assert winner is not None
    assert winner.candidate_index == 2
    assert reasoning["strategy_effective"] == "legacy_rank"
    assert reasoning["fallback_reason"] == "incompatible_objective_signatures"


def test_select_best_candidate_hypervolume_uses_marginal_contribution() -> None:
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="hypervolume",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    archive_state = merge_archive_state(
        archive_state,
        (
            _member(
                candidate_index=1,
                signature=(("fit", "max"), ("risk", "max")),
                objective_values={"fit": 0.5, "risk": 1.0},
            ),
            _member(
                candidate_index=2,
                signature=(("fit", "max"), ("risk", "max")),
                objective_values={"fit": 1.0, "risk": 0.4},
            ),
            _member(
                candidate_index=1,
                signature=(("fit", "max"), ("risk", "max")),
                objective_values={"fit": 0.8, "risk": 0.8},
            ),
        ),
    )

    winner, reasoning = _select_best_candidate_with_reasoning(
        [
            _record(candidate_index=1, primary_progress_value=0.5),
            _record(candidate_index=2, primary_progress_value=1.0),
        ],
        archive_state=archive_state,
        strategy_requested="hypervolume",
    )

    assert winner is not None
    assert winner.candidate_index == 1
    assert reasoning["strategy_effective"] == "hypervolume"
    assert reasoning["fallback_reason"] is None


def test_select_best_candidate_hypervolume_falls_back_to_top_k_when_dimension_unsupported() -> (
    None
):
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="hypervolume",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    archive_state = merge_archive_state(
        archive_state,
        (
            _member(
                candidate_index=1,
                signature=(("fit", "max"),),
                objective_values={"fit": 0.4},
            ),
            _member(
                candidate_index=2,
                signature=(("fit", "max"),),
                objective_values={"fit": 0.9},
            ),
        ),
    )

    winner, reasoning = _select_best_candidate_with_reasoning(
        [
            _record(candidate_index=1, primary_progress_value=0.4),
            _record(candidate_index=2, primary_progress_value=0.9),
        ],
        archive_state=archive_state,
        strategy_requested="hypervolume",
    )

    assert winner is not None
    assert winner.candidate_index == 2
    assert reasoning["strategy_effective"] == "top_k"
    assert reasoning["fallback_reason"] == "hypervolume_unsupported_dimensions"


def test_select_best_candidate_hypervolume_falls_back_on_incompatible_signatures() -> (
    None
):
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="hypervolume",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    archive_state = merge_archive_state(
        archive_state,
        (
            _member(candidate_index=1, signature=(("fit", "max"),)),
            _member(candidate_index=2, signature=(("latency", "min"),)),
        ),
    )

    winner, reasoning = _select_best_candidate_with_reasoning(
        [
            _record(candidate_index=1, primary_progress_value=0.2),
            _record(candidate_index=2, primary_progress_value=0.7),
        ],
        archive_state=archive_state,
        strategy_requested="hypervolume",
    )

    assert winner is not None
    assert winner.candidate_index == 2
    assert reasoning["strategy_effective"] == "legacy_rank"
    assert reasoning["fallback_reason"] == "incompatible_objective_signatures"


def _skeleton_payload(summary: str) -> dict[str, object]:
    return {
        "summary": summary,
        "chain_profile": "bitcoin",
        "rationale": "",
        "chain_family_hypothesis": "bitcoin",
        "requested_capabilities": [],
        "enabled_modules": [
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        "component_selections": [],
        "parameter_intents": [],
        "discrete_choices": [],
        "objective_specs": [
            {
                "name": "fit",
                "direction": "max",
                "weight": 1.0,
                "metric": "fit",
                "rationale": "",
            },
            {
                "name": "risk",
                "direction": "max",
                "weight": 1.0,
                "metric": "risk",
                "rationale": "",
            },
        ],
        "constraints": [],
        "derived_metrics": [],
        "acceptance_rules": {"all_of": []},
        "redesign_policy": {},
        "parameter_priors": {},
        "primary_progress_metric": "fit",
        "assumptions": [],
        "unresolved_gaps": [],
        "component_intents": [],
        "evidence_confidence": 0.7,
        "metadata": {"selected_references": [], "notes": []},
    }


def _fake_archive_compile_result(candidate_index: int) -> dict[str, object]:
    scoring_plan = {
        "primary_progress_metric": "fit",
        "primary_progress_direction": "max",
        "objective_weights": {"fit": 1.0, "risk": 1.0},
        "objective_directions": {"fit": "max", "risk": "max"},
    }
    compiled_package = _FakeCompiledPackage(
        candidate_index=candidate_index,
        scoring_plan=scoring_plan,
    )
    payload = {"candidate_index": candidate_index}
    return {
        "lineage_id": f"lineage_{candidate_index}",
        "request_envelope": _FakeArtifact(payload),
        "evidence_pack": _FakeArtifact(payload),
        "design_brief": _FakeArtifact(payload),
        "problem_formulation": _FakeArtifact(payload),
        "evaluation_contract": _FakeArtifact(
            {"primary_progress_metric": "fit", "primary_progress_direction": "max"}
        ),
        "skeleton_contract": _FakeArtifact(payload),
        "authored_package": _FakeArtifact({"candidate_index": candidate_index}),
        "compiled_artifacts": SimpleNamespace(
            compiled_package=compiled_package,
            compile_report={"candidate_index": candidate_index, "status": "ok"},
        ),
        "compiled_skeleton": {
            "skeleton_id": f"skeleton_{candidate_index}",
            "chain_profile": "bitcoin",
            "enabled_modules": ["network", "telemetry"],
            "parameter_bounds": {"x": [0.0, 1.0]},
            "discrete_choices": [{"parameter": "mode"}],
            "evaluation_contract": {
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
            },
            "compiled_package_hash": f"hash_{candidate_index}",
        },
        "custom_components": tuple(),
        "baseline_kpis": {},
    }


def test_run_build_archive_mode_adds_artifacts_and_prompt_exemplars(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compile_counter = {"value": 0}
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin"],
                "requested_outcomes": [],
                "evaluation_signals": ["fit"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            _skeleton_payload("candidate one"),
            _skeleton_payload("candidate two"),
        ]
    )

    def fake_compile(**kwargs: object) -> dict[str, object]:
        compile_counter["value"] += 1
        return _fake_archive_compile_result(compile_counter["value"])

    def fake_stage2(**kwargs: object) -> object:
        candidate_index = int(getattr(kwargs["compiled_package"], "candidate_index"))
        frontier_point = {
            "configuration": {"candidate_index": candidate_index},
            "objectives": {
                "fit": 0.6 if candidate_index == 1 else 0.95,
                "risk": 0.4 if candidate_index == 1 else 0.85,
            },
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "score_evaluation": {
                "objective_weights": {"fit": 1.0, "risk": 1.0},
                "objective_directions": {"fit": "max", "risk": "max"},
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
                "primary_progress_value": 0.6 if candidate_index == 1 else 0.95,
            },
        }
        best_record = SimpleNamespace(
            index=1,
            best_configuration={"candidate_index": candidate_index},
            best_objectives=dict(frontier_point["objectives"]),
            constraints_satisfied=True,
            artifacts={},
            optimization_input={
                "input_skeleton_id": f"skeleton_{candidate_index}",
                "input_package_revision": candidate_index,
            },
            optimization_output={
                "optimization_result": {"pareto_frontier": [frontier_point]},
                "best_simulation_results": {},
                "score_evaluation": {},
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
            },
            feedback_payload={},
            redesign_output={},
            package_revision_output={
                "output_package_revision": candidate_index,
                "output_compiled_package_hash": f"hash_{candidate_index}",
            },
        )
        return SimpleNamespace(
            records=[best_record],
            summary={
                "best_iteration_index": 1,
                "best_configuration": {"candidate_index": candidate_index},
                "best_objectives": dict(frontier_point["objectives"]),
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
                "redesign_events": 0,
                "redesign_attempts": 0,
            },
            best_record=best_record,
            best_simulation={},
            final_compiled_package=_FakeCompiledPackage(
                candidate_index=candidate_index,
                scoring_plan={
                    "primary_progress_metric": "fit",
                    "primary_progress_direction": "max",
                    "objective_weights": {"fit": 1.0, "risk": 1.0},
                    "objective_directions": {"fit": "max", "risk": "max"},
                },
            ),
        )

    def fake_score_report(
        *, compiled_package: object, best_record: object, summary: object
    ) -> dict[str, object]:
        candidate_index = int(best_record.best_configuration["candidate_index"])
        primary_progress_value = 0.6 if candidate_index == 1 else 0.95
        return {
            "primary_progress_metric": "fit",
            "primary_progress_value": primary_progress_value,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {
                "fit": primary_progress_value,
                "risk": 0.4 if candidate_index == 1 else 0.85,
            },
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report", fake_score_report
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        bench_output="__AUTO__",
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        agent=agent,
        committee_mode="off",
        enable_global_archive=True,
        archive_strategy="top_k",
        exemplar_top_k=1,
    )

    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )
    deliverables = json.loads(
        (tmp_path / "run" / "deliverables" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    candidate_two = json.loads(
        (tmp_path / "run" / "candidates" / "candidate_02" / "candidate.json").read_text(
            encoding="utf-8"
        )
    )
    candidate_two_exemplars = json.loads(
        (
            tmp_path
            / "run"
            / "candidates"
            / "candidate_02"
            / "prompts"
            / "skeleton_draft_exemplars.json"
        ).read_text(encoding="utf-8")
    )
    selection_summary = json.loads(
        (tmp_path / "run" / "archive" / "selection_summary.json").read_text(
            encoding="utf-8"
        )
    )
    exemplar_history = json.loads(
        (tmp_path / "run" / "archive" / "exemplar_history.json").read_text(
            encoding="utf-8"
        )
    )
    telemetry_events = load_telemetry_events(tmp_path / "run" / "bench")
    completed_event = telemetry_events[-1]

    assert result.best_candidate_index == 2
    assert run_manifest["metadata"]["archive"]["enabled"] is True
    assert run_manifest["metadata"]["archive"]["strategy_requested"] == "top_k"
    assert run_manifest["metadata"]["archive"]["strategy_effective"] == "top_k"
    assert run_manifest["metadata"]["archive"]["bucket_count"] == 1
    assert run_manifest["metadata"]["archive"]["member_count"] >= 1
    assert "archive_state" in deliverables
    assert "archive_selection_summary" in deliverables
    assert "archive_exemplar_history" in deliverables
    assert candidate_two["metadata"]["prompt_exemplars_path"].endswith(
        "skeleton_draft_exemplars.json"
    )
    assert candidate_two["metadata"]["local_frontier_path"].endswith(
        "local_frontier.json"
    )
    assert candidate_two_exemplars["members"]
    assert candidate_two_exemplars["members"][0]["candidate_index"] == 1
    assert selection_summary["strategy_effective"] == "top_k"
    assert len(exemplar_history) == 2
    assert exemplar_history[0]["fallback_reason"] == "archive_empty"
    assert completed_event["kind"] == "research_build_completed"
    assert completed_event["archive_bucket_count"] == 1
    assert completed_event["archive_member_count"] >= 1
    assert completed_event["strategy_requested"] == "top_k"
    assert completed_event["strategy_effective"] == "top_k"
    assert completed_event["exemplar_selection_count"] == 1
    assert "hypervolume_compute_time_ms" not in completed_event


def test_run_build_archive_mode_emits_hypervolume_telemetry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compile_counter = {"value": 0}
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin"],
                "requested_outcomes": [],
                "evaluation_signals": ["fit"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            _skeleton_payload("candidate one"),
            _skeleton_payload("candidate two"),
        ]
    )

    def fake_compile(**kwargs: object) -> dict[str, object]:
        compile_counter["value"] += 1
        return _fake_archive_compile_result(compile_counter["value"])

    def fake_stage2(**kwargs: object) -> object:
        candidate_index = int(getattr(kwargs["compiled_package"], "candidate_index"))
        frontier_point = {
            "configuration": {"candidate_index": candidate_index},
            "objectives": {
                "fit": 0.5 if candidate_index == 1 else 1.0,
                "risk": 1.0 if candidate_index == 1 else 0.4,
            },
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "score_evaluation": {
                "objective_weights": {"fit": 1.0, "risk": 1.0},
                "objective_directions": {"fit": "max", "risk": "max"},
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
                "primary_progress_value": 0.5 if candidate_index == 1 else 1.0,
            },
        }
        extra_frontier_point = (
            {
                "configuration": {"candidate_index": 1, "variant": "extra"},
                "objectives": {"fit": 0.8, "risk": 0.8},
                "constraints_satisfied": True,
                "violations": [],
                "constraint_ratio": 1.0,
                "score_evaluation": {
                    "objective_weights": {"fit": 1.0, "risk": 1.0},
                    "objective_directions": {"fit": "max", "risk": "max"},
                    "primary_progress_metric": "fit",
                    "primary_progress_direction": "max",
                    "primary_progress_value": 0.8,
                },
            }
            if candidate_index == 1
            else None
        )
        frontier = [frontier_point]
        if extra_frontier_point is not None:
            frontier.append(extra_frontier_point)
        best_record = SimpleNamespace(
            index=1,
            best_configuration={"candidate_index": candidate_index},
            best_objectives=dict(frontier_point["objectives"]),
            constraints_satisfied=True,
            artifacts={},
            optimization_input={
                "input_skeleton_id": f"skeleton_{candidate_index}",
                "input_package_revision": candidate_index,
            },
            optimization_output={
                "optimization_result": {"pareto_frontier": frontier},
                "best_simulation_results": {},
                "score_evaluation": {},
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
            },
            feedback_payload={},
            redesign_output={},
            package_revision_output={
                "output_package_revision": candidate_index,
                "output_compiled_package_hash": f"hash_{candidate_index}",
            },
        )
        return SimpleNamespace(
            records=[best_record],
            summary={
                "best_iteration_index": 1,
                "best_configuration": {"candidate_index": candidate_index},
                "best_objectives": dict(frontier_point["objectives"]),
                "primary_progress_metric": "fit",
                "primary_progress_direction": "max",
                "redesign_events": 0,
                "redesign_attempts": 0,
            },
            best_record=best_record,
            best_simulation={},
            final_compiled_package=_FakeCompiledPackage(
                candidate_index=candidate_index,
                scoring_plan={
                    "primary_progress_metric": "fit",
                    "primary_progress_direction": "max",
                    "objective_weights": {"fit": 1.0, "risk": 1.0},
                    "objective_directions": {"fit": "max", "risk": "max"},
                },
            ),
        )

    def fake_score_report(
        *, compiled_package: object, best_record: object, summary: object
    ) -> dict[str, object]:
        candidate_index = int(best_record.best_configuration["candidate_index"])
        primary_progress_value = 0.5 if candidate_index == 1 else 1.0
        return {
            "primary_progress_metric": "fit",
            "primary_progress_value": primary_progress_value,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {
                "fit": primary_progress_value,
                "risk": 1.0 if candidate_index == 1 else 0.4,
            },
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report", fake_score_report
    )

    run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        bench_output="__AUTO__",
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        agent=agent,
        committee_mode="off",
        enable_global_archive=True,
        archive_strategy="hypervolume",
        exemplar_top_k=1,
    )

    completed_event = load_telemetry_events(tmp_path / "run" / "bench")[-1]

    assert completed_event["kind"] == "research_build_completed"
    assert completed_event["strategy_requested"] == "hypervolume"
    assert completed_event["strategy_effective"] == "hypervolume"
    assert completed_event["exemplar_selection_count"] == 1
    assert completed_event["hypervolume_compute_time_ms"] >= 0.0


def test_run_build_rejects_archive_strategy_when_archive_is_disabled() -> None:
    with pytest.raises(ValueError, match="archive_strategy_requires_global_archive"):
        run_build(
            request_text="Design a Bitcoin twin",
            candidate_budget=1,
            stage2_max_iterations=1,
            repair_attempts=0,
            disable_global_archive=True,
            archive_strategy="top_k",
            agent=_FakeAgent(
                [
                    {
                        "normalized_problem": "Design a Bitcoin twin",
                        "evidence_summary": [],
                        "chain_family_candidates": ["bitcoin"],
                        "requested_outcomes": [],
                        "evaluation_signals": ["fit"],
                        "assumptions": [],
                        "unresolved_gaps": [],
                        "attachment_inventory": [],
                        "metadata": {"ingest_notes": [], "dataset_kinds": []},
                    }
                ]
            ),
        )
