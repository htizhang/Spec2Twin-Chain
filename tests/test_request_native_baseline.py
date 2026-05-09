"""Regression tests for request-native baseline-KPI plumbing.

These tests pin the fix for the Part 1 v2 Smoke 5 paradox where
`fit_error_metrics_compared=0` despite the runtime emitting all 10 canonical
KPIs: the request-native lane previously shipped `compiled_package.baseline_kpis={}`
because `run_request_native_stage1_pipeline` never loaded the baseline attachment
into the authored package. The structured lane was unaffected because
`compute_baseline_kpis(inputs)` wired the file content into metadata directly.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dt_builder_backend.packages.pipeline import (
    load_baseline_kpis_from_attachments,
    run_request_native_stage1_pipeline,
)
from tests.conftest import make_minimal_skeleton_package


def _write_baseline_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_load_baseline_kpis_from_attachments_returns_normalized_dict(
    tmp_path: Path,
) -> None:
    baseline_path = _write_baseline_json(
        tmp_path / "baseline_kpis.json",
        {
            "blocks": 100,
            "block_time_avg": 12.42,
            "tps": 20.0,
            "tx_total": 2484,
            "total_gas_used": 87_984_000,
            "uncle_count_total": 2,
            "uncle_rate": 0.02,
        },
    )
    attachments = (str(baseline_path), str(tmp_path / "unrelated.txt"))

    loaded = load_baseline_kpis_from_attachments(attachments)

    assert loaded, "baseline_kpis must not be empty when a baseline file is present"
    assert loaded["blocks"] == 100
    assert loaded["tps"] == pytest.approx(20.0)
    assert loaded["uncle_rate"] == pytest.approx(0.02)


def test_load_baseline_kpis_from_attachments_matches_kpi_heuristic(
    tmp_path: Path,
) -> None:
    kpi_path = _write_baseline_json(
        tmp_path / "ground_truth_kpis.json",
        {"blocks": 50, "block_time_avg": 15.0},
    )
    attachments = (str(kpi_path),)

    loaded = load_baseline_kpis_from_attachments(attachments)

    assert loaded == {"blocks": 50, "block_time_avg": 15.0}


def test_load_baseline_kpis_from_attachments_returns_empty_without_match(
    tmp_path: Path,
) -> None:
    other_path = _write_baseline_json(
        tmp_path / "blocksim_spec.json", {"Binterval": 12.42}
    )

    loaded = load_baseline_kpis_from_attachments((str(other_path),))

    assert loaded == {}


def test_load_baseline_kpis_from_attachments_tolerates_missing_path(
    tmp_path: Path,
) -> None:
    loaded = load_baseline_kpis_from_attachments(
        (str(tmp_path / "missing_baseline_kpis.json"),)
    )

    assert loaded == {}


def test_run_request_native_stage1_pipeline_threads_baseline_kpis(
    tmp_path: Path,
) -> None:
    """Verify the pipeline passes baseline_kpis into package_author.

    Uses lightweight doubles so we don't need a real Codex runtime: the test
    only asserts the kwargs wiring, which is the regression surface.
    """
    from types import SimpleNamespace

    from dt_builder_backend.packages import pipeline as pipeline_module

    baseline_payload = {"blocks": 7, "block_time_avg": 11.5, "tps": 0.61}
    baseline_path = _write_baseline_json(
        tmp_path / "baseline_kpis.json", baseline_payload
    )

    sentinel_design_brief_metadata = {"compiled_skeleton_contract": {}}
    fake_design_brief = SimpleNamespace(metadata=sentinel_design_brief_metadata)
    fake_intake = SimpleNamespace(
        design_brief=fake_design_brief,
        request_envelope=object(),
        evidence_pack=object(),
        problem_formulation=object(),
        evaluation_contract=object(),
    )

    def fake_intake_runner(**_kwargs):
        return fake_intake

    def fake_skeleton_contract_from_design_brief(_brief):
        return SimpleNamespace(metadata={}, chain_profile="evm_pow")

    observed_baseline_kpis: list[dict] = []

    fake_authored_package = SimpleNamespace(
        request_envelope=None,
        evidence_pack=None,
        problem_formulation=None,
        evaluation_contract=None,
        design_brief=None,
        runtime_capability_contract=None,
    )

    def fake_package_author(**kwargs):
        observed_baseline_kpis.append(dict(kwargs.get("baseline_kpis") or {}))
        return fake_authored_package

    def fake_component_synthesizer(**_kwargs):
        return tuple()

    fake_compiled_artifacts = SimpleNamespace(
        compiled_package=SimpleNamespace(baseline_kpis=baseline_payload)
    )

    def fake_compiler(_package):
        return fake_compiled_artifacts

    class FakeRuntime:
        worker_name = "test-worker"
        bundle_paths = ()
        bundle_manifest_path = None
        client = object()
        runtime_root = None

    # Patch the late-bound helper the pipeline looks up via attribute on the
    # compiler import. It's fine to monkeypatch via the module namespace.
    original = (
        pipeline_module.authored_package_from_request_intake
    )  # keep referenced to avoid lint on unused import
    assert original is not None

    # The pipeline looks up skeleton_contract_from_design_brief lazily; patch it
    # through sys.modules so the local import inside the function resolves.
    import dt_builder_backend.packages.compiler as compiler_module

    monkey = compiler_module.skeleton_contract_from_design_brief
    compiler_module.skeleton_contract_from_design_brief = (
        fake_skeleton_contract_from_design_brief
    )
    try:
        pipeline_module.run_request_native_stage1_pipeline(
            request_text="calibrate blocksim",
            attachments=(str(baseline_path),),
            manifest_path=None,
            worker_runtime=FakeRuntime(),
            intake_runner=fake_intake_runner,
            component_synthesizer=fake_component_synthesizer,
            package_author=fake_package_author,
            compiler=fake_compiler,
        )
    finally:
        compiler_module.skeleton_contract_from_design_brief = monkey

    assert len(observed_baseline_kpis) == 2, (
        "package_author should be invoked twice (provisional + final)"
    )
    for kwargs_baseline in observed_baseline_kpis:
        assert kwargs_baseline == baseline_payload, (
            "baseline_kpis must be threaded from attachments into package_author "
            f"(saw {kwargs_baseline!r})"
        )


def test_run_request_native_stage1_pipeline_threads_discovery_requirements_to_stage0() -> (
    None
):
    from types import SimpleNamespace

    captured: dict[str, dict] = {}
    fake_intake = SimpleNamespace(
        design_brief=SimpleNamespace(metadata={"compiled_skeleton_contract": {}}),
        request_envelope=object(),
        evidence_pack=object(),
        problem_formulation=object(),
        evaluation_contract=object(),
    )

    def fake_intake_runner(**kwargs):
        captured["benchmark_metadata"] = dict(kwargs.get("benchmark_metadata") or {})
        return fake_intake

    def fake_skeleton_contract_from_design_brief(_brief):
        return SimpleNamespace(metadata={}, chain_profile="evm_pow")

    fake_authored_package = SimpleNamespace(
        request_envelope=None,
        evidence_pack=None,
        problem_formulation=None,
        evaluation_contract=None,
        design_brief=None,
        runtime_capability_contract=None,
    )

    class FakeRuntime:
        worker_name = "test-worker"
        bundle_paths = ()
        bundle_manifest_path = None
        client = object()
        runtime_root = None

    import dt_builder_backend.packages.compiler as compiler_module

    original = compiler_module.skeleton_contract_from_design_brief
    compiler_module.skeleton_contract_from_design_brief = (
        fake_skeleton_contract_from_design_brief
    )
    try:
        run_request_native_stage1_pipeline(
            request_text="sender inclusion policy",
            attachments=(),
            manifest_path=None,
            worker_runtime=FakeRuntime(),
            requirements={
                "parameter_surface_discovery_enabled": True,
                "discovery_mode": "suggest",
                "enabled_capabilities": ["inclusion_policy"],
                "scoring_intent": {
                    "primary_progress_metric": "inclusion_prob_final"
                },
            },
            benchmark_metadata={"paper_experiment": "part2"},
            intake_runner=fake_intake_runner,
            component_synthesizer=lambda **_kwargs: tuple(),
            package_author=lambda **_kwargs: fake_authored_package,
            compiler=lambda _package: SimpleNamespace(compiled_package=object()),
        )
    finally:
        compiler_module.skeleton_contract_from_design_brief = original

    assert captured["benchmark_metadata"]["paper_experiment"] == "part2"
    assert captured["benchmark_metadata"]["parameter_surface_discovery_enabled"] is True
    assert captured["benchmark_metadata"]["discovery_mode"] == "suggest"
    assert captured["benchmark_metadata"]["enabled_capabilities"] == [
        "inclusion_policy"
    ]
    assert captured["benchmark_metadata"]["scoring_intent"][
        "primary_progress_metric"
    ] == "inclusion_prob_final"


def test_run_request_native_stage1_pipeline_keeps_discovery_report_out_of_stage2_requirements() -> (
    None
):
    from types import SimpleNamespace

    captured: dict[str, dict] = {}
    discovery_report = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "audit",
        "selected_keys": [],
        "suggested_canonical_bounds": {},
        "selected_for_guidance_bounds": {},
        "package_scoped_candidates": {},
        "candidate_records": [],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 0, "package_scoped": 0},
        "warnings": [],
        "provenance_summary": {},
    }
    fake_intake = SimpleNamespace(
        design_brief=SimpleNamespace(metadata={"compiled_skeleton_contract": {}}),
        request_envelope=object(),
        evidence_pack=object(),
        problem_formulation=object(),
        evaluation_contract=object(),
    )

    def fake_skeleton_contract_from_design_brief(_brief):
        return SimpleNamespace(metadata={}, chain_profile="evm_pow")

    fake_authored_package = SimpleNamespace(
        request_envelope=None,
        evidence_pack=None,
        problem_formulation=None,
        evaluation_contract=None,
        design_brief=None,
        runtime_capability_contract=None,
    )

    def fake_package_author(**kwargs):
        captured["package_author_requirements"] = dict(kwargs["requirements"])
        return fake_authored_package

    class FakeRuntime:
        worker_name = "test-worker"
        bundle_paths = ()
        bundle_manifest_path = None
        client = object()
        runtime_root = None

    import dt_builder_backend.packages.compiler as compiler_module

    original = compiler_module.skeleton_contract_from_design_brief
    compiler_module.skeleton_contract_from_design_brief = (
        fake_skeleton_contract_from_design_brief
    )
    try:
        run_request_native_stage1_pipeline(
            request_text="sender inclusion policy",
            attachments=(),
            manifest_path=None,
            worker_runtime=FakeRuntime(),
            requirements={
                "parameter_surface_discovery_enabled": True,
                "discovery_mode": "audit",
                "parameter_surface_discovery_report": discovery_report,
                "max_ticks": 33,
            },
            intake_runner=lambda **_kwargs: fake_intake,
            component_synthesizer=lambda **_kwargs: tuple(),
            package_author=fake_package_author,
            compiler=lambda _package: SimpleNamespace(
                compiled_package=SimpleNamespace(
                    runtime_requirements={
                        "request_native": True,
                        "parameter_surface_discovery_report": discovery_report,
                    }
                )
            ),
        )
    finally:
        compiler_module.skeleton_contract_from_design_brief = original

    assert (
        "parameter_surface_discovery_report"
        not in captured["package_author_requirements"]
    )
    assert (
        "parameter_surface_discovery_enabled"
        not in captured["package_author_requirements"]
    )
    assert "discovery_mode" not in captured["package_author_requirements"]
    assert captured["package_author_requirements"]["max_ticks"] == 33


def test_run_request_native_stage1_pipeline_threads_duration_metadata(
    tmp_path: Path,
) -> None:
    """Request-native Stage 1 must not leave runtime duration only in prose.

    Part 1 learned this the hard way: if ``requirements['max_ticks']`` reaches
    Stage 2 but the authored request envelope / skeleton still say the compiler
    default of 100 ticks, the artifact pack is internally inconsistent and
    future consumers can silently re-run the wrong window.
    """
    from types import SimpleNamespace

    from dt_builder_backend.builder.stage0 import IntakeArtifacts
    from dt_builder_backend.packages import pipeline as pipeline_module

    package = make_minimal_skeleton_package(reference_family="evm_pow")
    fake_intake = IntakeArtifacts(
        request_envelope=package.request_envelope,
        evidence_pack=package.evidence_pack,
        problem_formulation=package.problem_formulation,
        evaluation_contract=package.evaluation_contract,
        design_brief=package.design_brief,
    )
    observed: list[tuple[dict, dict, dict]] = []

    fake_authored_package = SimpleNamespace(
        request_envelope=None,
        evidence_pack=None,
        problem_formulation=None,
        evaluation_contract=None,
        design_brief=None,
        runtime_capability_contract=None,
    )

    def fake_package_author(**kwargs):
        observed.append(
            (
                dict(kwargs["skeleton_contract"].metadata),
                dict(kwargs["request_envelope"].metadata),
                dict(kwargs["requirements"]),
            )
        )
        return fake_authored_package

    def fake_compiler(_package):
        return SimpleNamespace(compiled_package=SimpleNamespace(baseline_kpis={}))

    class FakeRuntime:
        worker_name = "test-worker"
        bundle_paths = ()
        bundle_manifest_path = None
        client = object()
        runtime_root = str(tmp_path)

    result = pipeline_module.run_request_native_stage1_pipeline(
        request_text="calibrate the attached 33-block BlockSim trace",
        attachments=(),
        manifest_path=None,
        worker_runtime=FakeRuntime(),
        requirements={"max_ticks": 33},
        enable_custom_runtime=False,
        intake_runner=lambda **_kwargs: fake_intake,
        package_author=fake_package_author,
        compiler=fake_compiler,
    )

    assert result.skeleton_contract.metadata["duration_ticks"] == 33
    assert observed, "package_author should receive the hydrated metadata"
    for skeleton_metadata, request_metadata, requirements in observed:
        assert skeleton_metadata["duration_ticks"] == 33
        assert request_metadata["duration_ticks"] == 33
        assert request_metadata["max_ticks"] == 33
        assert requirements["max_ticks"] == 33


def test_run_request_native_stage1_pipeline_hydrates_missing_evaluation_targets(
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace

    from dt_builder_backend.builder.stage0 import IntakeArtifacts
    from dt_builder_backend.packages import pipeline as pipeline_module
    from dt_builder_backend.packages.contracts import DesignBrief, EvaluationContract

    baseline = {"blocks": 33, "tx_total": 4534.0, "uncle_rate": 0.2727}
    package = make_minimal_skeleton_package(reference_family="evm_pow")
    design_brief = DesignBrief(
        artifact_kind="design_brief",
        lineage_id="part1-targets",
        chain_profile="evm_pow",
        enabled_modules=("consensus", "execution", "mempool", "telemetry"),
        objectives={"blocksim_fit_error": 1.0},
        component_overrides={
            "telemetry": {
                "component": "telemetry",
                "fixed_context": {
                    "baseline_kpis": baseline,
                    "target_kpis": sorted(baseline.keys()),
                },
            }
        },
        scoring_intent={
            "objectives": {
                "blocksim_fit_error": {
                    "name": "blocksim_fit_error",
                    "metric": "blocksim_fit_error",
                    "expression": "raw.blocksim_fit_error",
                    "weight": 1.0,
                    "direction": "min",
                    "target": "blocksim_fit_error",
                }
            },
            "primary_progress_metric": "blocksim_fit_error",
            "targets": {},
        },
    )
    empty_evaluation = EvaluationContract(
        artifact_kind="evaluation_contract",
        lineage_id="part1-targets",
        objectives={
            "blocksim_fit_error": {
                "name": "blocksim_fit_error",
                "metric": "blocksim_fit_error",
                "expression": "raw.blocksim_fit_error",
                "weight": 1.0,
                "direction": "min",
                "target": "blocksim_fit_error",
            }
        },
        primary_progress_metric="blocksim_fit_error",
        targets={},
    )
    fake_intake = IntakeArtifacts(
        request_envelope=package.request_envelope,
        evidence_pack=package.evidence_pack,
        problem_formulation=package.problem_formulation,
        evaluation_contract=empty_evaluation,
        design_brief=design_brief,
    )
    observed_targets: list[dict] = []
    fake_authored_package = SimpleNamespace(
        request_envelope=None,
        evidence_pack=None,
        problem_formulation=None,
        evaluation_contract=None,
        design_brief=None,
        runtime_capability_contract=None,
    )

    def fake_package_author(**kwargs):
        observed_targets.append(dict(kwargs["evaluation_contract"].targets))
        return fake_authored_package

    def fake_compiler(_package):
        return SimpleNamespace(compiled_package=SimpleNamespace(baseline_kpis=baseline))

    class FakeRuntime:
        worker_name = "test-worker"
        bundle_paths = ()
        bundle_manifest_path = None
        client = object()
        runtime_root = str(tmp_path)

    result = pipeline_module.run_request_native_stage1_pipeline(
        request_text="calibrate blocksim",
        attachments=(),
        manifest_path=None,
        worker_runtime=FakeRuntime(),
        requirements={"evaluation_targets": {"kpi_values": baseline}},
        baseline_kpis=baseline,
        enable_custom_runtime=False,
        intake_runner=lambda **_kwargs: fake_intake,
        package_author=fake_package_author,
        compiler=fake_compiler,
    )

    assert observed_targets == [baseline, baseline]
    assert result.intake.evaluation_contract.targets == baseline


def test_evaluation_contract_uses_telemetry_baseline_targets_when_scoring_targets_missing() -> None:
    """Part 1 request-native input preserves baseline KPIs as telemetry fixed
    context. If a live worker omits ``scoring_intent.targets``, Stage 1 should
    still materialize those target values in the EvaluationContract for
    auditability."""
    from dt_builder_backend.packages.contracts import DesignBrief
    from dt_builder_backend.packages.evaluation import evaluation_contract_from_design_brief

    baseline = {"blocks": 33, "tx_total": 4534.0, "uncle_rate": 0.2727}
    design_brief = DesignBrief(
        artifact_kind="design_brief",
        lineage_id="part1-targets",
        chain_profile="evm_pow",
        enabled_modules=("consensus", "execution", "mempool", "telemetry"),
        objectives={"blocksim_fit_error": 1.0},
        component_overrides={
            "telemetry": {
                "component": "telemetry",
                "fixed_context": {
                    "baseline_kpis": baseline,
                    "target_kpis": sorted(baseline.keys()),
                },
            }
        },
        scoring_intent={
            "objectives": {
                "blocksim_fit_error": {
                    "name": "blocksim_fit_error",
                    "metric": "blocksim_fit_error",
                    "expression": "raw.blocksim_fit_error",
                    "weight": 1.0,
                    "direction": "min",
                    "target": "blocksim_fit_error",
                }
            },
            "primary_progress_metric": "blocksim_fit_error",
            "targets": {},
        },
    )

    contract = evaluation_contract_from_design_brief(
        design_brief,
        compatibility_lane=False,
    )

    assert contract.targets == baseline
