from __future__ import annotations

from dt_builder_research.contracts import AttachmentDescriptor, RequestPack
from dt_builder_research.prompts import PromptManager
from dt_builder_research.skills import SkillRegistry


def _registry() -> SkillRegistry:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app_bundle" / "skills"
    return SkillRegistry(root)


def test_request_pack_prompt_stays_generic_for_part1_inputs() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    prompt = prompt_manager.build_request_pack_prompt(
        request_text="Calibrate an Ethereum PoW mempool digital twin against BlockSim.",
        attachments=("C:/tmp/blocksim_spec.json", "C:/tmp/baseline_kpis.json"),
        skills=registry.list(("reference-family-evm-pow", "evaluation-normalization")),
        reference_summary="reference summary",
    )

    lowered = prompt.prompt_text.lower()
    assert "part 1 calibration intake rules" not in lowered
    assert "part 1 blocksim calibration hard rules" not in lowered
    assert "blocksim artifacts as primary evidence" not in lowered


def test_skeleton_prompt_stays_generic_for_part1_inputs() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    request_pack = RequestPack(
        normalized_problem="Calibrate an Ethereum PoW mempool digital twin against BlockSim.",
        chain_family_candidates=("evm_pow",),
        evaluation_signals=("minimize blocksim_fit_error",),
        attachment_inventory=(
            AttachmentDescriptor(path="C:/tmp/blocksim_spec.json", kind="blocksim_spec_json"),
            AttachmentDescriptor(path="C:/tmp/baseline_kpis.json", kind="baseline_kpis_json"),
        ),
    )
    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=("C:/tmp/blocksim_spec.json", "C:/tmp/baseline_kpis.json"),
        skills=registry.list(("reference-family-evm-pow", "evaluation-normalization")),
        reference_summary="reference summary",
        candidate_index=1,
    )

    assert "Part 1 BlockSim calibration hard rules:" not in prompt.prompt_text
    assert "`primary_progress_metric` MUST be the literal string `blocksim_fit_error`" not in prompt.prompt_text
    assert "Do not emit plain-string acceptance rules such as `blocks >= 25`." not in prompt.prompt_text
