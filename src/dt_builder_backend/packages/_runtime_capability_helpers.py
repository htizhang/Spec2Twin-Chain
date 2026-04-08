"""Internal runtime-capability helper utilities."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from dt_builder_backend.catalog.kpi_extractors import kpi_support_level
from dt_builder_backend.catalog.reference_skills import canonical_reference_family
from dt_builder_backend.packages.contracts import CompiledPackage, SkeletonPackage


def _effective_enabled_modules(package: SkeletonPackage) -> tuple[str, ...]:
    if (
        package.problem_formulation is not None
        and package.problem_formulation.enabled_modules
    ):
        return tuple(str(item) for item in package.problem_formulation.enabled_modules)
    if package.design_brief is not None and package.design_brief.enabled_modules:
        return tuple(str(item) for item in package.design_brief.enabled_modules)
    return tuple(
        str(item)
        for item in dict(package.skeleton_contract).get("enabled_modules", []) or []
    )


def _effective_reference_family(package: SkeletonPackage) -> str:
    raw = (
        str(package.metadata.get("reference_family", "")).strip()
        or str(package.metadata.get("anchor_family", "")).strip()
        or (
            str(package.design_brief.chain_profile).strip()
            if package.design_brief is not None
            else ""
        )
        or (
            str(package.problem_formulation.chain_profile).strip()
            if package.problem_formulation is not None
            else ""
        )
    )
    return canonical_reference_family(raw) if raw else ""


def _requested_kpi_sets(
    schema_id: str,
    kpi_references: Sequence[str],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    supported: list[str] = []
    partial: list[str] = []
    unsupported: list[str] = []
    for name in sorted(
        {str(item).strip() for item in kpi_references if str(item).strip()}
    ):
        if (
            name.startswith("blocksim_")
            or name.endswith("_fit_error")
            or name == "fit_error"
        ):
            continue
        level = kpi_support_level(schema_id, name)
        if level == "exact":
            supported.append(name)
        elif level == "adapted":
            partial.append(name)
        else:
            unsupported.append(name)
    return tuple(supported), tuple(partial), tuple(unsupported)
