from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.interfaces import WorkerRequest
from dt_builder_backend.packages.parameter_admission import build_parameter_admission_result
from dt_builder_backend.packages.components import compile_component_spec_from_source
from dt_builder_backend.packages.authoring_contracts import resolve_component_authoring_contract
from dt_builder_backend.runtime.custom_components.validator import validate_component_handler_code
from paper_experiments.scripts.run_part2_mev_12s import run_part2_mev_12s


_MASTER_LIVE_ENV = "DT_ENGINE_RUN_REAL_LLM_TESTS"
_LIVE_BENCHMARK_ENV = "DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS"
_PHASE6_LIVE_ENV = "DT_ENGINE_RUN_PHASE6_MEV_LIVE_TESTS"
_MEV_PROBE_SOURCE = (
    "def run(state, *, rng=None, profile=None, **_):\n"
    "    state.runtime['mev_probe_signal'] = 1.0\n"
    "    return state\n"
)
_MEV_PROBE_SOURCE_PATTERN = (
    r"^def run\(state, \*, rng=None, profile=None, \*\*_\):\n"
    r"    state\.runtime\['mev_probe_signal'\] = 1\.0\n"
    r"    return state\n?$"
)


def _live_enabled() -> bool:
    return (
        os.getenv(_MASTER_LIVE_ENV) == "1"
        and os.getenv(_LIVE_BENCHMARK_ENV) == "1"
        and os.getenv(_PHASE6_LIVE_ENV) == "1"
    )


def _runtime_or_skip():
    try:
        return create_worker_runtime("codex")
    except Exception as exc:  # pragma: no cover - live env dependent
        pytest.skip(str(exc))


def _invoke(runtime, *, prompt: str, output_schema: dict[str, object], task_kind: str):
    try:
        response = runtime.client.invoke(
            WorkerRequest(
                worker=runtime.worker_name,
                prompt=prompt,
                task_id=f"phase6_live_{uuid4().hex}",
                cwd=str(Path.cwd()),
                timeout_seconds=240,
                bundle_paths=runtime.bundle_paths,
                bundle_manifest_path=runtime.bundle_manifest_path,
                task_kind=task_kind,
                output_schema=output_schema,
                require_session_id_on_success=True,
            )
        )
    except Exception as exc:  # pragma: no cover - live env dependent
        message = str(exc).lower()
        if any(token in message for token in ("auth", "api key", "unauthorized", "quota", "billing")):
            pytest.skip(str(exc))
        raise
    assert response.success is True
    return json.loads(response.text)


def _request_text() -> str:
    return Path("paper_experiments/config/part2_mev/request_mev_12s.md").read_text(
        encoding="utf-8"
    )


def _artifact_root() -> Path:
    root = Path("paper_experiments/results/phase6_live")
    root.mkdir(parents=True, exist_ok=True)
    return root


@pytest.mark.skipif(not _live_enabled(), reason="Phase 6 live MEV tests require all live env gates")
def test_live_codex_mev_policy_architecture_is_gated() -> None:
    runtime = _runtime_or_skip()
    payload = _invoke(
        runtime,
        prompt=(
            _request_text()
            + "\n\nReturn one JSON object with fields: summary, policy_family, parameter_keys."
            + "\nPrefer canonical keys such as mev_search_budget_ms, mev_candidate_bundle_limit, "
            + "mev_latency_penalty_weight, mev_conflict_penalty."
        ),
        output_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "policy_family": {"type": "string"},
                "parameter_keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
            },
            "required": ["summary", "policy_family", "parameter_keys"],
            "additionalProperties": False,
        },
        task_kind="phase6_mev_policy_architecture",
    )

    assert payload["summary"].strip()
    assert payload["policy_family"].strip()
    assert payload["parameter_keys"]


@pytest.mark.skipif(not _live_enabled(), reason="Phase 6 live MEV tests require all live env gates")
def test_live_codex_parameter_surface_admission_is_gated() -> None:
    runtime = _runtime_or_skip()
    payload = _invoke(
        runtime,
        prompt=(
            "Return one JSON object with a canonical MEV/PBS parameter surface for the "
            "validator-side 12-second slot problem. Use keys from: "
            "mev_search_budget_ms, mev_candidate_bundle_limit, mev_latency_penalty_weight, mev_conflict_penalty."
        ),
        output_schema={
            "type": "object",
            "properties": {
                "parameter_bounds": {
                    "type": "object",
                    "additionalProperties": {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 2,
                        "maxItems": 2,
                    },
                }
            },
            "required": ["parameter_bounds"],
            "additionalProperties": False,
        },
        task_kind="phase6_mev_parameter_surface",
    )
    raw_bounds = dict(payload["parameter_bounds"])
    canonical_bounds = {
        str(key): (float(bounds[0]), float(bounds[1]))
        for key, bounds in raw_bounds.items()
    }
    admission = build_parameter_admission_result(
        raw_requested_parameter_bounds=raw_bounds,
        canonical_parameter_bounds=canonical_bounds,
        component_manifests=(),
        mode="audit",
        enable_custom_runtime=False,
    )

    assert admission.records


@pytest.mark.skipif(not _live_enabled(), reason="Phase 6 live MEV tests require all live env gates")
def test_live_codex_mev_component_compile_smoke_is_gated() -> None:
    runtime = _runtime_or_skip()
    contract = resolve_component_authoring_contract(
        intent={
            "name": "mev_probe",
            "mode": "overlay",
            "insert_after": "mempool",
            "safe_fallback": "return_zero_signal",
        }
    )
    payload = _invoke(
        runtime,
        prompt=(
            "Author a tiny bounded overlay component for a MEV/PBS probe. "
            "Return source_code as raw Python only, with no Markdown fences and no "
            "explanatory prose in source_code. Copy this source_code exactly; do "
            "not add helper functions, state/profile reads, classes, imports, or "
            "extra keys:\n\n"
            f"{_MEV_PROBE_SOURCE}"
        ),
        output_schema={
            "type": "object",
            "properties": {
                "description": {"type": "string"},
                "source_code": {
                    "type": "string",
                    "pattern": _MEV_PROBE_SOURCE_PATTERN,
                    "maxLength": len(_MEV_PROBE_SOURCE) + 1,
                },
            },
            "required": ["description", "source_code"],
            "additionalProperties": False,
        },
        task_kind="component_generation",
    )

    spec = compile_component_spec_from_source(
        intent={"name": "mev_probe", "mode": "overlay", "insert_after": "mempool"},
        source_code=payload["source_code"],
        authoring_contract=contract,
        generation_payload=payload,
    )
    outcome = validate_component_handler_code(
        "mev_probe",
        payload["source_code"],
        component_spec=spec,
    )

    assert outcome.report.valid is True, (
        outcome.report.errors,
        payload["source_code"],
    )


@pytest.mark.skipif(not _live_enabled(), reason="Phase 6 live MEV tests require all live env gates")
def test_live_codex_short_stage2_mev_smoke_is_gated(tmp_path) -> None:
    runtime = _runtime_or_skip()
    architecture = _invoke(
        runtime,
        prompt=(
            _request_text()
            + "\n\nReturn one JSON object with fields: summary, policy_family, parameter_keys."
        ),
        output_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "policy_family": {"type": "string"},
                "parameter_keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
            },
            "required": ["summary", "policy_family", "parameter_keys"],
            "additionalProperties": False,
        },
        task_kind="phase6_mev_policy_architecture",
    )
    payload = _invoke(
        runtime,
        prompt=(
            "Return one JSON object with fields search_budget_ms and candidate_bundle_limit "
            "for a short deterministic MEV/PBS replay."
        ),
        output_schema={
            "type": "object",
            "properties": {
                "search_budget_ms": {"type": "number"},
                "candidate_bundle_limit": {"type": "number"},
            },
            "required": ["search_budget_ms", "candidate_bundle_limit"],
            "additionalProperties": False,
        },
        task_kind="phase6_mev_short_stage2",
    )
    parameter_admission = build_parameter_admission_result(
        raw_requested_parameter_bounds={
            "mev_search_budget_ms": [100.0, float(payload["search_budget_ms"])],
            "mev_candidate_bundle_limit": [1.0, float(payload["candidate_bundle_limit"])],
        },
        canonical_parameter_bounds={
            "mev_search_budget_ms": (100.0, float(payload["search_budget_ms"])),
            "mev_candidate_bundle_limit": (1.0, float(payload["candidate_bundle_limit"])),
        },
        component_manifests=(),
        mode="audit",
        enable_custom_runtime=False,
    )
    contract = resolve_component_authoring_contract(
        intent={
            "name": "mev_probe",
            "mode": "overlay",
            "insert_after": "mempool",
            "safe_fallback": "return_zero_signal",
        }
    )
    component_payload = {
        "description": "Bounded MEV probe overlay",
        "source_code": (
            "def run(state, *, rng=None, profile=None, **_):\n"
            "    state.runtime['mev_probe_signal'] = 1.0\n"
            "    return state\n"
        ),
    }
    verifier_payload = _invoke(
        runtime,
        prompt=(
            "Review this bounded overlay component for a MEV/PBS probe. "
            "Return PASS if it defines exactly one run function, writes only the prefixed key "
            "`mev_probe_signal`, returns state, and uses no imports, filesystem, subprocess, or network access.\n\n"
            + component_payload["source_code"]
        ),
        output_schema={
            "type": "object",
            "properties": {
                "verdict": {"type": "string"},
                "confidence": {"type": ["number", "string"]},
                "required_fixes": {"type": "array", "items": {"type": ["string", "object"]}},
                "strengths": {"type": "array", "items": {"type": "string"}},
                "metadata": {"type": "object"},
            },
            "required": ["verdict", "required_fixes"],
            "additionalProperties": False,
        },
        task_kind="component_verification",
    )
    spec = compile_component_spec_from_source(
        intent={"name": "mev_probe", "mode": "overlay", "insert_after": "mempool"},
        source_code=component_payload["source_code"],
        authoring_contract=contract,
        generation_payload=component_payload,
    )
    validation = validate_component_handler_code(
        "mev_probe",
        component_payload["source_code"],
        component_spec=spec,
        verifier_verdict=verifier_payload,
    )
    assert validation.report.valid is True

    manifest = run_part2_mev_12s(
        output_dir=tmp_path,
        search_budget_ms=int(payload["search_budget_ms"]),
        candidate_bundle_limit=int(payload["candidate_bundle_limit"]),
    )

    artifact_root = _artifact_root()
    (artifact_root / "live_metadata.json").write_text(
        json.dumps(
            {
                "worker": runtime.worker_name,
                "runtime_root": str(getattr(runtime, "runtime_root", "")),
                "bundle_manifest_path": str(getattr(runtime, "bundle_manifest_path", "")),
                "model_contract": "gpt-5.4",
                "attempt_count": 1,
                "elapsed_seconds": None,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (artifact_root / "live_architecture.json").write_text(
        json.dumps(architecture, indent=2), encoding="utf-8"
    )
    (artifact_root / "parameter_admission_report.json").write_text(
        json.dumps(parameter_admission.to_dict(), indent=2), encoding="utf-8"
    )
    (artifact_root / "component_verifier_verdict.json").write_text(
        json.dumps(verifier_payload, indent=2), encoding="utf-8"
    )
    (artifact_root / "component_validation_report.json").write_text(
        json.dumps(
            {
                "valid": validation.report.valid,
                "errors": list(validation.report.errors),
                "warnings": list(validation.report.warnings),
                "dynamic_checks": dict(validation.report.dynamic_checks),
                "static_checks": dict(validation.report.static_checks),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    shutil.copy2(manifest["score_report"], artifact_root / "score_report.json")

    assert Path(manifest["score_report"]).is_file()
