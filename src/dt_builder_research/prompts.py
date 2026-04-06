"""Prompt assembly for the agent-orchestrated research builder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

from .contracts import (
    CandidateFeedbackSummary,
    PromptPack,
    RequestPack,
    SeedTemplate,
    request_pack_schema,
    skeleton_draft_schema,
)
from .skills import SkillDefinition, SkillRegistry

_DEVELOPER_INSTRUCTIONS = """You are Codex operating as the request-native DT research builder.

Your job is to author bounded structured artifacts for a blockchain digital twin:
- RequestPack during intake
- SkeletonDraft during skeleton design / repair

Rules:
- Treat built-in DT engine components as reference templates and execution anchors.
- Do not invent unrestricted arbitrary runtime code.
- If novel runtime behavior is required, express it only through bounded `component_intents` suitable for validated package-scoped custom components.
- Keep the outputs compile-oriented, explicit, and bounded for downstream optimization.
- Prefer canonical chain profiles and canonical component/module names.
- Make evaluation criteria explicit and stage-2-ready.
- Output must satisfy the provided JSON schema exactly.
"""

_COMPONENT_AUTHORING_INSTRUCTIONS = """You are Codex operating as a bounded DT package-scoped custom component authoring worker.

Rules:
- You may generate or verify runtime logic only through validated package-scoped custom components.
- Do not propose unrestricted simulator rewrites or out-of-band runtime modifications.
- Stay within the prompt's requested component scope and the provided output schema.
- Prefer narrow, compiler-friendly component behavior with explicit reads, writes, telemetry, and invariants.
- Output must satisfy the provided JSON schema exactly.
"""

_COMPONENT_VERIFIER_INSTRUCTIONS = """You are Codex operating as a bounded DT package-scoped custom component verifier.

Rules:
- Verify only the package-scoped component behavior described in the prompt.
- Do not broaden the scope into unrestricted simulator redesign.
- Enforce narrow, compiler-friendly custom component behavior and the provided output schema.
- Output must satisfy the provided JSON schema exactly.
"""


class PromptManager:
    def __init__(self, skill_registry: SkillRegistry) -> None:
        self.skill_registry = skill_registry

    @property
    def developer_instructions(self) -> str:
        return _DEVELOPER_INSTRUCTIONS.strip()

    @property
    def component_authoring_instructions(self) -> str:
        return _COMPONENT_AUTHORING_INSTRUCTIONS.strip()

    @property
    def component_verifier_instructions(self) -> str:
        return _COMPONENT_VERIFIER_INSTRUCTIONS.strip()

    @staticmethod
    def _attachment_lines(attachments: Sequence[str]) -> str:
        if not attachments:
            return "- none"
        return "\n".join(f"- {str(Path(path).resolve())}" for path in attachments)

    @staticmethod
    def _skill_invocation(skills: Sequence[SkillDefinition]) -> str:
        if not skills:
            return ""
        names = ", ".join(f"${skill.name}" for skill in skills)
        return f"Use these skills as references when useful: {names}."

    @staticmethod
    def _seed_section(seed_templates: Sequence[SeedTemplate]) -> str:
        if not seed_templates:
            return ""
        parts = ["Selected seed templates:"]
        for seed in seed_templates:
            parts.append(f"- {seed.name} ({seed.kind}): {seed.description}")
            if seed.catalog_refs:
                parts.append("  Catalog refs: " + ", ".join(seed.catalog_refs))
            if seed.prompt_notes:
                parts.append("  Notes: " + " | ".join(seed.prompt_notes))
            if seed.draft_seed:
                parts.append(
                    "  Draft seed JSON:\n"
                    + json.dumps(dict(seed.draft_seed), indent=2, sort_keys=True)
                )
        return "\n".join(parts).strip()

    @staticmethod
    def _feedback_section(feedback_history: Sequence[CandidateFeedbackSummary]) -> str:
        if not feedback_history:
            return ""
        lines = ["Prior candidate feedback summaries:"]
        for item in feedback_history:
            parts = [
                f"candidate {item.candidate_index}",
                f"outcome={item.outcome}",
                f"compile_status={item.compile_status}",
            ]
            if item.acceptance_passed is not None:
                parts.append(f"accepted={item.acceptance_passed}")
            if item.primary_progress_metric and item.primary_progress_value is not None:
                parts.append(
                    f"{item.primary_progress_metric}={item.primary_progress_value}"
                    f" ({item.primary_progress_direction or 'min'})"
                )
            if item.constraint_ratio is not None:
                parts.append(f"constraint_ratio={item.constraint_ratio}")
            if item.compile_error:
                parts.append(f"compile_error={item.compile_error}")
            if item.seed_names:
                parts.append("seeds=" + ",".join(item.seed_names))
            lines.append("- " + " | ".join(parts))
            if item.metric_snapshot:
                lines.append(
                    "  metric snapshot: "
                    + json.dumps(dict(item.metric_snapshot), sort_keys=True)
                )
            if item.notes:
                lines.append("  notes: " + " | ".join(item.notes))
        return "\n".join(lines).strip()

    def build_request_pack_prompt(
        self,
        *,
        request_text: str,
        attachments: Sequence[str],
        skills: Sequence[SkillDefinition],
        reference_summary: str,
    ) -> PromptPack:
        skill_cards = self.skill_registry.render_cards(skills)
        prompt_text = "\n\n".join(
            part
            for part in (
                "Stage: Request Intake",
                self._skill_invocation(skills),
                "Convert the raw user request and available attachments into a RequestPack.",
                "Goals:",
                "- normalize the problem statement",
                "- extract evidence and evaluation signals from the request and attachments",
                "- identify likely chain family candidates",
                "- make assumptions and unresolved gaps explicit",
                "- keep the output bounded and compiler-friendly",
                "",
                "The agent may inspect attachment paths in the workspace when needed.",
                f"User request:\n{request_text.strip()}",
                f"Attachment paths:\n{self._attachment_lines(attachments)}",
                reference_summary,
                "Selected skill cards:",
                skill_cards or "(no additional skill cards selected)",
            )
            if part
        )
        return PromptPack(
            stage="request_pack",
            schema_name="RequestPack",
            schema=request_pack_schema(),
            prompt_text=prompt_text.strip(),
            skill_names=tuple(skill.name for skill in skills),
            attachment_paths=tuple(str(Path(path).resolve()) for path in attachments),
            metadata={"stage": "request_pack"},
        )

    def build_skeleton_draft_prompt(
        self,
        *,
        request_pack: RequestPack,
        attachments: Sequence[str],
        skills: Sequence[SkillDefinition],
        reference_summary: str,
        candidate_index: int,
        seed_templates: Sequence[SeedTemplate] = (),
        feedback_history: Sequence[CandidateFeedbackSummary] = (),
        compile_error: str | None = None,
        prior_draft: dict | None = None,
    ) -> PromptPack:
        skill_cards = self.skill_registry.render_cards(skills)
        repair_section = ""
        if compile_error:
            repair_section = (
                "Compiler feedback from the previous attempt:\n"
                f"{compile_error.strip()}\n\n"
                "Revise the SkeletonDraft so it compiles against the DT backend. "
                "Fix the specific search-surface, objective, constraint, or component-reference issue."
            )
        prior_section = ""
        if prior_draft:
            prior_section = (
                "Previous SkeletonDraft JSON:\n"
                f"{json.dumps(dict(prior_draft), indent=2, sort_keys=True)}"
            )
        prompt_text = "\n\n".join(
            part
            for part in (
                f"Stage: Skeleton Design (candidate {candidate_index})",
                self._skill_invocation(skills),
                "Author a SkeletonDraft that can be compiled into an optimization-ready DT package.",
                "Requirements:",
                "- choose one canonical chain_profile",
                "- use enabled_modules and component selections to express the system skeleton",
                "- built-in components are references/templates; prefer canonical executable templates unless a novel runtime component is necessary",
                "- parameter_intents must define an explicit tunable search surface",
                "- objective_specs and constraints must be explicit and bounded",
                "- make the evaluation contract explicit via objective_specs, derived_metrics, acceptance_rules, and primary_progress_metric",
                "- stage 2 will tune only the compiled search surface, not raw narrative text",
                "- novel runtime behavior is allowed only through bounded component_intents that can be validated and compiled into package-scoped custom components",
                "- Stage 2 structural redesign is disabled in this prototype; the outer loop owns structure changes",
                "- use scoring expressions only when necessary; keep them simple and compiler-friendly",
                "- do not use raw.* references in scoring expressions",
                "- if the request lacks numeric target evidence, do not emit targets.* expressions, target-based *_error metrics, or acceptance rules that depend on missing targets",
                "- only reference KPI names that are plausibly supported by the selected chain profile and enabled modules",
                "- if custom runtime behavior is needed, describe it only through component_intents",
                "- when relevant, specify component intent fields such as mode, insert_after/replaces, runtime_prefix, reads, writes, telemetry, invariants, and runtime key contracts",
                "- custom runtime behavior must remain narrow, compiler-friendly, and package-scoped",
                repair_section,
                prior_section,
                self._seed_section(seed_templates),
                self._feedback_section(feedback_history),
                "RequestPack JSON:",
                json.dumps(request_pack.to_dict(), indent=2, sort_keys=True),
                f"Attachment paths:\n{self._attachment_lines(attachments)}",
                reference_summary,
                "Selected skill cards:",
                skill_cards or "(no additional skill cards selected)",
            )
            if part
        )
        return PromptPack(
            stage="skeleton_draft",
            schema_name="SkeletonDraft",
            schema=skeleton_draft_schema(),
            prompt_text=prompt_text.strip(),
            skill_names=tuple(skill.name for skill in skills),
            attachment_paths=tuple(str(Path(path).resolve()) for path in attachments),
            metadata={
                "stage": "skeleton_draft",
                "repair_mode": bool(compile_error),
                "candidate_index": int(candidate_index),
                "seed_names": [seed.name for seed in seed_templates],
            },
        )
