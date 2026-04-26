from __future__ import annotations

from dt_builder_research.contracts import CandidateFeedbackSummary, RequestPack
from dt_builder_research.prompts import PromptManager
from dt_builder_research.skills import SkillRegistry
from tests.test_prompts import _normalize_prompt_text, _read_fixture_text


def _registry() -> SkillRegistry:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app_bundle" / "skills"
    return SkillRegistry(root)


def test_prompt_manager_places_exemplars_before_feedback_history() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=RequestPack(
            normalized_problem="Design a Bitcoin twin",
            evaluation_signals=("calibration error",),
        ),
        attachments=(),
        skills=registry.list(("reference-family-bitcoin",)),
        reference_summary="catalog summary",
        candidate_index=2,
        exemplars=(
            {
                "candidate_index": 1,
                "chain_profile": "bitcoin",
                "enabled_modules": ["network", "telemetry"],
                "objective_signature": [["fit", "max"]],
                "primary_progress_metric": "fit",
                "primary_progress_value": 0.8,
                "constraints_satisfied": True,
            },
        ),
        feedback_history=(
            CandidateFeedbackSummary(
                candidate_index=1,
                outcome="stage2_evaluated",
                compile_status="ok",
                primary_progress_metric="fit",
                primary_progress_direction="max",
                primary_progress_value=0.8,
            ),
        ),
    )

    exemplar_index = prompt.prompt_text.index("Archive exemplars:")
    feedback_index = prompt.prompt_text.index("Prior candidate feedback")

    assert exemplar_index < feedback_index
    assert "candidate 1" in prompt.prompt_text.lower()


def test_prompt_manager_exemplar_prompt_snapshot_matches_fixture() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=RequestPack(
            normalized_problem="Design a Bitcoin twin",
            evaluation_signals=("calibration error",),
        ),
        attachments=(),
        skills=registry.list(("reference-family-bitcoin",)),
        reference_summary="catalog summary",
        candidate_index=2,
        exemplars=(
            {
                "candidate_index": 1,
                "chain_profile": "bitcoin",
                "enabled_modules": ["network", "telemetry"],
                "objective_signature": [["fit", "max"]],
                "primary_progress_metric": "fit",
                "primary_progress_value": 0.8,
                "constraints_satisfied": True,
            },
        ),
        feedback_history=(
            CandidateFeedbackSummary(
                candidate_index=1,
                outcome="stage2_evaluated",
                compile_status="ok",
                primary_progress_metric="fit",
                primary_progress_direction="max",
                primary_progress_value=0.8,
            ),
        ),
    )

    assert _normalize_prompt_text(prompt.prompt_text) == _read_fixture_text(
        "prompt_text/skeleton_draft_with_exemplars.txt"
    )
