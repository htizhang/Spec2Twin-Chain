"""Family-aware reference-skill registry for compiler-driven skeleton resolution."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

from dt_builder_backend._paths import app_bundle_layout
from dt_builder_backend.catalog.aliases import canonicalize_chain_profile
from dt_builder_backend.catalog.parameter_registry import get_parameter_entries
from dt_builder_backend.runtime.component_bindings import handler_nodes_for_component

_PARENTHETICAL_ANNOTATION_RE = re.compile(r"\s*\([^)]*\)")

_FAMILY_ALIASES = {
    "bitcoin": "bitcoin",
    "bitcoin-reference": "bitcoin",
    "bitcoin_reference": "bitcoin",
    "evm-pos": "evm_pos",
    "evm_pos": "evm_pos",
    "evm-pow": "evm_pow",
    "evm_pow": "evm_pow",
    "solana": "solana",
    "tendermint": "tendermint",
}

_PROFILE_BY_FAMILY = {
    "bitcoin": "bitcoin",
    "evm_pos": "evm-pos",
    "evm_pow": "evm-pow",
    "solana": "solana",
    "tendermint": "tendermint",
}

_SHIPPED_FAMILIES = ("bitcoin", "evm_pos", "evm_pow", "solana", "tendermint")


@dataclass(frozen=True)
class ReferenceSkill:
    """Deterministic reference skill for one shipped blockchain family."""

    family_name: str
    profile_name: str
    skill_slug: str
    resolved_skill_set: tuple[str, ...]
    canonical_components: tuple[str, ...]
    required_components: tuple[str, ...]
    optional_components: tuple[str, ...]
    required_nodes: tuple[str, ...]
    optional_nodes: tuple[str, ...]
    allowed_replacement_seams: tuple[str, ...]
    default_execution_schema: str
    default_parameter_keys: tuple[str, ...]
    default_parameter_bounds: Dict[str, tuple[float, float]]
    default_objectives: Dict[str, float]
    default_constraints: tuple[dict[str, Any], ...]
    safety_invariants: tuple[str, ...]
    scoring_defaults: Dict[str, Any] = field(default_factory=dict)
    profile_kpi_targets: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family_name": self.family_name,
            "profile_name": self.profile_name,
            "skill_slug": self.skill_slug,
            "resolved_skill_set": list(self.resolved_skill_set),
            "canonical_components": list(self.canonical_components),
            "required_components": list(self.required_components),
            "optional_components": list(self.optional_components),
            "required_nodes": list(self.required_nodes),
            "optional_nodes": list(self.optional_nodes),
            "allowed_replacement_seams": list(self.allowed_replacement_seams),
            "default_execution_schema": self.default_execution_schema,
            "default_parameter_keys": list(self.default_parameter_keys),
            "default_parameter_bounds": {
                key: [float(bounds[0]), float(bounds[1])]
                for key, bounds in self.default_parameter_bounds.items()
            },
            "default_objectives": dict(self.default_objectives),
            "default_constraints": [dict(item) for item in self.default_constraints],
            "safety_invariants": list(self.safety_invariants),
            "scoring_defaults": dict(self.scoring_defaults),
            "profile_kpi_targets": dict(self.profile_kpi_targets),
            "metadata": dict(self.metadata),
        }


def _ordered_unique(values: Sequence[str]) -> tuple[str, ...]:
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


def _parameter_bounds(keys: Sequence[str]) -> Dict[str, tuple[float, float]]:
    bounds: Dict[str, tuple[float, float]] = {}
    for key in keys:
        entries = [
            entry for entry in get_parameter_entries() if entry.config_key == key
        ]
        if not entries:
            continue
        entry = entries[0]
        if entry.typical_range is None:
            continue
        bounds[entry.config_key] = (
            float(entry.typical_range[0]),
            float(entry.typical_range[1]),
        )
    return bounds


def _profile_invariants(raw_profile: Mapping[str, Any]) -> tuple[str, ...]:
    invariants: list[str] = []
    for items in dict(raw_profile.get("invariants", {}) or {}).values():
        if not isinstance(items, list):
            continue
        invariants.extend(str(item) for item in items if str(item).strip())
    return _ordered_unique(invariants)


def _profile_targets(raw_profile: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        str(key): dict(value)
        for key, value in dict(raw_profile.get("kpi_targets", {}) or {}).items()
        if isinstance(value, Mapping)
    }


def _skill_path(skill_slug: str) -> str:
    return str(
        (app_bundle_layout(__file__)["skills"] / skill_slug / "SKILL.md").resolve()
    )


def _skill_metadata(
    family_name: str,
    profile_name: str,
    skill_slug: str,
    raw_profile: Mapping[str, Any],
) -> Dict[str, Any]:
    return {
        "family_name": family_name,
        "profile_name": profile_name,
        "compatibility_profile": family_name == "bitcoin"
        and canonicalize_chain_profile(profile_name) == "bitcoin-reference",
        "profile_description": str(raw_profile.get("description", "")).strip(),
        "skill_path": _skill_path(skill_slug),
    }


def _raw_profile_payload(profile_name: str) -> Mapping[str, Any]:
    profile_path = (
        Path(__file__).resolve().parent
        / "profiles"
        / f"{profile_name.replace('-', '_')}.json"
    )
    import json

    with profile_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return dict(payload)


def _reference_skill(
    *,
    family_name: str,
    profile_name: str,
    skill_slug: str,
    canonical_components: Sequence[str],
    required_components: Sequence[str],
    optional_components: Sequence[str],
    allowed_replacement_seams: Sequence[str],
    default_execution_schema: str,
    default_parameter_keys: Sequence[str],
    default_constraints: Sequence[Mapping[str, Any]],
    raw_profile: Mapping[str, Any],
) -> ReferenceSkill:
    required = _ordered_unique(required_components)
    optional = _ordered_unique(optional_components)
    parameter_keys = _ordered_unique(default_parameter_keys)
    return ReferenceSkill(
        family_name=family_name,
        profile_name=profile_name,
        skill_slug=skill_slug,
        resolved_skill_set=("blockchain-component-catalog", skill_slug),
        canonical_components=_ordered_unique(canonical_components),
        required_components=required,
        optional_components=optional,
        required_nodes=_component_nodes(required),
        optional_nodes=_component_nodes(optional),
        allowed_replacement_seams=_ordered_unique(allowed_replacement_seams),
        default_execution_schema=default_execution_schema,
        default_parameter_keys=parameter_keys,
        default_parameter_bounds=_parameter_bounds(parameter_keys),
        default_objectives={"blocksim_fit_error": 1.0},
        default_constraints=tuple(dict(item) for item in default_constraints),
        safety_invariants=_profile_invariants(raw_profile),
        scoring_defaults={"primary_progress_metric": "blocksim_fit_error"},
        profile_kpi_targets=_profile_targets(raw_profile),
        metadata=_skill_metadata(family_name, profile_name, skill_slug, raw_profile),
    )


def _build_bitcoin_reference_skill(raw_profile: Mapping[str, Any]) -> ReferenceSkill:
    return _reference_skill(
        family_name="bitcoin",
        profile_name="bitcoin",
        skill_slug="reference-family-bitcoin",
        canonical_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "mining",
            "fee_market",
            "agents",
            "telemetry",
        ),
        required_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "mining",
            "telemetry",
        ),
        optional_components=("fee_market", "agents"),
        allowed_replacement_seams=("mempool", "consensus", "mining", "execution"),
        default_execution_schema="btc_block_v1",
        default_parameter_keys=(
            "block_interval_sec",
            "pow_hash_rate",
            "pow_difficulty",
            "mempool_max_size",
            "block_size_bytes",
            "bytes_per_tx",
        ),
        default_constraints=({"metric": "block_time_avg", "op": "<=", "value": 720.0},),
        raw_profile=raw_profile,
    )


def _build_evm_pos_reference_skill(raw_profile: Mapping[str, Any]) -> ReferenceSkill:
    return _reference_skill(
        family_name="evm_pos",
        profile_name="evm-pos",
        skill_slug="reference-family-evm-pos",
        canonical_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "fee_market",
            "mev_pbs",
            "staking",
            "oracles",
            "bridges",
            "l2",
            "protocols",
            "agents",
            "telemetry",
        ),
        required_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "staking",
            "telemetry",
        ),
        optional_components=(
            "fee_market",
            "mev_pbs",
            "oracles",
            "bridges",
            "l2",
            "protocols",
            "agents",
        ),
        allowed_replacement_seams=("mempool", "consensus", "execution"),
        default_execution_schema="evm_pos_block_v1",
        default_parameter_keys=(
            "block_interval_sec",
            "block_gas_limit",
            "base_tx_per_tick",
            "mempool_max_size",
            "validator_count",
            "builder_efficiency",
        ),
        default_constraints=({"metric": "finality_time", "op": "<=", "value": 768.0},),
        raw_profile=raw_profile,
    )


def _build_evm_pow_reference_skill(raw_profile: Mapping[str, Any]) -> ReferenceSkill:
    return _reference_skill(
        family_name="evm_pow",
        profile_name="evm-pow",
        skill_slug="reference-family-evm-pow",
        canonical_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "fee_market",
            "mev_pbs",
            "mining",
            "oracles",
            "bridges",
            "protocols",
            "agents",
            "telemetry",
        ),
        required_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "mining",
            "telemetry",
        ),
        optional_components=(
            "fee_market",
            "mev_pbs",
            "oracles",
            "bridges",
            "protocols",
            "agents",
        ),
        allowed_replacement_seams=("mempool", "consensus", "mining", "execution"),
        default_execution_schema="evm_pow_block_v1",
        default_parameter_keys=(
            "block_interval_sec",
            "pow_hash_rate",
            "pow_difficulty",
            "block_gas_limit",
            "base_tx_per_tick",
            "mempool_max_size",
            "network_latency_ms",
            "fee_per_tx",
            "gas_per_tx",
        ),
        default_constraints=({"metric": "block_time_avg", "op": "<=", "value": 20.0},),
        raw_profile=raw_profile,
    )


def _build_solana_reference_skill(raw_profile: Mapping[str, Any]) -> ReferenceSkill:
    return _reference_skill(
        family_name="solana",
        profile_name="solana",
        skill_slug="reference-family-solana",
        canonical_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "fee_market",
            "staking",
            "programs",
            "agents",
            "telemetry",
        ),
        required_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "staking",
            "programs",
            "telemetry",
        ),
        optional_components=("fee_market", "agents"),
        allowed_replacement_seams=("mempool", "consensus", "execution"),
        default_execution_schema="solana_block_v1",
        default_parameter_keys=(
            "block_interval_sec",
            "base_tx_per_tick",
            "mempool_max_size",
            "validator_count",
            "program_invocation_ratio",
            "program_failure_rate",
        ),
        default_constraints=({"metric": "tps", "op": ">=", "value": 1.0},),
        raw_profile=raw_profile,
    )


def _build_tendermint_reference_skill(
    raw_profile: Mapping[str, Any],
) -> ReferenceSkill:
    return _reference_skill(
        family_name="tendermint",
        profile_name="tendermint",
        skill_slug="reference-family-tendermint",
        canonical_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "fee_market",
            "staking",
            "governance",
            "ibc",
            "protocols",
            "agents",
            "telemetry",
        ),
        required_components=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "staking",
            "governance",
            "ibc",
            "telemetry",
        ),
        optional_components=("fee_market", "protocols", "agents"),
        allowed_replacement_seams=("mempool", "consensus", "execution"),
        default_execution_schema="tendermint_block_v1",
        default_parameter_keys=(
            "block_interval_sec",
            "base_tx_per_tick",
            "mempool_max_size",
            "validator_count",
            "governance_participation_rate",
            "ibc_message_ratio",
        ),
        default_constraints=({"metric": "finality_time", "op": "<=", "value": 12.0},),
        raw_profile=raw_profile,
    )


_REFERENCE_SKILL_BUILDERS = {
    "bitcoin": _build_bitcoin_reference_skill,
    "evm_pos": _build_evm_pos_reference_skill,
    "evm_pow": _build_evm_pow_reference_skill,
    "solana": _build_solana_reference_skill,
    "tendermint": _build_tendermint_reference_skill,
}


def _build_registry() -> Dict[str, ReferenceSkill]:
    raw_profiles = {
        family: _raw_profile_payload(_PROFILE_BY_FAMILY[family])
        for family in _SHIPPED_FAMILIES
    }
    return {
        family: _REFERENCE_SKILL_BUILDERS[family](raw_profiles[family])
        for family in _SHIPPED_FAMILIES
    }


_REGISTRY = _build_registry()


def canonical_reference_family(profile_or_family: str) -> str:
    """Map a profile name or family alias to the canonical reference family.

    Strips parenthetical annotations (e.g. "evm_pow (primary canonical target)")
    before normalizing, so LLM-authored chain-family candidates with inline
    commentary resolve correctly.
    """
    raw = _PARENTHETICAL_ANNOTATION_RE.sub("", str(profile_or_family or "")).strip()
    normalized = canonicalize_chain_profile(raw)
    return _FAMILY_ALIASES.get(normalized, normalized.replace("-", "_"))


def get_reference_skill(profile_or_family: str) -> ReferenceSkill:
    """Return the reference skill for one shipped family."""
    family_name = canonical_reference_family(profile_or_family)
    if family_name not in _REGISTRY:
        raise ValueError(f"unsupported_reference_family:{profile_or_family}")
    return _REGISTRY[family_name]


def shipped_reference_families() -> tuple[str, ...]:
    """Return canonical shipped family names used by the Tier 3 pilot."""
    return tuple(_SHIPPED_FAMILIES)


def reference_skill_prompt_fragment(profile_or_family: str) -> str:
    """Render a structured fragment for bounded skeleton authoring prompts."""
    skill = get_reference_skill(profile_or_family)
    lines = [
        f"Reference family: {skill.family_name}",
        f"Profile name: {skill.profile_name}",
        f"Resolved skills: {', '.join(skill.resolved_skill_set)}",
        f"Canonical components: {', '.join(skill.canonical_components)}",
        f"Required components: {', '.join(skill.required_components)}",
        f"Optional components: {', '.join(skill.optional_components)}",
        f"Allowed replacement seams: {', '.join(skill.allowed_replacement_seams)}",
        f"Default execution schema: {skill.default_execution_schema}",
    ]
    if skill.default_parameter_keys:
        lines.append(
            f"Default parameter surface: {', '.join(skill.default_parameter_keys)}"
        )
    if skill.safety_invariants:
        lines.append(f"Key invariants: {', '.join(skill.safety_invariants[:8])}")
    return "\n".join(lines)


def reference_skill_manifest() -> list[dict[str, Any]]:
    """Return the registry as plain dictionaries for reports/tests."""
    return [skill.to_dict() for skill in _REGISTRY.values()]


__all__ = [
    "ReferenceSkill",
    "canonical_reference_family",
    "get_reference_skill",
    "reference_skill_manifest",
    "reference_skill_prompt_fragment",
    "shipped_reference_families",
]
