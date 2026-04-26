from __future__ import annotations

import json
from pathlib import Path

from dt_builder_research.catalog import ReferenceCatalog
from dt_builder_research.contracts import RequestPack
from dt_builder_research.pipeline_candidates import _candidate_skills_v2
from dt_builder_research.skills import SkillRegistry


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _registry() -> SkillRegistry:
    return SkillRegistry(PROJECT_ROOT / "app_bundle" / "skills")


def _catalog() -> ReferenceCatalog:
    return ReferenceCatalog(PROJECT_ROOT)


def _part1_request_pack() -> RequestPack:
    return RequestPack(
        normalized_problem=(
            "Calibrate an Ethereum proof-of-work mempool digital twin against "
            "BlockSim-era traces."
        ),
        chain_family_candidates=("evm_pow",),
        requested_outcomes=(
            "Keep request-native guidance aligned with Part 1 v3 publication gates.",
        ),
        evaluation_signals=(
            "Minimize calibration error with canonical KPI vocabulary.",
            "Use structured acceptance rules for mempool and mining fidelity.",
        ),
    )


def test_skill_registry_recommends_evm_pow_mempool_guidance_for_part1_request() -> None:
    registry = _registry()

    recommended = registry.recommend(
        request_text=(
            "Calibrate an Ethereum proof-of-work mempool twin against BlockSim "
            "evidence and queue-pressure traces."
        ),
        chain_family_candidates=("evm_pow",),
        attachments=("C:/tmp/blocksim_spec.json", "C:/tmp/baseline_kpis.json"),
    )

    assert "reference-family-evm-pow" in recommended
    assert "blockchain-mempool-modeling" in recommended
    assert "evaluation-normalization" in recommended
    assert "part1-evm-pow-calibration" in recommended


def test_skill_registry_does_not_auto_select_part1_skill_without_part1_attachments() -> None:
    registry = _registry()

    recommended = registry.recommend(
        request_text=(
            "Calibrate an Ethereum proof-of-work mempool twin against generic "
            "telemetry evidence."
        ),
        chain_family_candidates=("evm_pow",),
        attachments=("C:/tmp/trace.jsonl",),
    )

    assert "part1-evm-pow-calibration" not in recommended


def test_reference_catalog_prefers_part1_seed_for_evm_pow_mempool_calibration() -> None:
    catalog = _catalog()

    bundle = catalog.bundle_for_candidate(_part1_request_pack(), candidate_index=1)

    seed_names = [seed.name for seed in bundle]
    assert seed_names[0] == "family-evm-pow"
    assert "evaluation-part1-evm-pow-calibration" in seed_names


def test_candidate_skill_expansion_adds_part1_seed_recommended_guidance() -> None:
    registry = _registry()
    catalog = _catalog()
    request_pack = _part1_request_pack()

    base_skills = registry.select(
        request_text=request_pack.normalized_problem,
        chain_family_candidates=request_pack.chain_family_candidates,
    )
    seed_bundle = catalog.bundle_for_candidate(request_pack, candidate_index=1)

    candidate_skills = _candidate_skills_v2(
        registry=registry,
        base_skills=base_skills,
        seed_templates=seed_bundle,
    )

    candidate_skill_names = [skill.name for skill in candidate_skills]
    assert "part1-evm-pow-calibration" in candidate_skill_names
    assert "reference-family-evm-pow" in candidate_skill_names
    assert "blockchain-mempool-modeling" in candidate_skill_names
    assert "evaluation-normalization" in candidate_skill_names


def test_part1_seed_and_skill_capture_structured_acceptance_rule_guidance() -> None:
    seed = json.loads(
        (
            PROJECT_ROOT
            / "app_bundle"
            / "seeds"
            / "evaluation-part1-evm-pow-calibration.json"
        ).read_text(encoding="utf-8")
    )
    skill_text = (
        PROJECT_ROOT
        / "app_bundle"
        / "skills"
        / "part1-evm-pow-calibration"
        / "SKILL.md"
    ).read_text(encoding="utf-8")

    acceptance_rules = seed["draft_seed"]["acceptance_rules"]
    assert sorted(acceptance_rules) == ["all_of", "any_of", "notes"]
    assert acceptance_rules["all_of"] == []
    assert acceptance_rules["any_of"] == []
    assert any("numeric thresholds" in note for note in acceptance_rules["notes"])
    assert any("all_of/any_of/notes" in note for note in seed["prompt_notes"])

    lowered = skill_text.lower()
    assert "primary_progress_metric" in skill_text
    assert "blocksim_fit_error" in skill_text
    assert "acceptance_rules" in skill_text
    assert "all_of" in skill_text
    assert "any_of" in skill_text
    assert "notes" in skill_text
    assert "uncle_rate" in skill_text
    assert "block_time_avg" in skill_text
    assert "mempool" in lowered
