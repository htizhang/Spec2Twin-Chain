from __future__ import annotations

import json
from pathlib import Path
import tomllib

from tests.packaging_support import PROJECT_ROOT


BUNDLE_ROOT = PROJECT_ROOT / "app_bundle"
MIRROR_ROOT = PROJECT_ROOT / "src" / "dt_builder_backend" / "_bundled_app_bundle"
MANIFEST_PATH = BUNDLE_ROOT / "manifests" / "bundle_manifest.json"


PHASE7_FILES = {
    "codex/agents/congestion_regime_architect.toml",
    "skills/congestion-regime-modeling/SKILL.md",
    "seeds/capability-congestion.json",
    "seeds/evaluation-congestion-breakdown.json",
}

GENERIC_REUSABLE_FILES = PHASE7_FILES | {
    "codex/agents/component_contract_author.toml",
    "codex/agents/guardrail_formulator.toml",
    "codex/agents/mev_policy_architect.toml",
    "codex/agents/parameter_surface_designer.toml",
    "codex/agents/redesign_diagnostician.toml",
    "codex/agents/scoring_plan_reviewer.toml",
    "seeds/evaluation-mev-pbs-12s.json",
    "seeds/evaluation-three-axis.json",
    "seeds/family-evm-pow.json",
    "skills/blockchain-mempool-modeling/SKILL.md",
    "skills/capability-mev-pbs/SKILL.md",
    "skills/evaluation-normalization/SKILL.md",
    "skills/mev-policy-twin/SKILL.md",
}

ROLL_OUT_LABELS = ("Phase 3", "Phase 6", "Phase 7", "2.1a")


def _canonical(relative: str) -> Path:
    return BUNDLE_ROOT / relative


def _mirror(relative: str) -> Path:
    return MIRROR_ROOT / relative


def test_phase7_bundle_assets_exist_and_are_mirrored() -> None:
    for relative in sorted(PHASE7_FILES):
        canonical = _canonical(relative)
        mirrored = _mirror(relative)
        assert canonical.is_file(), canonical
        assert mirrored.is_file(), mirrored
        assert canonical.read_bytes() == mirrored.read_bytes(), relative


def test_phase7_reusable_bundle_assets_do_not_hardcode_phase_or_paper_section() -> None:
    for relative in sorted(PHASE7_FILES):
        content = _canonical(relative).read_text(encoding="utf-8")
        for forbidden in (*ROLL_OUT_LABELS, "Part 1", "paper tables"):
            assert forbidden not in content, f"{relative} contains {forbidden!r}"


def test_generic_reusable_assets_do_not_hardcode_rollout_labels() -> None:
    for relative in sorted(GENERIC_REUSABLE_FILES):
        content = _canonical(relative).read_text(encoding="utf-8")
        for forbidden in ROLL_OUT_LABELS:
            assert forbidden not in content, f"{relative} contains {forbidden!r}"


def test_phase7_agent_declares_congestion_artifact_schema() -> None:
    payload = tomllib.loads(
        _canonical("codex/agents/congestion_regime_architect.toml").read_text(
            encoding="utf-8"
        )
    )

    assert "CongestionRegimeArchitecture" in payload["developer_instructions"]
    assert "Phase 7" not in payload["developer_instructions"]
    assert "2.1a" not in payload["developer_instructions"]


def test_phase7_skill_documents_runtime_keys_guardrails_and_objectives() -> None:
    skill = _canonical("skills/congestion-regime-modeling/SKILL.md").read_text(
        encoding="utf-8"
    )

    assert "Phase 7" not in skill
    assert "2.1a" not in skill
    for key in (
        "congestion_throughput_tps",
        "congestion_latency_ms",
        "congestion_queue_depth_txs",
        "congestion_backpressure_signal",
    ):
        assert key in skill

    for objective in ("J_fit", "J_stab", "J_cost"):
        assert objective in skill

    assert "throughput_min >= floor" in skill
    assert "queue_depth <= computational_budget" in skill
    assert "no_simulation_divergence" in skill


def test_phase7_manifest_includes_new_bundle_assets() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    checksums = set(manifest.get("bundle_checksums", {}))

    expected = {f"app_bundle/{relative}" for relative in PHASE7_FILES}
    assert expected.issubset(checksums)
