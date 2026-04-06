"""Agent-orchestrated request-native build pipeline for the research prototype."""

from __future__ import annotations

import ast
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
from typing import Any, Mapping, Protocol, Sequence

from .app_server import AppServerConfig, CodexAppServerAgent
from .backend import project_root
from .catalog import ReferenceCatalog
from .contracts import (
    AttachmentDescriptor,
    BuildResult,
    CandidateFeedbackSummary,
    CompileAttemptRecord,
    CompiledSkeletonArtifact,
    ObjectiveSpec,
    PromptPack,
    RequestPack,
    RunManifest,
    SeedTemplate,
    SkeletonDraft,
    SkeletonCandidateRecord,
    Stage2ScoreSummary,
)
from .prompts import PromptManager
from .run_ledger import CandidateLedger, RunLedger, utc_now_iso
from .skills import SkillDefinition, SkillRegistry
from .worker_client import AppServerWorkerClient

from dt_builder_backend.packages.compiler import (
    authored_package_from_request_intake,
    build_attachment_record,
    build_score_report,
    compile_skeleton_package,
    deterministic_lineage_id,
    skeleton_contract_from_design_brief,
)
from dt_builder_backend.packages.components import synthesize_custom_components
from dt_builder_backend.packages.contracts import (
    DesignBrief,
    EvidencePack,
    RequestEnvelope,
)
from dt_builder_backend.catalog.kpi_extractors import supported_kpi_names
from dt_builder_backend.interfaces.contracts import WorkerClient
from dt_builder_backend.packages.evaluation import (
    evaluation_contract_from_design_brief,
    problem_formulation_from_design_brief,
)
from dt_builder_backend.packages.pipeline import run_stage2_package_pipeline


class AgentSession(Protocol):
    def start_thread(self, *, cwd: str, developer_instructions: str) -> str: ...

    def list_available_skills(
        self,
        *,
        cwd: str,
        extra_skill_root: str | None = None,
    ) -> list[dict[str, Any]]: ...

    def run_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_pack: PromptPack,
        skills: Sequence[SkillDefinition],
        cwd: str,
        timeout_seconds: int = 900,
    ): ...

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: Mapping[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ): ...

    def close(self) -> None: ...


def _json_dump(path: Path, payload: Mapping[str, Any] | Sequence[Any] | Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _run_dir(output_dir: str | None) -> Path:
    if output_dir:
        return Path(output_dir).resolve()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return (project_root() / "runs" / f"run_{timestamp}").resolve()


def _run_id(request_text: str, attachments: Sequence[str]) -> str:
    digest = hashlib.sha256(
        json.dumps(
            {
                "request_text": str(request_text),
                "attachments": [str(Path(item).resolve()) for item in attachments],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return f"dt_builder_research_{digest[:12]}"


def _lineage_id(request_text: str, attachments: Sequence[str]) -> str:
    return deterministic_lineage_id(
        "dt_builder_research",
        str(request_text),
        [str(Path(item).resolve()) for item in attachments],
    )


def _attachment_inventory(
    attachments: Sequence[str],
    *,
    existing_inventory: Sequence[AttachmentDescriptor] = (),
) -> tuple[AttachmentDescriptor, ...]:
    existing_by_path = {
        str(Path(item.path).resolve()): item
        for item in existing_inventory
        if str(item.path).strip()
    }
    inventory: list[AttachmentDescriptor] = []
    for item in attachments:
        path = Path(str(item)).resolve()
        existing = existing_by_path.get(str(path))
        inventory.append(
            AttachmentDescriptor(
                path=str(path),
                kind=(
                    str(existing.kind).strip()
                    if existing is not None and str(existing.kind).strip()
                    else (path.suffix.lower().lstrip(".") or "attachment")
                ),
                exists=path.exists(),
                notes=(
                    str(existing.notes)
                    if existing is not None and str(existing.notes).strip()
                    else ("" if path.exists() else "path_not_found")
                ),
            )
        )
    return tuple(inventory)


_CHAIN_PROFILE_ALIASES = {
    "bitcoin": "bitcoin",
    "bitcoin_reference": "bitcoin_reference",
    "bitcoin reference": "bitcoin_reference",
    "evm_pos": "evm_pos",
    "evm-pos": "evm_pos",
    "evm pos": "evm_pos",
    "ethereum": "evm_pos",
    "ethereum pos": "evm_pos",
    "proof of stake": "evm_pos",
    "evm_pow": "evm_pow",
    "evm-pow": "evm_pow",
    "evm pow": "evm_pow",
    "ethereum pow": "evm_pow",
    "proof of work": "evm_pow",
    "solana": "solana",
    "tendermint": "tendermint",
    "cosmos": "tendermint",
}
_MODULE_ALIASES = {
    "consensus_pos": "consensus",
    "consensus_pow": "consensus",
    "execution_evm": "execution",
    "execution_utxo": "execution",
    "execution_parallel": "execution",
    "state_storage": "state",
    "l2_rollups": "l2",
    "protocols_defi": "protocols",
    "program_runtime": "programs",
}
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


def _normalize_chain_profile(raw_value: str) -> str:
    key = str(raw_value).strip().lower().replace("-", " ").replace("_", " ")
    canonical = _CHAIN_PROFILE_ALIASES.get(key)
    if canonical:
        return canonical
    normalized = key.replace(" ", "_")
    if normalized in _CHAIN_PROFILE_ALIASES.values():
        return normalized
    return "evm_pos"


def _normalize_enabled_modules(values: Sequence[str]) -> tuple[str, ...]:
    selected: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        canonical = _MODULE_ALIASES.get(text.lower(), text.lower())
        if canonical not in selected:
            selected.append(canonical)
    if not selected:
        selected = [
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ]
    return tuple(selected)


def _normalize_request_pack(
    payload: Mapping[str, Any], attachments: Sequence[str]
) -> RequestPack:
    request_pack = RequestPack.from_dict(payload)
    return RequestPack(
        normalized_problem=request_pack.normalized_problem,
        evidence_summary=request_pack.evidence_summary,
        chain_family_candidates=request_pack.chain_family_candidates,
        requested_outcomes=request_pack.requested_outcomes,
        evaluation_signals=request_pack.evaluation_signals,
        assumptions=request_pack.assumptions,
        unresolved_gaps=request_pack.unresolved_gaps,
        attachment_inventory=_attachment_inventory(
            attachments,
            existing_inventory=request_pack.attachment_inventory,
        ),
        metadata=dict(request_pack.metadata),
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


def _request_envelope(
    *,
    lineage_id: str,
    request_text: str,
    attachments: Sequence[str],
) -> RequestEnvelope:
    return RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage_id,
        revision=1,
        request_text=str(request_text),
        input_mode="request_native_research",
        attachments=tuple(
            build_attachment_record(path, parser="path_reference")
            for path in attachments
        ),
        metadata={"builder": "dt_builder_research", "workflow": "app_server_first"},
    )


def _evidence_pack(
    *,
    lineage_id: str,
    request_pack: RequestPack,
) -> EvidencePack:
    items = [
        {
            "kind": item.kind,
            "path": item.path,
            "exists": item.exists,
            "notes": item.notes,
        }
        for item in request_pack.attachment_inventory
    ]
    return EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage_id,
        revision=1,
        extracted_items=tuple(items),
        warnings=tuple(),
        unresolved_gaps=tuple(request_pack.unresolved_gaps),
        metadata={
            "builder": "dt_builder_research",
            "evidence_summary": list(request_pack.evidence_summary),
            "evaluation_signals": list(request_pack.evaluation_signals),
        },
    )


def _design_brief_from_skeleton_draft(
    *,
    draft: SkeletonDraft,
    request_pack: RequestPack,
    lineage_id: str,
    revision: int = 1,
    selected_skills: Sequence[str] = (),
    selected_seeds: Sequence[str] = (),
) -> DesignBrief:
    parameter_bounds = {
        item.parameter_key: item.to_bound_pair() for item in draft.parameter_intents
    }
    objective_weights = {
        spec.name: float(spec.weight) for spec in draft.objective_specs
    } or {"blocksim_fit_error": 1.0}
    scoring_intent = {
        "objectives": {
            spec.name: spec.to_scoring_record() for spec in draft.objective_specs
        },
        "derived_metrics": [dict(item) for item in draft.derived_metrics],
        "constraints": [item.to_dict() for item in draft.constraints],
        "acceptance_rules": dict(draft.acceptance_rules),
        # The outer candidate loop owns structural search in this prototype.
        "redesign_policy": {
            "enabled": False,
            "notes": "disabled_in_dt_builder_research",
        },
        "targets": {
            "requested_outcomes": list(request_pack.requested_outcomes),
            "evaluation_signals": list(request_pack.evaluation_signals),
        },
        "parameter_priors": dict(draft.parameter_priors),
        "primary_progress_metric": str(draft.primary_progress_metric),
    }
    payload = {
        "artifact_kind": "design_brief",
        "lineage_id": lineage_id,
        "revision": revision,
        "summary": draft.summary or request_pack.normalized_problem,
        "chain_profile": draft.chain_profile,
        "requested_capabilities": list(draft.requested_capabilities),
        "enabled_modules": list(draft.enabled_modules),
        "component_overrides": {},
        "parameter_bounds": {
            key: [float(bounds[0]), float(bounds[1])]
            for key, bounds in parameter_bounds.items()
        },
        "discrete_choices": [item.to_dict() for item in draft.discrete_choices],
        "objectives": objective_weights,
        "constraints": [item.to_dict() for item in draft.constraints],
        "interaction_template": None,
        "assumptions": list(
            dict.fromkeys([*request_pack.assumptions, *draft.assumptions])
        ),
        "unresolved_gaps": list(
            dict.fromkeys([*request_pack.unresolved_gaps, *draft.unresolved_gaps])
        ),
        "evidence_confidence": float(draft.evidence_confidence),
        "component_intents": [dict(item) for item in draft.component_intents],
        "scoring_intent": scoring_intent,
        "metadata": {
            **dict(draft.metadata),
            "builder": "dt_builder_research",
            "workflow": "app_server_first",
            "request_pack": request_pack.to_dict(),
            "selected_skills": list(selected_skills),
            "selected_seeds": list(selected_seeds),
            "component_selections": [dict(item) for item in draft.component_selections],
            "skeleton_rationale": draft.rationale,
        },
    }
    return DesignBrief.from_dict(payload)


def _compiled_skeleton_payload(
    *,
    skeleton_contract: Any,
    evaluation_contract: Any,
    compiled_artifacts: Any,
) -> dict[str, Any]:
    compiled_package = compiled_artifacts.compiled_package
    capability_contract = dict(compiled_package.metadata or {}).get(
        "runtime_capability_contract",
        dict(compiled_artifacts.compile_report).get("runtime_capability_contract", {}),
    )
    return {
        "skeleton_id": str(getattr(skeleton_contract, "skeleton_id", "")),
        "chain_profile": str(getattr(skeleton_contract, "chain_profile", "")),
        "enabled_modules": list(
            getattr(skeleton_contract, "enabled_modules", []) or []
        ),
        "parameter_bounds": dict(
            getattr(skeleton_contract, "parameter_bounds", {}) or {}
        ),
        "discrete_choices": list(
            getattr(skeleton_contract, "discrete_choices", []) or []
        ),
        "objectives": dict(getattr(skeleton_contract, "objectives", {}) or {}),
        "constraints": list(getattr(skeleton_contract, "constraints", []) or []),
        "warnings": list(getattr(skeleton_contract, "warnings", []) or []),
        "evaluation_contract": evaluation_contract.to_dict(),
        "runtime_capability_contract": dict(capability_contract or {}),
        "compile_report": dict(compiled_artifacts.compile_report),
        "compiled_package_hash": compiled_package.to_dict().get("content_hash", ""),
    }


def _compiled_skeleton_artifact(payload: Mapping[str, Any]) -> CompiledSkeletonArtifact:
    parameter_bounds = dict(payload.get("parameter_bounds", {}) or {})
    discrete_choices = list(payload.get("discrete_choices", []) or [])
    evaluation_contract = dict(payload.get("evaluation_contract", {}) or {})
    return CompiledSkeletonArtifact(
        skeleton_id=str(payload.get("skeleton_id", "")),
        chain_profile=str(payload.get("chain_profile", "")),
        compiled_package_hash=str(payload.get("compiled_package_hash", "")),
        parameter_keys=tuple(sorted(str(key) for key in parameter_bounds.keys())),
        discrete_choice_keys=tuple(
            sorted(
                str(item.get("parameter", item.get("key", "")))
                for item in discrete_choices
                if isinstance(item, Mapping)
            )
        ),
        primary_progress_metric=str(
            evaluation_contract.get("primary_progress_metric", "blocksim_fit_error")
        ),
        payload=dict(payload),
    )


def _normalized_error_text(exc: Exception | str) -> str:
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    if not lines:
        return str(exc)
    return lines[0]


def _candidate_stage2_seed(*, seed: int, candidate_index: int) -> int:
    return int(seed) + max(0, int(candidate_index) - 1)


def _compact_metric_snapshot(
    metric_values: Mapping[str, Any],
    derived_metrics: Mapping[str, Any],
    *,
    limit: int = 6,
) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for source in (metric_values, derived_metrics):
        for key, value in dict(source).items():
            if len(snapshot) >= limit:
                return snapshot
            if isinstance(value, (int, float, str, bool)):
                snapshot[str(key)] = value
    return snapshot


def _score_summary_from_stage2(
    *,
    compiled_package: Any,
    stage2: Any,
) -> tuple[dict[str, Any], Stage2ScoreSummary]:
    score_report = build_score_report(
        compiled_package=compiled_package,
        best_record=stage2.best_record,
        summary=stage2.summary,
    )
    primary_direction = str(
        stage2.summary.get("primary_progress_direction", "min") or "min"
    )
    summary = Stage2ScoreSummary(
        primary_progress_metric=str(
            score_report.get("primary_progress_metric", "blocksim_fit_error")
        ),
        primary_progress_direction=primary_direction,
        primary_progress_value=(
            float(score_report["primary_progress_value"])
            if isinstance(score_report.get("primary_progress_value"), (int, float))
            else None
        ),
        acceptance_passed=bool(score_report.get("accepted", False)),
        constraint_ratio=(
            float(score_report["constraint_ratio"])
            if isinstance(score_report.get("constraint_ratio"), (int, float))
            else None
        ),
        best_iteration_index=(
            int(score_report["best_iteration_index"])
            if isinstance(score_report.get("best_iteration_index"), int)
            else None
        ),
        metric_values=dict(score_report.get("objective_values", {}) or {}),
        derived_metrics=dict(score_report.get("derived_metrics", {}) or {}),
        acceptance_details=dict(score_report.get("acceptance_details", {}) or {}),
    )
    return score_report, summary


def _feedback_from_compile_failure(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    skills: Sequence[SkillDefinition],
    compile_error: str,
) -> CandidateFeedbackSummary:
    return CandidateFeedbackSummary(
        candidate_index=int(candidate_index),
        outcome="compile_failed",
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in skills),
        compile_status="compile_failed",
        compile_error=_normalized_error_text(compile_error),
        notes=(
            "Use the compile error and prior feedback to propose a structurally different skeleton.",
        ),
    )


def _feedback_from_stage2(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    skills: Sequence[SkillDefinition],
    compile_status: str,
    score_summary: Stage2ScoreSummary,
) -> CandidateFeedbackSummary:
    notes = []
    if score_summary.acceptance_passed:
        notes.append(
            "This candidate passed acceptance; preserve the strong structural choices."
        )
    else:
        notes.append(
            "This candidate compiled but did not pass acceptance; change structure, objectives, or tunable surface."
        )
    return CandidateFeedbackSummary(
        candidate_index=int(candidate_index),
        outcome="stage2_evaluated",
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in skills),
        compile_status=str(compile_status),
        acceptance_passed=bool(score_summary.acceptance_passed),
        primary_progress_metric=score_summary.primary_progress_metric,
        primary_progress_direction=score_summary.primary_progress_direction,
        primary_progress_value=score_summary.primary_progress_value,
        constraint_ratio=score_summary.constraint_ratio,
        metric_snapshot=_compact_metric_snapshot(
            score_summary.metric_values,
            score_summary.derived_metrics,
        ),
        notes=tuple(notes),
    )


def _feedback_from_stage2_failure(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    skills: Sequence[SkillDefinition],
    stage2_error: str,
) -> CandidateFeedbackSummary:
    return CandidateFeedbackSummary(
        candidate_index=int(candidate_index),
        outcome="stage2_failed",
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in skills),
        compile_status="ok",
        metric_snapshot={},
        notes=(
            "Stage 2 failed for this candidate; propose a structurally safer evaluation surface in the next candidate.",
            _normalized_error_text(stage2_error),
        ),
    )


def _candidate_rank_key(
    record: SkeletonCandidateRecord,
) -> tuple[int, float, float, int]:
    if record.score_summary is None:
        return (0, float("-inf"), float("-inf"), -int(record.candidate_index))
    score = record.score_summary
    raw_value = score.primary_progress_value
    normalized_value = float("-inf")
    if isinstance(raw_value, (int, float)):
        normalized_value = float(raw_value)
        if str(score.primary_progress_direction).lower() == "min":
            normalized_value = -normalized_value
    constraint_ratio = (
        float(score.constraint_ratio)
        if isinstance(score.constraint_ratio, (int, float))
        else float("-inf")
    )
    return (
        1 if bool(score.acceptance_passed) else 0,
        normalized_value,
        constraint_ratio,
        -int(record.candidate_index),
    )


def _select_best_candidate(
    records: Sequence[SkeletonCandidateRecord],
) -> SkeletonCandidateRecord | None:
    eligible = [record for record in records if record.score_summary is not None]
    if not eligible:
        return None
    return max(eligible, key=_candidate_rank_key)


def _compile_package_from_skeleton_draft(
    *,
    request_text: str,
    attachments: Sequence[str],
    request_pack: RequestPack,
    skeleton_draft: SkeletonDraft,
    selected_skills: Sequence[str],
    selected_seeds: Sequence[str] = (),
    enable_custom_runtime: bool = False,
    worker_client: WorkerClient | None = None,
    worker_name: str = "codex_app_server",
    verifier_client: WorkerClient | None = None,
    verifier_name: str = "codex_app_server",
    cwd: str | None = None,
) -> dict[str, Any]:
    lineage_id = _lineage_id(request_text, attachments)
    request_envelope = _request_envelope(
        lineage_id=lineage_id,
        request_text=request_text,
        attachments=attachments,
    )
    evidence_pack = _evidence_pack(lineage_id=lineage_id, request_pack=request_pack)
    design_brief = _design_brief_from_skeleton_draft(
        draft=skeleton_draft,
        request_pack=request_pack,
        lineage_id=lineage_id,
        selected_skills=selected_skills,
        selected_seeds=selected_seeds,
    )
    problem_formulation = problem_formulation_from_design_brief(
        design_brief,
        metadata={
            "builder": "dt_builder_research",
            "request_pack": request_pack.to_dict(),
            "verification_outcome": "not_run",
        },
    )
    evaluation_contract = evaluation_contract_from_design_brief(
        design_brief,
        compatibility_lane=False,
        metadata={
            "builder": "dt_builder_research",
            "request_pack": request_pack.to_dict(),
        },
    )
    skeleton_contract = skeleton_contract_from_design_brief(design_brief)
    package_requirements = {
        "request_native": True,
        "agent_mode": "research_app_server",
        "orchestrator_worker": "codex_app_server",
        "runtime_codegen": (
            "package_scoped" if bool(enable_custom_runtime) else "disabled"
        ),
        "selected_skills": list(selected_skills),
    }
    provisional_package = authored_package_from_request_intake(
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        design_brief=design_brief,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        skeleton_contract=skeleton_contract,
        custom_components=tuple(),
        requirements=package_requirements,
    )
    custom_components = tuple()
    if bool(enable_custom_runtime) and design_brief.component_intents:
        if worker_client is None or verifier_client is None:
            raise RuntimeError("custom_runtime_worker_client_missing")
        resolved_cwd = str(Path(cwd or Path.cwd()).resolve())
        custom_components = synthesize_custom_components(
            design_brief=design_brief,
            worker_client=worker_client,
            worker_name=str(worker_name),
            bundle_paths=tuple(),
            bundle_manifest_path=None,
            verifier_client=verifier_client,
            verifier_name=str(verifier_name),
            verifier_bundle_paths=tuple(),
            verifier_bundle_manifest_path=None,
            worker_cwd=resolved_cwd,
            verifier_cwd=resolved_cwd,
            runtime_capability_contract=provisional_package.runtime_capability_contract,
            benchmark_metadata={
                "builder": "dt_builder_research",
                "enable_custom_runtime": True,
                "selected_skills": list(selected_skills),
                "selected_seeds": list(selected_seeds),
            },
        )
    authored_package = (
        authored_package_from_request_intake(
            request_envelope=request_envelope,
            evidence_pack=evidence_pack,
            design_brief=design_brief,
            problem_formulation=problem_formulation,
            evaluation_contract=evaluation_contract,
            skeleton_contract=skeleton_contract,
            custom_components=tuple(custom_components),
            requirements=package_requirements,
        )
        if custom_components
        else provisional_package
    )
    compiled_artifacts = compile_skeleton_package(authored_package)
    compiled_skeleton = _compiled_skeleton_payload(
        skeleton_contract=skeleton_contract,
        evaluation_contract=evaluation_contract,
        compiled_artifacts=compiled_artifacts,
    )
    return {
        "lineage_id": lineage_id,
        "request_envelope": request_envelope,
        "evidence_pack": evidence_pack,
        "design_brief": design_brief,
        "problem_formulation": problem_formulation,
        "evaluation_contract": evaluation_contract,
        "skeleton_contract": skeleton_contract,
        "authored_package": authored_package,
        "custom_components": tuple(custom_components),
        "compiled_artifacts": compiled_artifacts,
        "compiled_skeleton": compiled_skeleton,
    }


def _candidate_skills_v2(
    *,
    registry: SkillRegistry,
    base_skills: Sequence[SkillDefinition],
    seed_templates: Sequence[SeedTemplate],
) -> tuple[SkillDefinition, ...]:
    ordered: list[SkillDefinition] = list(base_skills)
    seen = {skill.name for skill in ordered}
    for seed in seed_templates:
        for skill_name in seed.recommended_skill_names:
            skill = registry.get(skill_name)
            if skill is not None and skill.name not in seen:
                ordered.append(skill)
                seen.add(skill.name)
    return tuple(ordered)


def _copy_file_v2(source: str | Path, destination: str | Path) -> Path:
    src = Path(source).resolve()
    dst = Path(destination).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def _mirror_candidate_to_root_v2(
    *,
    ledger: RunLedger,
    winner: SkeletonCandidateRecord,
) -> dict[str, Path]:
    if winner.skeleton_draft_path is None:
        raise RuntimeError("winner_missing_skeleton_draft")
    required_paths = {
        "skeleton_draft": winner.skeleton_draft_path,
        "design_brief": winner.design_brief_path,
        "authored_package": winner.authored_package_path,
        "compiled_package": winner.compiled_package_path,
        "compiled_skeleton": winner.compiled_skeleton_path,
        "compile_report": winner.compile_report_path,
        "optimization_summary": winner.optimization_summary_path,
        "score_report": winner.score_report_path,
        "best_configuration": winner.best_configuration_path,
        "best_simulation": winner.best_simulation_path,
    }
    for key, value in required_paths.items():
        if value is None:
            raise RuntimeError(f"winner_missing_artifact:{key}")
    return {
        "skeleton_draft": _copy_file_v2(
            required_paths["skeleton_draft"], ledger.package_dir / "skeleton_draft.json"
        ),
        "design_brief": _copy_file_v2(
            required_paths["design_brief"], ledger.package_dir / "design_brief.json"
        ),
        "authored_package": _copy_file_v2(
            required_paths["authored_package"],
            ledger.package_dir / "authored_package.json",
        ),
        "compiled_package": _copy_file_v2(
            required_paths["compiled_package"],
            ledger.package_dir / "compiled_package.json",
        ),
        "compiled_skeleton": _copy_file_v2(
            required_paths["compiled_skeleton"],
            ledger.package_dir / "compiled_skeleton.json",
        ),
        "compile_report": _copy_file_v2(
            required_paths["compile_report"], ledger.package_dir / "compile_report.json"
        ),
        "optimization_summary": _copy_file_v2(
            required_paths["optimization_summary"],
            ledger.optimize_dir / "stage2_summary.json",
        ),
        "score_report": _copy_file_v2(
            required_paths["score_report"], ledger.optimize_dir / "score_report.json"
        ),
        "best_configuration": _copy_file_v2(
            required_paths["best_configuration"],
            ledger.optimize_dir / "best_configuration.json",
        ),
        "best_simulation": _copy_file_v2(
            required_paths["best_simulation"],
            ledger.optimize_dir / "best_simulation.json",
        ),
    }


def _write_request_turn_v2(
    *,
    ledger: RunLedger,
    prompt_pack: PromptPack,
    turn_result: Any,
) -> None:
    request_prompts_dir = ledger.request_dir / "prompts"
    request_worker_dir = ledger.request_dir / "worker"
    request_prompts_dir.mkdir(parents=True, exist_ok=True)
    request_worker_dir.mkdir(parents=True, exist_ok=True)
    ledger.write_json(request_prompts_dir / "request_pack.json", prompt_pack.to_dict())
    ledger.write_text(request_prompts_dir / "request_pack.md", prompt_pack.prompt_text)
    ledger.write_json(request_worker_dir / "request_pack.json", turn_result.to_dict())
    ledger.write_text(request_worker_dir / "request_pack.txt", turn_result.final_text)


def _build_candidate_v2(
    *,
    candidate_index: int,
    request_text: str,
    attachments: Sequence[str],
    request_pack: RequestPack,
    request_pack_path: Path,
    base_design_skills: Sequence[SkillDefinition],
    seed_templates: Sequence[SeedTemplate],
    feedback_history: Sequence[CandidateFeedbackSummary],
    active_agent: AgentSession,
    thread_id: str,
    prompt_manager: PromptManager,
    catalog: ReferenceCatalog,
    registry: SkillRegistry,
    ledger: CandidateLedger,
    root: Path,
    repair_attempts: int,
    stage2_max_iterations: int,
    stage2_seed: int,
    enable_custom_runtime: bool,
    worker_client: WorkerClient | None,
    worker_name: str,
    verifier_client: WorkerClient | None,
    verifier_name: str,
) -> SkeletonCandidateRecord:
    selected_skills = _candidate_skills_v2(
        registry=registry,
        base_skills=base_design_skills,
        seed_templates=seed_templates,
    )
    attempts: list[CompileAttemptRecord] = []
    prior_draft: SkeletonDraft | None = None
    final_compile: dict[str, Any] | None = None
    skeleton_draft_path: Path | None = None
    design_brief_path: Path | None = None
    authored_package_path: Path | None = None
    compiled_package_path: Path | None = None
    compiled_skeleton_path: Path | None = None
    compile_report_path: Path | None = None

    for attempt_index in range(1, max(1, int(repair_attempts)) + 2):
        attempt_dir = ledger.attempt_dir(attempt_index)
        compile_error = attempts[-1].compile_error if attempts else None
        design_prompt = prompt_manager.build_skeleton_draft_prompt(
            request_pack=request_pack,
            attachments=attachments,
            skills=selected_skills,
            reference_summary=catalog.render_summary(),
            candidate_index=candidate_index,
            seed_templates=seed_templates,
            feedback_history=feedback_history,
            compile_error=compile_error,
            prior_draft=prior_draft.to_dict() if prior_draft is not None else None,
        )
        ledger.save_prompt(
            design_prompt, label=f"skeleton_draft_attempt_{attempt_index:02d}"
        )
        design_turn = active_agent.run_structured_turn(
            thread_id=thread_id,
            prompt_pack=design_prompt,
            skills=selected_skills,
            cwd=str(root),
        )
        ledger.save_turn_result(
            design_turn, label=f"skeleton_draft_attempt_{attempt_index:02d}"
        )
        current_draft = _normalize_skeleton_draft(
            design_turn.payload,
            request_pack=request_pack,
        )
        prior_draft = current_draft
        skeleton_draft_path = _json_dump(
            attempt_dir / "skeleton_draft.json", current_draft.to_dict()
        )
        try:
            final_compile = _compile_package_from_skeleton_draft(
                request_text=request_text,
                attachments=attachments,
                request_pack=request_pack,
                skeleton_draft=current_draft,
                selected_skills=[item.name for item in selected_skills],
                selected_seeds=[seed.name for seed in seed_templates],
                enable_custom_runtime=enable_custom_runtime,
                worker_client=worker_client,
                worker_name=worker_name,
                verifier_client=verifier_client,
                verifier_name=verifier_name,
                cwd=str(root),
            )
        except Exception as exc:
            error_text = str(exc)
            _json_dump(attempt_dir / "compile_error.json", {"message": error_text})
            attempts.append(
                CompileAttemptRecord(
                    attempt_index=attempt_index,
                    status="compile_failed",
                    compile_error=error_text,
                    request_pack_path=str(request_pack_path),
                    skeleton_draft_path=str(skeleton_draft_path),
                    metadata={"turn_id": design_turn.turn_id},
                )
            )
            if attempt_index > int(repair_attempts):
                feedback_summary = _feedback_from_compile_failure(
                    candidate_index=candidate_index,
                    seed_templates=seed_templates,
                    skills=selected_skills,
                    compile_error=error_text,
                )
                ledger.write_json("feedback/summary.json", feedback_summary.to_dict())
                record = SkeletonCandidateRecord(
                    candidate_index=candidate_index,
                    candidate_dir=str(ledger.root),
                    status="compile_failed",
                    stage2_seed=int(stage2_seed),
                    seed_names=tuple(seed.name for seed in seed_templates),
                    skill_names=tuple(skill.name for skill in selected_skills),
                    compile_attempts=tuple(attempts),
                    request_pack_path=str(request_pack_path),
                    skeleton_draft_path=(
                        str(skeleton_draft_path) if skeleton_draft_path else None
                    ),
                    feedback_summary=feedback_summary,
                    metadata={
                        "final_compile_error": _normalized_error_text(error_text),
                        "enable_custom_runtime": bool(enable_custom_runtime),
                    },
                )
                ledger.write_json("candidate.json", record.to_dict())
                return record
            continue

        design_brief_path = _json_dump(
            ledger.package_dir / "design_brief.json",
            final_compile["design_brief"].to_dict(),
        )
        _json_dump(
            ledger.package_dir / "problem_formulation.json",
            final_compile["problem_formulation"].to_dict(),
        )
        _json_dump(
            ledger.package_dir / "evaluation_contract.json",
            final_compile["evaluation_contract"].to_dict(),
        )
        authored_package_path = _json_dump(
            ledger.package_dir / "authored_package.json",
            final_compile["authored_package"].to_dict(),
        )
        compiled_package_path = _json_dump(
            ledger.package_dir / "compiled_package.json",
            final_compile["compiled_artifacts"].compiled_package.to_dict(),
        )
        compile_report_path = _json_dump(
            ledger.package_dir / "compile_report.json",
            final_compile["compiled_artifacts"].compile_report,
        )
        compiled_skeleton_path = _json_dump(
            ledger.package_dir / "compiled_skeleton.json",
            final_compile["compiled_skeleton"],
        )
        _json_dump(
            ledger.package_dir / "request_envelope.json",
            final_compile["request_envelope"].to_dict(),
        )
        _json_dump(
            ledger.package_dir / "evidence_pack.json",
            final_compile["evidence_pack"].to_dict(),
        )
        attempts.append(
            CompileAttemptRecord(
                attempt_index=attempt_index,
                status="ok",
                request_pack_path=str(request_pack_path),
                skeleton_draft_path=str(skeleton_draft_path),
                design_brief_path=str(design_brief_path),
                compiled_skeleton_path=str(compiled_skeleton_path),
                compile_report_path=str(compile_report_path),
                metadata={"turn_id": design_turn.turn_id},
            )
        )
        break

    if (
        final_compile is None
        or skeleton_draft_path is None
        or design_brief_path is None
        or authored_package_path is None
        or compiled_package_path is None
        or compiled_skeleton_path is None
        or compile_report_path is None
    ):
        raise RuntimeError("candidate_compile_state_incomplete")

    try:
        stage2 = run_stage2_package_pipeline(
            authored_package=final_compile["authored_package"],
            compiled_package=final_compile["compiled_artifacts"].compiled_package,
            max_iterations=int(stage2_max_iterations),
            seed=int(stage2_seed),
            redesign_worker=None,
            redesign_context={
                "builder": "dt_builder_research",
                "candidate_index": candidate_index,
            },
            extra_requirements={
                "enable_structural_feedback_loop": False,
                "structural_feedback_use_llm": False,
                "force_structural_redesign": False,
            },
        )
    except Exception as exc:
        stage2_error_path = _json_dump(
            ledger.optimize_dir / "stage2_error.json",
            {"message": str(exc)},
        )
        feedback_summary = _feedback_from_stage2_failure(
            candidate_index=candidate_index,
            seed_templates=seed_templates,
            skills=selected_skills,
            stage2_error=str(exc),
        )
        ledger.write_json("feedback/summary.json", feedback_summary.to_dict())
        record = SkeletonCandidateRecord(
            candidate_index=candidate_index,
            candidate_dir=str(ledger.root),
            status="stage2_failed",
            stage2_seed=int(stage2_seed),
            seed_names=tuple(seed.name for seed in seed_templates),
            skill_names=tuple(skill.name for skill in selected_skills),
            compile_attempts=tuple(attempts),
            request_pack_path=str(request_pack_path),
            skeleton_draft_path=str(skeleton_draft_path),
            design_brief_path=str(design_brief_path),
            authored_package_path=str(authored_package_path),
            compiled_package_path=str(compiled_package_path),
            compiled_skeleton_path=str(compiled_skeleton_path),
            compile_report_path=str(compile_report_path),
            compiled_skeleton=_compiled_skeleton_artifact(
                final_compile["compiled_skeleton"]
            ),
            feedback_summary=feedback_summary,
            metadata={
                "selected_seed_names": [seed.name for seed in seed_templates],
                "selected_skill_names": [skill.name for skill in selected_skills],
                "stage2_error_path": str(stage2_error_path),
                "final_stage2_error": _normalized_error_text(exc),
                "enable_custom_runtime": bool(enable_custom_runtime),
                "custom_component_count": len(
                    final_compile.get("custom_components", ())
                ),
                "custom_component_names": [
                    str(getattr(item, "name", ""))
                    for item in final_compile.get("custom_components", ())
                    if str(getattr(item, "name", "")).strip()
                ],
            },
        )
        ledger.write_json("candidate.json", record.to_dict())
        return record
    optimization_summary_path = _json_dump(
        ledger.optimize_dir / "stage2_summary.json", dict(stage2.summary)
    )
    best_configuration_path = _json_dump(
        ledger.optimize_dir / "best_configuration.json",
        dict(stage2.summary.get("best_configuration") or {}),
    )
    best_simulation_path = _json_dump(
        ledger.optimize_dir / "best_simulation.json",
        dict(stage2.best_simulation or {}),
    )
    score_report_payload, score_summary = _score_summary_from_stage2(
        compiled_package=stage2.final_compiled_package,
        stage2=stage2,
    )
    score_report_path = _json_dump(
        ledger.optimize_dir / "score_report.json", score_report_payload
    )
    feedback_summary = _feedback_from_stage2(
        candidate_index=candidate_index,
        seed_templates=seed_templates,
        skills=selected_skills,
        compile_status="ok",
        score_summary=score_summary,
    )
    ledger.write_json("feedback/summary.json", feedback_summary.to_dict())

    record = SkeletonCandidateRecord(
        candidate_index=candidate_index,
        candidate_dir=str(ledger.root),
        status="evaluated",
        stage2_seed=int(stage2_seed),
        seed_names=tuple(seed.name for seed in seed_templates),
        skill_names=tuple(skill.name for skill in selected_skills),
        compile_attempts=tuple(attempts),
        request_pack_path=str(request_pack_path),
        skeleton_draft_path=str(skeleton_draft_path),
        design_brief_path=str(design_brief_path),
        authored_package_path=str(authored_package_path),
        compiled_package_path=str(compiled_package_path),
        compiled_skeleton_path=str(compiled_skeleton_path),
        compile_report_path=str(compile_report_path),
        optimization_summary_path=str(optimization_summary_path),
        score_report_path=str(score_report_path),
        best_configuration_path=str(best_configuration_path),
        best_simulation_path=str(best_simulation_path),
        compiled_skeleton=_compiled_skeleton_artifact(
            final_compile["compiled_skeleton"]
        ),
        score_summary=score_summary,
        feedback_summary=feedback_summary,
        metadata={
            "selected_seed_names": [seed.name for seed in seed_templates],
            "selected_skill_names": [skill.name for skill in selected_skills],
            "enable_custom_runtime": bool(enable_custom_runtime),
            "custom_component_count": len(final_compile.get("custom_components", ())),
            "custom_component_names": [
                str(getattr(item, "name", ""))
                for item in final_compile.get("custom_components", ())
                if str(getattr(item, "name", "")).strip()
            ],
        },
    )
    ledger.write_json("candidate.json", record.to_dict())
    return record


def run_build(
    *,
    request_text: str,
    attachments: Sequence[str] = (),
    output_dir: str | None = None,
    candidate_budget: int = 1,
    stage2_max_iterations: int = 1,
    seed: int = 0,
    repair_attempts: int = 1,
    skill_names: Sequence[str] | None = None,
    model: str = "gpt-5.4",
    auth_mode: str = "chatgpt",
    enable_custom_runtime: bool = False,
    agent: AgentSession | None = None,
) -> BuildResult:
    if int(candidate_budget) < 1:
        raise ValueError("candidate_budget_must_be_positive")
    if int(stage2_max_iterations) < 1:
        raise ValueError("stage2_max_iterations_must_be_positive")
    if int(repair_attempts) < 0:
        raise ValueError("repair_attempts_must_be_non_negative")

    root = project_root()
    prototype_root = root
    run_dir = _run_dir(output_dir)
    ledger = RunLedger(run_dir)
    registry = SkillRegistry(prototype_root / "app_bundle" / "skills")
    catalog = ReferenceCatalog(root)
    prompt_manager = PromptManager(registry)
    run_id = _run_id(request_text, attachments)
    thread_id = ""

    initial_manifest = RunManifest(
        run_id=run_id,
        run_dir=str(run_dir),
        created_at_utc=utc_now_iso(),
        status="running",
        model=str(model),
        enable_custom_runtime=bool(enable_custom_runtime),
        seed=int(seed),
        candidate_budget=int(candidate_budget),
        stage2_max_iterations=int(stage2_max_iterations),
        repair_attempts=int(repair_attempts),
        request_text=str(request_text),
        attachments=tuple(str(Path(item).resolve()) for item in attachments),
    )
    run_manifest_path = ledger.init_manifest(initial_manifest)
    ledger.write_json(
        ledger.request_dir / "input.json",
        {
            "request_text": str(request_text),
            "attachments": [str(Path(item).resolve()) for item in attachments],
        },
    )
    ledger.write_json(
        ledger.skills_dir / "registry.json",
        {"skills": [item.to_dict() for item in registry.list()]},
    )
    ledger.write_json(ledger.request_dir / "reference_catalog.json", catalog.to_dict())
    ledger.write_text(
        ledger.request_dir / "reference_catalog.md", catalog.render_summary()
    )

    owns_agent = agent is None
    active_agent = (
        agent
        if agent is not None
        else CodexAppServerAgent(
            AppServerConfig(
                model=model,
                runtime_root=str(prototype_root / ".runtime"),
                cwd=str(root),
                auth_mode=str(auth_mode),
            )
        )
    )
    writer_worker_client: AppServerWorkerClient | None = None
    verifier_worker_client: AppServerWorkerClient | None = None

    try:
        thread_id = active_agent.start_thread(
            cwd=str(root),
            developer_instructions=prompt_manager.developer_instructions,
        )
        ledger.update_manifest(thread_id=thread_id)
        ledger.set_stage_status("transport", "ok", thread_id=thread_id)

        discovered_skills = active_agent.list_available_skills(
            cwd=str(root),
            extra_skill_root=str(prototype_root / "app_bundle" / "skills"),
        )
        ledger.write_json(
            ledger.skills_dir / "discovered_by_app_server.json", discovered_skills
        )

        intake_skills = registry.select(
            explicit_names=skill_names,
            request_text=request_text,
            attachments=attachments,
        )
        ledger.update_manifest(selected_skills=[item.name for item in intake_skills])
        ledger.write_json(
            ledger.skills_dir / "selected_request_skills.json",
            {"skills": [item.to_dict() for item in intake_skills]},
        )

        request_prompt = prompt_manager.build_request_pack_prompt(
            request_text=request_text,
            attachments=attachments,
            skills=intake_skills,
            reference_summary=catalog.render_summary(),
        )
        ledger.set_stage_status("request_pack", "running")
        request_turn = active_agent.run_structured_turn(
            thread_id=thread_id,
            prompt_pack=request_prompt,
            skills=intake_skills,
            cwd=str(root),
        )
        _write_request_turn_v2(
            ledger=ledger, prompt_pack=request_prompt, turn_result=request_turn
        )
        request_pack = _normalize_request_pack(request_turn.payload, attachments)
        request_pack_path = ledger.write_json(
            ledger.request_dir / "request_pack.json", request_pack.to_dict()
        )
        ledger.set_stage_status(
            "request_pack",
            "ok",
            turn_id=request_turn.turn_id,
            skill_names=[item.name for item in intake_skills],
        )

        base_design_skills = registry.select(
            explicit_names=skill_names,
            request_text=request_text,
            attachments=attachments,
            chain_family_candidates=request_pack.chain_family_candidates,
        )
        ledger.write_json(
            ledger.skills_dir / "selected_design_skills.json",
            {"skills": [item.to_dict() for item in base_design_skills]},
        )
        if bool(enable_custom_runtime):
            writer_worker_client = AppServerWorkerClient(
                agent=active_agent,  # type: ignore[arg-type]
                developer_instructions=prompt_manager.component_authoring_instructions,
                default_cwd=str(root),
            )
            verifier_worker_client = AppServerWorkerClient(
                agent=active_agent,  # type: ignore[arg-type]
                developer_instructions=prompt_manager.component_verifier_instructions,
                default_cwd=str(root),
            )
        ledger.update_manifest(
            metadata={
                **dict(ledger._manifest.get("metadata", {}) or {}),
                "enable_custom_runtime": bool(enable_custom_runtime),
            }
        )

        feedback_history: list[CandidateFeedbackSummary] = []
        candidates: list[SkeletonCandidateRecord] = []
        for candidate_index in range(1, int(candidate_budget) + 1):
            seed_templates = catalog.bundle_for_candidate(
                request_pack,
                candidate_index=candidate_index,
            )
            candidate_ledger = ledger.candidate(candidate_index)
            ledger.set_stage_status(
                "candidate_search",
                "running",
                candidate_index=candidate_index,
                seed_names=[seed.name for seed in seed_templates],
            )
            record = _build_candidate_v2(
                candidate_index=candidate_index,
                request_text=request_text,
                attachments=attachments,
                request_pack=request_pack,
                request_pack_path=request_pack_path,
                base_design_skills=base_design_skills,
                seed_templates=seed_templates,
                feedback_history=tuple(feedback_history),
                active_agent=active_agent,
                thread_id=thread_id,
                prompt_manager=prompt_manager,
                catalog=catalog,
                registry=registry,
                ledger=candidate_ledger,
                root=root,
                repair_attempts=int(repair_attempts),
                stage2_max_iterations=int(stage2_max_iterations),
                stage2_seed=_candidate_stage2_seed(
                    seed=int(seed), candidate_index=candidate_index
                ),
                enable_custom_runtime=bool(enable_custom_runtime),
                worker_client=writer_worker_client,
                worker_name="codex_app_server",
                verifier_client=verifier_worker_client,
                verifier_name="codex_app_server",
            )
            candidates.append(record)
            if record.feedback_summary is not None:
                feedback_history.append(record.feedback_summary)
            ledger.set_candidates([item.to_summary_dict() for item in candidates])
            ledger.set_stage_status(
                "candidate_search",
                "ok",
                candidate_index=candidate_index,
                candidate_status=record.status,
            )

        winner = _select_best_candidate(candidates)
        if winner is None:
            raise RuntimeError("research_build_failed:no_compile_valid_candidates")

        summarized_candidates: list[dict[str, Any]] = []
        for record in candidates:
            summary = record.to_summary_dict()
            summary["selected"] = record.candidate_index == winner.candidate_index
            summarized_candidates.append(summary)
        ledger.set_candidates(summarized_candidates)
        ledger.update_manifest(
            best_candidate_index=winner.candidate_index,
            best_candidate_dir=winner.candidate_dir,
        )

        mirrored = _mirror_candidate_to_root_v2(ledger=ledger, winner=winner)
        deliverables = {
            "run_manifest": str(run_manifest_path),
            "request_pack": str(request_pack_path),
            "skeleton_draft": str(mirrored["skeleton_draft"]),
            "design_brief": str(mirrored["design_brief"]),
            "authored_package": str(mirrored["authored_package"]),
            "compiled_package": str(mirrored["compiled_package"]),
            "compiled_skeleton": str(mirrored["compiled_skeleton"]),
            "compile_report": str(mirrored["compile_report"]),
            "optimization_summary": str(mirrored["optimization_summary"]),
            "score_report": str(mirrored["score_report"]),
            "best_configuration": str(mirrored["best_configuration"]),
            "best_simulation": str(mirrored["best_simulation"]),
        }
        deliverables_manifest_path = ledger.save_deliverables_manifest(deliverables)
        ledger.set_deliverables(deliverables)
        ledger.update_manifest(status="completed")

        summary_path = ledger.write_json(
            "run_summary.json",
            {
                "run_dir": str(run_dir),
                "thread_id": thread_id,
                "seed": int(seed),
                "enable_custom_runtime": bool(enable_custom_runtime),
                "request_pack_path": str(request_pack_path),
                "best_candidate_index": winner.candidate_index,
                "best_candidate_dir": winner.candidate_dir,
                "candidate_summaries": summarized_candidates,
            },
        )

        compile_report = json.loads(
            Path(mirrored["compile_report"]).read_text(encoding="utf-8")
        )
        optimization_summary = json.loads(
            Path(mirrored["optimization_summary"]).read_text(encoding="utf-8")
        )
        return BuildResult(
            run_dir=str(run_dir),
            run_manifest_path=str(run_manifest_path),
            request_pack_path=str(request_pack_path),
            skeleton_draft_path=str(mirrored["skeleton_draft"]),
            design_brief_path=str(mirrored["design_brief"]),
            authored_package_path=str(mirrored["authored_package"]),
            compiled_package_path=str(mirrored["compiled_package"]),
            compiled_skeleton_path=str(mirrored["compiled_skeleton"]),
            compile_report_path=str(mirrored["compile_report"]),
            deliverables_manifest_path=str(deliverables_manifest_path),
            summary_path=str(summary_path),
            thread_id=thread_id,
            enable_custom_runtime=bool(enable_custom_runtime),
            best_candidate_index=winner.candidate_index,
            compile_report=compile_report,
            optimization_summary=optimization_summary,
            candidate_summaries=tuple(summarized_candidates),
        )
    except Exception:
        ledger.update_manifest(status="failed")
        raise
    finally:
        if owns_agent:
            active_agent.close()
