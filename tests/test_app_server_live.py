from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from dt_builder_research.app_server import (
    AppServerConfig,
    AppServerError,
    CodexAppServerAgent,
)
from dt_builder_research.pipeline import run_build


_MASTER_LIVE_ENV = "DT_ENGINE_RUN_REAL_LLM_TESTS"
_APP_SERVER_LIVE_ENV = "DT_ENGINE_RUN_APP_SERVER_LIVE_TESTS"


def _live_enabled() -> bool:
    return (
        os.getenv(_MASTER_LIVE_ENV) == "1"
        and os.getenv(_APP_SERVER_LIVE_ENV) == "1"
    )


def _missing_gates() -> str:
    missing = []
    if os.getenv(_MASTER_LIVE_ENV) != "1":
        missing.append(_MASTER_LIVE_ENV)
    if os.getenv(_APP_SERVER_LIVE_ENV) != "1":
        missing.append(_APP_SERVER_LIVE_ENV)
    if missing:
        return (
            f"Codex app-server live tests require both gate env vars; "
            f"missing: {', '.join(missing)}"
        )
    return ""


def _live_auth_mode() -> str:
    raw = os.getenv("DT_ENGINE_LIVE_CODEX_AUTH_MODE", "auto").strip().lower()
    if raw in {"chatgpt", "api_key", "auto"}:
        return raw
    return "auto"


def _skip_if_live_auth_error(exc: AppServerError) -> None:
    message = str(exc).lower()
    if any(
        token in message
        for token in ("auth", "api key", "unauthorized", "quota", "billing")
    ):
        pytest.skip(str(exc))


def test_app_server_live_gate_documents_required_env() -> None:
    """Assert that this file references the two required live gate env vars."""
    source = open(__file__, encoding="utf-8").read()

    env_vars_referenced = set(re.findall(r"DT_ENGINE_RUN_\w+", source))
    required = {
        "DT_ENGINE_RUN_REAL_LLM_TESTS",
        "DT_ENGINE_RUN_APP_SERVER_LIVE_TESTS",
    }
    assert required <= env_vars_referenced, (
        f"Missing env var references in skip decorators: {required - env_vars_referenced}"
    )


@pytest.mark.parametrize(
    "real_llm, app_server, expected",
    [
        (False, False, False),
        (False, True, False),
        (True, False, False),
        (True, True, True),
    ],
    ids=[
        "row1_all_unset",
        "row2_only_app_server",
        "row3_only_real_llm",
        "row4_all_set",
    ],
)
def test_app_server_live_gates_require_both_env_vars(
    monkeypatch: pytest.MonkeyPatch,
    real_llm: bool,
    app_server: bool,
    expected: bool,
) -> None:
    """Enumerate all 4 rows of the 2^2 truth table for _live_enabled()."""
    monkeypatch.delenv(_MASTER_LIVE_ENV, raising=False)
    monkeypatch.delenv(_APP_SERVER_LIVE_ENV, raising=False)

    if real_llm:
        monkeypatch.setenv(_MASTER_LIVE_ENV, "1")
    if app_server:
        monkeypatch.setenv(_APP_SERVER_LIVE_ENV, "1")

    assert _live_enabled() is expected


@pytest.mark.skipif(not _live_enabled(), reason=_missing_gates() or "all gates present")
def test_live_codex_app_server_structured_turn_is_gated(tmp_path: Path) -> None:
    """Gated live smoke: the real `codex app-server` returns schema-valid JSON.

    This covers the app-server transport used by the research builder rather
    than the worker-runtime `codex exec` path covered by phase live suites.
    """
    cwd = str(Path.cwd())
    agent = CodexAppServerAgent(
        AppServerConfig(
            auth_mode=_live_auth_mode(),  # type: ignore[arg-type]
            reasoning_effort="low",
            runtime_root=str(tmp_path / "codex_app_server_runtime"),
        )
    )
    try:
        thread_id = agent.start_thread(
            cwd=cwd,
            developer_instructions=(
                "You are a live smoke-test harness. Do not inspect files. "
                "Return only schema-faithful JSON."
            ),
        )
        result = agent.run_raw_structured_turn(
            thread_id=thread_id,
            prompt_text=(
                "Return exactly one JSON object with status='ok', "
                "surface='app_server', and details containing 'structured_turn'."
            ),
            output_schema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["ok"]},
                    "surface": {"type": "string", "enum": ["app_server"]},
                    "details": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                    },
                },
                "required": ["status", "surface", "details"],
                "additionalProperties": False,
            },
            cwd=cwd,
            timeout_seconds=240,
            stage="live_app_server_smoke",
        )
    except AppServerError as exc:  # pragma: no cover - live env dependent
        _skip_if_live_auth_error(exc)
        raise
    finally:
        agent.close()

    assert result.status == "completed"
    assert result.payload["status"] == "ok"
    assert result.payload["surface"] == "app_server"
    assert "structured_turn" in result.payload["details"]
    assert "turn/completed" in result.notification_methods


@pytest.mark.skipif(not _live_enabled(), reason=_missing_gates() or "all gates present")
def test_live_codex_app_server_builder_flow_is_gated(tmp_path: Path) -> None:
    """Gated live builder flow: real app-server authors request + skeleton drafts.

    This covers the research builder's normal app-server path, then lets the
    deterministic compiler/runtime finish the smallest viable candidate. The
    test disables optional custom-runtime, committee, archive, and redesign
    branches so failures isolate the app-server builder boundary rather than
    unrelated expensive feature lanes.
    """
    agent = CodexAppServerAgent(
        AppServerConfig(
            auth_mode=_live_auth_mode(),  # type: ignore[arg-type]
            reasoning_effort="low",
            runtime_root=str(tmp_path / "codex_app_server_builder_runtime"),
        )
    )
    try:
        result = run_build(
            request_text=(
                "Design a minimal Bitcoin digital twin for deterministic block "
                "production smoke testing. Use only coarse-heuristic built-in "
                "runtime claims; avoid faithful, protocol-faithful, exact, "
                "per-node, event-driven, or BlockSim-equivalent fidelity claims."
            ),
            output_dir=str(tmp_path / "live_builder_flow"),
            candidate_budget=1,
            stage2_max_iterations=1,
            seed=7,
            repair_attempts=1,
            three_axis_mode="off",
            committee_mode="off",
            disable_global_archive=True,
            enable_custom_runtime=False,
            enable_stage2_redesign=False,
            reasoning_effort="low",
            agent=agent,
        )
    except AppServerError as exc:  # pragma: no cover - live env dependent
        _skip_if_live_auth_error(exc)
        raise
    finally:
        agent.close()

    manifest = json.loads(Path(result.run_manifest_path).read_text(encoding="utf-8"))
    deliverables = json.loads(
        Path(result.deliverables_manifest_path).read_text(encoding="utf-8")
    )

    assert manifest["status"] == "completed"
    assert result.thread_id
    assert result.best_candidate_index == 1
    assert result.candidate_summaries
    assert result.candidate_summaries[0]["status"] == "evaluated"
    assert Path(result.request_pack_path).is_file()
    assert Path(result.skeleton_draft_path).is_file()
    assert Path(result.compiled_package_path).is_file()
    assert {"request_pack", "skeleton_draft", "compiled_package"} <= set(deliverables)
