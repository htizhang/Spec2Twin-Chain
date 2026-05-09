from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import dt_builder_research.cli as cli_module
from dt_builder_backend.methodology.parameter_surface import stable_discovery_hash
from dt_builder_backend.packages.compiler import (
    build_score_report,
    compile_skeleton_package,
)
from dt_builder_backend.packages.contracts import CustomComponentArtifact
from dt_builder_research.cli import _run_build, _run_inspect, create_parser
from dt_builder_research.contracts import RunManifest
from dt_builder_research.run_ledger import RunLedger, utc_now_iso

from tests.conftest import make_minimal_skeleton_package


def _without_compile_cache(payload: dict[str, object]) -> dict[str, object]:
    normalized = json.loads(json.dumps(payload))
    metadata = dict(normalized.get("metadata", {}) or {})
    metadata.pop("compile_cache", None)
    normalized["metadata"] = metadata
    normalized.pop("content_hash", None)
    return normalized


def _without_report_volatiles(payload: dict[str, object]) -> dict[str, object]:
    normalized = json.loads(json.dumps(payload))
    normalized.pop("compile_cache", None)
    normalized.pop("created_at_utc", None)
    normalized.pop("compiled_at_utc", None)
    normalized.pop("content_hash", None)
    return normalized


def _discovery_report(*, mode: str) -> dict[str, object]:
    report: dict[str, object] = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": mode,
        "selected_keys": ["block_interval_sec"] if mode != "off" else [],
        "suggested_canonical_bounds": (
            {"block_interval_sec": [8.0, 20.0]} if mode != "off" else {}
        ),
        "selected_for_guidance_bounds": {},
        "package_scoped_candidates": {},
        "candidate_records": (
            [
                {
                    "raw_key": "block_interval_sec",
                    "effective_key": "block_interval_sec",
                    "source": "registry",
                    "classification": "canonical_registry",
                    "objective_links": ["fit"],
                    "runtime_metric_links": ["block_time_avg"],
                    "guardrail_links": [],
                    "owner_component": "consensus",
                }
            ]
            if mode != "off"
            else []
        ),
        "rejected_candidates": [],
        "selected_counts": {"canonical": 1 if mode != "off" else 0, "package_scoped": 0},
        "warnings": [],
        "provenance_summary": {},
    }
    report["content_hash"] = stable_discovery_hash(report)
    return report


def test_compile_cache_hits_and_clear_uses_deterministic_key(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("DT_BUILDER_ENABLE_COMPILE_CACHE", "1")
    monkeypatch.setenv("DT_BUILDER_COMPILE_CACHE_DIR", str(tmp_path / "compile-cache"))
    monkeypatch.delenv("DT_BUILDER_CLEAR_COMPILE_CACHE", raising=False)

    package = make_minimal_skeleton_package()

    first = compile_skeleton_package(package)
    second = compile_skeleton_package(package)

    assert first.compile_report["compile_cache"]["enabled"] is True
    assert first.compile_report["compile_cache"]["hit"] is False
    assert second.compile_report["compile_cache"]["hit"] is True
    assert (
        first.compile_report["compile_cache"]["cache_key"]
        == second.compile_report["compile_cache"]["cache_key"]
    )
    assert _without_compile_cache(
        first.compiled_package.to_dict()
    ) == _without_compile_cache(second.compiled_package.to_dict())

    monkeypatch.setenv("DT_BUILDER_CLEAR_COMPILE_CACHE", "1")
    third = compile_skeleton_package(package)

    assert third.compile_report["compile_cache"]["enabled"] is True
    assert third.compile_report["compile_cache"]["hit"] is False
    assert (
        third.compile_report["compile_cache"]["cache_key"]
        == first.compile_report["compile_cache"]["cache_key"]
    )


def test_compile_cache_key_changes_for_catalog_version_and_custom_components(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("DT_BUILDER_ENABLE_COMPILE_CACHE", "1")
    monkeypatch.setenv("DT_BUILDER_COMPILE_CACHE_DIR", str(tmp_path / "compile-cache"))
    monkeypatch.delenv("DT_BUILDER_CLEAR_COMPILE_CACHE", raising=False)

    base_package = make_minimal_skeleton_package()
    base_artifacts = compile_skeleton_package(base_package)

    catalog_changed = replace(
        base_package,
        metadata={**base_package.metadata, "catalog_version": "2026-04-22"},
    )
    catalog_artifacts = compile_skeleton_package(catalog_changed)

    component_a = CustomComponentArtifact(
        artifact_kind="custom_component_artifact",
        lineage_id="test-lineage",
        revision=1,
        name="overlay_component",
        source_code="def run(state, *, rng=None, profile=None, **kwargs):\n    return state\n",
        component_spec={"name": "overlay_component", "mode": "overlay"},
        validation_report={"valid": True},
        verifier_verdict={"verdict": "PASS"},
        metadata={},
    )
    component_b = replace(
        component_a,
        source_code=(
            "def run(state, *, rng=None, profile=None, **kwargs):\n"
            "    state = dict(state)\n"
            "    state['overlay'] = True\n"
            "    return state\n"
        ),
    )
    component_package = make_minimal_skeleton_package(custom_components=(component_b,))
    component_artifacts = compile_skeleton_package(component_package)

    assert (
        base_artifacts.compile_report["compile_cache"]["cache_key"]
        != catalog_artifacts.compile_report["compile_cache"]["cache_key"]
    )
    assert (
        base_artifacts.compile_report["compile_cache"]["cache_key"]
        != component_artifacts.compile_report["compile_cache"]["cache_key"]
    )
    assert catalog_artifacts.compile_report["compile_cache"]["hit"] is False
    assert component_artifacts.compile_report["compile_cache"]["hit"] is False


def test_discovery_off_is_compile_cache_and_report_invariant(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("DT_BUILDER_ENABLE_COMPILE_CACHE", "1")
    monkeypatch.setenv("DT_BUILDER_COMPILE_CACHE_DIR", str(tmp_path / "compile-cache"))
    monkeypatch.delenv("DT_BUILDER_CLEAR_COMPILE_CACHE", raising=False)

    base_package = make_minimal_skeleton_package()
    off_report = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "off",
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
    explicit_off_package = replace(
        base_package,
        metadata={
            **dict(base_package.metadata),
            "discovery_mode": "off",
            "parameter_surface_discovery_enabled": False,
            "parameter_surface_discovery_hash": "off-mode-hash",
            "consumed_parameter_surface_discovery_hash": "off-mode-consumed-hash",
            "parameter_surface_discovery_warnings": ["off-mode-diagnostic"],
            "parameter_surface_discovery_report": off_report,
            "stage1_requirements": {
                "discovery_mode": "off",
                "parameter_surface_discovery_enabled": False,
                "parameter_surface_discovery_hash": "off-mode-hash",
                "consumed_parameter_surface_discovery_hash": (
                    "off-mode-consumed-hash"
                ),
                "parameter_surface_discovery_warnings": ["off-mode-diagnostic"],
            },
        },
    )

    base_artifacts = compile_skeleton_package(base_package)
    explicit_off_artifacts = compile_skeleton_package(explicit_off_package)

    assert (
        "parameter_surface_discovery_report"
        not in explicit_off_artifacts.compile_report
    )
    assert (
        "parameter_surface_discovery_report"
        not in explicit_off_artifacts.compiled_package.metadata
    )
    assert (
        base_artifacts.compile_report["compile_cache"]["cache_key"]
        == explicit_off_artifacts.compile_report["compile_cache"]["cache_key"]
    )
    assert explicit_off_artifacts.compile_report["compile_cache"]["hit"] is True
    assert _without_report_volatiles(
        base_artifacts.compile_report
    ) == _without_report_volatiles(explicit_off_artifacts.compile_report)


def test_discovery_audit_uses_distinct_compile_cache_key_from_off(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("DT_BUILDER_ENABLE_COMPILE_CACHE", "1")
    monkeypatch.setenv("DT_BUILDER_COMPILE_CACHE_DIR", str(tmp_path / "compile-cache"))
    monkeypatch.delenv("DT_BUILDER_CLEAR_COMPILE_CACHE", raising=False)

    base_package = make_minimal_skeleton_package()
    off_package = replace(
        base_package,
        metadata={
            **dict(base_package.metadata),
            "discovery_mode": "off",
            "parameter_surface_discovery_report": _discovery_report(mode="off"),
            "stage1_requirements": {"discovery_mode": "off"},
        },
    )
    audit_package = replace(
        base_package,
        metadata={
            **dict(base_package.metadata),
            "discovery_mode": "audit",
            "parameter_surface_discovery_report": _discovery_report(mode="audit"),
            "stage1_requirements": {"discovery_mode": "audit"},
        },
    )

    off_artifacts = compile_skeleton_package(off_package)
    audit_artifacts = compile_skeleton_package(audit_package)

    assert "parameter_surface_discovery_report" not in off_artifacts.compile_report
    assert "parameter_surface_discovery_report" in audit_artifacts.compile_report
    assert (
        off_artifacts.compile_report["compile_cache"]["cache_key"]
        != audit_artifacts.compile_report["compile_cache"]["cache_key"]
    )
    assert audit_artifacts.compile_report["compile_cache"]["hit"] is False


def test_compile_cache_reporting_surfaces_include_run_manifest_and_inspect_output(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setenv("DT_BUILDER_ENABLE_COMPILE_CACHE", "1")
    monkeypatch.setenv("DT_BUILDER_COMPILE_CACHE_DIR", str(tmp_path / "compile-cache"))
    package = make_minimal_skeleton_package()

    compile_skeleton_package(package)
    cached = compile_skeleton_package(package)
    report = build_score_report(
        compiled_package=cached.compiled_package,
        best_record=None,
        summary={},
    )

    assert report["compile_cache"]["hit"] is True

    ledger = RunLedger(tmp_path / "run")
    ledger.init_manifest(
        RunManifest(
            run_id="run-1",
            run_dir=str(ledger.run_dir),
            created_at_utc=utc_now_iso(),
            status="completed",
            model="gpt-5.4",
            enable_custom_runtime=False,
            seed=0,
            candidate_budget=1,
            stage2_max_iterations=1,
            repair_attempts=0,
            request_text="Design a Bitcoin twin",
        )
    )
    ledger.record_compile_cache(report["compile_cache"])
    ledger.save_deliverables_manifest(
        {"score_report": "deliverables/score_report.json"}
    )

    args = create_parser().parse_args(["inspect-run", str(ledger.run_dir)])
    assert _run_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["compile_cache"]["hit"] is True
    assert payload["compile_cache"]["cache_key"] == report["compile_cache"]["cache_key"]


def test_run_build_exports_compile_cache_flags_to_environment(monkeypatch) -> None:
    observed: dict[str, str | None] = {}

    class _DummyResult:
        def to_dict(self) -> dict[str, object]:
            return {"status": "ok"}

    def _fake_run_build(**kwargs):
        observed["enable"] = os.environ.get("DT_BUILDER_ENABLE_COMPILE_CACHE")
        observed["clear"] = os.environ.get("DT_BUILDER_CLEAR_COMPILE_CACHE")
        return _DummyResult()

    monkeypatch.setattr(cli_module, "run_build", _fake_run_build)
    monkeypatch.delenv("DT_BUILDER_ENABLE_COMPILE_CACHE", raising=False)
    monkeypatch.delenv("DT_BUILDER_CLEAR_COMPILE_CACHE", raising=False)

    args = create_parser().parse_args(
        [
            "build",
            "--request",
            "Design a twin",
            "--enable-compile-cache",
            "--clear-compile-cache",
        ]
    )

    assert _run_build(args) == 0
    assert observed["enable"] == "1"
    assert observed["clear"] == "1"
    assert "DT_BUILDER_ENABLE_COMPILE_CACHE" not in os.environ
    assert "DT_BUILDER_CLEAR_COMPILE_CACHE" not in os.environ


def test_save_deliverables_manifest_promotes_compile_cache_metadata(
    tmp_path: Path,
) -> None:
    ledger = RunLedger(tmp_path / "run")
    ledger.init_manifest(
        RunManifest(
            run_id="run-1",
            run_dir=str(ledger.run_dir),
            created_at_utc=utc_now_iso(),
            status="completed",
            model="gpt-5.4",
            enable_custom_runtime=False,
            seed=0,
            candidate_budget=1,
            stage2_max_iterations=1,
            repair_attempts=0,
            request_text="Design a Bitcoin twin",
        )
    )
    compile_report_path = ledger.deliverables_dir / "compile_report.json"
    compile_report_path.write_text(
        json.dumps(
            {
                "compile_cache": {
                    "enabled": True,
                    "hit": False,
                    "cache_key": "cache-key",
                }
            }
        ),
        encoding="utf-8",
    )

    ledger.save_deliverables_manifest({"compile_report": str(compile_report_path)})

    payload = json.loads(ledger.run_manifest_path.read_text(encoding="utf-8"))
    assert payload["metadata"]["compile_cache"]["cache_key"] == "cache-key"
