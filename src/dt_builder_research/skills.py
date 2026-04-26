"""Skill loading, selection, and prompt formatting for the research builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

_GENERAL_SKILLS = (
    "blockchain-component-catalog",
    "evaluation-normalization",
)
_ATTACHMENT_SKILLS = {
    ".doc": "doc",
    ".docx": "doc",
    ".pdf": "pdf",
    ".csv": "spreadsheet",
    ".tsv": "spreadsheet",
    ".xls": "spreadsheet",
    ".xlsx": "spreadsheet",
}
_DOMAIN_SKILLS = {
    "mempool": "blockchain-mempool-modeling",
    "congestion": "congestion-regime-modeling",
    "backpressure": "congestion-regime-modeling",
    "breakdown": "congestion-regime-modeling",
    "mev": "blockchain-mev-pbs",
    "pbs": "blockchain-mev-pbs",
    "builder": "blockchain-mev-pbs",
    "proposer": "blockchain-mev-pbs",
}
_CAPABILITY_SKILLS = {
    "bridge": "capability-da-bridge",
    "data availability": "capability-da-bridge",
    "governance": "capability-governance",
    "ibc": "capability-ibc-messaging",
    "interchain": "capability-ibc-messaging",
    "rollup": "capability-rollup-l2",
    "layer 2": "capability-rollup-l2",
    "l2": "capability-rollup-l2",
    "program": "capability-program-runtime",
    "runtime": "capability-program-runtime",
    "mev": "capability-mev-pbs",
    "pbs": "capability-mev-pbs",
    "congestion": "congestion-regime-modeling",
    "backpressure": "congestion-regime-modeling",
}
_REFERENCE_SKILLS = {
    "bitcoin": "reference-family-bitcoin",
    "bitcoin_reference": "reference-family-bitcoin",
    "evm_pos": "reference-family-evm-pos",
    "evm_pow": "reference-family-evm-pow",
    "solana": "reference-family-solana",
    "tendermint": "reference-family-tendermint",
}
_PART1_ATTACHMENT_NAMES = frozenset({"baseline_kpis.json", "blocksim_spec.json"})


def _strip_frontmatter(text: str) -> tuple[dict[str, str], str]:
    source = str(text).replace("\r\n", "\n")
    if not source.startswith("---\n"):
        return {}, source.strip()
    end_marker = "\n---\n"
    end_index = source.find(end_marker, 4)
    if end_index == -1:
        return {}, source.strip()
    raw_frontmatter = source[4:end_index]
    body = source[end_index + len(end_marker) :].strip()
    metadata: dict[str, str] = {}
    for line in raw_frontmatter.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip().strip("'\"")
    return metadata, body


def _preview(body: str, *, max_chars: int = 360) -> str:
    value = " ".join(str(body).split())
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 3].rstrip() + "..."


def _token_set(text: str) -> set[str]:
    normalized = (
        str(text)
        .lower()
        .replace("-", " ")
        .replace("_", " ")
        .replace("/", " ")
        .replace(",", " ")
    )
    return {token for token in normalized.split() if token}


@dataclass(frozen=True)
class SkillDefinition:
    name: str
    path: str
    description: str
    body: str
    preview: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "description": self.description,
            "preview": self.preview,
            "metadata": dict(self.metadata),
        }


class SkillRegistry:
    def __init__(self, skills_root: str | Path) -> None:
        self.skills_root = Path(skills_root).resolve()
        self._skills = self._load()

    def _load(self) -> dict[str, SkillDefinition]:
        skills: dict[str, SkillDefinition] = {}
        if not self.skills_root.exists():
            return skills
        for candidate in sorted(self.skills_root.iterdir()):
            if not candidate.is_dir():
                continue
            skill_path = candidate / "SKILL.md"
            if not skill_path.is_file():
                continue
            raw = skill_path.read_text(encoding="utf-8")
            frontmatter, body = _strip_frontmatter(raw)
            description = frontmatter.get("description") or _preview(
                body, max_chars=140
            )
            skills[candidate.name] = SkillDefinition(
                name=str(frontmatter.get("name") or candidate.name),
                path=str(skill_path.resolve()),
                description=str(description),
                body=body,
                preview=_preview(body),
                metadata=dict(frontmatter),
            )
        return skills

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._skills))

    def get(self, name: str) -> SkillDefinition | None:
        return self._skills.get(str(name).strip())

    def list(self, names: Sequence[str] | None = None) -> tuple[SkillDefinition, ...]:
        if names is None:
            names = self.names()
        selected: list[SkillDefinition] = []
        for name in names:
            skill = self.get(str(name))
            if skill is not None:
                selected.append(skill)
        return tuple(selected)

    def recommend(
        self,
        *,
        request_text: str,
        attachments: Sequence[str] = (),
        chain_family_candidates: Sequence[str] = (),
    ) -> tuple[str, ...]:
        selected: list[str] = []

        def add(name: str) -> None:
            if name in self._skills and name not in selected:
                selected.append(name)

        for name in _GENERAL_SKILLS:
            add(name)
        for attachment in attachments:
            suffix = Path(str(attachment)).suffix.lower()
            skill_name = _ATTACHMENT_SKILLS.get(suffix)
            if skill_name:
                add(skill_name)
        attachment_names = {
            Path(str(attachment)).name.lower() for attachment in attachments if str(attachment).strip()
        }
        if _PART1_ATTACHMENT_NAMES.issubset(attachment_names):
            add("part1-evm-pow-calibration")
        lowered = str(request_text).lower()
        for token, skill_name in _DOMAIN_SKILLS.items():
            if token in lowered:
                add(skill_name)
        for token, skill_name in _CAPABILITY_SKILLS.items():
            if token in lowered:
                add(skill_name)
        for candidate in chain_family_candidates:
            skill_name = _REFERENCE_SKILLS.get(str(candidate).strip().lower())
            if skill_name:
                add(skill_name)
        if not any(name.startswith("reference-family-") for name in selected):
            tokens = _token_set(request_text)
            if {"bitcoin"} & tokens:
                add("reference-family-bitcoin")
            elif {"ethereum", "evm"} & tokens and {"stake", "pos"} & tokens:
                add("reference-family-evm-pos")
            elif {"ethereum", "evm"} & tokens and {"pow", "work"} & tokens:
                add("reference-family-evm-pow")
            elif "solana" in tokens:
                add("reference-family-solana")
            elif "tendermint" in tokens or "cosmos" in tokens:
                add("reference-family-tendermint")
        return tuple(selected)

    def select(
        self,
        *,
        explicit_names: Sequence[str] | None = None,
        request_text: str = "",
        attachments: Sequence[str] = (),
        chain_family_candidates: Sequence[str] = (),
    ) -> tuple[SkillDefinition, ...]:
        if explicit_names:
            return self.list(
                tuple(str(name).strip() for name in explicit_names if str(name).strip())
            )
        return self.list(
            self.recommend(
                request_text=request_text,
                attachments=attachments,
                chain_family_candidates=chain_family_candidates,
            )
        )

    def render_cards(
        self,
        skills: Sequence[SkillDefinition],
        *,
        max_body_chars: int = 420,
    ) -> str:
        parts: list[str] = []
        for skill in skills:
            body = skill.body.strip()
            if len(body) > max_body_chars:
                body = body[: max_body_chars - 16].rstrip() + "\n[... truncated]"
            parts.append(
                "\n".join(
                    (
                        f"## {skill.name}",
                        f"Description: {skill.description}",
                        f"Path: {skill.path}",
                        body,
                    )
                )
            )
        return "\n\n".join(parts).strip()

    @staticmethod
    def as_input_items(skills: Sequence[SkillDefinition]) -> list[dict[str, str]]:
        return [
            {"type": "skill", "name": skill.name, "path": skill.path}
            for skill in skills
        ]
