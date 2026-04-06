from __future__ import annotations

from pathlib import Path

from dt_builder_research.skills import SkillRegistry


def _registry() -> SkillRegistry:
    root = Path(__file__).resolve().parents[1] / "app_bundle" / "skills"
    return SkillRegistry(root)


def test_skill_registry_parses_frontmatter() -> None:
    registry = _registry()
    skill = registry.get("reference-family-evm-pos")
    assert skill is not None
    assert skill.name == "reference-family-evm-pos"
    assert "Reference skill" in skill.description
    assert skill.metadata["name"] == "reference-family-evm-pos"


def test_skill_registry_recommends_reference_and_attachment_skills() -> None:
    registry = _registry()
    selected = registry.select(
        request_text="Design an Ethereum proof-of-stake twin with governance",
        attachments=("notes.pdf", "data.csv"),
        chain_family_candidates=("evm_pos",),
    )
    names = {skill.name for skill in selected}
    assert "reference-family-evm-pos" in names
    assert "capability-governance" in names
    assert "pdf" in names
    assert "spreadsheet" in names
