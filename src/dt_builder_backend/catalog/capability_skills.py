"""Capability-skill registry for novel/hybrid skeleton composition."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Mapping, Sequence

from dt_builder_backend._paths import app_bundle_layout
from dt_builder_backend.catalog.node_contracts import replaceable_node_names
from dt_builder_backend.catalog.parameter_registry import (
    get_discrete_choice_entry,
    get_parameter_entries,
)
from dt_builder_backend.runtime.component_bindings import handler_nodes_for_component

_SCHEMA_EFFECT_PRESERVE_ANCHOR = "preserve_anchor"
_SCHEMA_EFFECT_REQUIRES_NOVEL_SCHEMA = "requires_novel_schema"
_VALID_SCHEMA_EFFECTS = {
    _SCHEMA_EFFECT_PRESERVE_ANCHOR,
    _SCHEMA_EFFECT_REQUIRES_NOVEL_SCHEMA,
}


@dataclass(frozen=True)
class CapabilitySkill:
    """Deterministic capability skill that composes on top of one anchor family."""

    skill_name: str
    skill_slug: str
    added_components: tuple[str, ...]
    required_components: tuple[str, ...]
    optional_components: tuple[str, ...]
    required_nodes: tuple[str, ...]
    optional_nodes: tuple[str, ...]
    parameter_bounds: Dict[str, tuple[float, float]]
    discrete_choice_defaults: tuple[dict[str, Any], ...]
    scoring_delta: dict[str, Any]
    safety_invariants: tuple[str, ...]
    schema_effect: str
    replacement_seam_hints: tuple[str, ...]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_name": self.skill_name,
            "skill_slug": self.skill_slug,
            "added_components": list(self.added_components),
            "required_components": list(self.required_components),
            "optional_components": list(self.optional_components),
            "required_nodes": list(self.required_nodes),
            "optional_nodes": list(self.optional_nodes),
            "parameter_bounds": {
                key: [float(bounds[0]), float(bounds[1])]
                for key, bounds in self.parameter_bounds.items()
            },
            "discrete_choice_defaults": [
                dict(item) for item in self.discrete_choice_defaults
            ],
            "scoring_delta": dict(self.scoring_delta),
            "safety_invariants": list(self.safety_invariants),
            "schema_effect": self.schema_effect,
            "replacement_seam_hints": list(self.replacement_seam_hints),
            "metadata": dict(self.metadata),
        }


def _ordered_unique(values: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return tuple(ordered)


def _component_nodes(components: Sequence[str]) -> tuple[str, ...]:
    nodes: list[str] = []
    for component in components:
        nodes.extend(handler_nodes_for_component(component))
    return _ordered_unique(nodes)


def _parameter_bounds(
    overrides: Mapping[str, tuple[float, float]],
) -> Dict[str, tuple[float, float]]:
    known_keys = {entry.config_key for entry in get_parameter_entries()}
    bounds: Dict[str, tuple[float, float]] = {}
    for key, value in dict(overrides).items():
        config_key = str(key).strip()
        if config_key not in known_keys:
            raise ValueError(f"unknown_capability_parameter:{config_key}")
        bounds[config_key] = (float(value[0]), float(value[1]))
    return bounds


def _discrete_defaults(
    *items: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    defaults: list[dict[str, Any]] = []
    for item in items:
        payload = dict(item)
        config_key = str(
            payload.get("config_key") or payload.get("parameter") or ""
        ).strip()
        entry = get_discrete_choice_entry(config_key)
        if entry is None:
            raise ValueError(f"unknown_capability_discrete_key:{config_key}")
        payload["config_key"] = entry.canonical_key
        payload["parameter"] = entry.canonical_key
        payload.setdefault("component", entry.consuming_node)
        options = tuple(
            str(option).strip()
            for option in payload.get("options", ())
            if str(option).strip()
        )
        if not options:
            raise ValueError(
                f"capability_discrete_options_required:{entry.canonical_key}"
            )
        payload["options"] = list(options)
        default_value = str(payload.get("default", "")).strip()
        if default_value and default_value not in options:
            raise ValueError(
                f"capability_discrete_default_not_in_options:{entry.canonical_key}:{default_value}"
            )
        if not default_value:
            payload["default"] = options[0]
        defaults.append(payload)
    return tuple(defaults)


def _skill_metadata(skill_slug: str) -> dict[str, Any]:
    return {
        "skill_path": str(
            (app_bundle_layout(__file__)["skills"] / skill_slug / "SKILL.md").resolve()
        ),
    }


def _with_discovery_metadata(
    skill_slug: str,
    discovery_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    metadata = _skill_metadata(skill_slug)
    if discovery_metadata:
        metadata["discovery"] = dict(discovery_metadata)
    return metadata


def _build_scoring_delta(
    *, constraints: Sequence[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    return {
        "constraints": [
            dict(item) for item in constraints if isinstance(item, Mapping)
        ],
    }


_REPLACEABLE_SEAMS = replaceable_node_names()


def _validate_replacement_hints(hints: Sequence[str]) -> tuple[str, ...]:
    normalized = _ordered_unique(hints)
    invalid = [hint for hint in normalized if hint not in _REPLACEABLE_SEAMS]
    if invalid:
        raise ValueError(
            f"capability_replacement_seam_not_replaceable:{','.join(invalid)}"
        )
    return normalized


def _capability_skill(
    *,
    skill_name: str,
    skill_slug: str,
    added_components: Sequence[str],
    required_components: Sequence[str],
    optional_components: Sequence[str] = (),
    parameter_bounds: Mapping[str, tuple[float, float]] | None = None,
    discrete_choice_defaults: Sequence[Mapping[str, Any]] = (),
    scoring_delta: Mapping[str, Any] | None = None,
    safety_invariants: Sequence[str] = (),
    schema_effect: str = _SCHEMA_EFFECT_PRESERVE_ANCHOR,
    replacement_seam_hints: Sequence[str] = (),
    discovery_metadata: Mapping[str, Any] | None = None,
) -> CapabilitySkill:
    if schema_effect not in _VALID_SCHEMA_EFFECTS:
        raise ValueError(f"unsupported_schema_effect:{schema_effect}")
    added = _ordered_unique(added_components)
    required = _ordered_unique(required_components)
    optional = _ordered_unique(optional_components)
    return CapabilitySkill(
        skill_name=skill_name,
        skill_slug=skill_slug,
        added_components=added,
        required_components=required,
        optional_components=optional,
        required_nodes=_component_nodes(required),
        optional_nodes=_component_nodes(optional),
        parameter_bounds=_parameter_bounds(parameter_bounds or {}),
        discrete_choice_defaults=_discrete_defaults(*discrete_choice_defaults),
        scoring_delta=dict(scoring_delta or {}),
        safety_invariants=_ordered_unique(safety_invariants),
        schema_effect=schema_effect,
        replacement_seam_hints=_validate_replacement_hints(replacement_seam_hints),
        metadata=_with_discovery_metadata(skill_slug, discovery_metadata),
    )


_REGISTRY: Dict[str, CapabilitySkill] = {
    "rollup_l2": _capability_skill(
        skill_name="rollup_l2",
        skill_slug="capability-rollup-l2",
        added_components=("l2",),
        required_components=("l2",),
        parameter_bounds={
            "l2_batch_size": (100.0, 5_000.0),
            "block_interval_sec": (2.0, 30.0),
        },
        scoring_delta=_build_scoring_delta(
            constraints=(
                {
                    "rule_id": "throughput_floor",
                    "metric": "tps",
                    "op": ">=",
                    "value": 1.0,
                },
            ),
        ),
        safety_invariants=("l2 backlog must remain finite",),
        replacement_seam_hints=("execution", "mempool"),
    ),
    "da_bridge": _capability_skill(
        skill_name="da_bridge",
        skill_slug="capability-da-bridge",
        added_components=("bridges",),
        required_components=("bridges",),
        parameter_bounds={
            "block_interval_sec": (1.0, 20.0),
        },
        safety_invariants=("DA posting must not exceed block availability budget",),
        replacement_seam_hints=("execution",),
    ),
    "ibc_messaging": _capability_skill(
        skill_name="ibc_messaging",
        skill_slug="capability-ibc-messaging",
        added_components=("ibc",),
        required_components=("ibc",),
        parameter_bounds={
            "ibc_message_ratio": (0.05, 0.35),
        },
        discrete_choice_defaults=(
            {
                "config_key": "consensus_technique",
                "options": ("bft", "pos"),
                "default": "bft",
            },
        ),
        scoring_delta=_build_scoring_delta(
            constraints=(
                {
                    "rule_id": "throughput_floor",
                    "metric": "tps",
                    "op": ">=",
                    "value": 1.0,
                },
            ),
        ),
        safety_invariants=("IBC message failures must remain bounded",),
        replacement_seam_hints=("consensus", "execution"),
    ),
    "governance": _capability_skill(
        skill_name="governance",
        skill_slug="capability-governance",
        added_components=("governance",),
        required_components=("governance",),
        parameter_bounds={
            "governance_participation_rate": (0.2, 0.9),
        },
        discrete_choice_defaults=(
            {
                "config_key": "consensus_technique",
                "options": ("bft",),
                "default": "bft",
            },
        ),
        safety_invariants=("Governance participation must remain non-zero",),
        replacement_seam_hints=("consensus",),
    ),
    "mev_pbs": _capability_skill(
        skill_name="mev_pbs",
        skill_slug="capability-mev-pbs",
        added_components=("mev_pbs",),
        required_components=("mev_pbs",),
        parameter_bounds={
            "builder_efficiency": (0.4, 1.0),
            "mev_search_budget_ms": (100.0, 12_000.0),
            "mev_candidate_bundle_limit": (1.0, 16.0),
            "mev_pruning_threshold": (-5.0, 5.0),
            "mev_conflict_penalty": (0.0, 5.0),
            "mev_surrogate_fee_weight": (0.25, 2.0),
            "mev_latency_penalty_weight": (0.0, 2.0),
            "mev_timeout_reserve_ms": (0.0, 3_000.0),
            "mev_risk_cap": (0.0, 5_000.0),
        },
        safety_invariants=("Builder efficiency must remain within declared bounds",),
        replacement_seam_hints=("mempool", "execution"),
    ),
    "congestion": _capability_skill(
        skill_name="congestion",
        skill_slug="congestion-regime-modeling",
        added_components=("mempool", "network", "execution"),
        required_components=("mempool", "network", "execution"),
        parameter_bounds={
            "congestion_traffic_rate_multiplier": (0.5, 2.0),
            "congestion_queue_threshold": (100.0, 5_000.0),
            "congestion_backpressure_coeff": (0.0, 1.0),
            "congestion_elasticity_exponent": (0.5, 3.0),
            "congestion_latency_sensitivity": (0.1, 5.0),
        },
        scoring_delta=_build_scoring_delta(
            constraints=(
                {
                    "rule_id": "throughput_floor",
                    "metric": "congestion_throughput_tps",
                    "op": ">=",
                    "value": 1.0,
                },
                {
                    "rule_id": "queue_depth_budget",
                    "metric": "congestion_queue_depth_txs",
                    "op": "<=",
                    "value": 5_000.0,
                },
            ),
        ),
        safety_invariants=("Congestion queue depth must remain finite",),
        replacement_seam_hints=("mempool", "execution"),
        discovery_metadata={
            "objective_families": (
                "congestion_breakdown",
                "queue_depth_stability",
                "latency_explosion",
            ),
            "runtime_metrics": (
                "congestion_throughput_tps",
                "congestion_queue_depth_txs",
                "congestion_latency_ms",
            ),
            "guardrail_links": ("throughput_floor", "queue_depth_budget"),
            "capability_tags": ("congestion", "mempool", "peak_load"),
        },
    ),
    "program_runtime": _capability_skill(
        skill_name="program_runtime",
        skill_slug="capability-program-runtime",
        added_components=("programs",),
        required_components=("programs",),
        parameter_bounds={
            "program_invocation_ratio": (0.1, 0.9),
            "program_failure_rate": (0.0, 0.3),
            "block_interval_sec": (1.0, 20.0),
        },
        scoring_delta=_build_scoring_delta(
            constraints=(
                {
                    "rule_id": "throughput_floor",
                    "metric": "tps",
                    "op": ">=",
                    "value": 1.0,
                },
            ),
        ),
        safety_invariants=("Program failures must remain bounded",),
        replacement_seam_hints=("execution",),
    ),
}


def get_capability_skill(skill_name: str) -> CapabilitySkill:
    normalized = str(skill_name or "").strip().lower().replace("-", "_")
    if normalized not in _REGISTRY:
        raise ValueError(f"unsupported_capability_skill:{skill_name}")
    return _REGISTRY[normalized]


def capability_skill_names() -> tuple[str, ...]:
    return tuple(_ordered_unique(_REGISTRY.keys()))


def capability_skill_manifest() -> list[dict[str, Any]]:
    return [skill.to_dict() for skill in _REGISTRY.values()]


def capability_discovery_metadata(skill_names: Sequence[str] = ()) -> dict[str, Any]:
    names = tuple(skill_names) or tuple(_REGISTRY)
    metadata: dict[str, Any] = {}
    for skill_name in names:
        skill = get_capability_skill(skill_name)
        discovery = dict(skill.metadata.get("discovery", {}) or {})
        if discovery:
            metadata[skill.skill_name] = discovery
    return metadata


def capability_skill_prompt_fragment(skill_names: Sequence[str]) -> str:
    lines: list[str] = []
    for skill_name in skill_names:
        skill = get_capability_skill(skill_name)
        lines.append(f"Capability skill: {skill.skill_name}")
        lines.append(f"- Added components: {', '.join(skill.added_components)}")
        lines.append(f"- Required components: {', '.join(skill.required_components)}")
        lines.append(f"- Schema effect: {skill.schema_effect}")
        if skill.replacement_seam_hints:
            lines.append(
                f"- Replacement seam hints: {', '.join(skill.replacement_seam_hints)}"
            )
        if skill.parameter_bounds:
            lines.append(
                f"- Parameter keys: {', '.join(skill.parameter_bounds.keys())}"
            )
    return "\n".join(lines)


__all__ = [
    "CapabilitySkill",
    "capability_discovery_metadata",
    "capability_skill_manifest",
    "capability_skill_names",
    "capability_skill_prompt_fragment",
    "get_capability_skill",
]
