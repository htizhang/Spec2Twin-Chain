from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from dt_builder_research.cli import create_parser
from dt_builder_research.pipeline import run_build

from tests.test_pipeline import _FakeAgent, _FakeArtifact


def _request_payload() -> dict[str, object]:
    return {
        "normalized_problem": "Design an EVM PoW twin",
        "evidence_summary": [],
        "chain_family_candidates": ["evm_pow"],
        "requested_outcomes": [],
        "evaluation_signals": ["calibration error"],
        "assumptions": [],
        "unresolved_gaps": [],
        "attachment_inventory": [],
        "metadata": {"ingest_notes": [], "dataset_kinds": []},
    }


def _candidate_payload() -> dict[str, object]:
    return {
        "summary": "candidate one",
        "chain_profile": "evm_pow",
        "rationale": "",
        "chain_family_hypothesis": "evm_pow",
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
        "redesign_policy": {"enabled": False, "notes": ""},
        "parameter_priors": {"strategy": "none", "notes": []},
        "primary_progress_metric": "blocksim_fit_error",
        "assumptions": [],
        "unresolved_gaps": [],
        "component_intents": [],
        "evidence_confidence": 0.7,
        "metadata": {"author_notes": [], "risk_flags": []},
    }


def test_build_parser_supports_agentic_authoring_flag() -> None:
    parser = create_parser()
    args = parser.parse_args(
        ["build", "--request", "Design a twin", "--agentic-authoring", "admit"]
    )

    assert args.agentic_authoring == "admit"


def test_run_build_agentic_authoring_off_passes_mode_to_compile_bridge(
    tmp_path: Path, monkeypatch
) -> None:
    captured: dict[str, object] = {}
    agent = _FakeAgent([_request_payload(), _candidate_payload()])

    def fake_compile(**kwargs: object) -> dict[str, object]:
        captured["agentic_authoring_mode"] = kwargs.get("agentic_authoring_mode")
        return {
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "authored_package": _FakeArtifact({"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=_FakeArtifact({"candidate_index": 1}),
                compile_report={"parameter_admission_report": {"records": [], "warnings": []}},
            ),
            "compiled_skeleton": {},
            "baseline_kpis": {},
            "custom_components": (),
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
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
    monkeypatch.setattr(
        "dt_builder_research.pipeline._finalize_run_build",
        lambda **kwargs: SimpleNamespace(best_candidate_index=1),
    )

    run_build(
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agentic_authoring_mode="off",
        agent=agent,
    )

    assert captured["agentic_authoring_mode"] == "off"


def test_run_build_defaults_agentic_authoring_admit_with_custom_runtime(
    tmp_path: Path, monkeypatch
) -> None:
    captured: dict[str, object] = {}
    agent = _FakeAgent([_request_payload(), _candidate_payload()])

    def fake_compile(**kwargs: object) -> dict[str, object]:
        captured["agentic_authoring_mode"] = kwargs.get("agentic_authoring_mode")
        captured["enable_custom_runtime"] = kwargs.get("enable_custom_runtime")
        return {
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "authored_package": _FakeArtifact({"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=_FakeArtifact({"candidate_index": 1}),
                compile_report={"parameter_admission_report": {"records": [], "warnings": []}},
            ),
            "compiled_skeleton": {},
            "baseline_kpis": {},
            "custom_components": (),
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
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
    monkeypatch.setattr(
        "dt_builder_research.pipeline._finalize_run_build",
        lambda **kwargs: SimpleNamespace(best_candidate_index=1),
    )

    run_build(
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agent=agent,
    )

    assert captured["agentic_authoring_mode"] == "admit"
    assert captured["enable_custom_runtime"] is True


def test_run_build_disable_custom_runtime_defaults_agentic_authoring_off(
    tmp_path: Path, monkeypatch
) -> None:
    captured: dict[str, object] = {}
    agent = _FakeAgent([_request_payload(), _candidate_payload()])

    def fake_compile(**kwargs: object) -> dict[str, object]:
        captured["agentic_authoring_mode"] = kwargs.get("agentic_authoring_mode")
        captured["enable_custom_runtime"] = kwargs.get("enable_custom_runtime")
        return {
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "authored_package": _FakeArtifact({"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=_FakeArtifact({"candidate_index": 1}),
                compile_report={"parameter_admission_report": {"records": [], "warnings": []}},
            ),
            "compiled_skeleton": {},
            "baseline_kpis": {},
            "custom_components": (),
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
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
    monkeypatch.setattr(
        "dt_builder_research.pipeline._finalize_run_build",
        lambda **kwargs: SimpleNamespace(best_candidate_index=1),
    )

    run_build(
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        enable_custom_runtime=False,
        agent=agent,
    )

    assert captured["agentic_authoring_mode"] == "off"
    assert captured["enable_custom_runtime"] is False


def test_run_build_records_agentic_authoring_mode_in_run_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    agent = _FakeAgent([_request_payload(), _candidate_payload()])

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: {
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "authored_package": _FakeArtifact({"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=_FakeArtifact({"candidate_index": 1}),
                compile_report={"parameter_admission_report": {"records": [], "warnings": []}},
            ),
            "compiled_skeleton": {},
            "baseline_kpis": {},
            "custom_components": (),
        },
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
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agentic_authoring_mode="audit",
        agent=agent,
    )

    payload = json.loads((tmp_path / "run" / "run.json").read_text(encoding="utf-8"))
    assert payload["metadata"]["agentic_authoring_mode"] == "audit"
