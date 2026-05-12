from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.app.commands._command_common import (
    stage2_feedback_payload,
    stage2_package_journal,
    stage2_redesign_payload,
    stage2_skeleton_journal,
)
from dt_builder_backend.builder.stage2.loop.redesign import (
    redesign_skeleton_contract,
    select_redesign_safety_worker,
    should_trigger_structural_redesign,
)
from dt_builder_backend.builder.stage2.orchestrator import (
    DesignLoopConfig,
    DesignLoopInputs,
    run_design_loop,
    summarize_design_loop,
)
from dt_builder_backend.interfaces.contracts import WorkerResponse
from dt_builder_backend.packages.compiler import (
    compile_skeleton_package,
    revise_skeleton_package,
)
from dt_builder_backend.packages.live_quality_benchmarks import (
    _deterministic_redesign_case,
    _load_request_pack_cases,
    _live_codex_primary_redesign_case,
    _seed_reduced_structure_package,
    run_tier7_live_quality_benchmarks,
)

from tests.conftest import make_minimal_skeleton_package


class _FakeWorkerClient:
    def __init__(
        self, payload: dict[str, object] | None = None, *, session_id: str = ""
    ):
        self.payload = payload or {}
        self.session_id = session_id
        self.requests = []

    def invoke(self, request):  # noqa: ANN001
        self.requests.append(request)
        return WorkerResponse(
            worker=str(request.worker),
            text=json.dumps(self.payload),
            success=True,
            session_id=self.session_id or request.session_id,
            metadata={"transport_status": "ok"},
        )


@pytest.mark.parametrize(
    (
        "feedback",
        "constraints_satisfied",
        "iteration_index",
        "max_iterations",
        "requirements",
        "expected",
    ),
    [
        (
            {},
            True,
            1,
            3,
            {"enable_structural_feedback_loop": False},
            {"triggered": False, "reason": "feedback_loop_disabled"},
        ),
        (
            {},
            True,
            1,
            3,
            {
                "enable_structural_feedback_loop": True,
                "force_structural_redesign": True,
            },
            {"triggered": True, "reason": "forced"},
        ),
        (
            {},
            False,
            1,
            3,
            {"enable_structural_feedback_loop": True},
            {"triggered": True, "reason": "constraint_failure"},
        ),
        (
            {"acceptance_passed": True},
            True,
            1,
            3,
            {
                "compiled_scoring_plan": {
                    "redesign_policy": {
                        "enabled": True,
                        "require_acceptance_failure": True,
                    }
                },
            },
            {"triggered": False, "reason": "acceptance_already_passed"},
        ),
        (
            {
                "primary_progress_metric": "blocksim_fit_error",
                "primary_progress_value": 0.6,
                "no_improvement_streak": 2,
            },
            True,
            2,
            4,
            {
                "enable_structural_feedback_loop": True,
                "redesign_fit_error_threshold": 0.5,
                "redesign_patience": 2,
            },
            {"triggered": True, "reason": "primary_metric_plateau"},
        ),
        (
            {
                "primary_progress_metric": "blocksim_fit_error",
                "primary_progress_value": 0.6,
                "no_improvement_streak": 0,
            },
            True,
            1,
            4,
            {
                "enable_structural_feedback_loop": True,
                "compiled_scoring_plan": {
                    "redesign_policy": {
                        "enabled": True,
                        "minimum_iterations_before_redesign": 2,
                    }
                },
            },
            {"triggered": False, "reason": "minimum_iteration_not_met"},
        ),
    ],
)
def test_should_trigger_structural_redesign_policy_matrix(
    feedback: dict[str, object],
    constraints_satisfied: bool,
    iteration_index: int,
    max_iterations: int,
    requirements: dict[str, object],
    expected: dict[str, object],
) -> None:
    result = should_trigger_structural_redesign(
        feedback=feedback,
        constraints_satisfied=constraints_satisfied,
        iteration_index=iteration_index,
        max_iterations=max_iterations,
        redesign_count=0,
        requirements=requirements,
    )
    assert result["triggered"] is expected["triggered"]
    assert result["reason"] == expected["reason"]


def test_select_redesign_safety_worker_warns_on_same_worker_fallback() -> None:
    redesign_worker = _FakeWorkerClient()
    selected, warnings = select_redesign_safety_worker(
        use_llm=True,
        explicit_worker=None,
        fallback_worker=redesign_worker,
        require_real_llm=False,
    )
    assert selected is redesign_worker
    assert warnings
    assert "falling back to the redesign worker identity" in warnings[0]


def test_redesign_skeleton_contract_noop_preserves_revision() -> None:
    package = make_minimal_skeleton_package()
    current = SkeletonContract.from_dict(
        compile_skeleton_package(package).compiled_package.skeleton_contract
    )
    updated, artifact = redesign_skeleton_contract(
        current_skeleton=current,
        feedback={
            "redesign_reason": "policy_triggered",
            "fit_error": 0.1,
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "metric_values": {"blocksim_fit_error": 0.1},
        },
        feedback_history=[],
        baseline_kpis={},
        requirements={},
        iteration_index=1,
        use_llm=False,
        llm_provider=None,
    )
    assert updated.skeleton_id == current.skeleton_id
    assert artifact["triggered"] is True
    assert artifact["effective_change"] is False


def test_redesign_skeleton_contract_material_change_increments_revision() -> None:
    package = make_minimal_skeleton_package()
    current_payload = dict(
        compile_skeleton_package(package).compiled_package.skeleton_contract
    )
    current_payload["enabled_modules"] = ["network", "execution"]
    current = SkeletonContract.from_dict(current_payload)
    updated, artifact = redesign_skeleton_contract(
        current_skeleton=current,
        feedback={
            "redesign_reason": "constraint_failure",
            "fit_error": 0.3,
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.3,
            "metric_values": {"blocksim_fit_error": 0.3},
        },
        feedback_history=[],
        baseline_kpis={},
        requirements={},
        iteration_index=1,
        use_llm=False,
        llm_provider=None,
    )
    assert updated.skeleton_id != current.skeleton_id
    assert updated.metadata.get("structural_revision") == 1
    assert artifact["effective_change"] is True
    assert "state" in updated.enabled_modules
    assert "telemetry" in updated.enabled_modules


def test_revise_skeleton_package_rebuilds_problem_and_evaluation_contracts() -> None:
    package = make_minimal_skeleton_package()
    skeleton_contract = dict(package.skeleton_contract)
    skeleton_contract["enabled_modules"] = ["network", "execution"]
    skeleton_contract["objectives"] = {"throughput": 1.0}
    revised = revise_skeleton_package(
        package,
        skeleton_contract=SkeletonContract.from_dict(skeleton_contract),
        iteration_index=1,
        redesign_artifact={
            "reason": "forced",
            "input_skeleton_id": "s1",
            "output_skeleton_id": "s2",
        },
        feedback={"primary_progress_metric": "throughput"},
    )
    assert tuple(sorted(revised.problem_formulation.enabled_modules)) == (
        "execution",
        "network",
    )
    assert revised.evaluation_contract.objective_ids
    assert (
        revised.scoring_spec.primary_progress_metric
        == revised.evaluation_contract.primary_progress_metric
    )
    assert (
        revised.metadata["problem_formulation_hash"]
        == revised.problem_formulation.to_dict()["content_hash"]
    )
    assert (
        revised.metadata["evaluation_contract_hash"]
        == revised.evaluation_contract.to_dict()["content_hash"]
    )


def test_reauthor_request_native_package_resumes_session_and_respects_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dt_builder_backend.packages import redesign as redesign_pkg

    package = make_minimal_skeleton_package()
    package = type(package).from_dict(
        {
            **package.to_dict(),
            "metadata": {
                **package.metadata,
                "redesign_session_id": "existing-session",
                "stage1_requirements": {"request_native": True},
            },
        }
    )
    compiled = compile_skeleton_package(package)
    skeleton = SkeletonContract.from_dict(compiled.compiled_package.skeleton_contract)
    worker = _FakeWorkerClient(
        payload={
            "summary": "revised package",
            "assumptions": [],
            "unresolved_gaps": [],
            "revision_gap_updates": [
                {
                    "gap_id": "evaluation_scoring_gap",
                    "scoring_updates": {
                        "objectives": {
                            "blocksim_fit_error": {
                                "direction": "min",
                                "weight": 1.0,
                                "metric": "blocksim_fit_error",
                            }
                        },
                        "primary_progress_metric": "blocksim_fit_error",
                    },
                }
            ],
        },
        session_id="existing-session",
    )

    monkeypatch.setattr(
        "dt_builder_backend.packages.components.synthesize_custom_components",
        lambda **_: tuple(),
    )

    revised = redesign_pkg.reauthor_request_native_package(
        package,
        skeleton_contract=skeleton,
        worker_client=worker,
        worker_name="codex",
        bundle_paths=tuple(),
        verifier_client=worker,
        verifier_name="critic",
        iteration_index=1,
        redesign_artifact={
            "reason": "forced",
            "input_skeleton_id": "s1",
            "output_skeleton_id": "s2",
        },
        feedback={"primary_progress_metric": "blocksim_fit_error"},
    )
    request = worker.requests[0]
    assert request.resume_session is True
    assert request.session_id == "existing-session"
    assert revised.metadata["redesign_session_id"] == "existing-session"
    assert revised.metadata["package_revision_contract_hash"]
    assert revised.metadata["redesign_intent_hash"]


def test_package_reauthor_prompt_contains_methodology_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dt_builder_backend.packages import redesign as redesign_pkg

    package = make_minimal_skeleton_package()
    package = type(package).from_dict(
        {
            **package.to_dict(),
            "metadata": {
                **package.metadata,
                "stage1_requirements": {"request_native": True},
            },
        }
    )
    compiled = compile_skeleton_package(package)
    skeleton = SkeletonContract.from_dict(compiled.compiled_package.skeleton_contract)
    worker = _FakeWorkerClient(
        payload={
            "summary": "revised package",
            "assumptions": [],
            "unresolved_gaps": [],
            "revision_gap_updates": [],
        }
    )

    monkeypatch.setattr(
        "dt_builder_backend.packages.components.synthesize_custom_components",
        lambda **_: tuple(),
    )

    redesign_pkg.reauthor_request_native_package(
        package,
        skeleton_contract=skeleton,
        worker_client=worker,
        worker_name="codex",
        bundle_paths=tuple(),
        verifier_client=worker,
        verifier_name="critic",
        iteration_index=1,
        redesign_artifact={
            "reason": "forced",
            "input_skeleton_id": "s1",
            "output_skeleton_id": "s2",
        },
        feedback={"primary_progress_metric": "blocksim_fit_error"},
        methodology_context={
            "methodology_exemplars": {"members": [{"candidate_index": 1}]},
            "methodology_prompt_history": {
                "iteration_index": 1,
                "archive_member_count": 1,
            },
        },
    )

    prompt = worker.requests[0].prompt
    assert "methodology_context" in prompt
    assert "methodology_exemplars" in prompt
    assert "methodology_prompt_history" in prompt


def test_run_design_loop_records_namespaced_artifacts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = make_minimal_skeleton_package()
    compiled = compile_skeleton_package(package).compiled_package

    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.run_mixed_nsga2",
        lambda *args, **kwargs: {
            "best_candidate": {
                "objectives": {"blocksim_fit_error": 0.1},
                "configuration": {"alpha": 1},
                "score_evaluation": {
                    "acceptance_active": False,
                    "acceptance_passed": False,
                    "constraint_ratio": 1.0,
                    "metric_values": {"blocksim_fit_error": 0.1},
                    "primary_progress_value": 0.1,
                },
                "simulation_results": {"dt_kpis": {"blocksim_fit_error": 0.1}},
                "constraints_satisfied": True,
            },
            "total_evaluations": 1,
            "pareto_frontier": [{"objectives": {"blocksim_fit_error": 0.1}}],
        },
    )

    records = run_design_loop(
        compiled.skeleton_contract,
        baseline_kpis={},
        requirements={
            "compiled_scoring_plan": dict(compiled.scoring_plan),
            "enable_structural_feedback_loop": False,
        },
        max_iterations=1,
        authored_package=package,
        compiled_package=compiled,
    )
    record = records[0]
    assert set(record.artifacts) == {
        "optimization_input",
        "optimization_output",
        "feedback",
        "redesign_output",
        "package_revision_output",
    }
    assert "output_package" not in record.artifacts
    assert record.optimization_output["score_evaluation"]["constraint_ratio"] == 1.0
    assert "output_compiled_package_hash" in record.package_revision_output


def test_summarize_design_loop_exposes_inner_optimizer_stop_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = make_minimal_skeleton_package()
    compiled = compile_skeleton_package(package).compiled_package

    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.run_mixed_nsga2",
        lambda *args, **kwargs: {
            "best_candidate": {
                "objectives": {"blocksim_fit_error": 0.04},
                "configuration": {"alpha": 1},
                "score_evaluation": {
                    "acceptance_active": False,
                    "acceptance_passed": False,
                    "constraint_ratio": 1.0,
                    "metric_values": {"blocksim_fit_error": 0.04},
                    "primary_progress_value": 0.04,
                },
                "simulation_results": {"dt_kpis": {"blocksim_fit_error": 0.04}},
                "constraints_satisfied": True,
            },
            "total_evaluations": 320,
            "pareto_frontier": [{"objectives": {"blocksim_fit_error": 0.04}}],
            "summary": {
                "stop_reason": "max_generations",
                "generations_completed": 1,
                "evaluations_used": 320,
                "evaluation_budget": 12960,
            },
        },
    )

    records = run_design_loop(
        compiled.skeleton_contract,
        baseline_kpis={},
        requirements={
            "compiled_scoring_plan": dict(compiled.scoring_plan),
            "enable_structural_feedback_loop": False,
        },
        max_iterations=1,
        authored_package=package,
        compiled_package=compiled,
    )
    summary = summarize_design_loop(records)

    assert summary["optimizer_summary"] == {
        "stop_reason": "max_generations",
        "generations_completed": 1,
        "evaluations_used": 320,
        "evaluation_budget": 12960,
    }


def test_run_design_loop_counts_noop_redesign_as_attempt_not_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = make_minimal_skeleton_package()
    compiled = compile_skeleton_package(package).compiled_package

    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.run_mixed_nsga2",
        lambda *args, **kwargs: {
            "best_candidate": {
                "objectives": {"blocksim_fit_error": 0.1},
                "configuration": {"alpha": 1},
                "score_evaluation": {
                    "acceptance_active": False,
                    "acceptance_passed": False,
                    "constraint_ratio": 1.0,
                    "metric_values": {"blocksim_fit_error": 0.1},
                    "primary_progress_value": 0.1,
                },
                "simulation_results": {"dt_kpis": {"blocksim_fit_error": 0.1}},
                "constraints_satisfied": True,
            },
            "total_evaluations": 1,
            "pareto_frontier": [{"objectives": {"blocksim_fit_error": 0.1}}],
        },
    )
    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.should_trigger_structural_redesign",
        lambda **kwargs: (
            {"triggered": True, "reason": "forced"}
            if int(kwargs.get("iteration_index", 0)) == 1
            else {"triggered": False, "reason": "last_iteration"}
        ),
    )
    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.redesign_skeleton_contract",
        lambda current_skeleton, **kwargs: (
            current_skeleton,
            {
                "triggered": True,
                "effective_change": False,
                "reason": "forced",
                "input_skeleton_id": (
                    current_skeleton.get("skeleton_id")
                    if isinstance(current_skeleton, dict)
                    else current_skeleton.skeleton_id
                ),
                "output_skeleton_id": (
                    current_skeleton.get("skeleton_id")
                    if isinstance(current_skeleton, dict)
                    else current_skeleton.skeleton_id
                ),
            },
        ),
    )

    records = run_design_loop(
        compiled.skeleton_contract,
        baseline_kpis={},
        requirements={
            "compiled_scoring_plan": {
                **dict(compiled.scoring_plan),
                "redesign_policy": {"enabled": True},
            },
            "enable_structural_feedback_loop": True,
            "force_structural_redesign": True,
        },
        max_iterations=2,
        authored_package=package,
        compiled_package=compiled,
    )
    summary = summarize_design_loop(records)
    assert summary["redesign_attempts"] == 1
    assert summary["redesign_events"] == 0


def test_run_design_loop_accepts_inputs_and_config_dataclasses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = make_minimal_skeleton_package()
    compiled = compile_skeleton_package(package)

    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.run_mixed_nsga2",
        lambda *args, **kwargs: {
            "best_candidate": {
                "configuration": {"network.latency_ms": 25.0},
                "constraints_satisfied": True,
                "objectives": {"blocksim_fit_error": 0.25},
                "score_evaluation": {
                    "acceptance_passed": True,
                    "primary_progress_value": 0.25,
                },
            }
        },
    )

    records = run_design_loop(
        DesignLoopInputs(
            skeleton_contract=compiled.compiled_package.skeleton_contract,
            baseline_kpis=compiled.compiled_package.baseline_kpis,
            requirements=compiled.compiled_package.runtime_requirements,
            authored_package=package,
            compiled_package=compiled.compiled_package,
        ),
        config=DesignLoopConfig(max_iterations=1, seed=7),
    )

    assert len(records) == 1
    assert records[0].best_objectives["blocksim_fit_error"] == 0.25


def test_command_common_stage2_journals_consume_namespaced_artifacts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = make_minimal_skeleton_package()
    compiled = compile_skeleton_package(package).compiled_package

    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.run_mixed_nsga2",
        lambda *args, **kwargs: {
            "best_candidate": {
                "objectives": {"blocksim_fit_error": 0.3},
                "configuration": {"alpha": 1},
                "score_evaluation": {
                    "acceptance_active": False,
                    "acceptance_passed": False,
                    "constraint_ratio": 1.0,
                    "metric_values": {"blocksim_fit_error": 0.3},
                    "primary_progress_value": 0.3,
                },
                "simulation_results": {"dt_kpis": {"blocksim_fit_error": 0.3}},
                "constraints_satisfied": True,
            },
            "total_evaluations": 1,
            "pareto_frontier": [{"objectives": {"blocksim_fit_error": 0.3}}],
        },
    )
    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.should_trigger_structural_redesign",
        lambda **kwargs: {"triggered": True, "reason": "forced"},
    )
    monkeypatch.setattr(
        "dt_builder_backend.builder.stage2.orchestrator.redesign_skeleton_contract",
        lambda current_skeleton, **kwargs: (
            (
                current_skeleton
                if isinstance(current_skeleton, SkeletonContract)
                else SkeletonContract.from_dict(current_skeleton)
            ),
            {
                "triggered": True,
                "effective_change": False,
                "reason": "forced",
                "input_skeleton_id": (
                    current_skeleton.get("skeleton_id")
                    if isinstance(current_skeleton, dict)
                    else current_skeleton.skeleton_id
                ),
                "output_skeleton_id": (
                    current_skeleton.get("skeleton_id")
                    if isinstance(current_skeleton, dict)
                    else current_skeleton.skeleton_id
                ),
            },
        ),
    )
    records = run_design_loop(
        compiled.skeleton_contract,
        baseline_kpis={},
        requirements={
            "compiled_scoring_plan": {
                **dict(compiled.scoring_plan),
                "redesign_policy": {"enabled": True},
            },
            "enable_structural_feedback_loop": True,
            "force_structural_redesign": True,
        },
        max_iterations=2,
        authored_package=package,
        compiled_package=compiled,
    )
    feedback_payload = stage2_feedback_payload(records)
    redesign_payload = stage2_redesign_payload(records)
    skeleton_journal = stage2_skeleton_journal(records)
    package_journal = stage2_package_journal(records)

    assert feedback_payload and "primary_progress_metric" in feedback_payload[0]
    assert redesign_payload and "effective_change" in redesign_payload[0]
    assert skeleton_journal[0]["input_skeleton_id"] == "skeleton-1"
    assert "compiled_package_hash" in package_journal[0]


def test_deterministic_redesign_case_reports_revision_hashes_and_journal() -> None:
    try:
        cases = _load_request_pack_cases()
    except FileNotFoundError:
        pytest.skip("request-pack fixtures unavailable in this environment")
    case = next(
        item for item in cases if item.case_id == "blocksim_request_native_pack"
    )
    result = _deterministic_redesign_case(case)
    assert result["status"] == "ok"
    assert int(result["final_revision"]) >= int(result["initial_revision"])
    assert result["redesign_intent_hash"]
    assert result["package_revision_contract_hash"]
    assert isinstance(result["redesign_journal"], list)


def test_seed_reduced_structure_package_applies_guidance_family_and_surface() -> None:
    package = make_minimal_skeleton_package()
    package_payload = package.to_dict()
    package_payload["evidence_pack"] = {
        **package.evidence_pack.to_dict(),
        "extracted_items": [
            {
                "kind": "json",
                "payload": {
                    "reference_family": "evm_pow",
                    "enabled_modules": [
                        "consensus",
                        "execution",
                        "fee_market",
                        "mempool",
                        "mining",
                        "network",
                        "state",
                        "telemetry",
                    ],
                    "canonical_parameter_bounds": {
                        "block_interval_sec": [8.0, 20.0],
                    },
                    "canonical_discrete_choices": [
                        {
                            "component": "consensus",
                            "parameter": "consensus_technique",
                            "options": ["pow"],
                        }
                    ],
                    "suggested_objectives": [
                        {"name": "blocksim_fit_error", "weight": 1.0}
                    ],
                },
            }
        ],
    }
    package_payload["design_brief"] = {
        **package.design_brief.to_dict(),
        "chain_profile": "evm_pos",
        "enabled_modules": [
            "consensus",
            "execution",
            "fee_market",
            "mempool",
            "network",
            "staking",
        ],
    }
    package_payload["metadata"] = {
        **dict(package.metadata),
        "reference_family": "evm_pos",
        "anchor_family": "evm_pos",
    }
    seeded = _seed_reduced_structure_package(type(package).from_dict(package_payload))

    assert seeded.design_brief.chain_profile == "evm_pow"
    assert "staking" not in seeded.design_brief.enabled_modules
    assert "mining" in seeded.design_brief.enabled_modules
    assert seeded.design_brief.parameter_bounds["block_interval_sec"] == (8.0, 20.0)


def test_live_redesign_benchmark_report_skips_cleanly_when_fixtures_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "dt_builder_backend.packages.live_quality_benchmarks._load_request_pack_cases",
        lambda: (_ for _ in ()).throw(FileNotFoundError("missing benchmark fixtures")),
    )
    report = run_tier7_live_quality_benchmarks(
        output_dir=tmp_path,
        mode="deterministic_replay",
        repeat_count=1,
        request_case_ids=["blocksim_request_native_pack"],
        redesign_case_ids=["blocksim_request_native_pack"],
    )
    assert report["verdict"]["status"] == "skipped"
    request_cases = json.loads(
        Path(report["request_pack_benchmark_report"]["path"]).read_text()
    )["cases"]
    redesign_cases = json.loads(
        Path(report["live_redesign_benchmark_report"]["path"]).read_text()
    )["cases"]
    assert request_cases[0]["skip_reason"] == "benchmark_fixtures_unavailable"
    assert redesign_cases[0]["skip_reason"] == "benchmark_fixtures_unavailable"


def test_deterministic_tier7_request_pack_entrypoint_executes_from_committed_fixtures(
    tmp_path: Path,
) -> None:
    report = run_tier7_live_quality_benchmarks(
        output_dir=tmp_path,
        mode="deterministic_replay",
        repeat_count=1,
        request_case_ids=["blocksim_request_native_pack"],
        redesign_case_ids=["blocksim_request_native_pack"],
    )

    assert report["verdict"]["status"] == "ok"
    assert report["verdict"]["request_pack_success_count"] >= 1
    assert report["verdict"]["redesign_success_count"] >= 1


@pytest.mark.skipif(
    os.getenv("DT_RUN_LIVE_REDESIGN_TESTS") != "1",
    reason="live redesign tests require DT_RUN_LIVE_REDESIGN_TESTS=1",
)
def test_live_codex_primary_redesign_case_is_gated(tmp_path: Path) -> None:
    case = next(
        item
        for item in _load_request_pack_cases()
        if item.case_id == "blocksim_request_native_pack"
    )
    result = _live_codex_primary_redesign_case(
        case,
        benchmark_mode="live_codex_primary",
        output_dir=tmp_path,
    )
    assert result["status"] in {"ok", "skipped"}
    if result["status"] == "ok":
        assert int(result["final_revision"]) >= int(result["initial_revision"])
        assert "worker_audit" in result
        assert "redesign_journal" in result
        assert "package_revision_contract_hash" in result
    else:
        assert str(result.get("skip_reason", "")).strip()
