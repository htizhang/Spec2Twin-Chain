"""Capability matrix and drift reporting for blockchain component layers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Set

from dt_builder_backend.catalog.chain_profiles import (
    available_chain_profiles,
    resolve_profile_path,
)
from dt_builder_backend.catalog.components import (
    known_components,
    module_to_component,
)
from dt_builder_backend.catalog.registry import (
    load_component_manifests,
)
from dt_builder_backend.catalog.spec.invariants import (
    DEFAULT_INVARIANT_CHECKER,
)
from dt_builder_backend.catalog.spec.kpis import get_kpi_registry
from dt_builder_backend.catalog.spec.schema import SchemaLoader
from dt_builder_backend.runtime.component_bindings import (
    executable_components,
)

_KPI_CATEGORY_COMPONENT_OVERRIDES: Mapping[str, str] = {
    "evm": "execution",
    "overall": "telemetry",
}


@dataclass(frozen=True)
class ComponentCapabilityRow:
    """Capability flags for one canonical component token."""

    component: str
    defined: bool
    profile_selectable: bool
    schema_specified: bool
    runtime_executable: bool
    kpi_backed: bool
    invariant_backed: bool


@dataclass(frozen=True)
class CapabilityReport:
    """Aggregate capability matrix and cross-layer drift diagnostics."""

    rows: List[ComponentCapabilityRow]
    drift: Dict[str, List[str]]
    hard_drift: Dict[str, List[str]]
    soft_drift: Dict[str, List[str]]

    @property
    def has_drift(self) -> bool:
        return self.has_hard_drift or any(values for values in self.soft_drift.values())

    @property
    def has_hard_drift(self) -> bool:
        return any(values for values in self.hard_drift.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rows": [
                {
                    "component": row.component,
                    "defined": row.defined,
                    "profile_selectable": row.profile_selectable,
                    "schema_specified": row.schema_specified,
                    "runtime_executable": row.runtime_executable,
                    "kpi_backed": row.kpi_backed,
                    "invariant_backed": row.invariant_backed,
                }
                for row in self.rows
            ],
            "drift": {key: list(values) for key, values in self.drift.items()},
            "hard_drift": {
                key: list(values) for key, values in self.hard_drift.items()
            },
            "soft_drift": {
                key: list(values) for key, values in self.soft_drift.items()
            },
            "has_drift": self.has_drift,
            "has_hard_drift": self.has_hard_drift,
        }


def _canonical_token(name: str) -> str:
    normalized = str(name).strip().lower()
    mapped = module_to_component(normalized)
    if mapped:
        return mapped
    return normalized


def _profile_module_tokens() -> Set[str]:
    tokens: Set[str] = set()
    for profile_name in available_chain_profiles():
        path = resolve_profile_path(profile_name)
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            continue
        for key in ("enabled_modules", "disabled_modules"):
            for token in payload.get(key, []) or []:
                if isinstance(token, str) and token.strip():
                    tokens.add(token.strip())
    return tokens


def _schema_components() -> Set[str]:
    return {_canonical_token(name) for name in SchemaLoader.get_all_components()}


def _runtime_components() -> Set[str]:
    return {_canonical_token(name) for name in executable_components()}


def _kpi_components() -> Set[str]:
    registry = get_kpi_registry()
    components: Set[str] = set()
    for definition in registry.get_all_kpis():
        category = definition.category.value
        component = _KPI_CATEGORY_COMPONENT_OVERRIDES.get(category, category)
        components.add(_canonical_token(component))
    return components


def _invariant_components() -> Set[str]:
    components: Set[str] = set()
    for definition in DEFAULT_INVARIANT_CHECKER.list_invariants():
        for component in definition.components:
            components.add(_canonical_token(component))
    return components


def _build_rows(
    catalog_components: Set[str],
    profile_components: Set[str],
    schema_components: Set[str],
    runtime_components: Set[str],
    kpi_components: Set[str],
    invariant_components: Set[str],
) -> List[ComponentCapabilityRow]:
    universe = sorted(
        catalog_components
        | profile_components
        | schema_components
        | runtime_components
        | kpi_components
        | invariant_components
    )
    return [
        ComponentCapabilityRow(
            component=name,
            defined=name in catalog_components,
            profile_selectable=name in profile_components,
            schema_specified=name in schema_components,
            runtime_executable=name in runtime_components,
            kpi_backed=name in kpi_components,
            invariant_backed=name in invariant_components,
        )
        for name in universe
    ]


def _compute_drift(
    *,
    catalog_components: Set[str],
    profile_components: Set[str],
    schema_components: Set[str],
    runtime_components: Set[str],
    kpi_components: Set[str],
    invariant_components: Set[str],
) -> Dict[str, List[str]]:
    return {
        "profile_not_in_catalog": sorted(profile_components - catalog_components),
        "schema_not_in_catalog": sorted(schema_components - catalog_components),
        "runtime_not_in_catalog": sorted(runtime_components - catalog_components),
        "catalog_not_schema": sorted(catalog_components - schema_components),
        "catalog_not_runtime_executable": sorted(
            catalog_components - runtime_components
        ),
        "catalog_without_kpi": sorted(catalog_components - kpi_components),
        "catalog_without_invariant": sorted(catalog_components - invariant_components),
    }


def _split_drift_by_policy(
    drift: Mapping[str, Sequence[str]],
    *,
    coverage_policy_by_component: Mapping[str, str],
) -> tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    hard: Dict[str, List[str]] = {}
    soft: Dict[str, List[str]] = {}

    # These buckets represent tokens outside canonical catalog namespace.
    always_hard = {
        "profile_not_in_catalog",
        "schema_not_in_catalog",
        "runtime_not_in_catalog",
    }

    for bucket, entries in drift.items():
        hard_entries: List[str] = []
        soft_entries: List[str] = []
        for entry in entries:
            token = _canonical_token(entry)
            if bucket in always_hard:
                hard_entries.append(token)
                continue

            policy = (
                str(
                    coverage_policy_by_component.get(token)
                    or coverage_policy_by_component.get(entry)
                    or "strict"
                )
                .strip()
                .lower()
            )
            if policy in {"advisory", "soft"}:
                soft_entries.append(token)
            else:
                hard_entries.append(token)

        hard[bucket] = sorted(dict.fromkeys(hard_entries))
        soft[bucket] = sorted(dict.fromkeys(soft_entries))
    return hard, soft


def build_capability_report(*, strict: bool = False) -> CapabilityReport:
    """Build capability matrix report for catalog/profile/schema/runtime layers."""
    catalog_components = {_canonical_token(name) for name in known_components()}
    profile_components = {_canonical_token(name) for name in _profile_module_tokens()}
    schema_components = _schema_components()
    runtime_components = _runtime_components()
    kpi_components = _kpi_components()
    invariant_components = _invariant_components()
    manifests = load_component_manifests()
    coverage_policy_by_component = {
        _canonical_token(component_id): manifest.coverage_policy
        for component_id, manifest in manifests.items()
    }
    drift = _compute_drift(
        catalog_components=catalog_components,
        profile_components=profile_components,
        schema_components=schema_components,
        runtime_components=runtime_components,
        kpi_components=kpi_components,
        invariant_components=invariant_components,
    )
    hard_drift, soft_drift = _split_drift_by_policy(
        drift, coverage_policy_by_component=coverage_policy_by_component
    )

    report = CapabilityReport(
        rows=_build_rows(
            catalog_components,
            profile_components,
            schema_components,
            runtime_components,
            kpi_components,
            invariant_components,
        ),
        drift=drift,
        hard_drift=hard_drift,
        soft_drift=soft_drift,
    )
    if strict and report.has_hard_drift:
        drift_summary = ", ".join(
            f"{name}={len(values)}"
            for name, values in report.hard_drift.items()
            if values
        )
        raise ValueError(f"component_layer_drift_detected:{drift_summary}")
    return report


def capability_matrix(*, strict: bool = False) -> List[ComponentCapabilityRow]:
    """Return capability rows only."""
    return build_capability_report(strict=strict).rows


def detect_layer_drift(*, strict: bool = False) -> Dict[str, List[str]]:
    """Return cross-layer drift diagnostics only."""
    return build_capability_report(strict=strict).drift


__all__ = [
    "ComponentCapabilityRow",
    "CapabilityReport",
    "build_capability_report",
    "capability_matrix",
    "detect_layer_drift",
]
