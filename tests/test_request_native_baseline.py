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
)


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
