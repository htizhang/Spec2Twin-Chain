from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from dt_builder_research.contracts import (
    AttachmentDescriptor,
    RequestPack,
    SkeletonDraft,
)
from dt_builder_research.pipeline import run_build
from dt_builder_research.pipeline_compile import _compile_package_from_skeleton_draft

from tests.fixture_agent_support import FixtureAgent


FIXTURE_PATH = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "end_to_end_fixture"
    / "agent_payloads.json"
)


def _write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_compile_package_from_skeleton_draft_loads_baseline_kpis_from_attachments(
    tmp_path: Path,
    monkeypatch,
) -> None:
    baseline_payload = {"blocks": 100, "block_time_avg": 12.42, "tps": 20.0}
    baseline_path = _write_json(tmp_path / "baseline_kpis.json", baseline_payload)
    request_pack = RequestPack(
        normalized_problem="Calibrate an Ethereum PoW mempool digital twin against BlockSim.",
        chain_family_candidates=("evm_pow",),
        evaluation_signals=("minimize blocksim_fit_error",),
        attachment_inventory=(
            AttachmentDescriptor(path=str(baseline_path), kind="baseline_kpis_json"),
        ),
    )
    draft = SkeletonDraft(
        summary="Part 1 calibration draft",
        chain_profile="evm_pow",
        enabled_modules=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "mining",
            "telemetry",
        ),
        acceptance_rules={"all_of": [], "any_of": [], "notes": []},
    )

    observed_baselines: list[dict] = []

    class _FakeArtifact:
        def __init__(self, baseline_kpis: dict) -> None:
            self.metadata = {}
            self.baseline_kpis = dict(baseline_kpis)

        def to_dict(self) -> dict[str, object]:
            return {"content_hash": "fake-compiled-package"}

    def fake_authored_package_from_request_intake(**kwargs):
        observed_baselines.append(dict(kwargs.get("baseline_kpis") or {}))
        return SimpleNamespace(runtime_capability_contract=None)

    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.authored_package_from_request_intake",
        fake_authored_package_from_request_intake,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.problem_formulation_from_design_brief",
        lambda *args, **kwargs: SimpleNamespace(),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.evaluation_contract_from_design_brief",
        lambda *args, **kwargs: SimpleNamespace(to_dict=lambda: {}),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.skeleton_contract_from_design_brief",
        lambda _brief: SimpleNamespace(
            skeleton_id="skeleton-1",
            chain_profile="evm_pow",
            enabled_modules=["network", "mempool"],
            parameter_bounds={},
            discrete_choices=[],
            objectives={"blocksim_fit_error": 1.0},
            constraints=[],
            warnings=[],
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.compile_skeleton_package",
        lambda _package: SimpleNamespace(
            compiled_package=_FakeArtifact(baseline_payload),
            compile_report={},
        ),
    )

    result = _compile_package_from_skeleton_draft(
        request_text="Calibrate Ethereum PoW",
        attachments=(str(baseline_path),),
        request_pack=request_pack,
        skeleton_draft=draft,
        selected_skills=("reference-family-evm-pow",),
        selected_seeds=("family-evm-pow",),
    )

    assert observed_baselines == [baseline_payload]
    assert result["baseline_kpis"] == baseline_payload


def test_run_build_passes_resolved_baseline_kpis_to_stage2(
    tmp_path: Path,
    monkeypatch,
) -> None:
    baseline_payload = {"blocks": 100, "block_time_avg": 12.42, "tps": 20.0}
    baseline_path = _write_json(tmp_path / "baseline_kpis.json", baseline_payload)
    captured: dict[str, Any] = {}

    def fake_compile(**kwargs):
        artifact = SimpleNamespace(
            baseline_kpis={},
            content_hash="compiled-hash",
            to_dict=lambda: {"content_hash": "compiled-hash", "baseline_kpis": {}},
        )
        return {
            "authored_package": SimpleNamespace(to_dict=lambda: {"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=artifact, compile_report={}
            ),
            "compiled_skeleton": {"chain_profile": "evm_pow"},
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "baseline_kpis": dict(baseline_payload),
            "custom_components": tuple(),
        }

    def fake_stage2(**kwargs):
        captured["baseline_kpis"] = dict(kwargs.get("baseline_kpis") or {})
        return SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={
                "dt_kpis": {"blocks": 100, "block_time_avg": 12.0, "tps": 19.5},
                "fit_error_metrics_compared": 3,
            },
            final_package=SimpleNamespace(revision=1),
            package_revisions={1: SimpleNamespace(revision=1)},
            final_compiled_artifacts=SimpleNamespace(
                compiled_package=SimpleNamespace(
                    baseline_kpis=dict(baseline_payload),
                    content_hash="compiled-hash",
                )
            ),
            final_compiled_package=SimpleNamespace(
                baseline_kpis=dict(baseline_payload),
                content_hash="compiled-hash",
            ),
        )

    def fake_score_report(*, compiled_package, best_record, summary):
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        fake_stage2,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        fake_score_report,
    )

    run_build(
        request_text="Calibrate an Ethereum PoW mempool digital twin against BlockSim.",
        attachments=(str(baseline_path),),
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        enable_stage2_redesign=False,
        agent=FixtureAgent.from_path(FIXTURE_PATH),
    )

    assert captured["baseline_kpis"] == baseline_payload


def test_run_build_forwards_explicit_stage2_requirements_to_stage2(
    tmp_path: Path,
    monkeypatch,
) -> None:
    baseline_payload = {"blocks": 33, "tps": 9.3}
    baseline_path = _write_json(tmp_path / "baseline_kpis.json", baseline_payload)
    captured: dict[str, Any] = {}

    def fake_compile(**kwargs):
        captured["compile_runtime_requirements"] = dict(
            kwargs.get("runtime_requirements") or {}
        )
        artifact = SimpleNamespace(
            baseline_kpis=dict(baseline_payload),
            content_hash="compiled-hash",
            runtime_requirements={},
            to_dict=lambda: {
                "content_hash": "compiled-hash",
                "baseline_kpis": dict(baseline_payload),
            },
        )
        return {
            "authored_package": SimpleNamespace(to_dict=lambda: {"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=artifact, compile_report={}
            ),
            "compiled_skeleton": {"chain_profile": "evm_pow"},
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "baseline_kpis": dict(baseline_payload),
            "custom_components": tuple(),
        }

    def fake_stage2(**kwargs):
        captured["extra_requirements"] = dict(kwargs.get("extra_requirements") or {})
        return SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={
                "dt_kpis": {"blocks": 33, "tps": 9.0},
                "fit_error_metrics_compared": 2,
            },
            final_package=SimpleNamespace(revision=1),
            package_revisions={1: SimpleNamespace(revision=1)},
            final_compiled_artifacts=SimpleNamespace(
                compiled_package=SimpleNamespace(
                    baseline_kpis=dict(baseline_payload),
                    content_hash="compiled-hash",
                )
            ),
            final_compiled_package=SimpleNamespace(
                baseline_kpis=dict(baseline_payload),
                content_hash="compiled-hash",
            ),
        )

    def fake_score_report(*, compiled_package, best_record, summary):
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        fake_stage2,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        fake_score_report,
    )

    run_build(
        request_text="Calibrate an Ethereum PoW mempool digital twin against BlockSim.",
        attachments=(str(baseline_path),),
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        stage2_requirements={
            "duration_ticks": 33,
            "max_ticks": 33,
            "trace_block_count": 33,
        },
        repair_attempts=0,
        enable_stage2_redesign=False,
        agent=FixtureAgent.from_path(FIXTURE_PATH),
    )

    assert captured["compile_runtime_requirements"]["max_ticks"] == 33
    assert captured["compile_runtime_requirements"]["duration_ticks"] == 33
    assert captured["extra_requirements"]["max_ticks"] == 33
    assert captured["extra_requirements"]["duration_ticks"] == 33
    assert captured["extra_requirements"]["trace_block_count"] == 33
