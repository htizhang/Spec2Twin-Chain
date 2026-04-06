"""Registry helpers for catalog views."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

from dt_builder_backend.catalog.governance.provenance import (
    build_pack_provenance,
)
from dt_builder_backend.catalog.governance.versioning import (
    compatibility_diagnostics,
    load_spec_version,
    normalize_semver,
    parse_compatibility_window,
)

from .aliases import CHAIN_PROFILE_ALIASES
from .chain_profiles import available_chain_profiles
from .components import known_components, module_to_component
from .models import (
    CatalogSnapshot,
    ComponentManifest,
    RuntimeBindingDescriptor,
)
from .templates import KNOWN_INTERACTION_TEMPLATES

_SPEC_VERSION = load_spec_version(Path(__file__).resolve().parents[1] / "spec")


def component_manifests_dir() -> Path:
    """Return canonical component manifest directory."""
    return Path(__file__).resolve().parent / "manifests"


def _canonical_component_token(name: str) -> str:
    normalized = str(name).strip().lower()
    mapped = module_to_component(normalized)
    if mapped:
        return mapped
    return normalized


def _parse_manifest(path: Path) -> ComponentManifest:
    with path.open("r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"Component manifest {path.name} must be a JSON object.")

    component_id = _canonical_component_token(
        str(payload.get("id") or path.stem).strip()
    )
    runtime_raw = payload.get("runtime_binding", {})
    runtime_binding = None
    if isinstance(runtime_raw, dict):
        runtime_binding = RuntimeBindingDescriptor(
            node=str(runtime_raw.get("node", "")).strip(),
            timeline_anchor=str(runtime_raw.get("timeline_anchor", "")).strip(),
            executable=bool(runtime_raw.get("executable", False)),
            mode=str(runtime_raw.get("mode", "")).strip(),
            reason=str(runtime_raw.get("reason", "")).strip(),
        )

    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}

    applicability = str(
        metadata.get("applicability")
        or payload.get("applicability")
        or "configurable_component"
    ).strip()
    coverage_policy = str(
        metadata.get("coverage_policy") or payload.get("coverage_policy") or "strict"
    ).strip()

    raw_manifest_version = (
        metadata.get("manifest_version") or payload.get("version") or "1.0.0"
    )
    manifest_version, version_diagnostics = normalize_semver(
        raw_manifest_version, default="1.0.0"
    )
    compatibility_window, window_diagnostics = parse_compatibility_window(
        payload, default_version=manifest_version
    )
    compatibility_notes = compatibility_diagnostics(
        artifact_label=f"manifest:{component_id}",
        artifact_version=manifest_version,
        spec_version=_SPEC_VERSION,
        window=compatibility_window,
    )
    diagnostics = version_diagnostics + window_diagnostics + compatibility_notes
    provenance = build_pack_provenance(
        payload=payload,
        source_path=str(path),
        artifact_type="manifest",
        artifact_version=manifest_version,
        compatibility_window=compatibility_window,
    )

    return ComponentManifest(
        component_id=component_id,
        category=str(payload.get("category", "")).strip(),
        description=str(payload.get("description", "")).strip(),
        dependencies=[
            _canonical_component_token(str(item))
            for item in payload.get("dependencies", []) or []
            if str(item).strip()
        ],
        conflicts=[
            _canonical_component_token(str(item))
            for item in payload.get("conflicts", []) or []
            if str(item).strip()
        ],
        config_schema_refs=[
            str(item).strip()
            for item in payload.get("config_schema_refs", []) or []
            if str(item).strip()
        ],
        runtime_binding=runtime_binding,
        kpi_refs=[
            str(item).strip()
            for item in payload.get("kpi_refs", []) or []
            if str(item).strip()
        ],
        invariant_refs=[
            str(item).strip()
            for item in payload.get("invariant_refs", []) or []
            if str(item).strip()
        ],
        maturity=str(payload.get("maturity", "experimental")).strip(),
        applicability=applicability,
        coverage_policy=coverage_policy,
        version=manifest_version,
        compatibility_window=compatibility_window,
        provenance=provenance,
        diagnostics=diagnostics,
        raw=payload,
    )


def load_component_manifests() -> Dict[str, ComponentManifest]:
    """Load all component manifest files from catalog/manifests."""
    root = component_manifests_dir()
    manifests: Dict[str, ComponentManifest] = {}
    if not root.exists():
        return manifests
    for path in sorted(root.glob("*.json")):
        manifest = _parse_manifest(path)
        manifests[manifest.component_id] = manifest
    return manifests


def validate_manifest_coverage() -> Tuple[bool, List[str]]:
    """Validate that known catalog components have manifests."""
    known = {_canonical_component_token(name) for name in known_components()}
    manifests = load_component_manifests()
    manifest_ids = set(manifests.keys())

    errors: List[str] = []
    missing = sorted(known - manifest_ids)
    unexpected = sorted(manifest_ids - known)

    if missing:
        errors.append(f"missing_manifests:{','.join(missing)}")
    if unexpected:
        errors.append(f"unexpected_manifest_ids:{','.join(unexpected)}")
    return len(errors) == 0, errors


def get_catalog_snapshot() -> CatalogSnapshot:
    """Return a complete catalog snapshot."""
    return CatalogSnapshot(
        profiles=available_chain_profiles(),
        components=known_components(),
        aliases=dict(CHAIN_PROFILE_ALIASES),
        templates=list(KNOWN_INTERACTION_TEMPLATES),
        manifests=load_component_manifests(),
    )
