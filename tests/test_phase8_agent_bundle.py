from __future__ import annotations

import json
from pathlib import Path
import tomllib

from tests.packaging_support import PROJECT_ROOT


BUNDLE_ROOT = PROJECT_ROOT / "app_bundle"
MIRROR_ROOT = PROJECT_ROOT / "src" / "dt_builder_backend" / "_bundled_app_bundle"
MANIFEST_PATH = BUNDLE_ROOT / "manifests" / "bundle_manifest.json"


PHASE8_FILES = {
    "codex/agents/sender_inclusion_policy_architect.toml",
    "skills/inclusion-policy-twin/SKILL.md",
}

# Strings that must not appear in phase-agnostic reusable bundle assets.
_FORBIDDEN_STRINGS = ("2.2b", "Phase 8", "Phase-8")


def _canonical(relative: str) -> Path:
    return BUNDLE_ROOT / relative


def _mirror(relative: str) -> Path:
    return MIRROR_ROOT / relative


def test_phase8_bundle_assets_exist_and_are_mirrored() -> None:
    for relative in sorted(PHASE8_FILES):
        canonical = _canonical(relative)
        mirrored = _mirror(relative)
        assert canonical.is_file(), canonical
        assert mirrored.is_file(), mirrored
        assert canonical.read_bytes() == mirrored.read_bytes(), relative


def test_phase8_reusable_bundle_assets_do_not_hardcode_phase_or_paper_section() -> None:
    for relative in sorted(PHASE8_FILES):
        content = _canonical(relative).read_text(encoding="utf-8")
        for forbidden in _FORBIDDEN_STRINGS:
            assert forbidden not in content, (
                f"{relative} contains forbidden string {forbidden!r}"
            )


def test_phase8_agent_declares_sender_policy_architecture_output_schema() -> None:
    payload = tomllib.loads(
        _canonical("codex/agents/sender_inclusion_policy_architect.toml").read_text(
            encoding="utf-8"
        )
    )

    assert "SenderPolicyArchitecture" in payload["developer_instructions"]
    # Must not contain roll-out labels
    for forbidden in _FORBIDDEN_STRINGS:
        assert forbidden not in payload["developer_instructions"], (
            f"developer_instructions contains {forbidden!r}"
        )


def test_phase8_skill_documents_runtime_keys_guardrails_and_objectives() -> None:
    skill = _canonical("skills/inclusion-policy-twin/SKILL.md").read_text(
        encoding="utf-8"
    )

    for forbidden in _FORBIDDEN_STRINGS:
        assert forbidden not in skill, f"skill contains {forbidden!r}"

    # Runtime keys
    for key in (
        "inclusion_prob_over_n_blocks",
        "inclusion_fee_paid",
        "inclusion_overpayment",
        "inclusion_invalid_replacement_count",
        "inclusion_target_horizon_satisfied",
    ):
        assert key in skill, f"skill missing runtime key {key!r}"

    # Objectives
    for objective in ("J_fit", "J_stab", "J_cost"):
        assert objective in skill, f"skill missing objective {objective!r}"

    # Guardrails
    assert "inclusion_fee_cap_eth" in skill
    assert "inclusion_invalid_replacement_count" in skill
    assert "inclusion_target_horizon_blocks" in skill


def test_phase8_manifest_includes_new_bundle_assets() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    checksums = set(manifest.get("bundle_checksums", {}))

    expected = {f"app_bundle/{relative}" for relative in PHASE8_FILES}
    assert expected.issubset(checksums), (
        f"Missing from manifest checksums: {expected - checksums}"
    )
