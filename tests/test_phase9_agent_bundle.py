from __future__ import annotations

import json
from pathlib import Path
import tomllib

from tests.packaging_support import PROJECT_ROOT


BUNDLE_ROOT = PROJECT_ROOT / "app_bundle"
MIRROR_ROOT = PROJECT_ROOT / "src" / "dt_builder_backend" / "_bundled_app_bundle"
MANIFEST_PATH = BUNDLE_ROOT / "manifests" / "bundle_manifest.json"
MIRROR_MANIFEST_PATH = MIRROR_ROOT / "manifests" / "bundle_manifest.json"


PHASE9_FILES = {
    "codex/agents/adversarial_scenario_architect.toml",
    "codex/agents/detection_oracle_reviewer.toml",
    "skills/adversarial-mempool-modeling/SKILL.md",
    "skills/fingerprint-oracle-authoring/SKILL.md",
}

# Strings that must not appear in phase-agnostic reusable bundle assets.
_FORBIDDEN_STRINGS = ("2.1b", "Phase 9", "Phase-9")


def _canonical(relative: str) -> Path:
    return BUNDLE_ROOT / relative


def _mirror(relative: str) -> Path:
    return MIRROR_ROOT / relative


# ---------------------------------------------------------------------------
# Existence and mirror tests
# ---------------------------------------------------------------------------


def test_phase9_bundle_assets_exist_and_are_mirrored() -> None:
    for relative in sorted(PHASE9_FILES):
        canonical = _canonical(relative)
        mirrored = _mirror(relative)
        assert canonical.is_file(), canonical
        assert mirrored.is_file(), mirrored
        assert canonical.read_bytes() == mirrored.read_bytes(), relative


# ---------------------------------------------------------------------------
# Anti-contamination: no phase or paper-section literals in reusable assets
# ---------------------------------------------------------------------------


def test_phase9_reusable_bundle_assets_do_not_hardcode_phase_or_paper_section() -> None:
    for relative in sorted(PHASE9_FILES):
        content = _canonical(relative).read_text(encoding="utf-8")
        for forbidden in _FORBIDDEN_STRINGS:
            assert forbidden not in content, (
                f"{relative} contains forbidden string {forbidden!r}"
            )


# ---------------------------------------------------------------------------
# Output schema name tests
# ---------------------------------------------------------------------------


def test_phase9_scenario_architect_declares_adversarial_scenario_architecture_output_schema() -> None:
    payload = tomllib.loads(
        _canonical("codex/agents/adversarial_scenario_architect.toml").read_text(
            encoding="utf-8"
        )
    )
    assert "AdversarialScenarioArchitecture" in payload["developer_instructions"]
    for forbidden in _FORBIDDEN_STRINGS:
        assert forbidden not in payload["developer_instructions"], (
            f"developer_instructions contains {forbidden!r}"
        )


def test_phase9_oracle_reviewer_declares_detection_oracle_review_verdict_output_schema() -> None:
    payload = tomllib.loads(
        _canonical("codex/agents/detection_oracle_reviewer.toml").read_text(
            encoding="utf-8"
        )
    )
    assert "DetectionOracleReviewVerdict" in payload["developer_instructions"]
    for forbidden in _FORBIDDEN_STRINGS:
        assert forbidden not in payload["developer_instructions"], (
            f"developer_instructions contains {forbidden!r}"
        )


# ---------------------------------------------------------------------------
# Skill content tests
# ---------------------------------------------------------------------------


def test_phase9_adversarial_mempool_modeling_skill_documents_runtime_keys_and_channels() -> None:
    skill = _canonical("skills/adversarial-mempool-modeling/SKILL.md").read_text(
        encoding="utf-8"
    )

    for forbidden in _FORBIDDEN_STRINGS:
        assert forbidden not in skill, f"skill contains {forbidden!r}"

    # Allowed attack channels
    for channel in (
        "tx_pool",
        "peer_network",
        "block_candidate",
        "validator_timing",
        "replacement_stream",
    ):
        assert channel in skill, f"skill missing attack channel {channel!r}"

    # Admissible runtime keys
    for key in (
        "adversarial.adversary_intensity",
        "adversarial.concealment_strength",
        "adversarial.adversary_budget",
        "adversarial.attack_channel",
        "adversarial.disruption_magnitude",
        "adversarial.detectability_score",
    ):
        assert key in skill, f"skill missing runtime key {key!r}"

    # Scoring objectives
    for objective in ("J_fit", "J_stab", "J_cost"):
        assert objective in skill, f"skill missing objective {objective!r}"


def test_phase9_fingerprint_oracle_authoring_skill_documents_detection_oracle_result_contract() -> None:
    skill = _canonical("skills/fingerprint-oracle-authoring/SKILL.md").read_text(
        encoding="utf-8"
    )

    for forbidden in _FORBIDDEN_STRINGS:
        assert forbidden not in skill, f"skill contains {forbidden!r}"

    # DetectionOracleResult contract fields
    for field in (
        "anomaly_score",
        "fingerprint_match",
        "covertness_estimate",
        "detection_latency_blocks",
        "detection_consistent",
    ):
        assert field in skill, f"skill missing DetectionOracleResult field {field!r}"

    # Pure-function requirement mentioned
    assert "pure" in skill.lower(), "skill must document pure-function requirement"

    # Covertness / detectability guidance
    assert "covert" in skill.lower(), "skill must document covertness guidance"
    assert "DetectionOracleReviewVerdict" in skill, (
        "skill must reference DetectionOracleReviewVerdict"
    )


# ---------------------------------------------------------------------------
# Manifest checksum tests
# ---------------------------------------------------------------------------


def test_phase9_manifest_includes_new_bundle_assets() -> None:
    for manifest_path in (MANIFEST_PATH, MIRROR_MANIFEST_PATH):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        checksums = set(manifest.get("bundle_checksums", {}))

        expected = {f"app_bundle/{relative}" for relative in PHASE9_FILES}
        assert expected.issubset(checksums), (
            f"Missing from {manifest_path.name} checksums: {expected - checksums}"
        )
