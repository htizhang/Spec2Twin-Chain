"""Typed contracts for the app-server-first DT research builder."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Mapping, Sequence

SUPPORTED_CHAIN_PROFILES = (
    "bitcoin",
    "bitcoin_reference",
    "evm_pos",
    "evm_pow",
    "solana",
    "tendermint",
)


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {
            item.name: _jsonable(getattr(value, item.name)) for item in fields(value)
        }
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return value


def _string_tuple(values: Sequence[Any] | None) -> tuple[str, ...]:
    return tuple(str(item) for item in values or ())


@dataclass(frozen=True)
class AttachmentDescriptor:
    path: str
    kind: str = "attachment"
    exists: bool = True
    notes: str = ""


@dataclass(frozen=True)
class RequestPack:
    normalized_problem: str
    evidence_summary: tuple[str, ...] = field(default_factory=tuple)
    chain_family_candidates: tuple[str, ...] = field(default_factory=tuple)
    requested_outcomes: tuple[str, ...] = field(default_factory=tuple)
    evaluation_signals: tuple[str, ...] = field(default_factory=tuple)
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    unresolved_gaps: tuple[str, ...] = field(default_factory=tuple)
    attachment_inventory: tuple[AttachmentDescriptor, ...] = field(
        default_factory=tuple
    )
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RequestPack":
        inventory = []
        for item in payload.get("attachment_inventory", []) or []:
            if not isinstance(item, Mapping):
                continue
            inventory.append(
                AttachmentDescriptor(
                    path=str(item.get("path", "")),
                    kind=str(item.get("kind", "attachment") or "attachment"),
                    exists=bool(item.get("exists", True)),
                    notes=str(item.get("notes", "")),
                )
            )
        return cls(
            normalized_problem=str(payload.get("normalized_problem", "")),
            evidence_summary=_string_tuple(payload.get("evidence_summary")),
            chain_family_candidates=_string_tuple(
                payload.get("chain_family_candidates")
            ),
            requested_outcomes=_string_tuple(payload.get("requested_outcomes")),
            evaluation_signals=_string_tuple(payload.get("evaluation_signals")),
            assumptions=_string_tuple(payload.get("assumptions")),
            unresolved_gaps=_string_tuple(payload.get("unresolved_gaps")),
            attachment_inventory=tuple(inventory),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class ParameterIntent:
    parameter_key: str
    lower_bound: float
    upper_bound: float
    rationale: str = ""
    units: str = ""
    default_value: float | None = None

    def to_bound_pair(self) -> tuple[float, float]:
        return (float(self.lower_bound), float(self.upper_bound))


@dataclass(frozen=True)
class DiscreteChoiceSpec:
    key: str
    options: tuple[Any, ...]
    default: Any | None = None
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "key": self.key,
            "options": _jsonable(self.options),
            "rationale": self.rationale,
        }
        if self.default is not None:
            payload["default"] = _jsonable(self.default)
        return payload


@dataclass(frozen=True)
class ObjectiveSpec:
    name: str
    direction: str
    weight: float
    metric: str | None = None
    expression: str | None = None
    target: str | None = None
    fallback_value: float | None = None
    rationale: str = ""

    def to_scoring_record(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "direction": self.direction,
            "weight": float(self.weight),
        }
        if self.metric:
            payload["metric"] = self.metric
        if self.expression:
            payload["expression"] = self.expression
        if self.target:
            payload["target"] = self.target
        if self.fallback_value is not None:
            payload["fallback_value"] = float(self.fallback_value)
        if self.rationale:
            payload["rationale"] = self.rationale
        return payload


@dataclass(frozen=True)
class ConstraintSpec:
    name: str
    operator: str
    threshold: float
    metric: str | None = None
    expression: str | None = None
    severity: str = "hard"
    skip_on_error: bool = False
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "operator": self.operator,
            "threshold": float(self.threshold),
            "severity": self.severity,
            "skip_on_error": bool(self.skip_on_error),
        }
        if self.metric:
            payload["metric"] = self.metric
        if self.expression:
            payload["expression"] = self.expression
        if self.rationale:
            payload["rationale"] = self.rationale
        return payload


@dataclass(frozen=True)
class SkeletonDraft:
    summary: str
    chain_profile: str
    rationale: str = ""
    chain_family_hypothesis: str = ""
    requested_capabilities: tuple[str, ...] = field(default_factory=tuple)
    enabled_modules: tuple[str, ...] = field(default_factory=tuple)
    component_selections: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    parameter_intents: tuple[ParameterIntent, ...] = field(default_factory=tuple)
    discrete_choices: tuple[DiscreteChoiceSpec, ...] = field(default_factory=tuple)
    objective_specs: tuple[ObjectiveSpec, ...] = field(default_factory=tuple)
    constraints: tuple[ConstraintSpec, ...] = field(default_factory=tuple)
    derived_metrics: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    acceptance_rules: dict[str, Any] = field(default_factory=dict)
    redesign_policy: dict[str, Any] = field(default_factory=dict)
    parameter_priors: dict[str, Any] = field(default_factory=dict)
    primary_progress_metric: str = "blocksim_fit_error"
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    unresolved_gaps: tuple[str, ...] = field(default_factory=tuple)
    component_intents: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    evidence_confidence: float = 0.7
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "SkeletonDraft":
        parameter_intents = []
        for item in payload.get("parameter_intents", []) or []:
            if not isinstance(item, Mapping):
                continue
            parameter_intents.append(
                ParameterIntent(
                    parameter_key=str(item.get("parameter_key", "")),
                    lower_bound=float(item.get("lower_bound", 0.0)),
                    upper_bound=float(item.get("upper_bound", 0.0)),
                    rationale=str(item.get("rationale", "")),
                    units=str(item.get("units", "")),
                    default_value=(
                        float(item["default_value"])
                        if item.get("default_value") is not None
                        else None
                    ),
                )
            )
        discrete_choices = []
        for item in payload.get("discrete_choices", []) or []:
            if not isinstance(item, Mapping):
                continue
            discrete_choices.append(
                DiscreteChoiceSpec(
                    key=str(item.get("key", "")),
                    options=tuple(item.get("options", []) or ()),
                    default=item.get("default"),
                    rationale=str(item.get("rationale", "")),
                )
            )
        objective_specs = []
        for item in payload.get("objective_specs", []) or []:
            if not isinstance(item, Mapping):
                continue
            objective_specs.append(
                ObjectiveSpec(
                    name=str(item.get("name", "")),
                    direction=str(item.get("direction", "min") or "min"),
                    weight=float(item.get("weight", 1.0) or 1.0),
                    metric=(
                        str(item.get("metric"))
                        if item.get("metric") is not None
                        else None
                    ),
                    expression=(
                        str(item.get("expression"))
                        if item.get("expression") is not None
                        else None
                    ),
                    target=(
                        str(item.get("target"))
                        if item.get("target") is not None
                        else None
                    ),
                    fallback_value=(
                        float(item["fallback_value"])
                        if item.get("fallback_value") is not None
                        else None
                    ),
                    rationale=str(item.get("rationale", "")),
                )
            )
        constraints = []
        for item in payload.get("constraints", []) or []:
            if not isinstance(item, Mapping):
                continue
            constraints.append(
                ConstraintSpec(
                    name=str(item.get("name", "")),
                    operator=str(item.get("operator", "<=") or "<="),
                    threshold=float(item.get("threshold", 0.0)),
                    metric=(
                        str(item.get("metric"))
                        if item.get("metric") is not None
                        else None
                    ),
                    expression=(
                        str(item.get("expression"))
                        if item.get("expression") is not None
                        else None
                    ),
                    severity=str(item.get("severity", "hard") or "hard"),
                    skip_on_error=bool(item.get("skip_on_error", False)),
                    rationale=str(item.get("rationale", "")),
                )
            )
        return cls(
            summary=str(payload.get("summary", "")),
            chain_profile=str(payload.get("chain_profile", "")),
            rationale=str(payload.get("rationale", "")),
            chain_family_hypothesis=str(payload.get("chain_family_hypothesis", "")),
            requested_capabilities=_string_tuple(payload.get("requested_capabilities")),
            enabled_modules=_string_tuple(payload.get("enabled_modules")),
            component_selections=tuple(
                dict(item)
                for item in payload.get("component_selections", []) or []
                if isinstance(item, Mapping)
            ),
            parameter_intents=tuple(parameter_intents),
            discrete_choices=tuple(discrete_choices),
            objective_specs=tuple(objective_specs),
            constraints=tuple(constraints),
            derived_metrics=tuple(
                dict(item)
                for item in payload.get("derived_metrics", []) or []
                if isinstance(item, Mapping)
            ),
            acceptance_rules=dict(payload.get("acceptance_rules", {}) or {}),
            redesign_policy=dict(payload.get("redesign_policy", {}) or {}),
            parameter_priors=dict(payload.get("parameter_priors", {}) or {}),
            primary_progress_metric=str(
                payload.get("primary_progress_metric", "blocksim_fit_error")
                or "blocksim_fit_error"
            ),
            assumptions=_string_tuple(payload.get("assumptions")),
            unresolved_gaps=_string_tuple(payload.get("unresolved_gaps")),
            component_intents=tuple(
                dict(item)
                for item in payload.get("component_intents", []) or []
                if isinstance(item, Mapping)
            ),
            evidence_confidence=float(payload.get("evidence_confidence", 0.7) or 0.7),
            metadata=dict(payload.get("metadata", {}) or {}),
        )


@dataclass(frozen=True)
class PromptPack:
    stage: str
    schema_name: str
    schema: dict[str, Any]
    prompt_text: str
    skill_names: tuple[str, ...] = field(default_factory=tuple)
    attachment_paths: tuple[str, ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class StructuredTurnResult:
    thread_id: str
    turn_id: str
    stage: str
    status: str
    final_text: str
    payload: dict[str, Any]
    notification_methods: tuple[str, ...] = field(default_factory=tuple)
    raw_notifications: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    thread_snapshot: dict[str, Any] = field(default_factory=dict)
    stderr_lines: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class SeedTemplate:
    name: str
    kind: str
    description: str
    match: dict[str, Any] = field(default_factory=dict)
    recommended_skill_names: tuple[str, ...] = field(default_factory=tuple)
    catalog_refs: tuple[str, ...] = field(default_factory=tuple)
    draft_seed: dict[str, Any] = field(default_factory=dict)
    prompt_notes: tuple[str, ...] = field(default_factory=tuple)
    priority: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class CompileAttemptRecord:
    attempt_index: int
    status: str
    compile_error: str | None = None
    request_pack_path: str | None = None
    skeleton_draft_path: str | None = None
    design_brief_path: str | None = None
    compiled_skeleton_path: str | None = None
    compile_report_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class CandidateFeedbackSummary:
    candidate_index: int
    outcome: str
    seed_names: tuple[str, ...] = field(default_factory=tuple)
    skill_names: tuple[str, ...] = field(default_factory=tuple)
    compile_status: str = "not_started"
    compile_error: str | None = None
    acceptance_passed: bool | None = None
    primary_progress_metric: str | None = None
    primary_progress_direction: str | None = None
    primary_progress_value: float | None = None
    constraint_ratio: float | None = None
    metric_snapshot: dict[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class CompiledSkeletonArtifact:
    skeleton_id: str
    chain_profile: str
    compiled_package_hash: str = ""
    parameter_keys: tuple[str, ...] = field(default_factory=tuple)
    discrete_choice_keys: tuple[str, ...] = field(default_factory=tuple)
    primary_progress_metric: str = "blocksim_fit_error"
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class Stage2ScoreSummary:
    primary_progress_metric: str
    primary_progress_direction: str
    primary_progress_value: float | None = None
    acceptance_passed: bool = False
    constraint_ratio: float | None = None
    best_iteration_index: int | None = None
    metric_values: dict[str, Any] = field(default_factory=dict)
    derived_metrics: dict[str, Any] = field(default_factory=dict)
    acceptance_details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class CompileCacheSummary:
    enabled: bool
    hit: bool
    cache_key: str
    scope: str = "per_run"
    cache_dir: str = ""
    cache_entry_path: str = ""
    cleared: bool = False

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "CompileCacheSummary":
        return cls(
            enabled=bool(payload.get("enabled", False)),
            hit=bool(payload.get("hit", False)),
            cache_key=str(payload.get("cache_key", "")),
            scope=str(payload.get("scope", "per_run") or "per_run"),
            cache_dir=str(payload.get("cache_dir", "")),
            cache_entry_path=str(payload.get("cache_entry_path", "")),
            cleared=bool(payload.get("cleared", False)),
        )


@dataclass(frozen=True)
class WarmStartSummary:
    fraction: float
    requested_seed_count: int
    applied_seed_count: int
    source: str
    available_seed_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "WarmStartSummary":
        return cls(
            fraction=float(payload.get("fraction", 0.0) or 0.0),
            requested_seed_count=int(payload.get("requested_seed_count", 0) or 0),
            applied_seed_count=int(payload.get("applied_seed_count", 0) or 0),
            source=str(payload.get("source", "cold_start") or "cold_start"),
            available_seed_count=int(payload.get("available_seed_count", 0) or 0),
        )


@dataclass(frozen=True)
class SkeletonCandidateRecord:
    candidate_index: int
    candidate_dir: str
    status: str
    stage2_seed: int | None = None
    seed_names: tuple[str, ...] = field(default_factory=tuple)
    skill_names: tuple[str, ...] = field(default_factory=tuple)
    compile_attempts: tuple[CompileAttemptRecord, ...] = field(default_factory=tuple)
    request_pack_path: str | None = None
    skeleton_draft_path: str | None = None
    design_brief_path: str | None = None
    authored_package_path: str | None = None
    compiled_package_path: str | None = None
    compiled_skeleton_path: str | None = None
    compile_report_path: str | None = None
    optimization_summary_path: str | None = None
    score_report_path: str | None = None
    best_configuration_path: str | None = None
    best_simulation_path: str | None = None
    compiled_skeleton: CompiledSkeletonArtifact | None = None
    score_summary: Stage2ScoreSummary | None = None
    feedback_summary: CandidateFeedbackSummary | None = None
    selected: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)

    def to_summary_dict(self) -> dict[str, Any]:
        payload = {
            "candidate_index": int(self.candidate_index),
            "candidate_dir": str(self.candidate_dir),
            "status": str(self.status),
            "seed_names": list(self.seed_names),
            "skill_names": list(self.skill_names),
            "selected": bool(self.selected),
        }
        if self.stage2_seed is not None:
            payload["stage2_seed"] = int(self.stage2_seed)
        custom_component_count = self.metadata.get("custom_component_count")
        if isinstance(custom_component_count, int):
            payload["custom_component_count"] = custom_component_count
        custom_component_names = self.metadata.get("custom_component_names")
        if isinstance(custom_component_names, list):
            payload["custom_component_names"] = list(custom_component_names)
        for key in (
            "stage2_redesign_enabled",
            "stage2_redesign_worker",
            "stage2_redesign_safety_worker",
            "stage2_redesign_event_count",
            "stage2_redesign_attempt_count",
            "archive_bucket_key",
            "local_frontier_path",
            "prompt_exemplars_path",
            "exemplar_bucket_key",
            "exemplar_fallback_reason",
            "archive_member_count",
        ):
            value = self.metadata.get(key)
            if value is None:
                continue
            payload[key] = _jsonable(value)
        if self.score_summary is not None:
            payload.update(
                {
                    "acceptance_passed": bool(self.score_summary.acceptance_passed),
                    "primary_progress_metric": self.score_summary.primary_progress_metric,
                    "primary_progress_direction": self.score_summary.primary_progress_direction,
                    "primary_progress_value": self.score_summary.primary_progress_value,
                    "constraint_ratio": self.score_summary.constraint_ratio,
                }
            )
        elif self.feedback_summary is not None:
            payload.update(
                {
                    "acceptance_passed": self.feedback_summary.acceptance_passed,
                    "primary_progress_metric": self.feedback_summary.primary_progress_metric,
                    "primary_progress_direction": self.feedback_summary.primary_progress_direction,
                    "primary_progress_value": self.feedback_summary.primary_progress_value,
                    "constraint_ratio": self.feedback_summary.constraint_ratio,
                }
            )
        if self.compile_attempts:
            payload["compile_attempt_count"] = len(self.compile_attempts)
        return payload


@dataclass(frozen=True)
class RunManifest:
    run_id: str
    run_dir: str
    created_at_utc: str
    status: str
    model: str
    enable_custom_runtime: bool
    seed: int
    candidate_budget: int
    stage2_max_iterations: int
    repair_attempts: int
    request_text: str
    attachments: tuple[str, ...] = field(default_factory=tuple)
    thread_id: str | None = None
    selected_skills: tuple[str, ...] = field(default_factory=tuple)
    best_candidate_index: int | None = None
    best_candidate_dir: str | None = None
    stage_status: dict[str, Any] = field(default_factory=dict)
    candidates: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    deliverables: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class BuildResult:
    run_dir: str
    run_manifest_path: str
    request_pack_path: str
    skeleton_draft_path: str
    design_brief_path: str
    authored_package_path: str
    compiled_package_path: str
    compiled_skeleton_path: str
    compile_report_path: str
    deliverables_manifest_path: str
    summary_path: str
    thread_id: str
    enable_custom_runtime: bool = False
    best_candidate_index: int | None = None
    compile_report: Mapping[str, Any] = field(default_factory=dict)
    optimization_summary: Mapping[str, Any] = field(default_factory=dict)
    candidate_summaries: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


def request_pack_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "normalized_problem": {"type": "string"},
            "evidence_summary": {"type": "array", "items": {"type": "string"}},
            "chain_family_candidates": {"type": "array", "items": {"type": "string"}},
            "requested_outcomes": {"type": "array", "items": {"type": "string"}},
            "evaluation_signals": {"type": "array", "items": {"type": "string"}},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "unresolved_gaps": {"type": "array", "items": {"type": "string"}},
            "attachment_inventory": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "kind": {"type": "string"},
                        "exists": {"type": "boolean"},
                        "notes": {"type": "string"},
                    },
                    "required": ["path", "kind", "exists", "notes"],
                    "additionalProperties": False,
                },
            },
            "metadata": {
                "type": "object",
                "properties": {
                    "ingest_notes": {"type": "array", "items": {"type": "string"}},
                    "dataset_kinds": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["ingest_notes", "dataset_kinds"],
                "additionalProperties": False,
            },
        },
        "required": [
            "normalized_problem",
            "evidence_summary",
            "chain_family_candidates",
            "requested_outcomes",
            "evaluation_signals",
            "assumptions",
            "unresolved_gaps",
            "attachment_inventory",
            "metadata",
        ],
        "additionalProperties": False,
    }


def skeleton_draft_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "chain_profile": {"type": "string", "enum": list(SUPPORTED_CHAIN_PROFILES)},
            "rationale": {"type": "string"},
            "chain_family_hypothesis": {"type": "string"},
            "requested_capabilities": {"type": "array", "items": {"type": "string"}},
            "enabled_modules": {"type": "array", "items": {"type": "string"}},
            "component_selections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "component": {"type": "string"},
                        "selection": {"type": "string"},
                        "mode": {"type": "string"},
                        "notes": {"type": "string"},
                    },
                    "required": ["component", "selection", "mode", "notes"],
                    "additionalProperties": False,
                },
            },
            "parameter_intents": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "parameter_key": {"type": "string"},
                        "lower_bound": {"type": "number"},
                        "upper_bound": {"type": "number"},
                        "rationale": {"type": "string"},
                        "units": {"type": "string"},
                        "default_value": {"type": ["number", "null"]},
                    },
                    "required": [
                        "parameter_key",
                        "lower_bound",
                        "upper_bound",
                        "rationale",
                        "units",
                        "default_value",
                    ],
                    "additionalProperties": False,
                },
            },
            "discrete_choices": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string"},
                        "options": {"type": "array", "items": {"type": "string"}},
                        "default": {"type": ["string", "null"]},
                        "rationale": {"type": "string"},
                    },
                    "required": ["key", "options", "default", "rationale"],
                    "additionalProperties": False,
                },
            },
            "objective_specs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "direction": {"type": "string", "enum": ["min", "max"]},
                        "weight": {"type": "number"},
                        "metric": {"type": ["string", "null"]},
                        "expression": {"type": ["string", "null"]},
                        "target": {"type": ["string", "null"]},
                        "fallback_value": {"type": ["number", "null"]},
                        "rationale": {"type": "string"},
                    },
                    "required": [
                        "name",
                        "direction",
                        "weight",
                        "metric",
                        "expression",
                        "target",
                        "fallback_value",
                        "rationale",
                    ],
                    "additionalProperties": False,
                },
            },
            "constraints": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "operator": {"type": "string"},
                        "threshold": {"type": "number"},
                        "metric": {"type": ["string", "null"]},
                        "expression": {"type": ["string", "null"]},
                        "severity": {"type": "string"},
                        "skip_on_error": {"type": "boolean"},
                        "rationale": {"type": "string"},
                    },
                    "required": [
                        "name",
                        "operator",
                        "threshold",
                        "metric",
                        "expression",
                        "severity",
                        "skip_on_error",
                        "rationale",
                    ],
                    "additionalProperties": False,
                },
            },
            "derived_metrics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "expression": {"type": "string"},
                    },
                    "required": ["name", "expression"],
                    "additionalProperties": False,
                },
            },
            "acceptance_rules": {
                "type": "object",
                "properties": {
                    "all_of": {"type": "array", "items": {"type": "string"}},
                    "any_of": {"type": "array", "items": {"type": "string"}},
                    "notes": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["all_of", "any_of", "notes"],
                "additionalProperties": False,
            },
            "redesign_policy": {
                "type": "object",
                "properties": {
                    "allow_repair": {"type": "boolean"},
                    "allow_structural_redesign": {"type": "boolean"},
                    "notes": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "allow_repair",
                    "allow_structural_redesign",
                    "notes",
                ],
                "additionalProperties": False,
            },
            "parameter_priors": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
            "primary_progress_metric": {"type": "string"},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "unresolved_gaps": {"type": "array", "items": {"type": "string"}},
            "component_intents": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "intent": {"type": "string"},
                        "mode": {"type": ["string", "null"]},
                        "insert_after": {"type": ["string", "null"]},
                        "replacement_node": {"type": ["string", "null"]},
                        "replaces": {"type": ["string", "null"]},
                        "runtime_prefix": {"type": ["string", "null"]},
                        "reads": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "writes": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "telemetry": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "parameters": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "key": {"type": "string"},
                                    "value": {
                                        "type": [
                                            "string",
                                            "number",
                                            "boolean",
                                            "null",
                                        ]
                                    },
                                    "notes": {"type": "string"},
                                },
                                "required": ["key", "value", "notes"],
                                "additionalProperties": False,
                            },
                        },
                        "invariants": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "required_runtime_keys": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "provided_runtime_keys": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "produced_block_schema": {"type": ["string", "null"]},
                        "notes": {"type": "string"},
                    },
                    "required": [
                        "name",
                        "intent",
                        "mode",
                        "insert_after",
                        "replacement_node",
                        "replaces",
                        "runtime_prefix",
                        "reads",
                        "writes",
                        "telemetry",
                        "parameters",
                        "invariants",
                        "required_runtime_keys",
                        "provided_runtime_keys",
                        "produced_block_schema",
                        "notes",
                    ],
                    "additionalProperties": False,
                },
            },
            "evidence_confidence": {"type": "number"},
            "metadata": {
                "type": "object",
                "properties": {
                    "selected_references": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "notes": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["selected_references", "notes"],
                "additionalProperties": False,
            },
        },
        "required": [
            "summary",
            "chain_profile",
            "rationale",
            "chain_family_hypothesis",
            "requested_capabilities",
            "enabled_modules",
            "component_selections",
            "parameter_intents",
            "discrete_choices",
            "objective_specs",
            "constraints",
            "derived_metrics",
            "acceptance_rules",
            "redesign_policy",
            "parameter_priors",
            "primary_progress_metric",
            "assumptions",
            "unresolved_gaps",
            "component_intents",
            "evidence_confidence",
            "metadata",
        ],
        "additionalProperties": False,
    }
