"""Reference catalog and seed-template registry for prompt assembly."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Sequence

from dt_builder_backend._paths import app_bundle_layout

from .contracts import RequestPack, SeedTemplate


@dataclass(frozen=True)
class ProfileReference:
    name: str
    description: str
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ComponentReference:
    name: str
    description: str
    category: str
    dependencies: tuple[str, ...] = field(default_factory=tuple)
    conflicts: tuple[str, ...] = field(default_factory=tuple)
    runtime_node: str = ""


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


class ReferenceCatalog:
    def __init__(self, project_root: str | Path | None = None) -> None:
        self.project_root = (
            Path(project_root).resolve() if project_root is not None else None
        )
        try:
            import dt_builder_backend.catalog as backend_catalog_module

            self.catalog_root = Path(backend_catalog_module.__file__).resolve().parent
        except Exception:
            fallback_root = self.project_root or Path.cwd().resolve()
            self.catalog_root = fallback_root / "src" / "dt_builder_backend" / "catalog"
        self.seed_root = app_bundle_layout(__file__)["seeds"]
        self.profiles = self._load_profiles()
        self.components = self._load_components()
        self.seed_templates = self._load_seeds()
        self.replaceable_nodes = ("mempool", "consensus", "execution", "mining")

    def _load_profiles(self) -> tuple[ProfileReference, ...]:
        root = self.catalog_root / "profiles"
        references: list[ProfileReference] = []
        for path in sorted(root.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            references.append(
                ProfileReference(
                    name=str(payload.get("profile_name", path.stem)),
                    description=str(payload.get("description", "")),
                    enabled_modules=tuple(
                        str(item) for item in payload.get("enabled_modules", []) or []
                    ),
                )
            )
        return tuple(references)

    def _load_components(self) -> tuple[ComponentReference, ...]:
        root = self.catalog_root / "manifests"
        references: list[ComponentReference] = []
        for path in sorted(root.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            runtime_binding = dict(payload.get("runtime_binding", {}) or {})
            references.append(
                ComponentReference(
                    name=str(payload.get("id", path.stem)),
                    description=str(payload.get("description", "")),
                    category=str(payload.get("category", "unknown")),
                    dependencies=tuple(
                        str(item) for item in payload.get("dependencies", []) or []
                    ),
                    conflicts=tuple(
                        str(item) for item in payload.get("conflicts", []) or []
                    ),
                    runtime_node=str(runtime_binding.get("node", "")),
                )
            )
        return tuple(references)

    def _load_seeds(self) -> tuple[SeedTemplate, ...]:
        seeds: list[SeedTemplate] = []
        if not self.seed_root.exists():
            return tuple()
        for path in sorted(self.seed_root.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            seeds.append(
                SeedTemplate(
                    name=str(payload.get("name", path.stem)),
                    kind=str(payload.get("kind", "family")),
                    description=str(payload.get("description", "")),
                    match=dict(payload.get("match", {}) or {}),
                    recommended_skill_names=tuple(
                        str(item)
                        for item in payload.get("recommended_skill_names", []) or []
                    ),
                    catalog_refs=tuple(
                        str(item) for item in payload.get("catalog_refs", []) or []
                    ),
                    draft_seed=dict(payload.get("draft_seed", {}) or {}),
                    prompt_notes=tuple(
                        str(item) for item in payload.get("prompt_notes", []) or []
                    ),
                    priority=int(payload.get("priority", 0) or 0),
                    metadata=dict(payload.get("metadata", {}) or {}),
                )
            )
        return tuple(seeds)

    def to_dict(self) -> dict[str, Any]:
        return {
            "profiles": [
                {
                    "name": item.name,
                    "description": item.description,
                    "enabled_modules": list(item.enabled_modules),
                }
                for item in self.profiles
            ],
            "components": [
                {
                    "name": item.name,
                    "description": item.description,
                    "category": item.category,
                    "dependencies": list(item.dependencies),
                    "conflicts": list(item.conflicts),
                    "runtime_node": item.runtime_node,
                }
                for item in self.components
            ],
            "seeds": [item.to_dict() for item in self.seed_templates],
            "replaceable_nodes": list(self.replaceable_nodes),
        }

    def render_summary(self, *, max_components: int = 19) -> str:
        profile_lines = [f"- {item.name}: {item.description}" for item in self.profiles]
        component_lines = []
        for item in self.components[:max_components]:
            dependency_text = ", ".join(item.dependencies) or "none"
            component_lines.append(
                f"- {item.name} ({item.category}; deps: {dependency_text}): {item.description}"
            )
        return "\n".join(
            (
                "Reference catalog summary:",
                "Built-in components remain canonical execution templates and compiler anchors.",
                "They are references/templates during authoring, not the only valid authoring path.",
                "Replaceable runtime nodes: " + ", ".join(self.replaceable_nodes),
                "",
                "Shipped chain profiles:",
                *profile_lines,
                "",
                "Canonical component references:",
                *component_lines,
            )
        ).strip()

    def render_seed_bundle(self, seeds: tuple[SeedTemplate, ...]) -> str:
        if not seeds:
            return "No explicit seed templates selected."
        parts: list[str] = ["Selected seed templates:"]
        for seed in seeds:
            parts.append(f"- {seed.name} ({seed.kind}): {seed.description}")
            if seed.catalog_refs:
                parts.append("  Catalog refs: " + ", ".join(seed.catalog_refs))
            if seed.prompt_notes:
                parts.append("  Notes: " + " | ".join(seed.prompt_notes))
            if seed.draft_seed:
                parts.append(
                    "  Draft seed:\n"
                    + json.dumps(dict(seed.draft_seed), indent=2, sort_keys=True)
                )
        return "\n".join(parts).strip()

    def render_parameter_surface(
        self, family_candidates: Sequence[str] = ()
    ) -> str:
        candidates = [str(item).strip() for item in family_candidates if str(item).strip()]
        if not candidates:
            return ""
        try:
            from dt_builder_backend.catalog.reference_skills import (
                canonical_reference_family,
                get_reference_skill,
            )
            from dt_builder_backend.catalog.parameter_registry import (
                get_discrete_choice_entries,
            )
        except ImportError:
            return (
                "Canonical parameter surface unavailable: failed to load backend "
                "reference skill metadata."
            )
        family = canonical_reference_family(candidates[0])
        skill = get_reference_skill(family)
        discrete_choice_keys: set[str] = set()
        for entry in get_discrete_choice_entries():
            entry_key = str(
                getattr(entry, "canonical_key", "")
                or getattr(entry, "config_key", "")
            ).strip()
            if entry_key:
                discrete_choice_keys.add(entry_key)
        bounds_lines = [
            f"- {key}: [{float(bounds[0])}, {float(bounds[1])}]"
            for key, bounds in skill.default_parameter_bounds.items()
        ]
        return "\n".join(
            (
                "Canonical parameter surface:",
                "- Prefer these canonical tunable parameter keys: "
                + ", ".join(skill.default_parameter_keys),
                "Canonical parameter bounds:",
                *bounds_lines,
                "Canonical discrete choices:",
                "- Supported discrete choice keys: "
                + (
                    ", ".join(sorted(discrete_choice_keys))
                    if discrete_choice_keys
                    else "(none)"
                ),
                "- If a discrete choice is not necessary, leave it empty rather than inventing profile or policy selector keys.",
                "- Default objective ids: "
                + ", ".join(str(key) for key in skill.default_objectives.keys()),
                "- Allowed replacement seams: "
                + ", ".join(skill.allowed_replacement_seams),
                "- Do not invent additional parameter keys unless the backend catalog explicitly supports them.",
            )
        ).strip()

    def select_seed_bundles(
        self, request_pack: RequestPack
    ) -> tuple[tuple[SeedTemplate, ...], ...]:
        haystack = " ".join(
            (
                request_pack.normalized_problem,
                *request_pack.evidence_summary,
                *request_pack.requested_outcomes,
                *request_pack.evaluation_signals,
            )
        )
        tokens = _token_set(haystack)
        family_candidates = [
            str(item).strip().lower() for item in request_pack.chain_family_candidates
        ]

        family_matches = self._rank_seeds(
            kind="family", tokens=tokens, family_candidates=family_candidates
        )
        capability_matches = self._rank_seeds(
            kind="capability", tokens=tokens, family_candidates=family_candidates
        )
        evaluation_matches = self._rank_seeds(
            kind="evaluation", tokens=tokens, family_candidates=family_candidates
        )

        top_capability = capability_matches[0] if capability_matches else None
        top_evaluation = evaluation_matches[0] if evaluation_matches else None

        bundles: list[tuple[SeedTemplate, ...]] = []

        def add_bundle(items: tuple[SeedTemplate | None, ...]) -> None:
            filtered = tuple(item for item in items if item is not None)
            if not filtered:
                return
            if filtered not in bundles:
                bundles.append(filtered)

        if family_matches:
            add_bundle((family_matches[0], top_capability, top_evaluation))
            for family in family_matches[1:]:
                add_bundle((family, top_capability, top_evaluation))
        elif top_capability or top_evaluation:
            add_bundle((top_capability, top_evaluation))

        for capability in capability_matches[1:]:
            add_bundle(
                (
                    family_matches[0] if family_matches else None,
                    capability,
                    top_evaluation,
                )
            )
        for evaluation in evaluation_matches[1:]:
            add_bundle(
                (
                    family_matches[0] if family_matches else None,
                    top_capability,
                    evaluation,
                )
            )

        return tuple(bundle[:3] for bundle in bundles)

    def bundle_for_candidate(
        self,
        request_pack: RequestPack,
        *,
        candidate_index: int,
    ) -> tuple[SeedTemplate, ...]:
        bundles = self.select_seed_bundles(request_pack)
        if not bundles:
            return tuple()
        position = candidate_index - 1
        if position < len(bundles):
            return bundles[position]
        return bundles[0]

    def _rank_seeds(
        self,
        *,
        kind: str,
        tokens: set[str],
        family_candidates: list[str],
    ) -> list[SeedTemplate]:
        scored: list[tuple[int, str, SeedTemplate]] = []
        for seed in self.seed_templates:
            if seed.kind != kind:
                continue
            score = seed.priority
            chain_profiles = [
                str(item).strip().lower()
                for item in list(seed.match.get("chain_profiles", []) or [])
                if str(item).strip()
            ]
            if kind == "family" and family_candidates:
                if not chain_profiles or not any(
                    candidate in chain_profiles for candidate in family_candidates
                ):
                    continue
            for index, candidate in enumerate(family_candidates):
                if candidate in chain_profiles:
                    score += 100 - index
            for token in list(seed.match.get("tokens", []) or []):
                normalized = str(token).strip().lower()
                if normalized and normalized in tokens:
                    score += 10
            if score > 0:
                scored.append((score, seed.name, seed))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in scored]
