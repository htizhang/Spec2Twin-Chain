"""Objective-aware advisory discovery for methodology parameter surfaces.

Discovery proposes and explains candidate ``Theta(d)`` knobs. It does not admit
optimizer-visible parameters; compiler/package admission remains authoritative.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from dt_builder_backend._paths import app_bundle_layout
from dt_builder_backend.catalog.parameter_registry import (
    get_parameter_entries,
    get_parameter_entry,
)

from .hashing import stable_hash

_DISCOVERY_MODES = {"off", "audit", "suggest"}
_NON_SURFACE_PARAMETER_KEYS = {
    "duration_sec",
    "node_count",
    "sim_time_sec",
    "simulation.duration_sec",
    "simulation_time_sec",
}
_SOURCE_PRECEDENCE = {
    "registry": 0,
    "component_manifest": 1,
    "capability_seed": 2,
    "request_raw": 3,
}
_STOP_TERMS = {
    "parameter",
    "parameters",
    "surface",
    "bounds",
    "bound",
    "config",
    "configuration",
    "runtime",
    "target",
    "metric",
    "metrics",
    "objective",
    "objectives",
    "j",
    "fit",
    "stab",
    "cost",
    "sec",
    "ms",
    "pct",
    "eth",
    "count",
    "policy",
    "twin",
}


def normalize_discovery_mode(value: str | None) -> str:
    """Normalize discovery mode, defaulting invalid/missing values to ``off``."""
    normalized = str(value or "off").strip().lower()
    return normalized if normalized in _DISCOVERY_MODES else "off"


def stable_discovery_hash(payload: Any) -> str:
    """Hash discovery payloads with the runtime's canonical JSON protocol."""
    return stable_hash(payload)


def _ordered_unique(values: Sequence[Any]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return tuple(ordered)


def _terms_from_text(value: Any) -> set[str]:
    text = str(value or "").lower().replace("-", "_").replace(".", "_")
    token = ""
    terms: set[str] = set()
    for char in text:
        if char.isalnum() or char == "_":
            token += char
            continue
        if token:
            terms.update(_split_term(token))
            token = ""
    if token:
        terms.update(_split_term(token))
    return {term for term in terms if term and term not in _STOP_TERMS}


def _split_term(token: str) -> set[str]:
    parts = [part for part in token.split("_") if part]
    terms = set(parts)
    if token:
        terms.add(token)
    return terms


def _terms_from_nested(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, Mapping):
        terms: set[str] = set()
        for key, item in value.items():
            terms.update(_terms_from_text(key))
            terms.update(_terms_from_nested(item))
        return terms
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        terms: set[str] = set()
        for item in value:
            terms.update(_terms_from_nested(item))
        return terms
    return _terms_from_text(value)


def _normalized_capability_name(value: Any) -> str:
    text = str(value or "").strip().lower().replace("-", "_")
    if text.startswith("capability_"):
        text = text.removeprefix("capability_")
    return text


def _capability_seed_aliases(seed: Mapping[str, Any], *, path: Path | None = None) -> set[str]:
    draft = dict(seed.get("draft_seed", {}) or {})
    aliases = {
        _normalized_capability_name(seed.get("name")),
        _normalized_capability_name(draft.get("capability_name")),
    }
    aliases.update(
        _normalized_capability_name(item)
        for item in draft.get("requested_capabilities", []) or []
    )
    aliases.update(
        _normalized_capability_name(str(item).split(":", 1)[-1])
        for item in seed.get("catalog_refs", []) or []
    )
    if path is not None:
        aliases.add(_normalized_capability_name(path.stem))
    return {alias for alias in aliases if alias}


def _load_capability_seed_payloads(
    capability_names: Sequence[str] = (),
) -> tuple[Mapping[str, Any], ...]:
    """Load bundled capability seeds matching requested names.

    Discovery can be invoked from the generic methodology runtime without
    experiment scripts manually passing seed JSON. The loader is deterministic
    and advisory: compiler admission still decides what reaches optimization.
    """
    seeds_root = app_bundle_layout(__file__)["seeds"]
    if not seeds_root.exists():
        return ()
    requested = {
        _normalized_capability_name(name)
        for name in capability_names
        if _normalized_capability_name(name)
    }
    if not requested:
        return ()
    payloads: list[Mapping[str, Any]] = []
    for path in sorted(seeds_root.glob("capability-*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, Mapping):
            continue
        aliases = _capability_seed_aliases(payload, path=path)
        if not (requested & aliases):
            continue
        payloads.append(dict(payload))
    return tuple(payloads)


def _bounds_pair(value: Any) -> tuple[float, float] | None:
    if isinstance(value, Mapping):
        if "bounds" in value:
            return _bounds_pair(value.get("bounds"))
        if "min" in value and "max" in value:
            return _bounds_pair((value.get("min"), value.get("max")))
        return None
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return None
    if len(value) < 2:
        return None
    try:
        low = float(value[0])
        high = float(value[1])
    except (TypeError, ValueError):
        return None
    return (low, high) if high >= low else (high, low)


def _canonical_guidance_bounds(
    value: Any,
) -> dict[str, tuple[float, float]]:
    if not isinstance(value, Mapping):
        return {}
    filtered: dict[str, tuple[float, float]] = {}
    for raw_key, raw_bounds in sorted(value.items()):
        key = str(raw_key).strip()
        if not key:
            continue
        entry = get_parameter_entry(key)
        if entry is None:
            continue
        canonical_key = str(entry.canonical_key or entry.config_key)
        bounds = _bounds_pair(raw_bounds)
        if bounds is None:
            continue
        filtered[canonical_key] = bounds
    return filtered


def _package_scoped_candidates(value: Any) -> dict[str, Mapping[str, Any]]:
    if not isinstance(value, Mapping):
        return {}
    candidates: dict[str, Mapping[str, Any]] = {}
    for raw_key, raw_candidate in sorted(value.items()):
        key = str(raw_key).strip()
        if not key or get_parameter_entry(key) is not None:
            continue
        if isinstance(raw_candidate, Mapping):
            candidates[key] = dict(raw_candidate)
        else:
            candidates[key] = {"value": raw_candidate}
    return candidates


def _spec_default(value: Any) -> float | None:
    if not isinstance(value, Mapping) or "default" not in value:
        return None
    try:
        return float(value["default"])
    except (TypeError, ValueError):
        return None


def _metadata_tuple(metadata: Mapping[str, Any], *keys: str) -> tuple[str, ...]:
    values: list[str] = []
    for key in keys:
        raw = metadata.get(key)
        if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
            values.extend(str(item).strip() for item in raw if str(item).strip())
        elif raw not in (None, ""):
            values.append(str(raw).strip())
    return _ordered_unique(values)


def _metadata_mapping(metadata: Mapping[str, Any], key: str) -> dict[str, Any]:
    raw = metadata.get(key)
    return dict(raw) if isinstance(raw, Mapping) else {}


@dataclass(frozen=True)
class ObjectiveParameterSurfaceRequest:
    """Inputs used to discover an advisory objective-conditioned surface."""

    request_text: str = ""
    enabled_modules: tuple[str, ...] = ()
    enabled_capabilities: tuple[str, ...] = ()
    scoring_intent: Mapping[str, Any] | None = None
    objectives: tuple[Any, ...] = ()
    constraints: tuple[Any, ...] = ()
    guardrails: tuple[str, ...] = ()
    evidence_summary_keys: tuple[str, ...] = ()
    baseline_kpis: Mapping[str, Any] | None = None
    component_manifests: tuple[Mapping[str, Any], ...] = ()
    capability_seed_payloads: tuple[Mapping[str, Any], ...] = ()
    raw_requested_bounds: Mapping[str, Any] | None = None
    discovery_mode: str = "off"
    custom_runtime_enabled: bool = False
    metadata: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ParameterSurfaceCandidate:
    """One discovered candidate knob with provenance and classification."""

    raw_key: str
    effective_key: str
    source: str
    classification: str
    owner_component: str | None = None
    bounds: tuple[float, float] | None = None
    default_value: float | None = None
    units: str | None = None
    expected_type: str | None = None
    objective_links: tuple[str, ...] = ()
    runtime_metric_links: tuple[str, ...] = ()
    guardrail_links: tuple[str, ...] = ()
    capability_tags: tuple[str, ...] = ()
    provenance: Mapping[str, Any] = field(default_factory=dict)
    selected_for_guidance: bool = False
    reason: str = "candidate"

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "raw_key": self.raw_key,
            "effective_key": self.effective_key,
            "source": self.source,
            "classification": self.classification,
            "owner_component": self.owner_component,
            "objective_links": list(self.objective_links),
            "runtime_metric_links": list(self.runtime_metric_links),
            "guardrail_links": list(self.guardrail_links),
            "capability_tags": list(self.capability_tags),
            "provenance": dict(self.provenance),
            "selected_for_guidance": bool(self.selected_for_guidance),
            "reason": self.reason,
        }
        if self.bounds is not None:
            payload["bounds"] = [float(self.bounds[0]), float(self.bounds[1])]
        if self.default_value is not None:
            payload["default"] = float(self.default_value)
        if self.units:
            payload["units"] = self.units
        if self.expected_type:
            payload["expected_type"] = self.expected_type
        return payload


@dataclass(frozen=True)
class ParameterSurfaceDiscoveryReport:
    """Advisory discovery report; distinct from compiler admission."""

    discovery_mode: str
    suggested_canonical_bounds: Mapping[str, tuple[float, float]] = field(
        default_factory=dict
    )
    selected_for_guidance_bounds: Mapping[str, tuple[float, float]] = field(
        default_factory=dict
    )
    package_scoped_candidates: Mapping[str, Mapping[str, Any]] = field(
        default_factory=dict
    )
    candidate_records: tuple[ParameterSurfaceCandidate, ...] = ()
    rejected_candidates: tuple[ParameterSurfaceCandidate, ...] = ()
    warnings: tuple[str, ...] = ()
    provenance_summary: Mapping[str, Any] = field(default_factory=dict)
    compiler_admission_ref: Mapping[str, Any] | None = None
    integrity_status: str = "generated"

    @property
    def selected_keys(self) -> tuple[str, ...]:
        return tuple(candidate.effective_key for candidate in self.candidate_records)

    def to_dict(self) -> dict[str, Any]:
        candidate_records = [
            candidate.to_dict() for candidate in self.candidate_records
        ]
        rejected = [candidate.to_dict() for candidate in self.rejected_candidates]
        selected_keys = sorted(
            candidate["effective_key"] for candidate in candidate_records
        )
        canonical = {
            str(key): [float(bounds[0]), float(bounds[1])]
            for key, bounds in sorted(self.suggested_canonical_bounds.items())
        }
        guidance = {
            str(key): [float(bounds[0]), float(bounds[1])]
            for key, bounds in sorted(self.selected_for_guidance_bounds.items())
        }
        package = {
            str(key): dict(value)
            for key, value in sorted(self.package_scoped_candidates.items())
        }
        payload: dict[str, Any] = {
            "artifact_kind": "parameter_surface_discovery_report",
            "schema_version": "1.0",
            "discovery_mode": self.discovery_mode,
            "suggested_canonical_bounds": canonical,
            "selected_for_guidance_bounds": guidance,
            "package_scoped_candidates": package,
            "candidate_records": candidate_records,
            "rejected_candidates": rejected,
            "selected_keys": selected_keys,
            "selected_counts": {
                "canonical": len(canonical),
                "package_scoped": len(package),
            },
            "warnings": list(self.warnings),
            "provenance_summary": dict(self.provenance_summary),
            "integrity_status": str(self.integrity_status or "generated"),
        }
        if self.compiler_admission_ref is not None:
            payload["compiler_admission_ref"] = dict(self.compiler_admission_ref)
        payload["content_hash"] = stable_discovery_hash(
            {key: value for key, value in payload.items() if key != "content_hash"}
        )
        return payload


def sanitize_parameter_surface_discovery_report(
    report: Mapping[str, Any] | None,
    *,
    discovery_mode: str | None = None,
) -> dict[str, Any] | None:
    """Validate/filter externally supplied discovery reports before exposure.

    Incoming reports are advisory and may be user- or experiment-supplied. This
    function preserves report observability while preventing package-scoped or
    unknown keys from masquerading as canonical prompt guidance.
    """
    if not isinstance(report, Mapping):
        return None
    raw = dict(report)
    artifact_kind = str(
        raw.get("artifact_kind", "parameter_surface_discovery_report")
    ).strip()
    if artifact_kind != "parameter_surface_discovery_report":
        return None

    expected_hash = str(raw.get("content_hash", "")).strip()
    original_payload_without_hash = {
        key: value for key, value in raw.items() if key != "content_hash"
    }
    mode = normalize_discovery_mode(discovery_mode or str(raw.get("discovery_mode", "")))
    suggested = _canonical_guidance_bounds(raw.get("suggested_canonical_bounds"))
    guidance = _canonical_guidance_bounds(raw.get("selected_for_guidance_bounds"))
    package_candidates = _package_scoped_candidates(
        raw.get("package_scoped_candidates")
    )
    candidate_records = (
        list(raw.get("candidate_records", []) or [])
        if isinstance(raw.get("candidate_records", []), Sequence)
        and not isinstance(raw.get("candidate_records", []), (str, bytes))
        else []
    )
    rejected_candidates = (
        list(raw.get("rejected_candidates", []) or [])
        if isinstance(raw.get("rejected_candidates", []), Sequence)
        and not isinstance(raw.get("rejected_candidates", []), (str, bytes))
        else []
    )
    warnings = [
        str(item)
        for item in raw.get("warnings", []) or []
        if str(item).strip()
    ]
    integrity_status = str(raw.get("integrity_status", "") or "").strip()
    hash_mismatch = bool(
        expected_hash and expected_hash != stable_discovery_hash(
            original_payload_without_hash
        )
    )
    if hash_mismatch:
        warnings.append("invalid_parameter_surface_discovery_hash")
        integrity_status = "hash_mismatch"
        suggested = {}
        guidance = {}
    elif expected_hash and not integrity_status:
        integrity_status = "verified"
    elif not integrity_status:
        integrity_status = "unsigned"
    if mode != "suggest":
        guidance = {}
    canonical_keys = set(suggested) | set(guidance)
    payload: dict[str, Any] = {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": str(raw.get("schema_version", "1.0") or "1.0"),
        "discovery_mode": mode,
        "suggested_canonical_bounds": {
            key: [float(bounds[0]), float(bounds[1])]
            for key, bounds in sorted(suggested.items())
        },
        "selected_for_guidance_bounds": {
            key: [float(bounds[0]), float(bounds[1])]
            for key, bounds in sorted(guidance.items())
        },
        "package_scoped_candidates": {
            key: dict(value) for key, value in sorted(package_candidates.items())
        },
        "candidate_records": candidate_records,
        "rejected_candidates": rejected_candidates,
        "selected_keys": sorted(canonical_keys | set(package_candidates)),
        "selected_counts": {
            "canonical": len(canonical_keys),
            "package_scoped": len(package_candidates),
        },
        "warnings": list(_ordered_unique(warnings)),
        "provenance_summary": (
            dict(raw.get("provenance_summary", {}) or {})
            if isinstance(raw.get("provenance_summary"), Mapping)
            else {}
        ),
        "integrity_status": integrity_status,
    }
    if isinstance(raw.get("compiler_admission_ref"), Mapping):
        payload["compiler_admission_ref"] = dict(raw["compiler_admission_ref"])
    payload["content_hash"] = stable_discovery_hash(payload)
    return payload


@dataclass
class _MutableCandidate:
    raw_key: str
    effective_key: str
    source: str
    classification: str
    owner_component: str | None = None
    bounds: tuple[float, float] | None = None
    default_value: float | None = None
    units: str | None = None
    expected_type: str | None = None
    objective_links: list[str] = field(default_factory=list)
    runtime_metric_links: list[str] = field(default_factory=list)
    guardrail_links: list[str] = field(default_factory=list)
    capability_tags: list[str] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)

    def merge(self, other: "_MutableCandidate") -> None:
        if _SOURCE_PRECEDENCE.get(other.source, 99) < _SOURCE_PRECEDENCE.get(
            self.source, 99
        ):
            self.source = other.source
        self.classification = (
            "canonical_registry"
            if self.classification == "canonical_registry"
            or other.classification == "canonical_registry"
            else other.classification
        )
        self.owner_component = self.owner_component or other.owner_component
        self.bounds = self.bounds or other.bounds
        self.default_value = (
            self.default_value
            if self.default_value is not None
            else other.default_value
        )
        self.units = self.units or other.units
        self.expected_type = self.expected_type or other.expected_type
        self.objective_links.extend(other.objective_links)
        self.runtime_metric_links.extend(other.runtime_metric_links)
        self.guardrail_links.extend(other.guardrail_links)
        self.capability_tags.extend(other.capability_tags)
        self.provenance.update(other.provenance)

    def freeze(self, *, selected: bool, reason: str) -> ParameterSurfaceCandidate:
        return ParameterSurfaceCandidate(
            raw_key=self.raw_key,
            effective_key=self.effective_key,
            source=self.source,
            classification=self.classification,
            owner_component=self.owner_component,
            bounds=self.bounds,
            default_value=self.default_value,
            units=self.units,
            expected_type=self.expected_type,
            objective_links=_ordered_unique(self.objective_links),
            runtime_metric_links=_ordered_unique(self.runtime_metric_links),
            guardrail_links=_ordered_unique(self.guardrail_links),
            capability_tags=_ordered_unique(self.capability_tags),
            provenance=dict(sorted(self.provenance.items())),
            selected_for_guidance=selected,
            reason=reason,
        )


def _entry_metadata(entry: Any) -> dict[str, Any]:
    return {
        "objective_families": list(getattr(entry, "objective_families", ()) or ()),
        "runtime_metrics": list(getattr(entry, "runtime_metrics", ()) or ()),
        "guardrail_links": list(getattr(entry, "guardrail_links", ()) or ()),
        "capability_tags": list(getattr(entry, "capability_tags", ()) or ()),
        "provenance": dict(getattr(entry, "provenance", {}) or {}),
    }


def _candidate_from_registry(entry: Any) -> _MutableCandidate:
    metadata = _entry_metadata(entry)
    return _MutableCandidate(
        raw_key=str(entry.config_key),
        effective_key=str(entry.canonical_key or entry.config_key),
        source="registry",
        classification="canonical_registry",
        owner_component=str(entry.consuming_node),
        bounds=entry.typical_range,
        units=entry.units,
        expected_type=entry.expected_type,
        objective_links=list(metadata["objective_families"]),
        runtime_metric_links=list(metadata["runtime_metrics"]),
        guardrail_links=list(metadata["guardrail_links"]),
        capability_tags=list(metadata["capability_tags"]),
        provenance={"registry_key": str(entry.config_key), **metadata["provenance"]},
    )


def _capability_names_from_seed(seed: Mapping[str, Any]) -> tuple[str, ...]:
    draft = dict(seed.get("draft_seed", {}) or {})
    values: list[str] = [str(seed.get("name", ""))]
    values.extend(str(item) for item in draft.get("requested_capabilities", []) or [])
    if draft.get("capability_name"):
        values.append(str(draft["capability_name"]))
    values.extend(
        str(item).split(":", 1)[-1] for item in seed.get("catalog_refs", []) or []
    )
    return _ordered_unique(values)


def _candidate_metadata_from_spec(
    *,
    key: str,
    spec: Any,
    seed_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    seed_metadata = dict(seed_metadata or {})
    spec_metadata = (
        dict(spec.get("discovery", {}) or {}) if isinstance(spec, Mapping) else {}
    )
    keyed_metadata = {}
    parameter_discovery = seed_metadata.get("parameter_discovery")
    if isinstance(parameter_discovery, Mapping):
        raw = parameter_discovery.get(key)
        keyed_metadata = dict(raw) if isinstance(raw, Mapping) else {}
    merged: dict[str, Any] = {}
    merged.update(seed_metadata)
    merged.update(keyed_metadata)
    merged.update(spec_metadata)
    return merged


def _candidate_from_parameter_spec(
    *,
    key: str,
    spec: Any,
    source: str,
    owner_component: str | None,
    seed_metadata: Mapping[str, Any] | None = None,
) -> _MutableCandidate:
    entry = get_parameter_entry(key)
    bounds = _bounds_pair(spec)
    metadata = _candidate_metadata_from_spec(
        key=key, spec=spec, seed_metadata=seed_metadata
    )
    classification = (
        "canonical_registry" if entry is not None else "package_scoped_candidate"
    )
    effective_key = str(entry.canonical_key or entry.config_key) if entry else key
    owner = str(entry.consuming_node) if entry else str(owner_component or "").strip()
    if not owner:
        owner = None
    if entry is not None and bounds is None:
        bounds = entry.typical_range
    return _MutableCandidate(
        raw_key=key,
        effective_key=effective_key,
        source=source,
        classification=classification,
        owner_component=owner,
        bounds=bounds,
        default_value=_spec_default(spec),
        units=(
            str(spec.get("units"))
            if isinstance(spec, Mapping) and spec.get("units")
            else (entry.units if entry else None)
        ),
        expected_type=(
            str(spec.get("type"))
            if isinstance(spec, Mapping) and spec.get("type")
            else (entry.expected_type if entry else None)
        ),
        objective_links=list(
            _metadata_tuple(
                metadata, "objective_families", "objectives", "objective_links"
            )
        ),
        runtime_metric_links=list(
            _metadata_tuple(
                metadata, "runtime_metrics", "metrics", "runtime_metric_links"
            )
        ),
        guardrail_links=list(
            _metadata_tuple(metadata, "guardrails", "guardrail_links")
        ),
        capability_tags=list(_metadata_tuple(metadata, "capability_tags", "tags")),
        provenance={
            "source": source,
            **_metadata_mapping(metadata, "provenance"),
        },
    )


def _candidates_from_capability_seed(
    seed: Mapping[str, Any],
) -> list[_MutableCandidate]:
    draft = dict(seed.get("draft_seed", {}) or {})
    parameter_bounds = draft.get("parameter_bounds")
    if not isinstance(parameter_bounds, Mapping):
        return []
    seed_discovery = dict(seed.get("discovery", {}) or {})
    seed_discovery.update(dict(draft.get("discovery", {}) or {}))
    owner = next(iter(_capability_names_from_seed(seed)), None)
    candidates: list[_MutableCandidate] = []
    for key, spec in sorted(parameter_bounds.items()):
        candidates.append(
            _candidate_from_parameter_spec(
                key=str(key),
                spec=spec,
                source="capability_seed",
                owner_component=owner,
                seed_metadata=seed_discovery,
            )
        )
    return candidates


def _parameters_from_component_manifest(
    manifest: Mapping[str, Any],
) -> tuple[str | None, Mapping[str, Any]]:
    component_spec = dict(manifest.get("component_spec", {}) or {})
    owner = str(
        component_spec.get("name")
        or manifest.get("name")
        or manifest.get("component")
        or ""
    ).strip()
    raw_params = component_spec.get("parameters")
    if isinstance(raw_params, Mapping):
        return owner or None, raw_params
    return owner or None, {}


def _candidates_from_component_manifest(
    manifest: Mapping[str, Any],
) -> list[_MutableCandidate]:
    owner, parameters = _parameters_from_component_manifest(manifest)
    manifest_discovery = dict(manifest.get("discovery", {}) or {})
    component_spec = dict(manifest.get("component_spec", {}) or {})
    manifest_discovery.update(dict(component_spec.get("discovery", {}) or {}))
    return [
        _candidate_from_parameter_spec(
            key=str(key),
            spec=spec,
            source="component_manifest",
            owner_component=owner,
            seed_metadata=manifest_discovery,
        )
        for key, spec in sorted(parameters.items())
    ]


def _signal_terms(request: ObjectiveParameterSurfaceRequest) -> set[str]:
    terms = _terms_from_nested(request.scoring_intent or {})
    terms.update(_terms_from_nested(request.objectives))
    terms.update(_terms_from_nested(request.constraints))
    terms.update(_terms_from_nested(request.guardrails))
    terms.update(_terms_from_nested(request.evidence_summary_keys))
    terms.update(_terms_from_nested(request.baseline_kpis or {}))
    terms.update(_terms_from_nested(request.enabled_capabilities))
    return terms


def _candidate_link_terms(candidate: _MutableCandidate) -> set[str]:
    terms = _terms_from_text(candidate.raw_key)
    terms.update(_terms_from_text(candidate.effective_key))
    terms.update(_terms_from_text(candidate.owner_component or ""))
    terms.update(_terms_from_nested(candidate.objective_links))
    terms.update(_terms_from_nested(candidate.runtime_metric_links))
    terms.update(_terms_from_nested(candidate.guardrail_links))
    terms.update(_terms_from_nested(candidate.capability_tags))
    return terms


def _candidate_objective_terms(candidate: _MutableCandidate) -> set[str]:
    terms = _terms_from_nested(candidate.objective_links)
    terms.update(_terms_from_nested(candidate.runtime_metric_links))
    terms.update(_terms_from_nested(candidate.guardrail_links))
    return terms


def _candidate_owner_terms(candidate: _MutableCandidate) -> set[str]:
    terms = _terms_from_text(candidate.raw_key)
    terms.update(_terms_from_text(candidate.effective_key))
    terms.update(_terms_from_text(candidate.owner_component or ""))
    terms.update(_terms_from_nested(candidate.capability_tags))
    return terms


def _merge_candidates(
    candidates: Sequence[_MutableCandidate],
) -> list[_MutableCandidate]:
    merged: dict[str, _MutableCandidate] = {}
    for candidate in sorted(
        candidates,
        key=lambda item: (_SOURCE_PRECEDENCE.get(item.source, 99), item.effective_key),
    ):
        key = candidate.effective_key
        if key in merged:
            merged[key].merge(candidate)
        else:
            merged[key] = candidate
    return [merged[key] for key in sorted(merged)]


def _raw_rejections(
    raw_requested_bounds: Mapping[str, Any] | None,
    selected_or_known: set[str],
) -> list[ParameterSurfaceCandidate]:
    rejected: list[ParameterSurfaceCandidate] = []
    for raw_key in sorted(dict(raw_requested_bounds or {})):
        key = str(raw_key).strip()
        if not key or key in selected_or_known:
            continue
        reason = (
            "non_surface_parameter"
            if key in _NON_SURFACE_PARAMETER_KEYS
            else "unknown_parameter"
        )
        rejected.append(
            ParameterSurfaceCandidate(
                raw_key=key,
                effective_key=key,
                source="request_raw",
                classification="rejected",
                reason=reason,
                provenance={"source": "raw_requested_bounds"},
            )
        )
    return rejected


def _is_selected(candidate: _MutableCandidate, signal_terms: set[str]) -> bool:
    if not candidate.owner_component:
        return False
    if candidate.bounds is None:
        return False
    objective_terms = _candidate_objective_terms(candidate)
    if not objective_terms:
        return False
    owner_terms = _candidate_owner_terms(candidate)
    return bool(objective_terms & signal_terms and owner_terms & signal_terms)


def discover_parameter_surface(
    request: ObjectiveParameterSurfaceRequest,
) -> ParameterSurfaceDiscoveryReport:
    """Discover advisory candidate bounds from objectives, metadata, and evidence."""
    mode = normalize_discovery_mode(request.discovery_mode)
    signal_terms = _signal_terms(request)
    raw_candidates: list[_MutableCandidate] = []
    raw_candidates.extend(
        _candidate_from_registry(entry) for entry in get_parameter_entries()
    )
    raw_candidates.extend(
        candidate
        for seed in _load_capability_seed_payloads(request.enabled_capabilities)
        for candidate in _candidates_from_capability_seed(dict(seed))
    )
    for seed in request.capability_seed_payloads:
        raw_candidates.extend(_candidates_from_capability_seed(dict(seed)))
    for manifest in request.component_manifests:
        raw_candidates.extend(_candidates_from_component_manifest(dict(manifest)))

    selected: list[ParameterSurfaceCandidate] = []
    known_keys: set[str] = set()
    for candidate in _merge_candidates(raw_candidates):
        known_keys.add(candidate.raw_key)
        known_keys.add(candidate.effective_key)
        if not _is_selected(candidate, signal_terms):
            continue
        selected.append(
            candidate.freeze(selected=True, reason="objective_surface_match")
        )

    canonical_bounds: dict[str, tuple[float, float]] = {}
    package_candidates: dict[str, Mapping[str, Any]] = {}
    for candidate in selected:
        if candidate.bounds is None:
            continue
        if candidate.classification == "canonical_registry":
            canonical_bounds[candidate.effective_key] = candidate.bounds
        else:
            package_candidates[candidate.effective_key] = {
                "bounds": [float(candidate.bounds[0]), float(candidate.bounds[1])],
                "default": candidate.default_value,
                "units": candidate.units,
                "expected_type": candidate.expected_type,
                "owner_component": candidate.owner_component,
                "source": candidate.source,
            }

    rejected = _raw_rejections(request.raw_requested_bounds, known_keys)
    provenance_summary = {
        "selection_invariant": "requires_objective_or_metric_or_guardrail_link_and_owner",
        "signal_terms": sorted(signal_terms),
        "candidate_count": len(raw_candidates),
    }
    return ParameterSurfaceDiscoveryReport(
        discovery_mode=mode,
        suggested_canonical_bounds=canonical_bounds,
        selected_for_guidance_bounds=canonical_bounds if mode == "suggest" else {},
        package_scoped_candidates=package_candidates,
        candidate_records=tuple(sorted(selected, key=lambda item: item.effective_key)),
        rejected_candidates=tuple(rejected),
        provenance_summary=provenance_summary,
    )


__all__ = [
    "ObjectiveParameterSurfaceRequest",
    "ParameterSurfaceCandidate",
    "ParameterSurfaceDiscoveryReport",
    "discover_parameter_surface",
    "normalize_discovery_mode",
    "sanitize_parameter_surface_discovery_report",
    "stable_discovery_hash",
]
