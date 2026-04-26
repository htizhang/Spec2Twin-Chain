from __future__ import annotations

import json
from pathlib import Path
import tomllib

from tests.packaging_support import PROJECT_ROOT, build_wheel, extract_wheel


BUNDLE_ROOT = PROJECT_ROOT / "app_bundle"
MIRROR_ROOT = PROJECT_ROOT / "src" / "dt_builder_backend" / "_bundled_app_bundle"
MANIFEST_PATH = BUNDLE_ROOT / "manifests" / "bundle_manifest.json"

PHASE6_AGENTS = {
    "parameter_surface_designer.toml": "ParameterSurfaceProposal",
    "component_contract_author.toml": "ComponentContractProposal",
    "guardrail_formulator.toml": "GuardrailSpec",
    "scoring_plan_reviewer.toml": "ScoringReviewVerdict",
    "mev_policy_architect.toml": "MEVPolicyArchitectureDraft",
}

PHASE6_SKILL_FILES = {
    "skills/mev-policy-twin/SKILL.md",
    "skills/blockchain-mev-pbs/SKILL.md",
    "skills/blockchain-mempool-modeling/SKILL.md",
}

PHASE6_RUNTIME_KEYS = {
    "candidate_txs",
    "builder_efficiency",
    "mev_available_value",
    "mev_captured_value",
    "mev_capture_rate",
    "mev_reward_delta",
    "mev_bundle_conflicts_seen",
    "mev_bundle_conflicts_resolved",
    "mev_invalid_conflict_count",
    "mev_wall_clock_ms",
    "mev_timeout_used",
    "mev_valid_block",
}

PHASE6_GUARDRAILS = {
    "wall_clock_ms <= 12000",
    "mev_valid_block == 1",
    "mev_invalid_conflict_count == 0",
}

PHASE6_OBJECTIVES = {"J_fit", "J_stab", "J_cost"}


def _canonical(relative: str) -> Path:
    return BUNDLE_ROOT / relative


def _mirror(relative: str) -> Path:
    return MIRROR_ROOT / relative


def test_phase6_bundle_assets_exist_and_are_mirrored() -> None:
    bundle_files = {
        *(f"codex/agents/{name}" for name in PHASE6_AGENTS),
        *PHASE6_SKILL_FILES,
    }

    for relative in sorted(bundle_files):
        canonical = _canonical(relative)
        mirrored = _mirror(relative)
        assert canonical.is_file(), canonical
        assert mirrored.is_file(), mirrored
        assert canonical.read_bytes() == mirrored.read_bytes(), relative


def test_phase6_agents_declare_unique_artifact_schemas() -> None:
    seen_schemas: set[str] = set()

    for agent_name, schema_name in PHASE6_AGENTS.items():
        payload = tomllib.loads(
            _canonical(f"codex/agents/{agent_name}").read_text(encoding="utf-8")
        )
        instructions = str(payload["developer_instructions"])
        assert schema_name in instructions
        assert schema_name not in seen_schemas
        seen_schemas.add(schema_name)


def test_phase6_mev_skills_document_runtime_keys_guardrails_and_objectives() -> None:
    mev_policy_skill = _canonical("skills/mev-policy-twin/SKILL.md").read_text(
        encoding="utf-8"
    )
    mev_reference_skill = _canonical("skills/blockchain-mev-pbs/SKILL.md").read_text(
        encoding="utf-8"
    )
    mempool_skill = _canonical(
        "skills/blockchain-mempool-modeling/SKILL.md"
    ).read_text(encoding="utf-8")

    for key in sorted(PHASE6_RUNTIME_KEYS):
        assert key in mev_policy_skill
        assert key in mev_reference_skill

    for guardrail in sorted(PHASE6_GUARDRAILS):
        assert guardrail in mev_policy_skill
        assert guardrail in mev_reference_skill

    for objective in sorted(PHASE6_OBJECTIVES):
        assert objective in mev_policy_skill
        assert objective in mev_reference_skill

    assert "time_budget_ms" in mempool_skill
    assert "candidate_txs" in mempool_skill
    assert "summary telemetry" in mempool_skill
    assert "raw transaction" in mempool_skill


def test_phase6_manifest_and_packaged_wheel_include_new_assets(tmp_path: Path) -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    checksums = set(manifest.get("bundle_checksums", {}))

    expected_manifest_entries = {
        *(f"app_bundle/codex/agents/{name}" for name in PHASE6_AGENTS),
        *(f"app_bundle/{relative}" for relative in PHASE6_SKILL_FILES),
    }
    assert expected_manifest_entries.issubset(checksums)

    wheel = build_wheel(tmp_path)
    extracted = extract_wheel(wheel, tmp_path)
    packaged_root = extracted / "dt_builder_backend" / "_bundled_app_bundle"

    for relative in sorted(
        {
            *(f"codex/agents/{name}" for name in PHASE6_AGENTS),
            *PHASE6_SKILL_FILES,
        }
    ):
        packaged = packaged_root / relative
        source = _mirror(relative)
        assert packaged.is_file(), relative
        assert packaged.read_bytes() == source.read_bytes(), relative
