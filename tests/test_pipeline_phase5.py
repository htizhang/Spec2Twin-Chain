from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from dt_builder_backend.optimization._telemetry import load_telemetry_events
from dt_builder_research.contracts import RequestPack
from dt_builder_research.pipeline import run_build
from dt_builder_research.pipeline_skeleton import _normalize_skeleton_draft

from tests.test_pipeline import _FakeAgent, _FakeCompiledPackage
from tests.test_pipeline_phase2 import _fake_archive_compile_result


def _skeleton_payload(
    summary: str, *, chain_profile: str = "bitcoin"
) -> dict[str, object]:
    return {
        "summary": summary,
        "chain_profile": chain_profile,
        "enabled_modules": [
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        "objective_specs": [],
        "constraints": [],
        "derived_metrics": [],
        "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
        "redesign_policy": {},
        "parameter_priors": {},
        "primary_progress_metric": "blocksim_fit_error",
        "assumptions": [],
        "unresolved_gaps": [],
        "component_intents": [],
        "evidence_confidence": 0.7,
        "metadata": {"selected_references": [], "notes": []},
    }


def _committee_decision(decision: str = "accept") -> dict[str, object]:
    return {"decision": decision, "rationale": "looks good", "proposed_changes": []}


def _objective_lookup(draft) -> dict[str, object]:
    return {spec.name: spec for spec in draft.objective_specs}


def test_run_build_phase5_no_flag_defaults_graduate_methodology_surface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    compile_counter = {"value": 0}
    captured_drafts: list[object] = []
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
            _committee_decision(),
            _skeleton_payload("candidate two"),
            _committee_decision(),
        ]
    )

    def fake_compile(**kwargs: object) -> dict[str, object]:
        compile_counter["value"] += 1
        captured_drafts.append(kwargs["skeleton_draft"])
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
    )

    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )
    selection_summary = json.loads(
        (tmp_path / "run" / "archive" / "selection_summary.json").read_text(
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
    advisory_artifact = json.loads(
        (
            tmp_path
            / "run"
            / "candidates"
            / "candidate_01"
            / "committee"
            / "architecture_critic.json"
        ).read_text(encoding="utf-8")
    )
    telemetry_events = load_telemetry_events(tmp_path / "run" / "bench")
    completed_event = telemetry_events[-1]

    assert result.best_candidate_index == 2
    assert run_manifest["metadata"]["three_axis_mode"] == "always"
    assert run_manifest["metadata"]["committee_mode"] == "advisory"
    assert run_manifest["metadata"]["archive"]["enabled"] is True
    assert run_manifest["metadata"]["archive"]["strategy_requested"] == "top_k"
    assert run_manifest["metadata"]["archive"]["strategy_effective"] == "top_k"
    assert selection_summary["strategy_effective"] == "top_k"
    assert candidate_two["metadata"]["prompt_exemplars_path"].endswith(
        "skeleton_draft_exemplars.json"
    )
    assert candidate_two_exemplars["members"][0]["candidate_index"] == 1
    assert advisory_artifact["decision"] == "accept"
    assert completed_event["archive_enabled"] is True
    assert completed_event["committee_mode"] == "advisory"
    assert completed_event["three_axis_mode"] == "always"

    for draft in captured_drafts:
        objectives = _objective_lookup(draft)
        assert list(objectives) == ["J_fit", "J_stab", "J_cost"]


def test_run_build_phase5_explicit_legacy_rank_rollback_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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

    run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        bench_output="__AUTO__",
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        archive_strategy="legacy_rank",
        agent=agent,
    )

    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )
    selection_summary = json.loads(
        (tmp_path / "run" / "archive" / "selection_summary.json").read_text(
            encoding="utf-8"
        )
    )
    telemetry_events = load_telemetry_events(tmp_path / "run" / "bench")
    completed_event = telemetry_events[-1]

    assert run_manifest["metadata"]["archive"]["enabled"] is True
    assert run_manifest["metadata"]["archive"]["strategy_requested"] == "legacy_rank"
    assert run_manifest["metadata"]["archive"]["strategy_effective"] == "legacy_rank"
    assert selection_summary["strategy_requested"] == "legacy_rank"
    assert selection_summary["strategy_effective"] == "legacy_rank"
    assert completed_event["strategy_requested"] == "legacy_rank"
    assert completed_event["strategy_effective"] == "legacy_rank"


def test_normalize_skeleton_draft_phase5_always_mode_keeps_calibration_seed_grounded() -> (
    None
):
    draft = _normalize_skeleton_draft(
        {
            "summary": "Bitcoin candidate",
            "chain_profile": "bitcoin",
            "enabled_modules": [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "telemetry",
            ],
            "objective_specs": [],
            "constraints": [],
            "primary_progress_metric": "blocksim_fit_error",
            "metadata": {"notes": []},
        },
        request_pack=RequestPack(
            normalized_problem="Design a Bitcoin twin",
            evaluation_signals=("calibration error",),
        ),
        selected_seed_names=("evaluation-calibration",),
        three_axis_mode="always",
    )

    objectives = _objective_lookup(draft)
    assert list(objectives) == ["J_fit", "J_stab", "J_cost"]
    assert objectives["J_fit"].weight == 1.0
    assert objectives["J_stab"].weight == 0.0
    assert objectives["J_cost"].weight == 0.0


def test_normalize_skeleton_draft_phase5_always_mode_does_not_fabricate_unsupported_axes() -> (
    None
):
    draft = _normalize_skeleton_draft(
        {
            "summary": "Bitcoin candidate",
            "chain_profile": "bitcoin",
            "enabled_modules": [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "telemetry",
            ],
            "objective_specs": [],
            "constraints": [],
            "primary_progress_metric": "blocksim_fit_error",
            "metadata": {"notes": []},
        },
        request_pack=RequestPack(normalized_problem="Design a Bitcoin twin"),
        selected_seed_names=(),
        three_axis_mode="always",
    )

    objectives = _objective_lookup(draft)
    assert list(objectives) == ["J_fit", "J_stab", "J_cost"]
    assert objectives["J_fit"].weight == 0.5
    assert objectives["J_stab"].weight == 0.0
    assert objectives["J_cost"].weight == 0.0
    assert objectives["J_stab"].metric == "blocksim_fit_error"
    assert objectives["J_cost"].metric == "blocksim_fit_error"
    assert (
        "Phase 3 normalized `J_stab` to weight=0.0 because no supported metric is currently available for this profile/module set."
        in draft.metadata["notes"]
    )
    assert (
        "Phase 3 normalized `J_cost` to weight=0.0 because no supported metric is currently available for this profile/module set."
        in draft.metadata["notes"]
    )
