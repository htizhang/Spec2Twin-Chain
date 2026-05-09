"""Backend-owned Algorithm-2 methodology runtime facade."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from .archive import (
    ArchiveState,
    build_archive_members,
    exemplar_payload,
    extract_stage2_frontier,
    merge_archive_state,
    new_archive_state,
)
from .context import (
    build_methodology_prompt_history,
    build_redesign_context_with_archive,
)
from .invariants import ProgressSignal, validate_methodology_progress
from .hashing import stable_hash
from .parameter_surface import (
    ObjectiveParameterSurfaceRequest,
    discover_parameter_surface,
    normalize_discovery_mode,
    sanitize_parameter_surface_discovery_report,
)


@dataclass(frozen=True)
class MethodologyRuntimeConfig:
    """Configuration for the Algorithm-2 outer runtime."""

    algorithm_iterations: int = 1
    candidate_budget_per_iteration: int = 1
    stage2_max_iterations: int = 1
    archive_enabled: bool = True
    archive_strategy: str = "top_k"
    exemplars_enabled: bool = True
    exemplar_top_k: int = 3
    seed: int = 0
    parameter_surface_discovery_enabled: bool = False
    discovery_mode: str = "off"


@dataclass(frozen=True)
class MethodologyRuntimeInputs:
    """Generic request inputs carried by the methodology runtime."""

    request_text: str = ""
    attachments: tuple[str, ...] = ()
    requirements: Mapping[str, Any] | None = None
    baseline_kpis: Mapping[str, Any] | None = None
    metadata: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ProposalRequest:
    """Typed upper-level proposal request for Algorithm-2 candidate generation."""

    iteration_index: int
    request_inputs: MethodologyRuntimeInputs
    methodology_prompt_history: Mapping[str, Any]
    methodology_exemplars: Mapping[str, Any]
    candidate_budget: int
    methodology_prompt_history_hash: str | None = None
    parameter_surface_discovery_hash: str | None = None


@dataclass(frozen=True)
class ProposalCandidate:
    """Candidate architecture/package input produced by the upper-level worker."""

    design: Mapping[str, Any]
    authored_package: Any | None = None
    compiled_package: Any | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProposalResult:
    """Typed upper-level proposal result."""

    candidates: tuple[ProposalCandidate, ...]
    consumed_prompt_history_hash: str | None = None
    consumed_parameter_surface_discovery_hash: str | None = None


@dataclass(frozen=True)
class Stage2Request:
    """Typed lower-level Stage-2 request for one candidate design."""

    iteration_index: int
    candidate_index: int
    candidate: ProposalCandidate
    stage2_max_iterations: int
    seed: int
    redesign_context: Mapping[str, Any]
    redesign_context_hash: str | None = None
    parameter_surface_discovery_hash: str | None = None


@dataclass(frozen=True)
class MethodologyStage2Result:
    """Normalized Stage-2 result consumed by the methodology runtime."""

    frontier: Sequence[Mapping[str, Any]] = ()
    stage2: Any | None = None
    redesign_event_count: int = 0
    package_reauthor_event_count: int = 0
    consumed_redesign_context_hash: str | None = None
    consumed_parameter_surface_discovery_hash: str | None = None


@dataclass(frozen=True)
class MethodologyIterationRecord:
    """Runtime record for one Algorithm-2 outer iteration."""

    iteration_index: int
    archive_member_count: int
    archive_state_hash: str
    top_k_selection_hash: str
    redesign_event_count: int = 0
    package_reauthor_event_count: int = 0
    prompt_history_consumed: bool = False
    prompt_history_input_hash: str | None = None
    proposal_consumed_prompt_history_hash: str | None = None
    redesign_context_input_hash: str | None = None
    stage2_consumed_redesign_context_hash: str | None = None
    parameter_surface_discovery_hash: str | None = None
    proposal_consumed_parameter_surface_discovery_hash: str | None = None
    stage2_consumed_parameter_surface_discovery_hash: str | None = None
    redesign_context: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MethodologyRuntimeResult:
    """Result of the backend-owned Algorithm-2 runtime."""

    status: str
    archive_state: ArchiveState
    iterations: tuple[MethodologyIterationRecord, ...] = ()
    candidate_budget_status: str = "bounded_single_candidate"
    diagnostics: Mapping[str, Any] = field(default_factory=dict)


def _stable_hash(payload: Any) -> str:
    return stable_hash(payload)


def _normalize_inputs(
    inputs: MethodologyRuntimeInputs | None,
) -> MethodologyRuntimeInputs:
    if inputs is None:
        return MethodologyRuntimeInputs(requirements={}, baseline_kpis={}, metadata={})
    return MethodologyRuntimeInputs(
        request_text=inputs.request_text,
        attachments=tuple(inputs.attachments or ()),
        requirements=dict(inputs.requirements or {}),
        baseline_kpis=dict(inputs.baseline_kpis or {}),
        metadata=dict(inputs.metadata or {}),
    )


def _normalize_candidate(candidate: Any) -> ProposalCandidate:
    if isinstance(candidate, ProposalCandidate):
        return candidate
    if isinstance(candidate, Mapping):
        if "design" in candidate:
            raw_design = candidate.get("design", {})
            if not isinstance(raw_design, Mapping):
                raise TypeError("proposal_candidate_design_must_be_mapping")
            design = dict(raw_design)
            raw_metadata = candidate.get("metadata", {})
            metadata = dict(raw_metadata) if isinstance(raw_metadata, Mapping) else {}
            return ProposalCandidate(
                design=design,
                authored_package=candidate.get("authored_package"),
                compiled_package=candidate.get("compiled_package"),
                metadata=metadata,
            )
        return ProposalCandidate(design=dict(candidate))
    raise TypeError("proposal_candidate_must_be_mapping_or_dataclass")


def _normalize_proposal_result(result: Any) -> ProposalResult:
    if isinstance(result, ProposalResult):
        return result
    if isinstance(result, ProposalCandidate):
        return ProposalResult(candidates=(result,))
    if isinstance(result, Mapping):
        if "candidates" in result:
            candidates = tuple(
                _normalize_candidate(item)
                for item in result.get("candidates", [])
                if isinstance(item, (ProposalCandidate, Mapping))
            )
            return ProposalResult(
                candidates=candidates,
                consumed_prompt_history_hash=result.get("consumed_prompt_history_hash"),
                consumed_parameter_surface_discovery_hash=result.get(
                    "consumed_parameter_surface_discovery_hash"
                ),
            )
        return ProposalResult(candidates=(_normalize_candidate(result),))
    candidates = getattr(result, "candidates", None)
    if candidates is not None:
        return ProposalResult(
            candidates=tuple(
                _normalize_candidate(candidate) for candidate in candidates
            ),
            consumed_prompt_history_hash=getattr(
                result, "consumed_prompt_history_hash", None
            ),
            consumed_parameter_surface_discovery_hash=getattr(
                result, "consumed_parameter_surface_discovery_hash", None
            ),
        )
    raise TypeError("proposal_runner_must_return_candidate_result")


def _normalize_stage2_result(result: Any) -> MethodologyStage2Result:
    if isinstance(result, MethodologyStage2Result):
        return result
    if isinstance(result, Mapping):
        return MethodologyStage2Result(
            frontier=tuple(dict(item) for item in result.get("frontier", []) or ()),
            stage2=result.get("stage2"),
            redesign_event_count=int(result.get("redesign_event_count", 0) or 0),
            package_reauthor_event_count=int(
                result.get("package_reauthor_event_count", 0) or 0
            ),
            consumed_redesign_context_hash=result.get("consumed_redesign_context_hash"),
            consumed_parameter_surface_discovery_hash=result.get(
                "consumed_parameter_surface_discovery_hash"
            ),
        )
    frontier, _source_iteration = extract_stage2_frontier(result)
    summary = dict(getattr(result, "summary", {}) or {})
    return MethodologyStage2Result(
        frontier=tuple(frontier),
        stage2=result,
        redesign_event_count=int(summary.get("redesign_events", 0) or 0),
        package_reauthor_event_count=int(
            summary.get("package_reauthor_events", 0) or 0
        ),
        consumed_redesign_context_hash=getattr(
            result, "consumed_redesign_context_hash", None
        ),
        consumed_parameter_surface_discovery_hash=getattr(
            result, "consumed_parameter_surface_discovery_hash", None
        ),
    )


def _candidate_dir(candidate: ProposalCandidate, candidate_index: int) -> str:
    return str(
        candidate.metadata.get("candidate_dir") or f"candidate_{candidate_index:02d}"
    )


def _sequence_from_mapping(*values: Any) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            raw_items = value
        else:
            raw_items = (value,)
        for item in raw_items:
            text = str(item or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            ordered.append(text)
    return tuple(ordered)


def _discovery_report_payload(
    *,
    active_config: MethodologyRuntimeConfig,
    active_inputs: MethodologyRuntimeInputs,
    diagnostics: dict[str, Any],
) -> tuple[str, dict[str, Any] | None, str | None, bool]:
    metadata = dict(active_inputs.metadata or {})
    requirements = dict(active_inputs.requirements or {})
    mode = normalize_discovery_mode(
        metadata.get("discovery_mode") or active_config.discovery_mode
    )
    enabled = bool(
        active_config.parameter_surface_discovery_enabled
        or metadata.get("parameter_surface_discovery_enabled", False)
        or requirements.get("parameter_surface_discovery_enabled", False)
    )
    raw_report = metadata.get("parameter_surface_discovery_report")
    if mode == "off":
        if isinstance(raw_report, Mapping):
            diagnostics["ignored_parameter_surface_discovery_report"] = True
        return mode, None, None, False
    if isinstance(raw_report, Mapping):
        report = sanitize_parameter_surface_discovery_report(
            raw_report, discovery_mode=mode
        )
        if report is None:
            diagnostics["invalid_parameter_surface_discovery_report"] = True
            return mode, None, None, False
    elif enabled:
        report = discover_parameter_surface(
            ObjectiveParameterSurfaceRequest(
                request_text=active_inputs.request_text,
                enabled_modules=_sequence_from_mapping(
                    metadata.get("enabled_modules"), requirements.get("enabled_modules")
                ),
                enabled_capabilities=_sequence_from_mapping(
                    metadata.get("enabled_capabilities"),
                    metadata.get("requested_capabilities"),
                    requirements.get("enabled_capabilities"),
                    requirements.get("requested_capabilities"),
                ),
                scoring_intent=(
                    metadata.get("scoring_intent")
                    if isinstance(metadata.get("scoring_intent"), Mapping)
                    else requirements.get("scoring_intent")
                    if isinstance(requirements.get("scoring_intent"), Mapping)
                    else {}
                ),
                objectives=_sequence_from_mapping(
                    metadata.get("objectives"), requirements.get("objectives")
                ),
                constraints=_sequence_from_mapping(
                    metadata.get("constraints"), requirements.get("constraints")
                ),
                guardrails=_sequence_from_mapping(
                    metadata.get("guardrails"), requirements.get("guardrails")
                ),
                evidence_summary_keys=_sequence_from_mapping(
                    metadata.get("evidence_summary_keys"),
                    requirements.get("evidence_summary_keys"),
                ),
                baseline_kpis=dict(active_inputs.baseline_kpis or {}),
                raw_requested_bounds=(
                    metadata.get("raw_requested_parameter_bounds")
                    if isinstance(
                        metadata.get("raw_requested_parameter_bounds"), Mapping
                    )
                    else requirements.get("raw_requested_parameter_bounds")
                    if isinstance(
                        requirements.get("raw_requested_parameter_bounds"), Mapping
                    )
                    else {}
                ),
                discovery_mode=mode,
                custom_runtime_enabled=bool(
                    metadata.get("enable_custom_runtime")
                    or requirements.get("enable_custom_runtime", False)
                ),
                metadata=metadata,
            )
        ).to_dict()
    else:
        return mode, None, None, False
    report_hash = _stable_hash(report)
    diagnostics["parameter_surface_discovery_mode"] = mode
    diagnostics["parameter_surface_discovery_hash"] = report_hash
    diagnostics["parameter_surface_discovery_selected_counts"] = dict(
        report.get("selected_counts", {}) or {}
    )
    diagnostics["parameter_surface_discovery_selected_keys"] = list(
        report.get("selected_keys", []) or []
    )
    return mode, report, report_hash, mode == "suggest"


def _inputs_with_discovery_metadata(
    inputs: MethodologyRuntimeInputs,
    *,
    discovery_mode: str,
    discovery_report: Mapping[str, Any] | None,
) -> MethodologyRuntimeInputs:
    metadata = dict(inputs.metadata or {})
    if discovery_mode != "suggest":
        metadata.pop("parameter_surface_discovery_report", None)
        metadata.pop("parameter_surface_discovery_enabled", None)
        metadata.pop("discovery_mode", None)
        return MethodologyRuntimeInputs(
            request_text=inputs.request_text,
            attachments=tuple(inputs.attachments),
            requirements=dict(inputs.requirements or {}),
            baseline_kpis=dict(inputs.baseline_kpis or {}),
            metadata=metadata,
        )
    metadata["discovery_mode"] = discovery_mode
    if discovery_report is not None:
        metadata["parameter_surface_discovery_enabled"] = True
        metadata["parameter_surface_discovery_report"] = _prompt_safe_discovery_report(
            discovery_report
        )
    return MethodologyRuntimeInputs(
        request_text=inputs.request_text,
        attachments=tuple(inputs.attachments),
        requirements=dict(inputs.requirements or {}),
        baseline_kpis=dict(inputs.baseline_kpis or {}),
        metadata=metadata,
    )


def _prompt_safe_discovery_report(report: Mapping[str, Any]) -> dict[str, Any]:
    prompt_report = dict(report)
    prompt_report.pop("provenance_summary", None)
    return prompt_report


def run_methodology_runtime(
    *,
    config: MethodologyRuntimeConfig | None = None,
    inputs: MethodologyRuntimeInputs | None = None,
    proposal_runner: Callable[[ProposalRequest], Any],
    stage2_runner: Callable[[Stage2Request], Any],
) -> MethodologyRuntimeResult:
    """Run a bounded, explicit Algorithm-2 archive/top-K/redesign loop."""
    active_config = config or MethodologyRuntimeConfig()
    active_inputs = _normalize_inputs(inputs)
    candidate_budget = int(active_config.candidate_budget_per_iteration)
    archive_state = new_archive_state(
        enabled=bool(active_config.archive_enabled),
        strategy_requested=str(active_config.archive_strategy),
        exemplars_enabled=bool(active_config.exemplars_enabled),
        exemplar_top_k=int(active_config.exemplar_top_k),
    )
    if candidate_budget != 1:
        return MethodologyRuntimeResult(
            status="methodology_incomplete",
            archive_state=archive_state,
            candidate_budget_status="unsupported_candidate_budget",
            diagnostics={
                "candidate_budget_per_iteration": candidate_budget,
                "requested_candidate_budget": candidate_budget,
            },
        )

    candidate_budget_status = "bounded_single_candidate"
    diagnostics: dict[str, Any] = {
        "candidate_budget_per_iteration": candidate_budget,
    }
    (
        discovery_mode,
        parameter_surface_discovery,
        parameter_surface_discovery_hash,
        expose_parameter_surface_discovery,
    ) = _discovery_report_payload(
        active_config=active_config,
        active_inputs=active_inputs,
        diagnostics=diagnostics,
    )
    diagnostics["parameter_surface_discovery_mode"] = discovery_mode
    active_inputs = _inputs_with_discovery_metadata(
        active_inputs,
        discovery_mode=discovery_mode,
        discovery_report=parameter_surface_discovery,
    )
    previous_prompt_history: Mapping[str, Any] = {}
    previous_exemplars: Mapping[str, Any] = {}
    previous_redesign_context: Mapping[str, Any] = {}
    records: list[MethodologyIterationRecord] = []
    progress_signals: list[ProgressSignal] = []

    for iteration_index in range(
        1, max(1, int(active_config.algorithm_iterations)) + 1
    ):
        try:
            proposal_prompt_history = dict(previous_prompt_history)
            if expose_parameter_surface_discovery and parameter_surface_discovery:
                proposal_prompt_history["parameter_surface_discovery"] = (
                    _prompt_safe_discovery_report(parameter_surface_discovery)
                )
            proposal_prompt_history_hash = (
                _stable_hash(proposal_prompt_history)
                if proposal_prompt_history
                else None
            )
            proposal_request = ProposalRequest(
                iteration_index=iteration_index,
                request_inputs=active_inputs,
                methodology_prompt_history=proposal_prompt_history,
                methodology_prompt_history_hash=proposal_prompt_history_hash,
                methodology_exemplars=dict(previous_exemplars),
                candidate_budget=candidate_budget,
                parameter_surface_discovery_hash=(
                    parameter_surface_discovery_hash
                    if expose_parameter_surface_discovery
                    else None
                ),
            )
            proposal_result = _normalize_proposal_result(
                proposal_runner(proposal_request)
            )
            if not proposal_result.candidates:
                raise RuntimeError("proposal_runner_returned_no_candidates")
            candidate = proposal_result.candidates[0]
            stage2_redesign_context = dict(previous_redesign_context)
            if expose_parameter_surface_discovery and parameter_surface_discovery:
                stage2_redesign_context["parameter_surface_discovery"] = (
                    _prompt_safe_discovery_report(parameter_surface_discovery)
                )
            stage2_redesign_context_hash = (
                _stable_hash(stage2_redesign_context)
                if stage2_redesign_context
                else None
            )
            stage2_request = Stage2Request(
                iteration_index=iteration_index,
                candidate_index=1,
                candidate=candidate,
                stage2_max_iterations=max(1, int(active_config.stage2_max_iterations)),
                seed=int(active_config.seed),
                redesign_context=stage2_redesign_context,
                redesign_context_hash=stage2_redesign_context_hash,
                parameter_surface_discovery_hash=(
                    parameter_surface_discovery_hash
                    if expose_parameter_surface_discovery
                    else None
                ),
            )
            stage2_result = _normalize_stage2_result(stage2_runner(stage2_request))
        except Exception as exc:  # noqa: BLE001 - stage runner failures become result state.
            return MethodologyRuntimeResult(
                status="stage_failed",
                archive_state=archive_state,
                iterations=tuple(records),
                candidate_budget_status=candidate_budget_status,
                diagnostics={**diagnostics, "error": str(exc)},
            )

        archive_members = build_archive_members(
            frontier=tuple(stage2_result.frontier),
            source_iteration_index=iteration_index,
            candidate_index=1,
            candidate_dir=_candidate_dir(candidate, 1),
            compiled_skeleton=dict(candidate.design),
            compiled_scoring_plan=dict(
                candidate.metadata.get("compiled_scoring_plan", {}) or {}
            ),
            source_paths=dict(candidate.metadata.get("source_paths", {}) or {}),
        )
        archive_state = merge_archive_state(archive_state, archive_members)
        selected_exemplars = exemplar_payload(
            archive_state,
            top_k=int(active_config.exemplar_top_k),
        )
        prompt_history = build_methodology_prompt_history(
            iteration_index=iteration_index,
            archive_state=archive_state,
            selected_exemplars=selected_exemplars,
        )
        if expose_parameter_surface_discovery and parameter_surface_discovery:
            prompt_history["parameter_surface_discovery"] = dict(
                parameter_surface_discovery
            )
        redesign_context = build_redesign_context_with_archive(
            archive_state=archive_state,
            selected_exemplars=selected_exemplars,
            methodology_prompt_history=prompt_history,
        )
        if expose_parameter_surface_discovery and parameter_surface_discovery:
            redesign_context["parameter_surface_discovery"] = dict(
                parameter_surface_discovery
            )
        archive_hash = _stable_hash(archive_state.to_dict())
        top_k_hash = _stable_hash(selected_exemplars)
        prompt_history_input_hash = proposal_request.methodology_prompt_history_hash
        redesign_context_input_hash = stage2_request.redesign_context_hash
        proposal_consumed_prompt_history_hash = (
            proposal_result.consumed_prompt_history_hash
        )
        stage2_consumed_redesign_context_hash = (
            stage2_result.consumed_redesign_context_hash
        )
        proposal_consumed_parameter_surface_discovery_hash = (
            proposal_result.consumed_parameter_surface_discovery_hash
        )
        stage2_consumed_parameter_surface_discovery_hash = (
            stage2_result.consumed_parameter_surface_discovery_hash
        )
        prompt_history_consumed = bool(
            iteration_index > 1
            and (
                (
                    prompt_history_input_hash is not None
                    and proposal_consumed_prompt_history_hash
                    == prompt_history_input_hash
                )
                or (
                    redesign_context_input_hash is not None
                    and stage2_consumed_redesign_context_hash
                    == redesign_context_input_hash
                )
            )
        )
        record = MethodologyIterationRecord(
            iteration_index=iteration_index,
            archive_member_count=int(archive_state.member_count),
            archive_state_hash=archive_hash,
            top_k_selection_hash=top_k_hash,
            redesign_event_count=int(stage2_result.redesign_event_count),
            package_reauthor_event_count=int(
                stage2_result.package_reauthor_event_count
            ),
            prompt_history_consumed=prompt_history_consumed,
            prompt_history_input_hash=prompt_history_input_hash,
            proposal_consumed_prompt_history_hash=(
                proposal_consumed_prompt_history_hash
            ),
            redesign_context_input_hash=redesign_context_input_hash,
            stage2_consumed_redesign_context_hash=(
                stage2_consumed_redesign_context_hash
            ),
            parameter_surface_discovery_hash=(
                parameter_surface_discovery_hash
                if expose_parameter_surface_discovery
                else None
            ),
            proposal_consumed_parameter_surface_discovery_hash=(
                proposal_consumed_parameter_surface_discovery_hash
            ),
            stage2_consumed_parameter_surface_discovery_hash=(
                stage2_consumed_parameter_surface_discovery_hash
            ),
            redesign_context=redesign_context,
        )
        records.append(record)
        progress_signals.append(
            ProgressSignal(
                iteration_index=record.iteration_index,
                archive_member_count=record.archive_member_count,
                archive_state_hash=record.archive_state_hash,
                top_k_selection_hash=record.top_k_selection_hash,
                redesign_event_count=record.redesign_event_count,
                package_reauthor_event_count=record.package_reauthor_event_count,
                prompt_history_consumed=record.prompt_history_consumed,
            )
        )
        previous_prompt_history = prompt_history
        previous_exemplars = selected_exemplars
        previous_redesign_context = redesign_context

    ok, reason = validate_methodology_progress(progress_signals)
    status = "complete" if ok else "methodology_incomplete"
    if not ok:
        diagnostics["incomplete_reason"] = reason
    return MethodologyRuntimeResult(
        status=status,
        archive_state=archive_state,
        iterations=tuple(records),
        candidate_budget_status=candidate_budget_status,
        diagnostics=diagnostics,
    )


__all__ = [
    "MethodologyIterationRecord",
    "MethodologyRuntimeConfig",
    "MethodologyRuntimeInputs",
    "MethodologyRuntimeResult",
    "MethodologyStage2Result",
    "ProposalCandidate",
    "ProposalRequest",
    "ProposalResult",
    "Stage2Request",
    "run_methodology_runtime",
]
