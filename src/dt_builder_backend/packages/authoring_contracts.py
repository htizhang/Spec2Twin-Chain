"""Deterministic authoring-contract compilation for skeletons and components."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Dict, Mapping, Sequence

from dt_builder_backend.catalog.capability_skills import (
    CapabilitySkill,
    get_capability_skill,
)
from dt_builder_backend.catalog.components import normalize_enabled_modules
from dt_builder_backend.catalog.block_schemas import get_block_schema
from dt_builder_backend.catalog.reference_skills import (
    ReferenceSkill,
    canonical_reference_family,
    get_reference_skill,
)
from dt_builder_backend.catalog.node_contracts import get_node_contract, is_replaceable
from dt_builder_backend.catalog.parameter_registry import (
    DiscreteChoiceEntry,
    ParameterEntry,
    get_discrete_choice_entries,
    get_discrete_choice_entry,
    get_parameter_entries,
    get_parameter_entry,
    parameter_registry_prompt_fragment,
)
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE
from dt_builder_backend.interfaces import ComponentSpec
from dt_builder_backend.packages.parameter_admission import (
    PackageScopedParameterSpec,
    normalize_package_scoped_parameter_specs,
)
from dt_builder_backend.runtime.custom_components import normalize_runtime_prefix
from dt_builder_backend.runtime.component_bindings import handler_nodes_for_component

_OVERLAY_MODE = "overlay"
_REPLACE_MODE = "replace"
_SCHEMA_EFFECT_PRESERVE_ANCHOR = "preserve_anchor"
_SCHEMA_EFFECT_REQUIRES_NOVEL_SCHEMA = "requires_novel_schema"
_STATE_READ_ORDER = {
    "runtime": 0,
    "config": 1,
    "block_history": 2,
    "tick": 3,
    "max_ticks": 4,
}
_RUNTIME_KEY_ORDER = {
    "pending_txs": 0,
    "mempool_utilization": 1,
    "consensus_allows_block": 2,
    "pow_hash_rate": 3,
    "pow_difficulty": 4,
    "mined_blocks": 5,
    "last_executed_txs": 6,
    "last_block_size_bytes": 7,
    "core_blocks": 8,
    "core_tx_total": 9,
    "core_fees_total": 10,
    "core_gas_total": 11,
}


def _normalize_component_name(name: str) -> str:
    lowered = str(name or "").strip().lower().replace("-", "_")
    normalized = re.sub(r"[^a-z0-9_]+", "_", lowered)
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    if not normalized:
        raise ValueError("component_name_required")
    if normalized[0].isdigit():
        normalized = f"c_{normalized}"
    return normalized


def _normalize_component_mode(value: Any) -> str:
    normalized = str(value or _OVERLAY_MODE).strip().lower()
    return _REPLACE_MODE if normalized == _REPLACE_MODE else _OVERLAY_MODE


def _normalize_optional_component_name(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return _normalize_component_name(text)


def _coerce_choice_key(item: Mapping[str, Any]) -> str | None:
    for key in ("config_key", "parameter", "key", "name"):
        value = item.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


_SEMANTIC_KEY_ALIASES = {
    "block_time_sec": "block_interval_sec",
    "block_time_target_sec": "block_interval_sec",
    "gas_limit_per_block": "block_gas_limit",
    "rate_tps": "base_tx_per_tick",
    "tx_arrival_rate_tps": "base_tx_per_tick",
}


def _semantic_alias_for_suffix(suffix: str) -> str | None:
    normalized = str(suffix).strip().lower()
    direct = _SEMANTIC_KEY_ALIASES.get(normalized)
    if direct:
        return direct
    if "block_reward" in normalized:
        return "block_reward"
    if "size" in normalized and any(
        token in normalized for token in ("tx", "transaction")
    ):
        if normalized.endswith("_mb"):
            return "tx_model.size_mb"
        if normalized.endswith("_bytes"):
            return "bytes_per_tx"
    if "block_size" in normalized and normalized.endswith("_mb"):
        return "block_size_mb"
    if "block_size" in normalized and normalized.endswith("_bytes"):
        return "block_size_bytes"
    if "gas_limit" in normalized:
        return "block_gas_limit"
    if normalized.endswith("_tps") and any(
        token in normalized for token in ("tx", "rate", "throughput")
    ):
        return "base_tx_per_tick"
    if normalized.endswith("_sec") and any(
        token in normalized for token in ("block_time", "slot_duration", "interval")
    ):
        return "block_interval_sec"
    return None


def _lookup_candidates(key: str) -> tuple[str, ...]:
    normalized = str(key).strip()
    if not normalized:
        return tuple()
    ordered: list[str] = [normalized]
    if "." in normalized:
        parts = normalized.split(".")
        for index in range(1, len(parts)):
            candidate = ".".join(parts[index:]).strip()
            if candidate and candidate not in ordered:
                ordered.append(candidate)
    semantic_candidates = [
        _semantic_alias_for_suffix(candidate.split(".")[-1].strip()) or ""
        for candidate in tuple(ordered)
    ]
    for candidate in semantic_candidates:
        candidate = str(candidate).strip()
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    return tuple(ordered)


def _to_parameter_entry(key: str) -> ParameterEntry | None:
    for candidate in _lookup_candidates(key):
        entry = get_parameter_entry(candidate)
        if entry is not None:
            return entry
    return None


def _to_discrete_choice_entry(key: str) -> DiscreteChoiceEntry | None:
    for candidate in _lookup_candidates(key):
        entry = get_discrete_choice_entry(candidate)
        if entry is not None:
            return entry
    return None


def _effective_config_key(
    entry: ParameterEntry | DiscreteChoiceEntry, fallback: str
) -> str:
    canonical = str(getattr(entry, "canonical_key", "") or "").strip()
    if canonical:
        return canonical
    config_key = str(getattr(entry, "config_key", "") or "").strip()
    return config_key or str(fallback).strip()


def _choice_lookup_candidates(item: Mapping[str, Any]) -> tuple[str, ...]:
    ordered: list[str] = []
    for key in ("config_key", "parameter", "key", "name"):
        value = item.get(key)
        text = str(value or "").strip()
        if text and text not in ordered:
            ordered.append(text)
    component = str(item.get("component", "") or "").strip()
    parameter = str(item.get("parameter", "") or "").strip()
    if component and parameter and "." not in parameter:
        combined = f"{component}.{parameter}"
        if combined not in ordered:
            ordered.append(combined)
    return tuple(ordered)


def _resolve_choice_registry_entry(
    item: Mapping[str, Any],
) -> tuple[ParameterEntry | DiscreteChoiceEntry | None, str | None, str | None]:
    for candidate in _choice_lookup_candidates(item):
        entry = _to_discrete_choice_entry(candidate)
        if entry is not None:
            return entry, _effective_config_key(entry, candidate), "discrete"
    for candidate in _choice_lookup_candidates(item):
        entry = _to_parameter_entry(candidate)
        if entry is not None:
            return entry, _effective_config_key(entry, candidate), "numeric"
    return None, None, None


@dataclass(frozen=True)
class CompiledParameterSurface:
    """Registry-backed tunable parameter surface."""

    parameter_bounds: Dict[str, tuple[float, float]]
    discrete_choices: tuple[dict[str, Any], ...]
    effective_parameter_keys: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_metadata(self) -> dict[str, Any]:
        return {
            "effective_tunable_parameters": list(self.effective_parameter_keys),
            "parameter_surface_warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class ComponentAuthoringContract:
    """Authoritative contract presented to worker-backed source authoring."""

    name: str
    description_seed: str
    component_spec: ComponentSpec
    effective_parameter_keys: tuple[str, ...]
    parameter_entries: tuple[dict[str, Any], ...]
    parameter_registry_fragment: str
    component_parameter_contracts: tuple[PackageScopedParameterSpec, ...] = tuple()

    def to_prompt_payload(self) -> dict[str, Any]:
        payload = asdict(self.component_spec)
        return {
            "name": self.name,
            "description_seed": self.description_seed,
            "authoritative_component_spec": payload,
            "effective_parameter_keys": list(self.effective_parameter_keys),
            "parameter_entries": [dict(item) for item in self.parameter_entries],
            "parameter_registry": self.parameter_registry_fragment,
            "component_parameter_contracts": [
                item.to_dict() for item in self.component_parameter_contracts
            ],
        }


@dataclass(frozen=True)
class NovelGapContract:
    """Structured unresolved skeleton seam."""

    gap_id: str
    gap_kind: str
    target_name: str
    target_node: str
    reason: str
    component_contract_payload: dict[str, Any]
    allowed_parameter_keys: tuple[str, ...]
    allowed_schema_ids: tuple[str, ...]
    compiler_owned_fields: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "gap_id": self.gap_id,
            "gap_kind": self.gap_kind,
            "target_name": self.target_name,
            "target_node": self.target_node,
            "reason": self.reason,
            "component_contract_payload": dict(self.component_contract_payload),
            "allowed_parameter_keys": list(self.allowed_parameter_keys),
            "allowed_schema_ids": list(self.allowed_schema_ids),
            "compiler_owned_fields": list(self.compiler_owned_fields),
        }


@dataclass(frozen=True)
class ScoringGapContract:
    """Structured unresolved scoring seam."""

    gap_id: str
    reason: str
    allowed_metrics: tuple[str, ...]
    allowed_objectives: tuple[str, ...]
    allowed_constraints: tuple[str, ...]
    default_scaffold: dict[str, Any]
    compiler_owned_fields: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "gap_id": self.gap_id,
            "reason": self.reason,
            "allowed_metrics": list(self.allowed_metrics),
            "allowed_objectives": list(self.allowed_objectives),
            "allowed_constraints": list(self.allowed_constraints),
            "default_scaffold": dict(self.default_scaffold),
            "compiler_owned_fields": list(self.compiler_owned_fields),
        }


@dataclass(frozen=True)
class SkeletonAuthoringContract:
    """Authoritative family-aware skeleton contract compiled before worker drafting."""

    reference_family: str
    anchor_family: str
    profile_name: str
    resolved_skill_set: tuple[str, ...]
    skeleton_resolution_mode: str
    enabled_modules: tuple[str, ...]
    required_components: tuple[str, ...]
    optional_components: tuple[str, ...]
    required_nodes: tuple[str, ...]
    optional_nodes: tuple[str, ...]
    allowed_replacement_seams: tuple[str, ...]
    effective_parameter_surface: CompiledParameterSurface
    default_execution_schema: str
    default_scoring_scaffold: dict[str, Any]
    novel_components_required: tuple[str, ...]
    unresolved_gaps: tuple[str, ...]
    safety_invariants: tuple[str, ...]
    applied_capability_skills: tuple[str, ...] = tuple()
    composition_basis: dict[str, Any] = field(default_factory=dict)
    novel_gap_contracts: tuple[NovelGapContract, ...] = tuple()
    scoring_gap_contract: ScoringGapContract | None = None
    interaction_template: str = DEFAULT_INTERACTION_TEMPLATE

    def to_dict(self) -> dict[str, Any]:
        return {
            "reference_family": self.reference_family,
            "anchor_family": self.anchor_family,
            "profile_name": self.profile_name,
            "resolved_skill_set": list(self.resolved_skill_set),
            "skeleton_resolution_mode": self.skeleton_resolution_mode,
            "enabled_modules": list(self.enabled_modules),
            "required_components": list(self.required_components),
            "optional_components": list(self.optional_components),
            "required_nodes": list(self.required_nodes),
            "optional_nodes": list(self.optional_nodes),
            "allowed_replacement_seams": list(self.allowed_replacement_seams),
            "effective_parameter_surface": {
                "parameter_bounds": {
                    key: [float(bounds[0]), float(bounds[1])]
                    for key, bounds in self.effective_parameter_surface.parameter_bounds.items()
                },
                "discrete_choices": [
                    dict(item)
                    for item in self.effective_parameter_surface.discrete_choices
                ],
                "effective_parameter_keys": list(
                    self.effective_parameter_surface.effective_parameter_keys
                ),
                "warnings": list(self.effective_parameter_surface.warnings),
            },
            "default_execution_schema": self.default_execution_schema,
            "default_scoring_scaffold": dict(self.default_scoring_scaffold),
            "novel_components_required": list(self.novel_components_required),
            "unresolved_gaps": list(self.unresolved_gaps),
            "applied_capability_skills": list(self.applied_capability_skills),
            "composition_basis": dict(self.composition_basis),
            "novel_gap_contracts": [
                item.to_dict() for item in self.novel_gap_contracts
            ],
            "scoring_gap_contract": (
                self.scoring_gap_contract.to_dict()
                if self.scoring_gap_contract is not None
                else None
            ),
            "safety_invariants": list(self.safety_invariants),
            "interaction_template": self.interaction_template,
        }

    def resolution_report(self) -> dict[str, Any]:
        selected_nodes = tuple(self.required_nodes) + tuple(self.optional_nodes)
        selected_node_count = len(selected_nodes)
        effective_parameter_keys = tuple(
            self.effective_parameter_surface.effective_parameter_keys
        )
        requested_parameter_count = max(
            len(effective_parameter_keys)
            + len(self.effective_parameter_surface.warnings),
            len(effective_parameter_keys),
            1,
        )
        compiler_resolved_nodes = max(
            selected_node_count - len(self.novel_components_required), 0
        )
        compiler_resolved_parameters = len(effective_parameter_keys)
        return {
            "reference_family": self.reference_family,
            "anchor_family": self.anchor_family,
            "profile_name": self.profile_name,
            "resolved_skill_set": list(self.resolved_skill_set),
            "skeleton_resolution_mode": self.skeleton_resolution_mode,
            "selected_components": list(self.enabled_modules),
            "selected_node_count": selected_node_count,
            "compiler_resolved_node_count": compiler_resolved_nodes,
            "compiler_resolution_rate_nodes": (
                float(compiler_resolved_nodes) / float(selected_node_count)
                if selected_node_count
                else 1.0
            ),
            "effective_parameter_surface": list(effective_parameter_keys),
            "requested_parameter_count": requested_parameter_count,
            "compiler_resolved_parameter_count": compiler_resolved_parameters,
            "compiler_resolution_rate_parameters": (
                float(compiler_resolved_parameters) / float(requested_parameter_count)
                if requested_parameter_count
                else 1.0
            ),
            "novel_components_required": list(self.novel_components_required),
            "novel_component_count": len(self.novel_components_required),
            "unresolved_gaps": list(self.unresolved_gaps),
            "applied_capability_skills": list(self.applied_capability_skills),
            "novel_gap_contract_count": len(self.novel_gap_contracts),
            "scoring_gap_contract_present": self.scoring_gap_contract is not None,
            "default_execution_schema": self.default_execution_schema,
            "schema_warning_count": 0,
            "parameter_surface_warnings": list(
                self.effective_parameter_surface.warnings
            ),
            "zero_inert_parameters": len(self.effective_parameter_surface.warnings)
            == 0,
        }

    def composition_report(self) -> dict[str, Any]:
        return {
            "anchor_family": self.anchor_family,
            "reference_family": self.reference_family,
            "profile_name": self.profile_name,
            "applied_capability_skills": list(self.applied_capability_skills),
            "resolved_skill_set": list(self.resolved_skill_set),
            "composition_basis": dict(self.composition_basis),
            "enabled_modules": list(self.enabled_modules),
            "required_nodes": list(self.required_nodes),
            "optional_nodes": list(self.optional_nodes),
            "default_execution_schema": self.default_execution_schema,
            "effective_parameter_surface": list(
                self.effective_parameter_surface.effective_parameter_keys
            ),
            "novel_gap_contracts": [
                item.to_dict() for item in self.novel_gap_contracts
            ],
            "scoring_gap_contract": (
                self.scoring_gap_contract.to_dict()
                if self.scoring_gap_contract is not None
                else None
            ),
        }


def compile_parameter_surface(
    *,
    parameter_bounds: Mapping[str, Any] | None,
    discrete_choices: Sequence[Mapping[str, Any]] | None,
    compatibility_lane: bool,
) -> CompiledParameterSurface:
    """Validate and normalize parameter bounds/discrete choices against the registry."""
    normalized_bounds: dict[str, tuple[float, float]] = {}
    normalized_choices: list[dict[str, Any]] = []
    normalized_choice_keys: list[str] = []
    warnings: list[str] = []

    for raw_key, raw_bounds in dict(parameter_bounds or {}).items():
        key = str(raw_key).strip()
        entry = _to_parameter_entry(key)
        if entry is None:
            warning = f"parameter_bounds_key_not_consumed:{key}"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        if not isinstance(raw_bounds, (list, tuple)) or len(raw_bounds) != 2:
            warning = f"parameter_bounds_invalid_shape:{key}"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        try:
            low = float(raw_bounds[0])
            high = float(raw_bounds[1])
        except (TypeError, ValueError) as exc:
            warning = f"parameter_bounds_invalid_numeric:{key}"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning) from exc
        canonical_scale = float(getattr(entry, "canonical_scale", 1.0) or 1.0)
        normalized_bounds[_effective_config_key(entry, key)] = (
            low * canonical_scale,
            high * canonical_scale,
        )

    for item in discrete_choices or ():
        if not isinstance(item, Mapping):
            warning = "discrete_choice_invalid_shape"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        key = _coerce_choice_key(item)
        if key is None:
            warning = "discrete_choice_missing_parameter_key"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        entry, effective_key, entry_kind = _resolve_choice_registry_entry(item)
        if entry is None or effective_key is None:
            warning = f"discrete_choice_key_not_consumed:{key}"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        normalized_item = dict(item)
        if entry_kind == "discrete":
            normalized_item["config_key"] = effective_key
            normalized_item["parameter"] = effective_key
            if not str(normalized_item.get("component", "") or "").strip():
                normalized_item["component"] = str(
                    getattr(entry, "consuming_node", "")
                ).strip()
        normalized_choices.append(normalized_item)
        if effective_key not in normalized_choice_keys:
            normalized_choice_keys.append(effective_key)

    effective_keys = list(normalized_bounds.keys())
    for key in normalized_choice_keys:
        if key and key not in effective_keys:
            effective_keys.append(key)

    return CompiledParameterSurface(
        parameter_bounds=normalized_bounds,
        discrete_choices=tuple(normalized_choices),
        effective_parameter_keys=tuple(sorted(effective_keys)),
        warnings=tuple(warnings),
    )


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


def _ordered_unique_options(values: Sequence[Any]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return tuple(ordered)


def _choice_config_key(item: Mapping[str, Any]) -> str | None:
    text = str(item.get("config_key") or item.get("parameter") or "").strip()
    return text or None


def _choice_default(item: Mapping[str, Any]) -> str | None:
    default = str(item.get("default") or "").strip()
    return default or None


def _intersect_numeric_bounds(
    left: tuple[float, float],
    right: tuple[float, float],
    *,
    key: str,
) -> tuple[float, float]:
    low = max(float(left[0]), float(right[0]))
    high = min(float(left[1]), float(right[1]))
    if low > high:
        raise ValueError(f"parameter_bounds_conflict:{key}")
    return (low, high)


def _intersect_choice_options(
    existing: Sequence[Any],
    incoming: Sequence[Any],
    *,
    key: str,
) -> tuple[str, ...]:
    incoming_set = {str(item).strip() for item in incoming if str(item).strip()}
    ordered = tuple(
        str(item).strip()
        for item in existing
        if str(item).strip() and str(item).strip() in incoming_set
    )
    if not ordered:
        raise ValueError(f"discrete_choice_options_conflict:{key}")
    return _ordered_unique_options(ordered)


def _score_rule_id(item: Mapping[str, Any], *, fallback_index: int) -> str:
    rule_id = str(item.get("rule_id", "")).strip()
    return rule_id or f"rule_{fallback_index}"


def _canonicalize_choice_entries(
    choices: Sequence[Mapping[str, Any]],
    *,
    compatibility_lane: bool,
) -> tuple[tuple[dict[str, Any], ...], tuple[str, ...]]:
    surface = compile_parameter_surface(
        parameter_bounds={},
        discrete_choices=choices,
        compatibility_lane=compatibility_lane,
    )
    return tuple(dict(item) for item in surface.discrete_choices), tuple(
        surface.warnings
    )


def _entry_to_payload(entry: ParameterEntry) -> dict[str, Any]:
    return {
        "config_key": entry.config_key,
        "canonical_name": entry.canonical_name,
        "consuming_node": entry.consuming_node,
        "expected_type": entry.expected_type,
        "units": entry.units,
        "typical_range": entry.typical_range,
        "tunable": bool(entry.tunable),
        "canonical_key": entry.canonical_key,
        "canonical_scale": entry.canonical_scale,
    }


def _discrete_entry_to_payload(entry: DiscreteChoiceEntry) -> dict[str, Any]:
    return {
        "config_key": entry.config_key,
        "canonical_name": entry.canonical_name,
        "consuming_node": entry.consuming_node,
        "expected_type": "categorical",
        "options": list(entry.options),
        "units": None,
        "typical_range": None,
        "tunable": bool(entry.tunable),
    }


def _effective_parameter_entries(
    *,
    node_name: str | None,
    effective_parameter_keys: Sequence[str],
) -> tuple[dict[str, Any], ...]:
    key_filter = {
        str(item).strip() for item in effective_parameter_keys if str(item).strip()
    }
    entries = (
        list(get_parameter_entries(node_name))
        if node_name
        else list(get_parameter_entries())
    )
    filtered = [entry for entry in entries if entry.config_key in key_filter]
    if not filtered and key_filter:
        filtered = [
            entry for entry in get_parameter_entries() if entry.config_key in key_filter
        ]
    discrete_filtered = [
        entry
        for entry in (
            list(get_discrete_choice_entries(node_name))
            if node_name
            else list(get_discrete_choice_entries())
        )
        if entry.config_key in key_filter
        or _effective_config_key(entry, entry.config_key) in key_filter
    ]
    payloads = [_entry_to_payload(entry) for entry in filtered]
    payloads.extend(_discrete_entry_to_payload(entry) for entry in discrete_filtered)
    return tuple(payloads)


def _ordered_components(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(normalize_enabled_modules(values))


def _ordered_handler_nodes(components: Sequence[str]) -> tuple[str, ...]:
    nodes: list[str] = []
    for component in components:
        nodes.extend(handler_nodes_for_component(component))
    seen: set[str] = set()
    ordered: list[str] = []
    for node in nodes:
        text = str(node).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return tuple(ordered)


def _objective_weights(payload: Mapping[str, Any] | None) -> Dict[str, float]:
    weights: Dict[str, float] = {}
    for key, value in dict(payload or {}).items():
        name = str(key).strip()
        if not name:
            continue
        if isinstance(value, Mapping):
            value = value.get("weight", 1.0)
        try:
            weights[name] = float(value)
        except (TypeError, ValueError):
            continue
    return weights


def _skill_scoring_scaffold(
    *,
    skill: ReferenceSkill,
    objectives: Mapping[str, Any] | None,
    constraints: Sequence[Mapping[str, Any]] | None,
    scoring_intent: Mapping[str, Any] | None,
) -> dict[str, Any]:
    weighted_objectives = _objective_weights(objectives)
    if not weighted_objectives:
        weighted_objectives = dict(skill.default_objectives)
    primary_metric = str(
        dict(scoring_intent or {}).get("primary_progress_metric")
        or (
            "blocksim_fit_error"
            if "blocksim_fit_error" in weighted_objectives
            else next(iter(weighted_objectives.keys()), "blocksim_fit_error")
        )
    )
    return {
        "objectives": weighted_objectives,
        "constraints": [
            dict(item)
            for item in (constraints or skill.default_constraints)
            if isinstance(item, Mapping)
        ],
        "primary_progress_metric": primary_metric,
        "targets": dict(skill.profile_kpi_targets),
    }


def _requested_components(
    *,
    skill: ReferenceSkill,
    enabled_modules: Sequence[str] | None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    requested = _ordered_components(enabled_modules or skill.canonical_components)
    required = tuple(
        component
        for component in skill.required_components
        if component in requested or component in skill.required_components
    )
    optional = tuple(
        component
        for component in requested
        if component not in required and component in skill.canonical_components
    )
    novel = tuple(
        component
        for component in requested
        if component not in skill.canonical_components
    )
    if not required:
        required = tuple(skill.required_components)
    return _ordered_components((*required, *optional)), novel


def _merge_numeric_parameter_bounds(
    *,
    anchor_bounds: Mapping[str, tuple[float, float]],
    capability_skills: Sequence[CapabilitySkill],
    requested_bounds: Mapping[str, Any] | None,
    compatibility_lane: bool,
) -> tuple[dict[str, tuple[float, float]], tuple[str, ...]]:
    merged = {
        str(key).strip(): (float(bounds[0]), float(bounds[1]))
        for key, bounds in dict(anchor_bounds).items()
    }
    warnings: list[str] = []

    for capability_skill in capability_skills:
        for key, bounds in dict(capability_skill.parameter_bounds).items():
            text = str(key).strip()
            normalized = (float(bounds[0]), float(bounds[1]))
            if text in merged:
                merged[text] = _intersect_numeric_bounds(
                    merged[text],
                    normalized,
                    key=text,
                )
            else:
                merged[text] = normalized

    requested_surface = compile_parameter_surface(
        parameter_bounds=requested_bounds or {},
        discrete_choices=(),
        compatibility_lane=compatibility_lane,
    )
    warnings.extend(requested_surface.warnings)
    capability_path_active = bool(capability_skills)
    for key, bounds in requested_surface.parameter_bounds.items():
        text = str(key).strip()
        if capability_path_active and text not in merged:
            warning = f"parameter_bounds_key_outside_composed_surface:{text}"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        if text in merged:
            merged[text] = _intersect_numeric_bounds(merged[text], bounds, key=text)
        else:
            merged[text] = bounds

    return merged, tuple(warnings)


def _merge_discrete_parameter_choices(
    *,
    capability_skills: Sequence[CapabilitySkill],
    requested_choices: Sequence[Mapping[str, Any]] | None,
    compatibility_lane: bool,
) -> tuple[tuple[dict[str, Any], ...], tuple[str, ...]]:
    merged: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []

    for capability_skill in capability_skills:
        defaults, default_warnings = _canonicalize_choice_entries(
            capability_skill.discrete_choice_defaults,
            compatibility_lane=compatibility_lane,
        )
        warnings.extend(default_warnings)
        for item in defaults:
            key = _choice_config_key(item)
            if key is None:
                continue
            incoming_options = _ordered_unique_options(item.get("options", ()))
            current = merged.get(key)
            if current is None:
                merged[key] = {
                    **dict(item),
                    "config_key": key,
                    "parameter": key,
                    "options": list(incoming_options),
                    "default": _choice_default(item) or incoming_options[0],
                }
                continue
            options = _intersect_choice_options(
                current.get("options", ()),
                incoming_options,
                key=key,
            )
            default_value = (
                _choice_default(item) or _choice_default(current) or options[0]
            )
            if default_value not in options:
                raise ValueError(
                    f"discrete_choice_default_conflict:{key}:{default_value}"
                )
            current.update(
                {
                    "config_key": key,
                    "parameter": key,
                    "options": list(options),
                    "default": default_value,
                    "component": str(
                        item.get("component") or current.get("component") or ""
                    ).strip(),
                }
            )

    requested_defaults, requested_warnings = _canonicalize_choice_entries(
        requested_choices or (),
        compatibility_lane=compatibility_lane,
    )
    warnings.extend(requested_warnings)
    capability_path_active = bool(capability_skills)
    for item in requested_defaults:
        key = _choice_config_key(item)
        if key is None:
            continue
        if capability_path_active and key not in merged:
            warning = f"discrete_choice_key_outside_composed_surface:{key}"
            if compatibility_lane:
                warnings.append(warning)
                continue
            raise ValueError(warning)
        incoming_options = _ordered_unique_options(item.get("options", ()))
        current = merged.get(key)
        if current is None:
            merged[key] = {
                **dict(item),
                "config_key": key,
                "parameter": key,
                "options": list(incoming_options),
                "default": _choice_default(item) or incoming_options[0],
            }
            continue
        options = _intersect_choice_options(
            current.get("options", ()),
            incoming_options,
            key=key,
        )
        preferred_default = (
            _choice_default(item) or _choice_default(current) or options[0]
        )
        if preferred_default not in options:
            raise ValueError(
                f"discrete_choice_default_conflict:{key}:{preferred_default}"
            )
        current.update(
            {
                "config_key": key,
                "parameter": key,
                "options": list(options),
                "default": preferred_default,
                "component": str(
                    item.get("component") or current.get("component") or ""
                ).strip(),
            }
        )

    ordered = tuple(merged[key] for key in sorted(merged.keys()))
    return ordered, tuple(warnings)


def _merge_scoring_scaffolds(
    *,
    anchor_skill: ReferenceSkill,
    capability_skills: Sequence[CapabilitySkill],
    objectives: Mapping[str, Any] | None,
    constraints: Sequence[Mapping[str, Any]] | None,
    scoring_intent: Mapping[str, Any] | None,
) -> dict[str, Any]:
    scaffold = _skill_scoring_scaffold(
        skill=anchor_skill,
        objectives=objectives,
        constraints=constraints,
        scoring_intent=scoring_intent,
    )
    merged_constraints = [
        dict(item)
        for item in scaffold.get("constraints", [])
        if isinstance(item, Mapping)
    ]
    seen_rule_ids = {
        _score_rule_id(item, fallback_index=index)
        for index, item in enumerate(merged_constraints)
    }
    for capability_skill in capability_skills:
        delta_constraints = [
            dict(item)
            for item in dict(capability_skill.scoring_delta).get("constraints", [])
            or []
            if isinstance(item, Mapping)
        ]
        for index, item in enumerate(delta_constraints):
            base_rule_id = _score_rule_id(item, fallback_index=index)
            namespaced_rule_id = f"{capability_skill.skill_slug}:{base_rule_id}"
            if namespaced_rule_id in seen_rule_ids:
                continue
            merged_constraints.append({**dict(item), "rule_id": namespaced_rule_id})
            seen_rule_ids.add(namespaced_rule_id)
    scaffold["constraints"] = merged_constraints
    return scaffold


def _composition_basis(
    *,
    anchor_skill: ReferenceSkill,
    capability_skills: Sequence[CapabilitySkill],
    non_native_components: Sequence[str],
    effective_parameter_surface: CompiledParameterSurface,
) -> dict[str, Any]:
    return {
        "anchor_family": anchor_skill.family_name,
        "anchor_skill_slug": anchor_skill.skill_slug,
        "applied_capability_skills": [item.skill_name for item in capability_skills],
        "capability_skill_slugs": [item.skill_slug for item in capability_skills],
        "non_native_components": list(_ordered_unique(non_native_components)),
        "parameter_surface_keys": list(
            effective_parameter_surface.effective_parameter_keys
        ),
        "composition_ruleset": "tier3_5_capability_composition_v1",
    }


def _build_novel_gap_contracts(
    *,
    anchor_skill: ReferenceSkill,
    capability_skills: Sequence[CapabilitySkill],
    effective_parameter_keys: Sequence[str],
    default_execution_schema: str,
) -> tuple[NovelGapContract, ...]:
    anchor_components = set(anchor_skill.canonical_components)
    contracts: list[NovelGapContract] = []
    seen_targets: set[str] = set()
    for capability_skill in capability_skills:
        for component in capability_skill.required_components:
            component_name = str(component).strip()
            if (
                not component_name
                or component_name in anchor_components
                or component_name in seen_targets
            ):
                continue
            seen_targets.add(component_name)
            nodes = tuple(handler_nodes_for_component(component_name))
            target_node = str(nodes[0]).strip() if nodes else component_name
            component_contract = resolve_component_authoring_contract(
                intent={
                    "name": f"{component_name}_capability_gap",
                    "description": (
                        f"Capability gap-fill hook for {component_name} composed on top of "
                        f"{anchor_skill.family_name}."
                    ),
                    "mode": _OVERLAY_MODE,
                    "insert_after": component_name,
                },
                effective_parameter_keys=effective_parameter_keys,
            )
            allowed_parameter_keys = tuple(
                _ordered_unique(
                    [
                        *effective_parameter_keys,
                        *(
                            entry.config_key
                            for entry in get_parameter_entries(target_node)
                        ),
                    ]
                )
            )
            allowed_schema_ids = (
                (default_execution_schema,)
                if capability_skill.schema_effect == _SCHEMA_EFFECT_PRESERVE_ANCHOR
                else tuple()
            )
            contracts.append(
                NovelGapContract(
                    gap_id=f"{anchor_skill.family_name}:{capability_skill.skill_name}:{component_name}",
                    gap_kind="component",
                    target_name=component_name,
                    target_node=target_node,
                    reason="non_native_capability_composition",
                    component_contract_payload=component_contract.to_prompt_payload(),
                    allowed_parameter_keys=allowed_parameter_keys,
                    allowed_schema_ids=allowed_schema_ids,
                    compiler_owned_fields=(
                        "anchor_family",
                        "applied_capability_skills",
                        "enabled_modules",
                        "effective_parameter_surface",
                        "effective_execution_schema",
                    ),
                )
            )
    return tuple(contracts)


def _build_scoring_gap_contract(
    *,
    default_scaffold: Mapping[str, Any],
) -> ScoringGapContract:
    objectives = dict(default_scaffold.get("objectives", {}) or {})
    constraints = [
        dict(item)
        for item in default_scaffold.get("constraints", []) or []
        if isinstance(item, Mapping)
    ]
    allowed_metrics = _ordered_unique(
        [
            *objectives.keys(),
            *(
                str(item.get("metric", "")).strip()
                for item in constraints
                if str(item.get("metric", "")).strip()
            ),
        ]
    )
    allowed_constraints = _ordered_unique(
        [
            str(item.get("metric", "")).strip()
            or _score_rule_id(item, fallback_index=index)
            for index, item in enumerate(constraints)
        ]
    )
    return ScoringGapContract(
        gap_id="scoring_refinement",
        reason="bounded_scoring_refinement",
        allowed_metrics=allowed_metrics,
        allowed_objectives=allowed_metrics,
        allowed_constraints=allowed_constraints,
        default_scaffold=dict(default_scaffold),
        compiler_owned_fields=("primary_progress_metric", "targets"),
    )


def compile_skeleton_authoring_contract(
    *,
    chain_profile: str,
    enabled_modules: Sequence[str] | None = None,
    capability_skill_names: Sequence[str] | None = None,
    parameter_bounds: Mapping[str, Any] | None = None,
    discrete_choices: Sequence[Mapping[str, Any]] | None = None,
    objectives: Mapping[str, Any] | None = None,
    constraints: Sequence[Mapping[str, Any]] | None = None,
    interaction_template: str | None = None,
    compatibility_lane: bool,
    scoring_intent: Mapping[str, Any] | None = None,
    resolution_mode: str = "reference_skill_compiler_only",
) -> SkeletonAuthoringContract:
    """Compile a family-aware Stage-1 skeleton authoring contract."""
    skill = get_reference_skill(chain_profile)
    capability_skills = tuple(
        get_capability_skill(item)
        for item in _ordered_unique(capability_skill_names or ())
    )
    selected_components, novel_components = _requested_components(
        skill=skill,
        enabled_modules=enabled_modules,
    )
    capability_required = _ordered_unique(
        component
        for capability_skill in capability_skills
        for component in capability_skill.required_components
    )
    capability_optional = _ordered_unique(
        component
        for capability_skill in capability_skills
        for component in capability_skill.optional_components
    )
    composed_components = _ordered_components(
        (*selected_components, *capability_required, *capability_optional)
    )
    numeric_bounds, numeric_warnings = _merge_numeric_parameter_bounds(
        anchor_bounds=skill.default_parameter_bounds,
        capability_skills=capability_skills,
        requested_bounds=parameter_bounds,
        compatibility_lane=compatibility_lane,
    )
    merged_choices, discrete_warnings = _merge_discrete_parameter_choices(
        capability_skills=capability_skills,
        requested_choices=discrete_choices,
        compatibility_lane=compatibility_lane,
    )
    surface = CompiledParameterSurface(
        parameter_bounds=dict(numeric_bounds),
        discrete_choices=tuple(dict(item) for item in merged_choices),
        effective_parameter_keys=tuple(
            sorted(
                {
                    *numeric_bounds.keys(),
                    *(
                        str(
                            item.get("config_key") or item.get("parameter") or ""
                        ).strip()
                        for item in merged_choices
                    ),
                }
            )
        ),
        warnings=tuple([*numeric_warnings, *discrete_warnings]),
    )
    unresolved_gaps = list(surface.warnings)
    unresolved_gaps.extend(
        f"novel_component_required:{name}" for name in novel_components
    )
    default_execution_schema = skill.default_execution_schema
    for capability_skill in capability_skills:
        if capability_skill.schema_effect == _SCHEMA_EFFECT_REQUIRES_NOVEL_SCHEMA:
            unresolved_gaps.append(
                f"novel_schema_required:{capability_skill.skill_name}"
            )
    required_components = _ordered_components(
        (*skill.required_components, *capability_required)
    )
    optional_components = tuple(
        component
        for component in composed_components
        if component not in required_components
    )
    required_nodes = _ordered_handler_nodes(required_components)
    optional_nodes = tuple(
        node
        for node in _ordered_handler_nodes(optional_components)
        if node not in required_nodes
    )
    allowed_replacement_seams = _ordered_unique(
        [
            *skill.allowed_replacement_seams,
            *(
                seam
                for capability_skill in capability_skills
                for seam in capability_skill.replacement_seam_hints
            ),
        ]
    )
    non_native_components = tuple(
        component
        for component in composed_components
        if component not in skill.canonical_components
    )
    default_scoring_scaffold = _merge_scoring_scaffolds(
        anchor_skill=skill,
        capability_skills=capability_skills,
        objectives=objectives,
        constraints=constraints,
        scoring_intent=scoring_intent,
    )
    novel_gap_contracts = _build_novel_gap_contracts(
        anchor_skill=skill,
        capability_skills=capability_skills,
        effective_parameter_keys=surface.effective_parameter_keys,
        default_execution_schema=default_execution_schema,
    )
    scoring_gap_contract = _build_scoring_gap_contract(
        default_scaffold=default_scoring_scaffold,
    )
    resolved_skill_set = _ordered_unique(
        [
            *skill.resolved_skill_set,
            *(capability_skill.skill_slug for capability_skill in capability_skills),
        ]
    )
    safety_invariants = _ordered_unique(
        [
            *skill.safety_invariants,
            *(
                invariant
                for capability_skill in capability_skills
                for invariant in capability_skill.safety_invariants
            ),
        ]
    )
    return SkeletonAuthoringContract(
        reference_family=canonical_reference_family(chain_profile),
        anchor_family=canonical_reference_family(chain_profile),
        profile_name=skill.profile_name,
        resolved_skill_set=tuple(resolved_skill_set),
        skeleton_resolution_mode=str(resolution_mode).strip()
        or "reference_skill_compiler_only",
        enabled_modules=tuple(composed_components),
        required_components=tuple(required_components),
        optional_components=tuple(optional_components),
        required_nodes=tuple(required_nodes),
        optional_nodes=tuple(optional_nodes),
        allowed_replacement_seams=tuple(allowed_replacement_seams),
        effective_parameter_surface=surface,
        default_execution_schema=default_execution_schema,
        default_scoring_scaffold=default_scoring_scaffold,
        novel_components_required=tuple(novel_components),
        unresolved_gaps=tuple(unresolved_gaps),
        safety_invariants=tuple(safety_invariants),
        applied_capability_skills=tuple(
            capability_skill.skill_name for capability_skill in capability_skills
        ),
        composition_basis=_composition_basis(
            anchor_skill=skill,
            capability_skills=capability_skills,
            non_native_components=non_native_components,
            effective_parameter_surface=surface,
        ),
        novel_gap_contracts=novel_gap_contracts,
        scoring_gap_contract=scoring_gap_contract,
        interaction_template=(
            str(interaction_template).strip()
            if str(interaction_template or "").strip()
            else DEFAULT_INTERACTION_TEMPLATE
        ),
    )


def design_spec_from_skeleton_authoring_contract(
    *,
    contract: SkeletonAuthoringContract,
    gap_fill_payload: Mapping[str, Any] | None = None,
    compatibility_lane: bool,
) -> dict[str, Any]:
    """Build a DesignSpec-shaped payload from the compiler-owned skeleton contract."""
    payload = dict(gap_fill_payload or {})
    base_bounds = {
        key: tuple(bounds)
        for key, bounds in contract.effective_parameter_surface.parameter_bounds.items()
    }
    allowed_gap_targets = {item.target_name for item in contract.novel_gap_contracts}
    allowed_scoring_metrics = (
        set(contract.scoring_gap_contract.allowed_metrics)
        if contract.scoring_gap_contract is not None
        else set()
    )
    allowed_objectives = (
        set(contract.scoring_gap_contract.allowed_objectives)
        if contract.scoring_gap_contract is not None
        else set()
    )
    allowed_constraints = (
        set(contract.scoring_gap_contract.allowed_constraints)
        if contract.scoring_gap_contract is not None
        else set()
    )
    gap_surface = compile_parameter_surface(
        parameter_bounds=payload.get("parameter_bounds") or {},
        discrete_choices=payload.get("discrete_choices") or (),
        compatibility_lane=compatibility_lane,
    )
    merged_bounds = dict(base_bounds)
    merged_bounds.update(gap_surface.parameter_bounds)

    merged_choices: list[dict[str, Any]] = [
        dict(item) for item in contract.effective_parameter_surface.discrete_choices
    ]
    existing_choice_keys = {
        _coerce_choice_key(item)
        for item in merged_choices
        if _coerce_choice_key(item) is not None
    }
    for item in gap_surface.discrete_choices:
        key = _coerce_choice_key(item)
        if key in existing_choice_keys:
            continue
        merged_choices.append(dict(item))
        if key is not None:
            existing_choice_keys.add(key)

    scoring = dict(contract.default_scoring_scaffold)
    worker_objectives = _objective_weights(payload.get("objectives"))
    if worker_objectives:
        if allowed_objectives:
            worker_objectives = {
                key: value
                for key, value in worker_objectives.items()
                if key in allowed_objectives
            }
        scoring["objectives"] = {
            **dict(scoring.get("objectives", {}) or {}),
            **worker_objectives,
        }
    worker_constraints = payload.get("constraints")
    if isinstance(worker_constraints, list) and worker_constraints:
        scoring["constraints"] = [
            dict(item)
            for index, item in enumerate(worker_constraints)
            if isinstance(item, Mapping)
            and (
                not allowed_constraints
                or (
                    str(item.get("metric", "")).strip() in allowed_constraints
                    or _score_rule_id(item, fallback_index=index) in allowed_constraints
                )
                or str(item.get("metric", "")).strip() in allowed_scoring_metrics
            )
        ]

    return {
        "enabled_modules": list(contract.enabled_modules),
        "parameter_bounds": dict(merged_bounds),
        "objectives": dict(scoring.get("objectives", {})),
        "constraints": list(scoring.get("constraints", [])),
        "discrete_choices": merged_choices,
        "component_overrides": {
            str(key): dict(value)
            for key, value in dict(payload.get("component_overrides", {}) or {}).items()
            if str(key).strip() in allowed_gap_targets and isinstance(value, Mapping)
        },
        "interaction_template": (
            str(
                payload.get("interaction_template") or contract.interaction_template
            ).strip()
            or contract.interaction_template
        ),
        "architecture_candidates": [
            dict(item)
            for item in payload.get("architecture_candidates", []) or []
            if isinstance(item, Mapping)
        ],
        "metadata": {
            "reference_family": contract.reference_family,
            "anchor_family": contract.anchor_family,
            "resolved_skill_set": list(contract.resolved_skill_set),
            "skeleton_resolution_mode": contract.skeleton_resolution_mode,
            "effective_execution_schema": contract.default_execution_schema,
            "novel_components_required": list(contract.novel_components_required),
            "applied_capability_skills": list(contract.applied_capability_skills),
            "composition_basis": dict(contract.composition_basis),
            "novel_gap_contracts": [
                item.to_dict() for item in contract.novel_gap_contracts
            ],
            "scoring_gap_contract": (
                contract.scoring_gap_contract.to_dict()
                if contract.scoring_gap_contract is not None
                else None
            ),
            "effective_parameter_surface": list(
                sorted(
                    {
                        *contract.effective_parameter_surface.effective_parameter_keys,
                        *gap_surface.effective_parameter_keys,
                    }
                )
            ),
            "resolution_warnings": [
                *list(contract.unresolved_gaps),
                *list(gap_surface.warnings),
            ],
        },
    }


def _ordered_state_reads(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        sorted(
            (str(item).strip() for item in values if str(item).strip()),
            key=lambda item: (_STATE_READ_ORDER.get(item, 999), item),
        )
    )


def _ordered_runtime_keys(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        sorted(
            (str(item).strip() for item in values if str(item).strip()),
            key=lambda item: (_RUNTIME_KEY_ORDER.get(item, 999), item),
        )
    )


def _parameter_registry_fragment_for_contract(
    *,
    node_name: str | None,
    effective_parameter_keys: Sequence[str],
) -> str:
    effective = {
        str(item).strip() for item in effective_parameter_keys if str(item).strip()
    }
    if node_name is not None:
        entries = [
            entry
            for entry in get_parameter_entries(node_name)
            if not effective or entry.config_key in effective
        ]
        if entries:
            return parameter_registry_prompt_fragment(
                node_names=[node_name],
            )
    if effective:
        lines = ["Available tunable parameters:"]
        seen = set()
        for entry in get_parameter_entries():
            if (
                entry.config_key not in effective
                or not entry.tunable
                or entry.config_key in seen
            ):
                continue
            seen.add(entry.config_key)
            range_str = ""
            if entry.typical_range is not None:
                range_str = (
                    f" range=[{entry.typical_range[0]}, {entry.typical_range[1]}]"
                )
            units_str = f" ({entry.units})" if entry.units else ""
            lines.append(
                f"- {entry.config_key}: {entry.canonical_name}{units_str} "
                f"[{entry.expected_type}]{range_str} -> consumed by {entry.consuming_node}"
            )
        return "\n".join(lines)
    return parameter_registry_prompt_fragment()


def resolve_component_authoring_contract(
    *,
    intent: Mapping[str, Any],
    effective_parameter_keys: Sequence[str] = (),
) -> ComponentAuthoringContract:
    """Compile an authoritative authoring contract from a loose component intent."""
    raw_name = (
        intent.get("name")
        or intent.get("component_name")
        or intent.get("component")
        or intent.get("component_id")
        or intent.get("id")
        or "component"
    )
    component_name = _normalize_component_name(str(raw_name))
    description_seed = str(
        intent.get("description")
        or intent.get("reason")
        or f"Package-scoped custom component for {component_name}."
    ).strip()
    mode = _normalize_component_mode(intent.get("mode") or intent.get("component_mode"))
    replaces = _normalize_optional_component_name(intent.get("replaces"))
    if mode == _REPLACE_MODE and replaces is None and is_replaceable(component_name):
        replaces = component_name
    insert_after = str(intent.get("insert_after", "")).strip()
    raw_runtime_prefix = str(intent.get("runtime_prefix", "")).strip()
    runtime_prefix = (
        normalize_runtime_prefix(component_name, raw_runtime_prefix)
        if raw_runtime_prefix
        else normalize_runtime_prefix(component_name)
    )
    if mode == _REPLACE_MODE and not insert_after:
        insert_after = replaces or component_name
    if not insert_after:
        insert_after = "execution"

    replacement_contract = (
        get_node_contract(replaces)
        if mode == _REPLACE_MODE and replaces is not None
        else None
    )
    raw_parameter_contracts = (
        intent.get("parameter_contracts")
        if isinstance(intent.get("parameter_contracts"), Mapping)
        else intent.get("parameters")
    )
    component_parameter_contracts = normalize_package_scoped_parameter_specs(
        raw_parameter_contracts if isinstance(raw_parameter_contracts, Mapping) else {},
        owner_component=component_name,
        strict=True,
    )
    parameter_mapping = {
        item.effective_key: item.to_parameter_mapping()
        for item in component_parameter_contracts
    }
    contract_metadata = {
        "component_role": str(
            intent.get("component_role") or intent.get("role") or ""
        ).strip(),
        "safe_fallback": str(
            intent.get("safe_fallback") or intent.get("fallback_behavior") or ""
        ).strip(),
        "failure_modes": list(intent.get("failure_modes", []) or []),
    }
    node_name_for_parameters = replaces or insert_after
    if replacement_contract is not None and replacement_contract.replaceable:
        telemetry = tuple(sorted(replacement_contract.required_outputs)[:1])
        raw_produced_block_schema = str(intent.get("produced_block_schema", "")).strip()
        if raw_produced_block_schema:
            if get_block_schema(raw_produced_block_schema) is None:
                raise ValueError(
                    f"unknown_produced_block_schema:{raw_produced_block_schema}"
                )
            produced_block_schema = raw_produced_block_schema
        else:
            produced_block_schema = (
                "core_block_v1"
                if replacement_contract.may_write_block_history
                else None
            )
        component_spec = ComponentSpec(
            name=component_name,
            description=description_seed,
            insert_after=insert_after,
            runtime_prefix=runtime_prefix,
            telemetry=telemetry,
            mode=mode,
            replaces=replaces,
            allowed_state_reads=_ordered_state_reads(
                tuple(replacement_contract.allowed_state_reads)
            ),
            allowed_state_writes=_ordered_runtime_keys(
                tuple(replacement_contract.allowed_state_writes)
            ),
            parameters=parameter_mapping,
            metadata=contract_metadata,
            required_runtime_keys=_ordered_runtime_keys(
                tuple(replacement_contract.required_outputs)
            ),
            provided_runtime_keys=_ordered_runtime_keys(
                tuple(replacement_contract.allowed_state_writes)
            ),
            produced_block_schema=produced_block_schema,
        )
    else:
        component_spec = ComponentSpec(
            name=component_name,
            description=description_seed,
            insert_after=insert_after,
            runtime_prefix=runtime_prefix,
            parameters=parameter_mapping,
            metadata=contract_metadata,
            mode=mode,
            replaces=replaces,
        )

    parameter_entries = _effective_parameter_entries(
        node_name=node_name_for_parameters,
        effective_parameter_keys=effective_parameter_keys,
    )
    return ComponentAuthoringContract(
        name=component_name,
        description_seed=description_seed,
        component_spec=component_spec,
        effective_parameter_keys=tuple(
            str(item).strip() for item in effective_parameter_keys if str(item).strip()
        ),
        parameter_entries=parameter_entries,
        parameter_registry_fragment=_parameter_registry_fragment_for_contract(
            node_name=node_name_for_parameters,
            effective_parameter_keys=effective_parameter_keys,
        ),
        component_parameter_contracts=tuple(component_parameter_contracts),
    )


__all__ = [
    "CompiledParameterSurface",
    "ComponentAuthoringContract",
    "NovelGapContract",
    "ScoringGapContract",
    "SkeletonAuthoringContract",
    "compile_parameter_surface",
    "compile_skeleton_authoring_contract",
    "design_spec_from_skeleton_authoring_contract",
    "resolve_component_authoring_contract",
]
