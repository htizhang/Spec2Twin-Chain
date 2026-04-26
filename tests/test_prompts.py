from __future__ import annotations

import json
from pathlib import Path
from dt_builder_research.contracts import (
    AttachmentDescriptor,
    CandidateFeedbackSummary,
    RequestPack,
    SeedTemplate,
    request_pack_schema,
    skeleton_draft_schema,
)
from dt_builder_research.prompts import PromptManager
from dt_builder_research.skills import SkillRegistry


def _registry() -> SkillRegistry:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app_bundle" / "skills"
    return SkillRegistry(root)


def _fixture_root() -> Path:
    return Path(__file__).resolve().parent / "fixtures"


def _read_fixture_json(relative_path: str) -> object:
    return json.loads((_fixture_root() / relative_path).read_text(encoding="utf-8"))


def _read_fixture_text(relative_path: str) -> str:
    return (
        (_fixture_root() / relative_path)
        .read_text(encoding="utf-8")
        .replace("\r\n", "\n")
        .strip()
    )


def _normalize_prompt_text(text: str) -> str:
    lines: list[str] = []
    for raw_line in text.replace("\r\n", "\n").strip().split("\n"):
        line = raw_line.rstrip()
        if line.startswith("- "):
            candidate = line[2:].strip()
            if "\\" in candidate or "/" in candidate:
                line = f"- <PATH:{Path(candidate).name}>"
        lines.append(line)
    return "\n".join(lines)


def test_prompt_manager_request_prompt_mentions_skill_and_attachments() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    skills = registry.list(("reference-family-evm-pos", "evaluation-normalization"))
    prompt = prompt_manager.build_request_pack_prompt(
        request_text="Design an Ethereum digital twin",
        attachments=("C:/tmp/input.pdf",),
        skills=skills,
        reference_summary="reference summary",
    )
    assert "$reference-family-evm-pos" in prompt.prompt_text
    assert "input.pdf" in prompt.prompt_text
    assert prompt.schema_name == "RequestPack"


def test_prompt_manager_repair_prompt_embeds_prior_draft_and_error() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    request_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin",
        attachment_inventory=(AttachmentDescriptor(path="C:/tmp/data.csv"),),
    )
    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=("C:/tmp/data.csv",),
        skills=registry.list(("reference-family-bitcoin",)),
        reference_summary="catalog summary",
        candidate_index=1,
        compile_error="unsupported_parameter_key",
        prior_draft={"chain_profile": "bitcoin", "enabled_modules": ["network"]},
    )
    assert "unsupported_parameter_key" in prompt.prompt_text
    assert '"chain_profile":"bitcoin"' in prompt.prompt_text
    assert prompt.schema_name == "SkeletonDraft"


def test_prompt_manager_skeleton_prompt_embeds_seed_and_feedback_context() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    request_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin with governance-like calibration targets",
        evaluation_signals=("minimize calibration error",),
    )
    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=(),
        skills=registry.list(("reference-family-bitcoin", "evaluation-normalization")),
        reference_summary="catalog summary",
        candidate_index=2,
        seed_templates=(
            SeedTemplate(
                name="family-bitcoin",
                kind="family",
                description="Bitcoin family seed",
                draft_seed={"chain_profile": "bitcoin"},
            ),
        ),
        feedback_history=(
            CandidateFeedbackSummary(
                candidate_index=1,
                outcome="compile_failed",
                compile_status="compile_failed",
                compile_error="unsupported_objective_expression",
                primary_progress_metric="blocksim_fit_error",
                primary_progress_direction="min",
                primary_progress_value=0.4,
            ),
        ),
    )
    assert "candidate 2" in prompt.prompt_text
    assert "family-bitcoin" in prompt.prompt_text
    assert "unsupported_objective_expression" in prompt.prompt_text


def test_prompt_manager_allows_bounded_custom_runtime_authoring() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    assert (
        "bounded `component_intents` suitable for validated package-scoped custom components"
        in prompt_manager.developer_instructions
    )
    assert (
        "do not inspect repository source files"
        in prompt_manager.developer_instructions.lower()
    )
    request_pack = RequestPack(normalized_problem="Design a Bitcoin twin")
    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=(),
        skills=registry.list(("reference-family-bitcoin",)),
        reference_summary="catalog summary",
        candidate_index=1,
    )
    assert (
        "novel runtime behavior is allowed only through bounded component_intents"
        in prompt.prompt_text.lower()
    )
    assert (
        "when relevant, specify component intent fields such as mode"
        in prompt.prompt_text
    )


def test_request_prompt_discourages_unnecessary_repo_inspection() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    prompt = prompt_manager.build_request_pack_prompt(
        request_text="Design a Bitcoin digital twin",
        attachments=(),
        skills=(),
        reference_summary="reference summary",
    )
    assert (
        "do not inspect repository files or project memory"
        in prompt.prompt_text.lower()
    )


def test_request_pack_prompt_context_sanitizes_blocked_fidelity_terms() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)
    request_pack = RequestPack(
        normalized_problem="Design a mainnet-faithful Bitcoin digital twin",
        requested_outcomes=("Preserve exact Bitcoin behavior.",),
        unresolved_gaps=("Need a protocol-faithful event-driven model.",),
    )

    prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=(),
        skills=(),
        reference_summary="catalog summary",
        candidate_index=1,
    )

    lowered = prompt.prompt_text.lower()
    assert "mainnet-faithful" not in lowered
    assert "protocol-faithful" not in lowered
    assert "event-driven" not in lowered
    assert "preserve exact bitcoin behavior" not in lowered


def test_prompt_manager_live_prompt_schema_registry_covers_current_prompt_packs() -> (
    None
):
    registry = PromptManager.live_prompt_schema_registry()

    assert list(registry) == [
        "request_pack",
        "skeleton_draft",
        "architecture_critic",
        "redesign_diagnostician",
    ]
    assert registry["request_pack"]["schema_name"] == "RequestPack"
    assert registry["request_pack"]["schema"] == request_pack_schema()
    assert registry["skeleton_draft"]["schema_name"] == "SkeletonDraft"
    assert registry["skeleton_draft"]["schema"] == skeleton_draft_schema()
    assert (
        registry["architecture_critic"]["schema_name"] == "ArchitectureCriticDecision"
    )
    assert (
        registry["redesign_diagnostician"]["schema_name"]
        == "RedesignDiagnosticianDecision"
    )


def test_prompt_schema_snapshots_match_current_contracts() -> None:
    assert request_pack_schema() == _read_fixture_json(
        "prompt_schemas/request_pack.json"
    )
    assert skeleton_draft_schema() == _read_fixture_json(
        "prompt_schemas/skeleton_draft.json"
    )


def test_prompt_text_snapshots_match_current_assembly() -> None:
    registry = _registry()
    prompt_manager = PromptManager(registry)

    request_prompt = prompt_manager.build_request_pack_prompt(
        request_text="Design an Ethereum digital twin",
        attachments=("C:/tmp/input.pdf",),
        skills=registry.list(("reference-family-evm-pos", "evaluation-normalization")),
        reference_summary="reference summary",
    )
    assert _normalize_prompt_text(request_prompt.prompt_text) == _read_fixture_text(
        "prompt_text/request_pack.txt"
    )

    request_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin with governance-like calibration targets",
        evaluation_signals=("minimize calibration error",),
    )
    skeleton_prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=(),
        skills=registry.list(("reference-family-bitcoin", "evaluation-normalization")),
        reference_summary="catalog summary",
        candidate_index=2,
        seed_templates=(
            SeedTemplate(
                name="family-bitcoin",
                kind="family",
                description="Bitcoin family seed",
                draft_seed={"chain_profile": "bitcoin"},
            ),
        ),
        feedback_history=(
            CandidateFeedbackSummary(
                candidate_index=1,
                outcome="compile_failed",
                compile_status="compile_failed",
                compile_error="unsupported_objective_expression",
                primary_progress_metric="blocksim_fit_error",
                primary_progress_direction="min",
                primary_progress_value=0.4,
            ),
        ),
    )
    assert _normalize_prompt_text(skeleton_prompt.prompt_text) == _read_fixture_text(
        "prompt_text/skeleton_draft.txt"
    )
