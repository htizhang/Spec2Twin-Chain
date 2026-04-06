"""Runtime capability contracts and reports."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from dt_builder_backend.catalog.kpi_extractors import (
    kpi_support_level,
    supported_kpi_names,
)
from dt_builder_backend.catalog.node_contracts import (
    kernel_owned_node_names,
    replaceable_node_names,
)
from dt_builder_backend.catalog.reference_skills import (
    canonical_reference_family,
    shipped_reference_families,
)
from dt_builder_backend.packages.contracts import (
    CompiledPackage,
    RuntimeCapabilityContract,
    SkeletonPackage,
    stable_content_hash,
    utc_now_iso,
)
from dt_builder_backend.runtime.backend_registry import (
    registered_backends,
    resolve_backend_request,
)
from dt_builder_backend.runtime.component_bindings import get_component_bindings
from dt_builder_backend.runtime.handlers import BASE_NODE_HANDLERS

_FIDELITY_NOTES = (
    "Built-in runtime handlers are deterministic aggregate approximations, not full protocol simulators.",
    "Backend selection is gated through the runtime registry; Tier 11 registers only the core backend.",
    "Component execution coverage is derived from the shipped binding registry and package-scoped compiled components.",
)
_BLOCKING_PHRASES = (
    ("protocol-faithful", "unsupported_fidelity_claim:protocol-faithful"),
    ("faithful", "unsupported_fidelity_claim:faithful"),
    ("per-node", "unsupported_fidelity_claim:per-node"),
    ("event-driven", "unsupported_fidelity_claim:event-driven"),
    ("blocksim-equivalent", "unsupported_fidelity_claim:blocksim-equivalent"),
)
_EXACT_FIDELITY_PATTERN = re.compile(
    r"\bexact\s+(?:simulator|parity|protocol|miner reward|uncle|stale|execution)\b",
    flags=re.IGNORECASE,
)
_DT_KPI_REF_PATTERN = re.compile(r"dt_kpis\.([A-Za-z0-9_]+)")
_NEGATED_FIDELITY_PREFIXES = (
    "not ",
    "rather than ",
    "instead of ",
    "without ",
    "avoid ",
    "avoids ",
    "avoiding ",
    "never ",
    "non-",
)
_POLICY_ONLY_METRIC_TOKENS = (
    "determinism_violation",
    "deterministic_replay_mismatch",
    "dry_run_missing_prefixed_telemetry",
    "dry_run_required_telemetry",
    "non_runtime_mutation",
    "non_runtime_state_mutation",
    "overlay_component_count",
    "prefixed_runtime_key_violation",
    "prefix_write_violation",
    "required_overlay_component_count",
    "required_prefixed_telemetry",
)
_KNOWN_RUNTIME_KPIS = frozenset(
    {
        *supported_kpi_names("core_block_v1"),
        *supported_kpi_names("btc_block_v1"),
        *supported_kpi_names("evm_pos_block_v1"),
        *supported_kpi_names("evm_pow_block_v1"),
        *supported_kpi_names("solana_block_v1"),
        *supported_kpi_names("tendermint_block_v1"),
    }
)


def _component_binding_rows(
    enabled_modules: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    bindings = get_component_bindings()
    rows: list[dict[str, Any]] = []
    selected = (
        sorted({str(item).strip() for item in enabled_modules if str(item).strip()})
        if enabled_modules
        else sorted(bindings)
    )
    for component in selected:
        binding = bindings.get(component)
        if binding is None:
            rows.append(
                {
                    "component": component,
                    "executable": False,
                    "handler_nodes": [],
                    "coverage_level": "none",
                    "maturity": "unknown",
                    "non_executable_reason": "unknown_component",
                }
            )
            continue
        rows.append(
            {
                "component": component,
                "executable": bool(binding.executable),
                "handler_nodes": list(binding.handler_nodes),
                "coverage_level": str(binding.coverage_level),
                "maturity": str(binding.maturity),
                "non_executable_reason": binding.non_executable_reason,
            }
        )
    return rows


def _package_component_rows(
    custom_components: Sequence[Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in custom_components:
        if isinstance(item, Mapping):
            manifest = dict(item)
            component_spec = dict(manifest.get("component_spec", {}) or {})
            name = str(manifest.get("name", "")).strip()
        else:
            manifest = {}
            component_spec = dict(getattr(item, "component_spec", {}) or {})
            name = str(getattr(item, "name", "")).strip()
        if not name:
            continue
        rows.append(
            {
                "name": name,
                "mode": str(
                    component_spec.get("mode", manifest.get("mode", "overlay"))
                ).strip()
                or "overlay",
                "replaces": component_spec.get("replaces", manifest.get("replaces")),
                "insert_after": str(
                    component_spec.get(
                        "insert_after", manifest.get("insert_after", "execution")
                    )
                ).strip()
                or "execution",
                "runtime_prefix": str(
                    component_spec.get(
                        "runtime_prefix", manifest.get("runtime_prefix", "")
                    )
                ).strip(),
                "produced_block_schema": str(
                    component_spec.get("produced_block_schema", "")
                ).strip(),
                "required_runtime_keys": list(
                    component_spec.get(
                        "required_runtime_keys",
                        manifest.get("required_runtime_keys", []),
                    )
                    or []
                ),
                "provided_runtime_keys": list(
                    component_spec.get(
                        "provided_runtime_keys",
                        manifest.get("provided_runtime_keys", []),
                    )
                    or []
                ),
                "runtime_scope": "package_scoped",
            }
        )
    return rows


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


def _effective_enabled_modules_for_compiled(
    compiled_package: CompiledPackage,
) -> tuple[str, ...]:
    return tuple(
        str(item).strip()
        for item in dict(compiled_package.skeleton_contract).get("enabled_modules", [])
        or []
        if str(item).strip()
    )


def _effective_reference_family_for_compiled(compiled_package: CompiledPackage) -> str:
    raw = (
        str(compiled_package.metadata.get("reference_family", "")).strip()
        or str(compiled_package.metadata.get("anchor_family", "")).strip()
        or str(
            dict(compiled_package.skeleton_contract).get("chain_profile", "")
        ).strip()
    )
    return canonical_reference_family(raw) if raw else ""


def _effective_block_schema_for_authored(
    package: SkeletonPackage,
    package_component_rows: Sequence[Mapping[str, Any]],
) -> str:
    schema_id = (
        str(
            package.metadata.get("effective_execution_schema")
            or dict(package.skeleton_contract)
            .get("metadata", {})
            .get(
                "effective_execution_schema",
                "core_block_v1",
            )
            or "core_block_v1"
        ).strip()
        or "core_block_v1"
    )
    for row in package_component_rows:
        if (
            str(row.get("mode", "overlay")).strip().lower() == "replace"
            and str(row.get("replaces", "")).strip().lower() == "execution"
        ):
            produced_schema = str(row.get("produced_block_schema", "")).strip()
            if produced_schema:
                return produced_schema
    return schema_id


def _evaluation_contract_kpi_dependencies(
    evaluation_contract: Any | None,
) -> tuple[str, ...]:
    if evaluation_contract is None:
        return tuple()

    references: set[str] = set()

    def _collect_expression_refs(expression: Any) -> set[str]:
        text = str(expression or "")
        return {
            str(match).strip()
            for match in _DT_KPI_REF_PATTERN.findall(text)
            if str(match).strip()
            and _metric_requires_runtime_support(str(match).strip())
        }

    objectives = getattr(evaluation_contract, "objectives", {})
    if isinstance(objectives, Mapping):
        for record in objectives.values():
            if not isinstance(record, Mapping):
                continue
            expression_refs = _collect_expression_refs(record.get("expression", ""))
            references.update(expression_refs)
            metric = str(record.get("metric", "")).strip()
            if (
                metric
                and not expression_refs
                and _metric_requires_runtime_support(metric)
            ):
                references.add(metric)

    for collection in (
        getattr(evaluation_contract, "derived_metrics", ()),
        getattr(evaluation_contract, "constraints", ()),
    ):
        for item in collection or ():
            if not isinstance(item, Mapping):
                continue
            references.update(_collect_expression_refs(item.get("expression", "")))

    acceptance_rules = getattr(evaluation_contract, "acceptance_rules", {})
    if isinstance(acceptance_rules, Mapping):
        for key in ("all_of", "any_of"):
            for item in acceptance_rules.get(key, []) or []:
                if not isinstance(item, Mapping):
                    continue
                references.update(_collect_expression_refs(item.get("expression", "")))

    return tuple(sorted(references))


def _compiled_scoring_plan_kpi_dependencies(
    scoring_plan: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    if not isinstance(scoring_plan, Mapping):
        return tuple()

    references: set[str] = set()

    def _collect_expression_refs(expression: Any) -> set[str]:
        text = str(expression or "")
        return {
            str(match).strip()
            for match in _DT_KPI_REF_PATTERN.findall(text)
            if str(match).strip()
            and _metric_requires_runtime_support(str(match).strip())
        }

    for collection_name in ("objective_specs", "derived_metrics", "constraints"):
        for item in scoring_plan.get(collection_name, []) or []:
            if not isinstance(item, Mapping):
                continue
            expression_refs = _collect_expression_refs(item.get("expression", ""))
            references.update(expression_refs)
            metric = str(item.get("metric", "")).strip()
            if metric and not expression_refs:
                references.add(metric)

    acceptance_rules = dict(scoring_plan.get("acceptance_rules", {}) or {})
    for key in ("all_of", "any_of"):
        for item in acceptance_rules.get(key, []) or []:
            if not isinstance(item, Mapping):
                continue
            references.update(_collect_expression_refs(item.get("expression", "")))
            metric = str(item.get("metric", "")).strip()
            if metric:
                references.add(metric)

    return tuple(sorted(references))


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


def _metric_requires_runtime_support(name: Any) -> bool:
    metric = str(name or "").strip()
    if not metric:
        return False
    lowered = metric.lower()
    if any(token in lowered for token in _POLICY_ONLY_METRIC_TOKENS):
        return False
    if metric in _KNOWN_RUNTIME_KPIS:
        return True
    if (
        metric.startswith("blocksim_")
        or metric.endswith("_fit_error")
        or metric == "fit_error"
    ):
        return True
    if metric.endswith("_error"):
        base_metric = metric[:-6].strip()
        if not base_metric:
            return False
        return base_metric in _KNOWN_RUNTIME_KPIS
    return False


def _text_corpus(package: SkeletonPackage) -> str:
    parts: list[str] = []
    if package.request_envelope is not None:
        parts.append(str(package.request_envelope.request_text))
    if package.problem_formulation is not None:
        parts.append(str(package.problem_formulation.summary))
        parts.extend(str(item) for item in package.problem_formulation.assumptions)
        parts.extend(str(item) for item in package.problem_formulation.unresolved_gaps)
    if package.design_brief is not None:
        parts.append(str(package.design_brief.summary))
        parts.extend(str(item) for item in package.design_brief.assumptions)
        parts.extend(str(item) for item in package.design_brief.unresolved_gaps)
    return "\n".join(parts)


def _phrase_is_negated(corpus: str, index: int) -> bool:
    prefix_window = corpus[max(0, index - 96) : index].lower()
    return any(token in prefix_window for token in _NEGATED_FIDELITY_PREFIXES)


def _fidelity_claim_blockers(package: SkeletonPackage) -> list[str]:
    corpus = _text_corpus(package).lower()
    blockers: list[str] = []
    for phrase, code in _BLOCKING_PHRASES:
        start = 0
        while True:
            index = corpus.find(phrase, start)
            if index < 0:
                break
            if not _phrase_is_negated(corpus, index):
                blockers.append(code)
                break
            start = index + len(phrase)
    for match in _EXACT_FIDELITY_PATTERN.finditer(corpus):
        if not _phrase_is_negated(corpus, match.start()):
            blockers.append("unsupported_fidelity_claim:exact")
            break
    return blockers


def _replacement_gate_findings(
    *,
    package: SkeletonPackage,
    package_component_rows: Sequence[Mapping[str, Any]],
) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    kernel_owned = set(kernel_owned_node_names())
    replaceable = set(replaceable_node_names())

    for row in package_component_rows:
        if str(row.get("mode", "overlay")).strip().lower() != "replace":
            continue
        target = str(row.get("replaces", "")).strip().lower()
        if not target:
            warnings.append("replacement_missing_target")
            continue
        if target in kernel_owned:
            blockers.append(f"kernel_owned_replacement:{target}")
            continue
        if target not in replaceable:
            blockers.append(f"replacement_not_supported:{target}")

    intents: list[Mapping[str, Any]] = []
    if package.problem_formulation is not None:
        intents.extend(
            item
            for item in package.problem_formulation.component_intents
            if isinstance(item, Mapping)
        )
    if package.design_brief is not None:
        intents.extend(
            item
            for item in package.design_brief.component_intents
            if isinstance(item, Mapping)
        )
    for intent in intents:
        if str(intent.get("mode", "overlay")).strip().lower() != "replace":
            continue
        target = str(intent.get("replaces", "")).strip().lower()
        if not target:
            continue
        if target in kernel_owned:
            blockers.append(f"kernel_owned_replacement:{target}")
        elif target not in replaceable:
            blockers.append(f"replacement_not_supported:{target}")
    return blockers, warnings


def build_runtime_capability_contract(
    *,
    authored_package: SkeletonPackage,
    explicit_requirements: Mapping[str, Any] | None = None,
    request_metadata: Mapping[str, Any] | None = None,
) -> RuntimeCapabilityContract:
    """Build the authored-side capability contract for one package."""

    effective_request_metadata = (
        dict(request_metadata)
        if request_metadata is not None
        else (
            dict(authored_package.request_envelope.metadata)
            if authored_package.request_envelope is not None
            else {}
        )
    )
    resolution = resolve_backend_request(
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=dict(
            authored_package.metadata.get("stage1_requirements", {}) or {}
        ),
        request_metadata=effective_request_metadata,
    )
    package_components = _package_component_rows(authored_package.custom_components)
    enabled_modules = _effective_enabled_modules(authored_package)
    coverage_rows = _component_binding_rows(enabled_modules)
    effective_schema = _effective_block_schema_for_authored(
        authored_package,
        package_components,
    )
    kpi_refs = _evaluation_contract_kpi_dependencies(
        authored_package.evaluation_contract
    )
    supported_kpis, partial_kpis, unsupported_kpis = _requested_kpi_sets(
        effective_schema,
        kpi_refs,
    )
    warnings: list[str] = []
    blockers: list[str] = []

    if not resolution.supported:
        requested = resolution.requested_backend or "unknown"
        blockers.append(f"unsupported_requested_backend:{requested}")

    reference_family = _effective_reference_family(authored_package)
    if reference_family and reference_family not in shipped_reference_families():
        blockers.append(f"unsupported_reference_family:{reference_family}")

    known_components = set(get_component_bindings().keys())
    for component in enabled_modules:
        if component not in known_components:
            blockers.append(f"unsupported_module:{component}")
    for row in coverage_rows:
        component = str(row.get("component", "")).strip()
        level = str(row.get("coverage_level", "none")).strip()
        if level == "partial":
            warnings.append(f"partial_component_coverage:{component}")
        elif level == "none":
            blockers.append(f"unsupported_module:{component}")

    replacement_blockers, replacement_warnings = _replacement_gate_findings(
        package=authored_package,
        package_component_rows=package_components,
    )
    blockers.extend(replacement_blockers)
    warnings.extend(replacement_warnings)

    for name in partial_kpis:
        warnings.append(f"partial_kpi_support:{name}")
    for name in unsupported_kpis:
        blockers.append(f"unsupported_kpi:{name}")

    fidelity_blockers = _fidelity_claim_blockers(authored_package)
    blockers.extend(fidelity_blockers)

    warnings.extend(
        [
            "runtime_fidelity:coarse_heuristic",
            "backend_registry:core_only",
        ]
    )

    blockers = sorted(dict.fromkeys(blockers))
    warnings = sorted(dict.fromkeys(warnings))
    gate_status = "blocked" if blockers else ("warning" if warnings else "ok")
    return RuntimeCapabilityContract(
        artifact_kind="runtime_capability_contract",
        lineage_id=authored_package.lineage_id,
        revision=int(authored_package.revision),
        runtime_family="heuristic_core",
        runtime_fidelity="coarse_heuristic",
        registered_backends=tuple(registered_backends()),
        requested_backend=resolution.requested_backend or None,
        effective_backend=resolution.effective_backend,
        backend_resolution=resolution.backend_resolution,
        reference_family=reference_family,
        enabled_modules=enabled_modules,
        replaceable_nodes=tuple(sorted(replaceable_node_names())),
        kernel_owned_nodes=tuple(sorted(kernel_owned_node_names())),
        effective_block_schema=effective_schema,
        supported_kpis=supported_kpis,
        partial_kpis=partial_kpis,
        unsupported_kpis=unsupported_kpis,
        component_runtime_coverage=tuple(coverage_rows),
        package_scoped_components=tuple(package_components),
        fidelity_notes=_FIDELITY_NOTES,
        capability_warnings=tuple(warnings),
        capability_blockers=tuple(blockers),
        fidelity_gate_status=gate_status,
        metadata={
            "handler_nodes": sorted(BASE_NODE_HANDLERS.keys()),
            "supported_reference_families": list(shipped_reference_families()),
            "requested_kpis": list(kpi_refs),
            "request_native": bool(
                authored_package.metadata.get("request_native", False)
            ),
        },
    )


def build_runtime_capability_prompt_context(
    *,
    authored_package: SkeletonPackage | None = None,
    contract: RuntimeCapabilityContract | None = None,
    explicit_requirements: Mapping[str, Any] | None = None,
    request_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build prompt-safe capability context for authoring workers."""

    active_contract = contract
    if active_contract is None and authored_package is not None:
        active_contract = build_runtime_capability_contract(
            authored_package=authored_package,
            explicit_requirements=explicit_requirements,
            request_metadata=request_metadata,
        )
    context = {
        "runtime_family": "heuristic_core",
        "runtime_fidelity": "coarse_heuristic",
        "registered_backends": list(registered_backends()),
        "supported_reference_families": list(shipped_reference_families()),
        "replaceable_nodes": sorted(replaceable_node_names()),
        "kernel_owned_nodes": sorted(kernel_owned_node_names()),
        "known_modules": sorted(get_component_bindings().keys()),
        "fidelity_gate_phrases": [
            "faithful",
            "protocol-faithful",
            "exact",
            "per-node",
            "event-driven",
            "BlockSim-equivalent",
        ],
        "fidelity_notes": list(_FIDELITY_NOTES),
    }
    if active_contract is not None:
        context.update(
            {
                "requested_backend": active_contract.requested_backend,
                "effective_backend": active_contract.effective_backend,
                "backend_resolution": active_contract.backend_resolution,
                "reference_family": active_contract.reference_family,
                "enabled_modules": list(active_contract.enabled_modules),
                "effective_block_schema": active_contract.effective_block_schema,
                "supported_kpis": list(active_contract.supported_kpis),
                "partial_kpis": list(active_contract.partial_kpis),
                "unsupported_kpis": list(active_contract.unsupported_kpis),
                "component_runtime_coverage": [
                    dict(item) for item in active_contract.component_runtime_coverage
                ],
                "capability_warnings": list(active_contract.capability_warnings),
                "capability_blockers": list(active_contract.capability_blockers),
                "fidelity_gate_status": active_contract.fidelity_gate_status,
            }
        )
    return context


def build_runtime_capability_report(
    *,
    compiled_package: CompiledPackage,
    explicit_requirements: Mapping[str, Any] | None = None,
    request_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic capability report for one compiled package."""

    resolution = resolve_backend_request(
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=dict(compiled_package.runtime_requirements),
        request_metadata=request_metadata or dict(compiled_package.metadata),
    )
    package_components = _package_component_rows(compiled_package.custom_components)
    replacement_nodes = sorted(
        {
            str(item.get("replaces", "")).strip()
            for item in package_components
            if str(item.get("mode", "overlay")).strip().lower() == "replace"
            and str(item.get("replaces", "")).strip()
        }
    )
    active_contract_payload = dict(
        compiled_package.metadata.get("runtime_capability_contract", {}) or {}
    )
    active_contract = (
        RuntimeCapabilityContract.from_dict(active_contract_payload)
        if active_contract_payload
        else None
    )
    enabled_modules = (
        list(active_contract.enabled_modules)
        if active_contract is not None
        else list(
            dict(compiled_package.skeleton_contract).get("enabled_modules", []) or []
        )
    )
    report = {
        "artifact_kind": "runtime_capability_report",
        "schema_version": "1.0",
        "lineage_id": compiled_package.lineage_id,
        "revision": int(compiled_package.revision),
        "created_at_utc": utc_now_iso(),
        "runtime_family": (
            active_contract.runtime_family
            if active_contract is not None
            else "heuristic_core"
        ),
        "runtime_fidelity": (
            active_contract.runtime_fidelity
            if active_contract is not None
            else "coarse_heuristic"
        ),
        "fidelity_notes": list(
            active_contract.fidelity_notes
            if active_contract is not None
            else _FIDELITY_NOTES
        ),
        "registered_backends": list(
            active_contract.registered_backends
            if active_contract is not None
            else registered_backends()
        ),
        "requested_backend": (
            active_contract.requested_backend
            if active_contract is not None
            else resolution.requested_backend
        ),
        "effective_backend": (
            active_contract.effective_backend
            if active_contract is not None
            else resolution.effective_backend
        ),
        "backend_resolution": (
            active_contract.backend_resolution
            if active_contract is not None
            else resolution.backend_resolution
        ),
        "handler_nodes": sorted(BASE_NODE_HANDLERS.keys()),
        "reference_family": (
            active_contract.reference_family
            if active_contract is not None
            else str(
                compiled_package.metadata.get(
                    "reference_family",
                    dict(compiled_package.runtime_requirements).get(
                        "reference_family", ""
                    ),
                )
            ).strip()
        ),
        "enabled_modules": enabled_modules,
        "replaceable_nodes": list(
            active_contract.replaceable_nodes
            if active_contract is not None
            else sorted(replaceable_node_names())
        ),
        "kernel_owned_nodes": list(
            active_contract.kernel_owned_nodes
            if active_contract is not None
            else sorted(kernel_owned_node_names())
        ),
        "effective_block_schema": (
            str(active_contract.effective_block_schema).strip()
            if active_contract is not None
            and str(active_contract.effective_block_schema).strip()
            else str(
                compiled_package.metadata.get("effective_block_schema", "core_block_v1")
            ).strip()
            or "core_block_v1"
        ),
        "supported_kpis": list(
            active_contract.supported_kpis if active_contract is not None else []
        ),
        "partial_kpis": list(
            active_contract.partial_kpis if active_contract is not None else []
        ),
        "unsupported_kpis": list(
            active_contract.unsupported_kpis if active_contract is not None else []
        ),
        "component_runtime_coverage": (
            [dict(item) for item in active_contract.component_runtime_coverage]
            if active_contract is not None
            else _component_binding_rows(enabled_modules)
        ),
        "package_scoped_components": (
            [dict(item) for item in active_contract.package_scoped_components]
            if active_contract is not None and active_contract.package_scoped_components
            else package_components
        ),
        "package_scoped_component_count": len(package_components),
        "replacement_nodes": replacement_nodes,
        "package_scoped_runtime": bool(
            dict(compiled_package.runtime_requirements).get(
                "package_scoped_runtime", False
            )
        ),
        "fidelity_gate_status": (
            str(active_contract.fidelity_gate_status).strip()
            if active_contract is not None
            else str(
                compiled_package.metadata.get("fidelity_gate_status", "ok")
            ).strip()
            or "ok"
        ),
        "capability_warnings": list(
            active_contract.capability_warnings
            if active_contract is not None
            else compiled_package.metadata.get("capability_warnings", []) or []
        ),
        "capability_blockers": list(
            active_contract.capability_blockers
            if active_contract is not None
            else compiled_package.metadata.get("capability_blockers", []) or []
        ),
        "runtime_capability_contract_hash": str(
            compiled_package.metadata.get("runtime_capability_contract_hash", "")
        ).strip(),
    }
    report["content_hash"] = stable_content_hash(report)
    return report


def build_runtime_capability_summary(
    *,
    explicit_requirements: Mapping[str, Any] | None = None,
    compiled_runtime_requirements: Mapping[str, Any] | None = None,
    request_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build non-persisted static capability summary for preflight/reporting."""

    resolution = resolve_backend_request(
        explicit_requirements=explicit_requirements,
        compiled_runtime_requirements=compiled_runtime_requirements,
        request_metadata=request_metadata,
    )
    return {
        "runtime_family": "heuristic_core",
        "runtime_fidelity": "coarse_heuristic",
        "fidelity_notes": [
            "Built-in runtime handlers are deterministic aggregate approximations.",
            "Tier 11 registers only the core backend for canonical execution paths.",
        ],
        **resolution.to_dict(),
        "handler_nodes": sorted(BASE_NODE_HANDLERS.keys()),
        "component_runtime_coverage": _component_binding_rows(),
    }


def validate_runtime_capability_coherence(
    *,
    contract: RuntimeCapabilityContract,
    compiled_report: Mapping[str, Any],
) -> list[str]:
    """Return authored/compiled coherence mismatches."""

    def _normalized_text(value: Any) -> str:
        return str(value).strip() if value is not None else ""

    def _normalized_string_list(values: Sequence[Any] | None) -> list[str]:
        return sorted(str(item).strip() for item in values or () if str(item).strip())

    def _normalized_mapping_rows(values: Sequence[Any] | None) -> list[str]:
        rows: list[str] = []
        for item in values or ():
            if isinstance(item, Mapping):
                rows.append(
                    json.dumps(
                        dict(item),
                        sort_keys=True,
                        ensure_ascii=True,
                        separators=(",", ":"),
                    )
                )
        return sorted(rows)

    mismatches: list[str] = []
    comparisons = (
        (
            "runtime_family",
            contract.runtime_family,
            compiled_report.get("runtime_family"),
        ),
        (
            "runtime_fidelity",
            contract.runtime_fidelity,
            compiled_report.get("runtime_fidelity"),
        ),
        (
            "requested_backend",
            contract.requested_backend,
            compiled_report.get("requested_backend"),
        ),
        (
            "effective_backend",
            contract.effective_backend,
            compiled_report.get("effective_backend"),
        ),
        (
            "backend_resolution",
            contract.backend_resolution,
            compiled_report.get("backend_resolution"),
        ),
        (
            "reference_family",
            contract.reference_family,
            compiled_report.get("reference_family"),
        ),
        (
            "effective_block_schema",
            contract.effective_block_schema,
            compiled_report.get("effective_block_schema"),
        ),
        (
            "fidelity_gate_status",
            contract.fidelity_gate_status,
            compiled_report.get("fidelity_gate_status"),
        ),
    )
    for key, authored_value, compiled_value in comparisons:
        if _normalized_text(authored_value) != _normalized_text(compiled_value):
            mismatches.append(
                f"{key}:authored={authored_value}:compiled={compiled_value}"
            )
    sequence_comparisons = (
        (
            "registered_backends",
            contract.registered_backends,
            compiled_report.get("registered_backends", []),
        ),
        (
            "enabled_modules",
            contract.enabled_modules,
            compiled_report.get("enabled_modules", []),
        ),
        (
            "replaceable_nodes",
            contract.replaceable_nodes,
            compiled_report.get("replaceable_nodes", []),
        ),
        (
            "kernel_owned_nodes",
            contract.kernel_owned_nodes,
            compiled_report.get("kernel_owned_nodes", []),
        ),
        (
            "supported_kpis",
            contract.supported_kpis,
            compiled_report.get("supported_kpis", []),
        ),
        (
            "partial_kpis",
            contract.partial_kpis,
            compiled_report.get("partial_kpis", []),
        ),
        (
            "unsupported_kpis",
            contract.unsupported_kpis,
            compiled_report.get("unsupported_kpis", []),
        ),
        (
            "capability_warnings",
            contract.capability_warnings,
            compiled_report.get("capability_warnings", []),
        ),
        (
            "capability_blockers",
            contract.capability_blockers,
            compiled_report.get("capability_blockers", []),
        ),
    )
    for key, authored_values, compiled_values in sequence_comparisons:
        if _normalized_string_list(authored_values) != _normalized_string_list(
            compiled_values
        ):
            mismatches.append(key)
    mapping_comparisons = (
        (
            "component_runtime_coverage",
            contract.component_runtime_coverage,
            compiled_report.get("component_runtime_coverage", []),
        ),
        (
            "package_scoped_components",
            contract.package_scoped_components,
            compiled_report.get("package_scoped_components", []),
        ),
    )
    for key, authored_values, compiled_values in mapping_comparisons:
        if _normalized_mapping_rows(authored_values) != _normalized_mapping_rows(
            compiled_values
        ):
            mismatches.append(key)
    contract_hash = str(contract.to_dict().get("content_hash", "")).strip()
    report_hash = _normalized_text(
        compiled_report.get("runtime_capability_contract_hash")
    )
    if report_hash and contract_hash and report_hash != contract_hash:
        mismatches.append("runtime_capability_contract_hash")
    return mismatches


def write_runtime_capability_report(
    *,
    compiled_package: CompiledPackage,
    destination: str | Path,
) -> Path:
    """Persist `runtime_capability_report.json` alongside a compiled package."""

    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    report = build_runtime_capability_report(compiled_package=compiled_package)
    path = target / "runtime_capability_report.json"
    path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    return path


def write_runtime_capability_contract(
    *,
    contract: RuntimeCapabilityContract,
    destination: str | Path,
) -> Path:
    """Persist `runtime_capability_contract.json` alongside an authored package."""

    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    path = target / "runtime_capability_contract.json"
    path.write_text(
        json.dumps(contract.to_dict(), indent=2),
        encoding="utf-8",
    )
    return path


__all__ = [
    "build_runtime_capability_contract",
    "build_runtime_capability_prompt_context",
    "build_runtime_capability_report",
    "build_runtime_capability_summary",
    "validate_runtime_capability_coherence",
    "write_runtime_capability_contract",
    "write_runtime_capability_report",
]
