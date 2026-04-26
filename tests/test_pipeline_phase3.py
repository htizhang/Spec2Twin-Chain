from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from dt_builder_research.cli import create_parser
from dt_builder_research.contracts import RequestPack
from dt_builder_research.pipeline import run_build
from dt_builder_research.pipeline_skeleton import _normalize_skeleton_draft

from tests.test_pipeline import _FakeAgent, _FakeArtifact
from tests.test_pipeline_phase2 import _fake_archive_compile_result, _skeleton_payload


def _objective_lookup(draft) -> dict[str, object]:
    return {spec.name: spec for spec in draft.objective_specs}


def test_build_parser_supports_three_axis_flag() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a Bitcoin twin",
            "--three-axis",
            "opt_in",
        ]
    )

    assert args.three_axis == "opt_in"


def test_build_parser_supports_component_synthesis_workers_flag() -> None:
    parser = create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Design a Bitcoin twin",
            "--component-synthesis-workers",
            "3",
        ]
    )

    assert args.component_synthesis_workers == 3


def test_normalize_skeleton_draft_off_mode_keeps_phase2_objectives() -> None:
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
        },
        request_pack=RequestPack(normalized_problem="Design a Bitcoin twin"),
        selected_seed_names=("evaluation-calibration",),
        three_axis_mode="off",
    )

    objective_names = {spec.name for spec in draft.objective_specs}
    assert "blocksim_fit_error" in objective_names
    assert "J_fit" not in objective_names
    assert "J_stab" not in objective_names
    assert "J_cost" not in objective_names


def test_normalize_skeleton_draft_off_mode_strips_authored_three_axis_objectives() -> (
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
            "objective_specs": [
                {
                    "name": "J_fit",
                    "direction": "min",
                    "weight": 1.0,
                    "metric": "blocksim_fit_error",
                },
                {
                    "name": "J_stab",
                    "direction": "min",
                    "weight": 0.0,
                    "metric": "blocksim_fit_error",
                },
            ],
            "constraints": [],
            "primary_progress_metric": "J_fit",
            "metadata": {"notes": []},
        },
        request_pack=RequestPack(normalized_problem="Design a Bitcoin twin"),
        selected_seed_names=(),
        three_axis_mode="off",
    )

    objective_names = {spec.name for spec in draft.objective_specs}
    assert "J_fit" not in objective_names
    assert "J_stab" not in objective_names
    assert draft.primary_progress_metric == "blocksim_fit_error"


def test_run_build_three_axis_off_filters_three_axis_seed_from_selected_seeds(
    tmp_path: Path, monkeypatch
) -> None:
    captured: dict[str, object] = {}
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin with fit stability and cost goals",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin"],
                "requested_outcomes": [],
                "evaluation_signals": ["fit", "stability", "cost"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            _skeleton_payload("candidate one"),
        ]
    )

    def fake_compile(**kwargs: object) -> dict[str, object]:
        captured["selected_seeds"] = tuple(kwargs.get("selected_seeds", ()))
        return _fake_archive_compile_result(1)

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            records=[
                SimpleNamespace(
                    index=1,
                    best_configuration={"candidate_index": 1},
                    best_objectives={"blocksim_fit_error": 0.1},
                    constraints_satisfied=True,
                    artifacts={},
                    optimization_input={},
                    optimization_output={
                        "optimization_result": {"pareto_frontier": []},
                        "best_simulation_results": {},
                        "score_evaluation": {},
                        "primary_progress_metric": "blocksim_fit_error",
                        "primary_progress_direction": "min",
                    },
                    feedback_payload={},
                    redesign_output={},
                    package_revision_output={},
                )
            ],
            summary={
                "best_iteration_index": 1,
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(
                index=1,
                best_configuration={"candidate_index": 1},
                optimization_output={
                    "optimization_result": {"pareto_frontier": []},
                    "best_simulation_results": {},
                    "score_evaluation": {},
                    "primary_progress_metric": "blocksim_fit_error",
                    "primary_progress_direction": "min",
                },
            ),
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
        request_text="Design a Bitcoin twin with fit stability and cost goals",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        three_axis_mode="off",
        agent=agent,
    )

    assert "evaluation-three-axis" not in set(captured["selected_seeds"])


def test_normalize_skeleton_draft_opt_in_calibration_seed_emits_three_axes() -> None:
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
        },
        request_pack=RequestPack(
            normalized_problem="Design a Bitcoin twin",
            evaluation_signals=("calibration error",),
        ),
        selected_seed_names=("evaluation-calibration",),
        three_axis_mode="opt_in",
    )

    objectives = _objective_lookup(draft)
    assert list(objectives) == ["J_fit", "J_stab", "J_cost"]
    assert objectives["J_fit"].weight == 1.0
    assert objectives["J_stab"].weight == 0.0
    assert objectives["J_cost"].weight == 0.0


def test_normalize_skeleton_draft_always_mode_emits_three_axes_without_seed() -> None:
    draft = _normalize_skeleton_draft(
        {
            "summary": "EVM PoS candidate",
            "chain_profile": "evm_pos",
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
        },
        request_pack=RequestPack(normalized_problem="Design an EVM PoS twin"),
        selected_seed_names=(),
        three_axis_mode="always",
    )

    objectives = _objective_lookup(draft)
    assert list(objectives) == ["J_fit", "J_stab", "J_cost"]
    assert objectives["J_fit"].weight > 0.0
