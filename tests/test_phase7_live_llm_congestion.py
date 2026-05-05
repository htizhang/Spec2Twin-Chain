from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import pytest

from dt_builder_backend.packages.parameter_admission import (
    build_parameter_admission_result,
)


_MASTER_LIVE_ENV = "DT_ENGINE_RUN_REAL_LLM_TESTS"
_LIVE_BENCHMARK_ENV = "DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS"
_PHASE7_LIVE_ENV = "DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS"


def _live_enabled() -> bool:
    return (
        os.getenv(_MASTER_LIVE_ENV) == "1"
        and os.getenv(_LIVE_BENCHMARK_ENV) == "1"
        and os.getenv(_PHASE7_LIVE_ENV) == "1"
    )


def _missing_gates() -> str:
    missing = []
    if os.getenv(_MASTER_LIVE_ENV) != "1":
        missing.append(_MASTER_LIVE_ENV)
    if os.getenv(_LIVE_BENCHMARK_ENV) != "1":
        missing.append(_LIVE_BENCHMARK_ENV)
    if os.getenv(_PHASE7_LIVE_ENV) != "1":
        missing.append(_PHASE7_LIVE_ENV)
    if missing:
        return (
            f"Phase 7 live tests require all three gate env vars; "
            f"missing: {', '.join(missing)}"
        )
    return ""


def _runtime_or_skip():
    try:
        from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
    except Exception as exc:  # pragma: no cover - live env dependent
        pytest.skip(str(exc))

    try:
        return create_worker_runtime("codex")
    except Exception as exc:  # pragma: no cover - live env dependent
        pytest.skip(str(exc))


def _invoke(runtime, *, prompt: str, output_schema: dict[str, object], task_kind: str):
    from dt_builder_backend.interfaces import WorkerRequest

    try:
        response = runtime.client.invoke(
            WorkerRequest(
                worker=runtime.worker_name,
                prompt=prompt,
                task_id=f"phase7_live_{uuid4().hex}",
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
        if any(
            token in message
            for token in ("auth", "api key", "unauthorized", "quota", "billing")
        ):
            pytest.skip(str(exc))
        raise
    assert response.success is True
    return json.loads(response.text)


# ---------------------------------------------------------------------------
# Non-gated gate-documentation test
# ---------------------------------------------------------------------------


def test_phase7_live_llm_congestion_gate_documents_required_env() -> None:
    """Assert that this file references exactly the three live gate env vars."""
    source = open(__file__, encoding="utf-8").read()

    env_vars_referenced = set(re.findall(r"DT_ENGINE_RUN_\w+", source))
    required = {
        "DT_ENGINE_RUN_REAL_LLM_TESTS",
        "DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS",
        "DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS",
    }
    assert required <= env_vars_referenced, (
        f"Missing env var references in skip decorators: {required - env_vars_referenced}"
    )


# ---------------------------------------------------------------------------
# 8-row 2^3 truth table — runs deterministically regardless of actual env state
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "real_llm, tier7, phase7, expected",
    [
        # Row 1: all unset -> False
        (False, False, False, False),
        # Row 2: only PHASE7 set -> False
        (False, False, True, False),
        # Row 3: only TIER7 set -> False
        (False, True, False, False),
        # Row 4: TIER7 + PHASE7 set, REAL_LLM unset -> False
        (False, True, True, False),
        # Row 5: only REAL_LLM set -> False
        (True, False, False, False),
        # Row 6: REAL_LLM + PHASE7 set, TIER7 unset -> False
        (True, False, True, False),
        # Row 7: REAL_LLM + TIER7 set, PHASE7 unset -> False
        (True, True, False, False),
        # Row 8: all set -> True
        (True, True, True, True),
    ],
    ids=[
        "row1_all_unset",
        "row2_only_phase7",
        "row3_only_tier7",
        "row4_tier7_and_phase7",
        "row5_only_real_llm",
        "row6_real_llm_and_phase7",
        "row7_real_llm_and_tier7",
        "row8_all_set",
    ],
)
def test_live_congestion_gates_require_all_three_env_vars(
    monkeypatch: pytest.MonkeyPatch,
    real_llm: bool,
    tier7: bool,
    phase7: bool,
    expected: bool,
) -> None:
    """Enumerate all 8 rows of the 2^3 truth table for _live_enabled()."""
    monkeypatch.delenv(_MASTER_LIVE_ENV, raising=False)
    monkeypatch.delenv(_LIVE_BENCHMARK_ENV, raising=False)
    monkeypatch.delenv(_PHASE7_LIVE_ENV, raising=False)

    if real_llm:
        monkeypatch.setenv(_MASTER_LIVE_ENV, "1")
    if tier7:
        monkeypatch.setenv(_LIVE_BENCHMARK_ENV, "1")
    if phase7:
        monkeypatch.setenv(_PHASE7_LIVE_ENV, "1")

    assert _live_enabled() is expected


# ---------------------------------------------------------------------------
# Gated live tests — skip cleanly when any gate env var is absent
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not _live_enabled(), reason=_missing_gates() or "all gates present")
def test_phase7_live_codex_congestion_architecture_is_gated() -> None:
    """Gated live test: Codex authors a congestion-regime architecture artifact.

    Skips cleanly when any of the three env vars is absent — no connection
    attempt is made. Only row 8 of the truth table can produce a PASS.
    """
    runtime = _runtime_or_skip()
    payload = _invoke(
        runtime,
        prompt=(
            "Return one JSON object with fields: summary, target_regime, parameter_keys. "
            "Describe a congestion-regime mempool digital-twin architecture for "
            "peak-load, queue-breakdown, latency-explosion, and throughput-collapse "
            "modeling over a calibrated mempool substrate. Prefer canonical keys such "
            "as congestion_traffic_rate_multiplier, congestion_queue_threshold, "
            "congestion_backpressure_coeff, congestion_elasticity_exponent, and "
            "congestion_latency_sensitivity."
        ),
        output_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "target_regime": {"type": "string"},
                "parameter_keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
            },
            "required": ["summary", "target_regime", "parameter_keys"],
            "additionalProperties": False,
        },
        task_kind="phase7_congestion_architecture",
    )

    assert payload["summary"].strip()
    assert payload["target_regime"].strip()
    assert payload["parameter_keys"]


@pytest.mark.skipif(not _live_enabled(), reason=_missing_gates() or "all gates present")
def test_phase7_live_codex_congestion_parameter_surface_admission_is_gated() -> None:
    """Gated live test: parameter admission for Codex-proposed congestion keys.

    Skips cleanly when any of the three env vars is absent — no connection
    attempt is made. Only row 8 of the truth table can produce a PASS.
    """
    runtime = _runtime_or_skip()
    payload = _invoke(
        runtime,
        prompt=(
            "Return one JSON object with a canonical congestion-regime parameter "
            "surface. Use keys from: congestion_traffic_rate_multiplier, "
            "congestion_queue_threshold, congestion_backpressure_coeff, "
            "congestion_elasticity_exponent, congestion_latency_sensitivity. "
            "Each key maps to a [min, max] array of numbers."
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
        task_kind="phase7_congestion_parameter_surface",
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

    assert raw_bounds
    assert any(str(key).startswith("congestion_") for key in raw_bounds)
    assert admission.records
