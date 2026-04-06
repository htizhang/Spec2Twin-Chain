"""Catalog data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List


@dataclass(frozen=True)
class ProfileDescriptor:
    """Metadata for a chain profile entry in the catalog."""

    name: str
    path: Path
    profile_version: str = "1.0.0"
    compatibility_window: Dict[str, str] = field(default_factory=dict)
    provenance: Dict[str, Any] = field(default_factory=dict)
    diagnostics: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuntimeBindingDescriptor:
    """Runtime binding metadata for a catalog component."""

    node: str
    timeline_anchor: str
    executable: bool
    mode: str = ""
    reason: str = ""


@dataclass(frozen=True)
class ComponentManifest:
    """Per-component lego-piece card."""

    component_id: str
    category: str
    description: str
    dependencies: List[str] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    config_schema_refs: List[str] = field(default_factory=list)
    runtime_binding: RuntimeBindingDescriptor | None = None
    kpi_refs: List[str] = field(default_factory=list)
    invariant_refs: List[str] = field(default_factory=list)
    maturity: str = "experimental"
    applicability: str = "configurable_component"
    coverage_policy: str = "strict"
    version: str = "1.0.0"
    compatibility_window: Dict[str, str] = field(default_factory=dict)
    provenance: Dict[str, Any] = field(default_factory=dict)
    diagnostics: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CatalogSnapshot:
    """Current state snapshot for catalog definitions."""

    profiles: List[str]
    components: List[str]
    aliases: Dict[str, str]
    templates: List[str]
    manifests: Dict[str, ComponentManifest] = field(default_factory=dict)
