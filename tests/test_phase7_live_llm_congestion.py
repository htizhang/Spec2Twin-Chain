from __future__ import annotations

import os

import pytest


@pytest.mark.skipif(
    os.environ.get("DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS") != "1",
    reason="Phase 7 live Codex congestion test is opt-in.",
)
def test_phase7_live_llm_congestion_gate_documents_required_env() -> None:
    assert os.environ.get("DT_ENGINE_RUN_REAL_LLM_TESTS") == "1"
