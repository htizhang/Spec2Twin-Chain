"""Skeleton normalization helpers for the research builder pipeline."""

from __future__ import annotations

import ast
from typing import Any, Mapping, Sequence

from .contracts import ObjectiveSpec, RequestPack, SkeletonDraft
from .pipeline_request import _normalize_chain_profile, _normalize_enabled_modules
from dt_builder_backend.catalog.kpi_extractors import supported_kpi_names


_CHAIN_PROFILE_TO_SCHEMA = {
    "bitcoin": "btc_block_v1",
    "bitcoin_reference": "btc_block_v1",
    "evm_pos": "evm_pos_block_v1",
    "evm_pow": "evm_pow_block_v1",
    "solana": "solana_block_v1",
    "tendermint": "tendermint_block_v1",
}


_MODULE_GATED_METRICS = {
    "base_fee_per_gas_avg": "fee_market",
    "priority_fees_total": "fee_market",
    "priority_fees_avg": "fee_market",
    "validator_participation_avg": "staking",
    "validator_participation_stability": "staking",
    "finality_delay_avg": "consensus",
    "uncle_count_total": "mining",
    "uncle_rate": "mining",
    "stale_probability_avg": "mining",
    "difficulty_avg": "mining",
    "hash_rate_avg": "mining",
    "hash_rate_stability": "mining",
    "ibc_packets_total": "ibc",
    "ibc_packets_avg": "ibc",
    "governance_votes_total": "governance",
    "governance_votes_avg": "governance",
}


_SAFE_EXPRESSION_NAMES = frozenset({"abs", "clamp", "max", "min", "round"})


_EXPRESSION_CONTEXT_NAMES = frozenset(
    {
        "dt_kpis",
        "targets",
        "derived",
        "objectives",
        "sim",
        "sim_kpis",
        "target",
        "baseline",
    }
)


def _normalize_component_intents(
    component_intents: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    normalized: list[dict[str, Any]] = []
    for item in component_intents:
        intent = dict(item)
        if (
            intent.get("replaces") in (None, "")
            and str(intent.get("replacement_node", "")).strip()
        ):
            intent["replaces"] = str(intent.get("replacement_node", "")).strip()
        raw_parameters = intent.get("parameters")
        if isinstance(raw_parameters, list):
            parameters: dict[str, Any] = {}
            for entry in raw_parameters:
                if not isinstance(entry, Mapping):
                    continue
                key = str(entry.get("key", "")).strip()
                if not key:
                    continue
                parameters[key] = entry.get("value")
            intent["parameters"] = parameters
        normalized.append(intent)
    return tuple(normalized)


def _schema_for_chain_profile(chain_profile: str) -> str:
    return _CHAIN_PROFILE_TO_SCHEMA.get(str(chain_profile).strip(), "core_block_v1")


def _request_has_numeric_target_evidence(request_pack: RequestPack | None) -> bool:
    if request_pack is None:
        return False
    dataset_kinds = list(
        dict(request_pack.metadata or {}).get("dataset_kinds", []) or []
    )
    numeric_dataset_tokens = {
        "benchmark",
        "csv",
        "dataset",
        "kpi",
        "metric",
        "metrics",
        "numeric",
        "numerical",
        "spreadsheet",
        "table",
        "tabular",
        "telemetry",
        "timeseries",
        "trace",
        "tsv",
        "xlsx",
        "xls",
    }
    for item in dataset_kinds:
        normalized = (
            str(item)
            .lower()
            .replace("-", " ")
            .replace("_", " ")
            .replace("/", " ")
            .replace(",", " ")
        )
        tokens = {token for token in normalized.split() if token}
        if tokens & numeric_dataset_tokens:
            return True
    return False


def _allowed_metrics_for_draft(
    *,
    chain_profile: str,
    enabled_modules: Sequence[str],
) -> frozenset[str]:
    metrics = set(supported_kpi_names(_schema_for_chain_profile(chain_profile)))
    metrics.add("blocksim_fit_error")
    modules = {str(item).strip().lower() for item in enabled_modules}
    for metric_name, required_module in _MODULE_GATED_METRICS.items():
        if required_module not in modules:
            metrics.discard(metric_name)
    return frozenset(metrics)


class _ExpressionSanitizer(ast.NodeTransformer):
    def __init__(
        self,
        *,
        allowed_metrics: frozenset[str],
        known_symbols: frozenset[str],
        allow_targets: bool,
    ) -> None:
        self.allowed_metrics = allowed_metrics
        self.known_symbols = known_symbols
        self.allow_targets = allow_targets
        self.invalid_references: list[str] = []

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id in _SAFE_EXPRESSION_NAMES or node.id in _EXPRESSION_CONTEXT_NAMES:
            return node
        if node.id in self.allowed_metrics:
            return ast.copy_location(
                ast.Attribute(
                    value=ast.Name(id="dt_kpis", ctx=ast.Load()),
                    attr=node.id,
                    ctx=node.ctx,
                ),
                node,
            )
        if node.id in self.known_symbols:
            return node
        self.invalid_references.append(node.id)
        return node

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        node = self.generic_visit(node)
        if not isinstance(node, ast.Attribute):
            return node
        if not isinstance(node.value, ast.Name):
            return node
        root = node.value.id
        attr = str(node.attr)
        if root in {"dt_kpis", "sim", "sim_kpis"}:
            if attr not in self.allowed_metrics:
                self.invalid_references.append(f"{root}.{attr}")
            return ast.copy_location(
                ast.Attribute(
                    value=ast.Name(id="dt_kpis", ctx=ast.Load()),
                    attr=attr,
                    ctx=node.ctx,
                ),
                node,
            )
        if root in {"targets", "target", "baseline"}:
            if not self.allow_targets or attr not in self.allowed_metrics:
                self.invalid_references.append(f"{root}.{attr}")
            return ast.copy_location(
                ast.Attribute(
                    value=ast.Name(id="targets", ctx=ast.Load()),
                    attr=attr,
                    ctx=node.ctx,
                ),
                node,
            )
        if root == "raw":
            self.invalid_references.append(f"raw.{attr}")
            return node
        if root in {"derived", "objectives"} and attr not in self.known_symbols:
            self.invalid_references.append(f"{root}.{attr}")
        return node


def _sanitize_expression(
    expression: str | None,
    *,
    allowed_metrics: frozenset[str],
    known_symbols: frozenset[str],
    allow_targets: bool,
) -> str | None:
    text = str(expression or "").strip()
    if not text:
        return None
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None
    sanitizer = _ExpressionSanitizer(
        allowed_metrics=allowed_metrics,
        known_symbols=known_symbols,
        allow_targets=allow_targets,
    )
    tree = sanitizer.visit(tree)
    ast.fix_missing_locations(tree)
    if sanitizer.invalid_references:
        return None
    return ast.unparse(tree)


def _sanitize_acceptance_rules(
    acceptance_rules: Mapping[str, Any] | None,
    *,
    allow_targets: bool,
) -> dict[str, Any]:
    payload = dict(acceptance_rules or {})
    current = {
        "all_of": [str(item) for item in payload.get("all_of", []) or []],
        "any_of": [str(item) for item in payload.get("any_of", []) or []],
        "notes": [str(item) for item in payload.get("notes", []) or []],
    }
    if allow_targets:
        return current
    if current["all_of"] or current["any_of"]:
        current["notes"].append(
            "Target-based acceptance rules were removed because this request did not include numeric target evidence."
        )
    current["all_of"] = []
    current["any_of"] = []
    return current


def _fallback_objective_specs(
    *,
    request_pack: RequestPack | None,
    allowed_metrics: frozenset[str],
    existing_names: frozenset[str],
) -> tuple[ObjectiveSpec, ...]:
    haystack = " ".join(
        (
            request_pack.normalized_problem if request_pack is not None else "",
            *(request_pack.requested_outcomes if request_pack is not None else ()),
            *(request_pack.evaluation_signals if request_pack is not None else ()),
        )
    ).lower()
    fallback: list[ObjectiveSpec] = []

    def add_objective(
        name: str, direction: str, weight: float, metric: str, rationale: str
    ) -> None:
        if name in existing_names or metric not in allowed_metrics:
            return
        fallback.append(
            ObjectiveSpec(
                name=name,
                direction=direction,
                weight=weight,
                metric=metric,
                rationale=rationale,
            )
        )

    add_objective(
        "blocksim_fit_error",
        "min",
        1.0,
        "blocksim_fit_error",
        "Default fit objective preserved by the prototype.",
    )
    if "throughput" in haystack or "tps" in haystack:
        add_objective("tps", "max", 0.35, "tps", "Fallback throughput objective.")
    if "block time" in haystack or "latency" in haystack or "confirmation" in haystack:
        add_objective(
            "block_time_avg",
            "min",
            0.25,
            "block_time_avg",
            "Fallback latency/block-time objective.",
        )
    if "gas" in haystack:
        add_objective(
            "avg_gas_used_per_block",
            "max",
            0.25,
            "avg_gas_used_per_block",
            "Fallback gas-throughput objective.",
        )
    if "fee" in haystack or "cost" in haystack:
        if "base_fee_per_gas_avg" in allowed_metrics:
            add_objective(
                "base_fee_per_gas_avg",
                "min",
                0.15,
                "base_fee_per_gas_avg",
                "Fallback fee-pressure objective.",
            )
        elif "avg_fees_per_block" in allowed_metrics:
            add_objective(
                "avg_fees_per_block",
                "min",
                0.15,
                "avg_fees_per_block",
                "Fallback fee-cost objective.",
            )
    if "validator" in haystack:
        add_objective(
            "validator_participation_avg",
            "max",
            0.2,
            "validator_participation_avg",
            "Fallback validator-participation objective.",
        )
    return tuple(fallback)


def _normalize_skeleton_draft(
    payload: Mapping[str, Any],
    *,
    request_pack: RequestPack | None = None,
) -> SkeletonDraft:
    draft = SkeletonDraft.from_dict(payload)
    normalized_profile = _normalize_chain_profile(draft.chain_profile)
    normalized_modules = _normalize_enabled_modules(draft.enabled_modules)
    allow_targets = _request_has_numeric_target_evidence(request_pack)
    allowed_metrics = _allowed_metrics_for_draft(
        chain_profile=normalized_profile,
        enabled_modules=normalized_modules,
    )
    sanitization_notes: list[str] = []

    sanitized_derived: list[dict[str, Any]] = []
    for item in draft.derived_metrics:
        name = str(dict(item).get("name", "")).strip()
        expression = _sanitize_expression(
            str(dict(item).get("expression", "")),
            allowed_metrics=allowed_metrics,
            known_symbols=frozenset(),
            allow_targets=allow_targets,
        )
        if not name or expression is None:
            if name:
                sanitization_notes.append(
                    f"Removed unsupported derived metric `{name}`."
                )
            continue
        sanitized_derived.append({"name": name, "expression": expression})

    known_symbols = frozenset(
        [str(item["name"]) for item in sanitized_derived]
        + [str(spec.name) for spec in draft.objective_specs]
    )
    sanitized_objectives: list[ObjectiveSpec] = []
    for spec in draft.objective_specs:
        metric = str(spec.metric).strip() if spec.metric else None
        target = str(spec.target).strip() if spec.target else None
        expression = _sanitize_expression(
            spec.expression,
            allowed_metrics=allowed_metrics,
            known_symbols=known_symbols,
            allow_targets=allow_targets,
        )
        if metric == "blocksim_fit_error":
            target = None
            expression = None
        elif metric and metric not in allowed_metrics:
            sanitization_notes.append(
                f"Removed unsupported objective metric `{metric}` from `{spec.name}`."
            )
            metric = None
        if target and not allow_targets:
            sanitization_notes.append(
                f"Removed target reference from `{spec.name}` because no numeric target evidence was supplied."
            )
            target = None
        if metric and metric.endswith("_error") and not allow_targets:
            sanitization_notes.append(
                f"Removed target-dependent error metric `{metric}` from `{spec.name}`."
            )
            metric = None
        if expression is None and spec.expression:
            sanitization_notes.append(
                f"Removed unsupported scoring expression from objective `{spec.name}`."
            )
        if metric is None and expression is None:
            continue
        sanitized_objectives.append(
            ObjectiveSpec(
                name=spec.name,
                direction=spec.direction,
                weight=spec.weight,
                metric=metric,
                expression=expression,
                target=target,
                fallback_value=spec.fallback_value,
                rationale=spec.rationale,
            )
        )

    sanitized_constraints = []
    for item in draft.constraints:
        metric = str(item.metric).strip() if item.metric else None
        expression = _sanitize_expression(
            item.expression,
            allowed_metrics=allowed_metrics,
            known_symbols=known_symbols,
            allow_targets=allow_targets,
        )
        if metric and metric not in allowed_metrics:
            sanitization_notes.append(
                f"Removed unsupported constraint metric `{metric}` from `{item.name}`."
            )
            metric = None
        if metric and metric.endswith("_error") and not allow_targets:
            sanitization_notes.append(
                f"Removed target-dependent constraint metric `{metric}` from `{item.name}`."
            )
            metric = None
        if expression is None and item.expression:
            sanitization_notes.append(
                f"Removed unsupported scoring expression from constraint `{item.name}`."
            )
        if metric is None and expression is None:
            continue
        sanitized_constraints.append(
            item.__class__(
                name=item.name,
                operator=item.operator,
                threshold=item.threshold,
                metric=metric,
                expression=expression,
                severity=item.severity,
                skip_on_error=item.skip_on_error,
                rationale=item.rationale,
            )
        )

    objective_names = frozenset(str(spec.name) for spec in sanitized_objectives)
    sanitized_objectives.extend(
        item
        for item in _fallback_objective_specs(
            request_pack=request_pack,
            allowed_metrics=allowed_metrics,
            existing_names=objective_names,
        )
        if item.name not in objective_names
    )
    if not sanitized_objectives:
        sanitized_objectives = [
            ObjectiveSpec(
                name="blocksim_fit_error",
                direction="min",
                weight=1.0,
                metric="blocksim_fit_error",
            )
        ]
    primary_progress_metric = draft.primary_progress_metric or "blocksim_fit_error"
    if (
        primary_progress_metric not in {spec.name for spec in sanitized_objectives}
        and primary_progress_metric not in allowed_metrics
    ):
        primary_progress_metric = sanitized_objectives[0].name
    acceptance_rules = _sanitize_acceptance_rules(
        draft.acceptance_rules,
        allow_targets=allow_targets,
    )
    unresolved_gaps = list(draft.unresolved_gaps)
    if not allow_targets:
        target_gap = "No numeric target evidence was supplied at intake; target-based scoring terms were removed during prototype normalization."
        if target_gap not in unresolved_gaps:
            unresolved_gaps.append(target_gap)
    metadata = dict(draft.metadata)
    if sanitization_notes:
        existing_notes = list(metadata.get("notes", []) or [])
        metadata["notes"] = [*existing_notes, *sanitization_notes]
    return SkeletonDraft(
        summary=draft.summary,
        chain_profile=normalized_profile,
        rationale=draft.rationale,
        chain_family_hypothesis=draft.chain_family_hypothesis or normalized_profile,
        requested_capabilities=draft.requested_capabilities,
        enabled_modules=normalized_modules,
        component_selections=draft.component_selections,
        parameter_intents=draft.parameter_intents,
        discrete_choices=draft.discrete_choices,
        objective_specs=tuple(sanitized_objectives),
        constraints=tuple(sanitized_constraints),
        derived_metrics=tuple(sanitized_derived),
        acceptance_rules=acceptance_rules,
        redesign_policy=draft.redesign_policy,
        parameter_priors=draft.parameter_priors,
        primary_progress_metric=primary_progress_metric,
        assumptions=draft.assumptions,
        unresolved_gaps=tuple(unresolved_gaps),
        component_intents=_normalize_component_intents(draft.component_intents),
        evidence_confidence=float(draft.evidence_confidence),
        metadata=metadata,
    )
