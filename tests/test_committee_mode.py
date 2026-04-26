from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from dt_builder_research.cli import create_parser
from dt_builder_research.pipeline import run_build

from tests.fixture_agent_support import FixtureAgent
from tests.test_pipeline import _FakeArtifact, _fake_compile_result


def _fixture_payload() -> dict[str, object]:
    return {
        "stage_payloads": {
            "request_pack": [
                {
                    "normalized_problem": "Design a Bitcoin twin",
                    "evidence_summary": [],
                    "chain_family_candidates": ["bitcoin"],
                    "requested_outcomes": [],
                    "evaluation_signals": ["calibration error"],
                    "assumptions": [],
                    "unresolved_gaps": [],
                    "attachment_inventory": [],
                    "metadata": {"ingest_notes": [], "dataset_kinds": []},
                }
            ],
            "skeleton_draft": [
                {
                    "summary": "candidate one",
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
                    "objective_specs": [],
                    "constraints": [],
                    "derived_metrics": [],
                    "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                    "redesign_policy": {
                        "allow_repair": True,
                        "allow_structural_redesign": False,
                        "notes": [],
                    },
                    "parameter_priors": {},
                    "primary_progress_metric": "blocksim_fit_error",
                    "assumptions": [],
                    "unresolved_gaps": [],
                    "component_intents": [],
                    "evidence_confidence": 0.7,
                    "metadata": {"selected_references": [], "notes": []},
                }
            ],
            "architecture_critic": [
                {
                    "decision": "accept",
                    "rationale": "structure looks valid",
                    "proposed_changes": [],
                }
            ],
        },
        "discovered_skills": [],
    }


def test_build_parser_supports_committee_mode_flag() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a Bitcoin twin",
            "--committee-mode",
            "advisory",
        ]
    )

    assert args.committee_mode == "advisory"


def test_run_build_committee_advisory_writes_architecture_critic_artifact(
    tmp_path: Path, monkeypatch
) -> None:
    agent = FixtureAgent(
        stage_payloads=dict(_fixture_payload()["stage_payloads"]), discovered_skills=[]
    )

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(candidate_index=1),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="advisory",
        agent=agent,
    )

    artifact = (
        tmp_path
        / "run"
        / "candidates"
        / "candidate_01"
        / "committee"
        / "architecture_critic.json"
    )
    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )

    assert artifact.is_file()
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert payload["decision"] == "accept"
    assert run_manifest["metadata"]["committee_mode"] == "advisory"


def test_run_build_committee_off_preserves_phase2_surface(
    tmp_path: Path, monkeypatch
) -> None:
    agent = FixtureAgent(
        stage_payloads=dict(_fixture_payload()["stage_payloads"]), discovered_skills=[]
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(candidate_index=1),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agent=agent,
    )

    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )
    committee_dir = tmp_path / "run" / "candidates" / "candidate_01" / "committee"

    assert "committee_mode" not in dict(run_manifest.get("metadata", {}) or {})
    assert not committee_dir.exists()


def test_run_build_committee_full_writes_d5_shadow_artifact(
    tmp_path: Path, monkeypatch
) -> None:
    payload = _fixture_payload()
    payload["stage_payloads"]["redesign_diagnostician"] = [
        {
            "root_cause": "plateau",
            "should_trigger_legacy_compatible": False,
            "confidence": 0.9,
            "recommended_action": "adjust structure",
            "estimated_effort": "low",
            "revised_parameters": {},
        }
    ]
    agent = FixtureAgent(
        stage_payloads=dict(payload["stage_payloads"]), discovered_skills=[]
    )

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(candidate_index=1),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
                "redesign_events": 0,
                "redesign_attempts": 0,
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="full",
        agent=agent,
    )

    artifact = (
        tmp_path
        / "run"
        / "candidates"
        / "candidate_01"
        / "committee"
        / "redesign_diagnostician.json"
    )

    assert result.best_candidate_index == 1
    assert artifact.is_file()
    artifact_payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert artifact_payload["root_cause"] == "plateau"
    assert artifact_payload["legacy_triggered"] is False
    assert artifact_payload["matches_legacy_trigger"] is True


def test_run_build_d5_shadow_records_legacy_trigger_parity_matrix(
    tmp_path: Path, monkeypatch
) -> None:
    cases = [
        {"attempts": 0, "diagnosis": False},
        {"attempts": 1, "diagnosis": True},
    ]
    for index, case in enumerate(cases, start=1):
        payload = _fixture_payload()
        payload["stage_payloads"]["redesign_diagnostician"] = [
            {
                "root_cause": (
                    "plateau" if not case["diagnosis"] else "constraint_infeasibility"
                ),
                "should_trigger_legacy_compatible": case["diagnosis"],
                "confidence": 0.9,
                "recommended_action": "adjust structure",
                "estimated_effort": "low",
                "revised_parameters": {},
            }
        ]
        agent = FixtureAgent(
            stage_payloads=dict(payload["stage_payloads"]), discovered_skills=[]
        )
        run_dir = tmp_path / f"run_{index:02d}"
        monkeypatch.setattr(
            "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
            lambda **kwargs: _fake_compile_result(candidate_index=1),
        )
        monkeypatch.setattr(
            "dt_builder_research.pipeline.run_stage2_package_pipeline",
            lambda **kwargs: SimpleNamespace(
                records=[],
                summary={
                    "best_configuration": {"candidate_index": 1},
                    "primary_progress_direction": "min",
                    "redesign_events": case["attempts"],
                    "redesign_attempts": case["attempts"],
                },
                best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
                best_simulation={"candidate_index": 1},
                final_compiled_package=_FakeArtifact({"candidate_index": 1}),
            ),
        )
        monkeypatch.setattr(
            "dt_builder_research.pipeline_ranking.build_score_report",
            lambda **kwargs: {
                "primary_progress_metric": "blocksim_fit_error",
                "primary_progress_value": 0.1,
                "accepted": True,
                "constraint_ratio": 1.0,
                "best_iteration_index": 1,
                "objective_values": {"blocksim_fit_error": 0.1},
                "derived_metrics": {},
                "acceptance_details": {},
            },
        )
        run_build(
            request_text="Design a Bitcoin twin",
            output_dir=str(run_dir),
            candidate_budget=1,
            stage2_max_iterations=1,
            repair_attempts=0,
            committee_mode="full",
            agent=agent,
        )
        artifact = json.loads(
            (
                run_dir
                / "candidates"
                / "candidate_01"
                / "committee"
                / "redesign_diagnostician.json"
            ).read_text(encoding="utf-8")
        )
        assert artifact["legacy_triggered"] is case["diagnosis"]
        assert artifact["matches_legacy_trigger"] is True


def test_run_build_committee_advisory_skips_on_architecture_critic_failure(
    tmp_path: Path, monkeypatch
) -> None:
    class _FailingCommitteeAgent(FixtureAgent):
        def run_structured_turn(self, **kwargs):  # type: ignore[override]
            prompt_pack = kwargs["prompt_pack"]
            if getattr(prompt_pack, "stage", "") == "architecture_critic":
                raise RuntimeError("committee_turn_failed")
            return super().run_structured_turn(**kwargs)

    agent = _FailingCommitteeAgent(
        stage_payloads=dict(_fixture_payload()["stage_payloads"]), discovered_skills=[]
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(candidate_index=1),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="advisory",
        agent=agent,
    )

    artifact = json.loads(
        (
            tmp_path
            / "run"
            / "candidates"
            / "candidate_01"
            / "committee"
            / "architecture_critic.json"
        ).read_text(encoding="utf-8")
    )

    assert result.best_candidate_index == 1
    assert artifact["skipped"] is True
    assert artifact["reason"] == "committee_turn_failed"


def test_run_build_committee_full_skips_on_redesign_diagnostician_failure(
    tmp_path: Path, monkeypatch
) -> None:
    payload = _fixture_payload()

    class _FailingCommitteeAgent(FixtureAgent):
        def run_structured_turn(self, **kwargs):  # type: ignore[override]
            prompt_pack = kwargs["prompt_pack"]
            if getattr(prompt_pack, "stage", "") == "redesign_diagnostician":
                raise RuntimeError("committee_turn_failed")
            return super().run_structured_turn(**kwargs)

    agent = _FailingCommitteeAgent(
        stage_payloads=dict(payload["stage_payloads"]), discovered_skills=[]
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(candidate_index=1),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
                "redesign_events": 0,
                "redesign_attempts": 0,
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="full",
        agent=agent,
    )

    artifact = json.loads(
        (
            tmp_path
            / "run"
            / "candidates"
            / "candidate_01"
            / "committee"
            / "redesign_diagnostician.json"
        ).read_text(encoding="utf-8")
    )

    assert result.best_candidate_index == 1
    assert artifact["skipped"] is True
    assert artifact["reason"] == "committee_turn_failed"
