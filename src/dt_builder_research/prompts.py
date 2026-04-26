"""Prompt assembly for the agent-orchestrated research builder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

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
- Use the provided request, attachments, reference summary, and skill cards as the primary sources for RequestPack and SkeletonDraft authoring.
- Do not inspect repository source files, project memory, or MCP tools unless attachment inspection is strictly necessary.
- If no attachments are supplied, do not use tools.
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


def architecture_critic_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "decision": {"type": "string", "enum": ["accept", "revise"]},
            "rationale": {"type": "string"},
            "proposed_changes": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["decision", "rationale", "proposed_changes"],
        "additionalProperties": False,
    }


def redesign_diagnostician_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "root_cause": {"type": "string"},
            "should_trigger_legacy_compatible": {"type": "boolean"},
            "confidence": {"type": "number"},
            "recommended_action": {"type": "string"},
            "estimated_effort": {
                "type": "string",
                "enum": ["low", "medium", "high"],
            },
            "revised_parameters": {"type": "object"},
        },
        "required": [
            "root_cause",
            "should_trigger_legacy_compatible",
            "confidence",
            "recommended_action",
            "estimated_effort",
            "revised_parameters",
        ],
        "additionalProperties": False,
    }


def _compact_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


_FIDELITY_TERM_REPLACEMENTS = (
    ("protocol-faithful", "protocol-level"),
    ("blocksim-equivalent", "BlockSim-like"),
    ("event-driven", "discrete-event"),
    ("per-node", "node-level"),
    ("mainnet-faithful", "mainnet-like"),
    ("faithful", "high-fidelity"),
    ("exact", "precise"),
)


def _sanitize_runtime_claim_text(text: str) -> str:
    sanitized = str(text)
    lowered = sanitized.lower()
    for source, replacement in _FIDELITY_TERM_REPLACEMENTS:
        if source in lowered:
            sanitized = sanitized.replace(source, replacement)
            sanitized = sanitized.replace(source.title(), replacement.title())
            sanitized = sanitized.replace(source.upper(), replacement.upper())
            lowered = sanitized.lower()
    return sanitized


def _truncate_text(text: str, *, max_chars: int = 140) -> str:
    value = " ".join(_sanitize_runtime_claim_text(text).split())
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 3].rstrip() + "..."


def _request_pack_prompt_context(request_pack: RequestPack) -> str:
    payload = {
        "normalized_problem": _truncate_text(
            request_pack.normalized_problem, max_chars=220
        ),
        "chain_family_candidates": list(request_pack.chain_family_candidates[:3]),
        "requested_outcomes": [
            _truncate_text(item) for item in request_pack.requested_outcomes[:3]
        ],
        "unresolved_gaps": [
            _truncate_text(item) for item in request_pack.unresolved_gaps[:2]
        ],
        "attachment_inventory": [
            {
                "path": item.path,
                "kind": item.kind,
                "exists": item.exists,
            }
            for item in request_pack.attachment_inventory[:4]
        ],
    }
    return _compact_json(payload)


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

    @classmethod
    def live_prompt_schema_registry(cls) -> dict[str, dict[str, Any]]:
        return {
            "request_pack": {
                "schema_name": "RequestPack",
                "schema": request_pack_schema(),
            },
            "skeleton_draft": {
                "schema_name": "SkeletonDraft",
                "schema": skeleton_draft_schema(),
            },
            "architecture_critic": {
                "schema_name": "ArchitectureCriticDecision",
                "schema": architecture_critic_schema(),
            },
            "redesign_diagnostician": {
                "schema_name": "RedesignDiagnosticianDecision",
                "schema": redesign_diagnostician_schema(),
            },
        }

    @classmethod
    def _schema_entry(cls, stage: str) -> tuple[str, dict[str, Any]]:
        entry = cls.live_prompt_schema_registry()[stage]
        return str(entry["schema_name"]), dict(entry["schema"])

    @staticmethod
    def _attachment_paths(attachments: Sequence[str]) -> tuple[str, ...]:
        return tuple(str(Path(path).resolve()) for path in attachments)

    @staticmethod
    def _attachment_lines(attachments: Sequence[str]) -> str:
        if not attachments:
            return "- none"
        return "\n".join(
            f"- {path}" for path in PromptManager._attachment_paths(attachments)
        )

    @staticmethod
    def _skill_invocation(skills: Sequence[SkillDefinition]) -> str:
        if not skills:
            return ""
        names = ", ".join(f"${skill.name}" for skill in skills)
        return f"Use these skills as references when useful: {names}."

    @staticmethod
    def _skill_summary(skills: Sequence[SkillDefinition]) -> str:
        if not skills:
            return "(no additional skills selected)"
        return ", ".join(skill.name for skill in skills)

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

    @staticmethod
    def _exemplar_section(exemplars: Sequence[Mapping[str, Any]]) -> str:
        if not exemplars:
            return ""
        lines = ["Archive exemplars:"]
        for raw_item in exemplars:
            item = dict(raw_item)
            parts = []
            candidate_index = item.get("candidate_index")
            if isinstance(candidate_index, int):
                parts.append(f"candidate {candidate_index}")
            chain_profile = str(item.get("chain_profile", "")).strip()
            if chain_profile:
                parts.append(f"chain_profile={chain_profile}")
            enabled_modules = [
                str(module)
                for module in item.get("enabled_modules", []) or []
                if str(module).strip()
            ]
            if enabled_modules:
                parts.append("enabled_modules=" + ",".join(enabled_modules))
            signature = [
                tuple(entry)
                for entry in item.get("objective_signature", []) or []
                if isinstance(entry, (list, tuple)) and len(entry) == 2
            ]
            if signature:
                parts.append(
                    "objective_signature="
                    + ",".join(f"{name}:{direction}" for name, direction in signature)
                )
            primary_metric = str(item.get("primary_progress_metric", "")).strip()
            primary_value = item.get("primary_progress_value")
            if primary_metric and isinstance(primary_value, (int, float)):
                parts.append(f"{primary_metric}={float(primary_value)}")
            if "constraints_satisfied" in item:
                parts.append(
                    "constraints_satisfied="
                    + str(bool(item.get("constraints_satisfied", False))).lower()
                )
            lines.append("- " + " | ".join(parts))
        return "\n".join(lines).strip()

    def build_request_pack_prompt(
        self,
        *,
        request_text: str,
        attachments: Sequence[str],
        skills: Sequence[SkillDefinition],
        reference_summary: str,
    ) -> PromptPack:
        schema_name, schema = self._schema_entry("request_pack")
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
                "Do not inspect repository files or project memory unless an attachment must be read.",
                f"User request:\n{request_text.strip()}",
                f"Attachment paths:\n{self._attachment_lines(attachments)}",
                reference_summary,
                "Selected skills:",
                self._skill_summary(skills),
            )
            if part
        )
        return PromptPack(
            stage="request_pack",
            schema_name=schema_name,
            schema=schema,
            prompt_text=prompt_text.strip(),
            skill_names=tuple(skill.name for skill in skills),
            attachment_paths=self._attachment_paths(attachments),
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
        exemplars: Sequence[Mapping[str, Any]] = (),
        feedback_history: Sequence[CandidateFeedbackSummary] = (),
        compile_error: str | None = None,
        prior_draft: dict | None = None,
    ) -> PromptPack:
        schema_name, schema = self._schema_entry("skeleton_draft")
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
                "Previous SkeletonDraft JSON:\n" f"{_compact_json(dict(prior_draft))}"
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
                "- Stage 2 structural redesign is enabled by default as a bounded helper; the outer loop remains the primary owner of structure changes",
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
                self._exemplar_section(exemplars),
                self._feedback_section(feedback_history),
                "RequestPack JSON:",
                _request_pack_prompt_context(request_pack),
                f"Attachment paths:\n{self._attachment_lines(attachments)}",
                reference_summary,
                "Selected skills:",
                self._skill_summary(skills),
            )
            if part
        )
        return PromptPack(
            stage="skeleton_draft",
            schema_name=schema_name,
            schema=schema,
            prompt_text=prompt_text.strip(),
            skill_names=tuple(skill.name for skill in skills),
            attachment_paths=self._attachment_paths(attachments),
            metadata={
                "stage": "skeleton_draft",
                "repair_mode": bool(compile_error),
                "candidate_index": int(candidate_index),
                "seed_names": [seed.name for seed in seed_templates],
                "exemplar_count": len(exemplars),
            },
        )

    def build_architecture_critic_prompt(
        self,
        *,
        request_pack: RequestPack,
        skeleton_draft: Mapping[str, Any],
        candidate_index: int,
    ) -> PromptPack:
        schema_name, schema = self._schema_entry("architecture_critic")
        prompt_text = "\n\n".join(
            (
                f"Stage: Architecture Critic (candidate {candidate_index})",
                "Review the proposed SkeletonDraft and return a binary advisory decision.",
                "Output JSON with keys: decision, rationale, proposed_changes.",
                "Use decision=`accept` when the structure is already viable.",
                "Use decision=`revise` only when you can name concrete bounded changes.",
                "RequestPack JSON:",
                _request_pack_prompt_context(request_pack),
                "Proposed SkeletonDraft JSON:",
                _compact_json(dict(skeleton_draft)),
            )
        )
        return PromptPack(
            stage="architecture_critic",
            schema_name=schema_name,
            schema=schema,
            prompt_text=prompt_text.strip(),
            metadata={
                "stage": "architecture_critic",
                "candidate_index": int(candidate_index),
            },
        )

    def build_redesign_diagnostician_prompt(
        self,
        *,
        request_pack: RequestPack,
        candidate_index: int,
        stage2_summary: Mapping[str, Any],
    ) -> PromptPack:
        skills = self.skill_registry.list(("redesign-diagnostic-playbook",))
        schema_name, schema = self._schema_entry("redesign_diagnostician")
        prompt_text = "\n\n".join(
            part
            for part in (
                f"Stage: Redesign Diagnostician (candidate {candidate_index})",
                self._skill_invocation(skills),
                "Analyze the completed Stage 2 summary and emit a bounded shadow diagnosis.",
                "Output JSON with keys: root_cause, should_trigger_legacy_compatible, confidence, recommended_action, estimated_effort, revised_parameters.",
                "This output is advisory only and must not assume authority to replace the current redesign heuristic.",
                "RequestPack JSON:",
                _request_pack_prompt_context(request_pack),
                "Stage 2 summary JSON:",
                _compact_json(dict(stage2_summary)),
                "Selected skills:",
                self._skill_summary(skills),
            )
            if part
        )
        return PromptPack(
            stage="redesign_diagnostician",
            schema_name=schema_name,
            schema=schema,
            prompt_text=prompt_text.strip(),
            skill_names=tuple(skill.name for skill in skills),
            metadata={
                "stage": "redesign_diagnostician",
                "candidate_index": int(candidate_index),
            },
        )
