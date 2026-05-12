"""Agent-orchestrated request-native build pipeline for the research prototype."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
from pathlib import Path
import traceback
from typing import Any, Literal, Mapping, Protocol, Sequence, cast

from .app_server import AppServerConfig, CodexAppServerAgent
from .backend import project_root
from .catalog import ReferenceCatalog
from .contracts import (
    BuildResult,
    CandidateFeedbackSummary,
    CompileAttemptRecord,
    PromptPack,
    RequestPack,
    RunManifest,
    SeedTemplate,
    SkeletonDraft,
    SkeletonCandidateRecord,
    StructuredTurnResult,
)
from .prompts import PromptManager
from .run_ledger import CandidateLedger, RunLedger, utc_now_iso
from .skills import SkillDefinition, SkillRegistry
from .worker_client import AppServerWorkerClient

from .pipeline_candidates import (
    _candidate_skills_v2,
    _mirror_candidate_to_root_v2,
    _write_request_turn_v2,
)
from .pipeline_compile import _compile_package_from_skeleton_draft
from .pipeline_ranking import (
    _candidate_stage2_seed,
    _compiled_skeleton_artifact,
    _feedback_from_compile_failure,
    _feedback_from_stage2,
    _feedback_from_stage2_failure,
    _normalized_error_text,
    _score_summary_from_stage2,
    _select_best_candidate_with_reasoning,
)
from .pipeline_request import _normalize_request_pack
from .pipeline_skeleton import _normalize_skeleton_draft
from .pareto_archive import (
    ArchiveMember,
    ArchiveState,
    build_archive_members,
    exemplar_payload,
    extract_stage2_frontier,
    local_frontier_payload,
    merge_archive_state,
    new_archive_state,
)

from dt_builder_backend.interfaces.contracts import WorkerClient
from dt_builder_backend.packages.pipeline import run_stage2_package_pipeline
from dt_builder_backend.app.commands._command_common import (
    stage2_feedback_payload as _stage2_feedback_payload,
    stage2_package_journal as _stage2_package_journal,
    stage2_redesign_payload as _stage2_redesign_payload,
    stage2_skeleton_journal as _stage2_skeleton_journal,
)
from dt_builder_backend._paths import app_bundle_layout
from dt_builder_backend.optimization._telemetry import (
    TelemetryWriter,
    create_telemetry_writer,
)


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
    ) -> StructuredTurnResult: ...

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: Mapping[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ) -> StructuredTurnResult: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class _CompileArtifactPaths:
    design_brief_path: Path
    authored_package_path: Path
    compiled_package_path: Path
    compiled_skeleton_path: Path
    compile_report_path: Path


@dataclass
class _CandidateCompileState:
    attempts: list[CompileAttemptRecord] = field(default_factory=list)
    prior_draft: SkeletonDraft | None = None
    final_compile: dict[str, Any] | None = None
    skeleton_draft_path: Path | None = None
    artifacts: _CompileArtifactPaths | None = None


@dataclass(frozen=True)
class _RequestPhaseResult:
    request_pack: RequestPack
    request_pack_path: Path
    base_design_skills: tuple[SkillDefinition, ...]


@dataclass(frozen=True)
class _RunSetup:
    root: Path
    run_dir: Path
    ledger: RunLedger
    bundle_layout: Mapping[str, Path]
    registry: SkillRegistry
    catalog: ReferenceCatalog
    prompt_manager: PromptManager
    run_manifest_path: Path
    bundle_metadata: dict[str, Any]
    telemetry_writer: TelemetryWriter | None


@dataclass(frozen=True)
class _WorkerClients:
    writer: AppServerWorkerClient | None = None
    verifier: AppServerWorkerClient | None = None
    redesign: AppServerWorkerClient | None = None
    redesign_safety: AppServerWorkerClient | None = None


@dataclass(frozen=True)
class _CandidateBuildInputs:
    request_text: str
    attachments: Sequence[str]
    request_pack: RequestPack
    request_pack_path: Path
    base_design_skills: Sequence[SkillDefinition]
    feedback_history: Sequence[CandidateFeedbackSummary]
    active_agent: AgentSession
    thread_id: str
    prompt_manager: PromptManager
    catalog: ReferenceCatalog
    registry: SkillRegistry
    root: Path
    repair_attempts: int
    stage2_max_iterations: int
    stage2_requirements: Mapping[str, Any]
    agentic_authoring_mode: str
    enable_custom_runtime: bool
    component_synthesis_workers: int
    three_axis_mode: str
    committee_mode: str
    worker_client: WorkerClient | None
    worker_name: str
    verifier_client: WorkerClient | None
    verifier_name: str
    enable_stage2_redesign: bool
    redesign_worker_client: WorkerClient | None
    redesign_worker_name: str
    redesign_safety_worker_client: WorkerClient | None
    redesign_safety_worker_name: str
    exemplars: Sequence[Mapping[str, Any]] = ()
    archive_prompt_metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _ArchiveConfig:
    enabled: bool = False
    strategy_requested: str = "legacy_rank"
    exemplars_enabled: bool = False
    exemplar_top_k: int = 0


@dataclass(frozen=True)
class _CandidateBuildOutcome:
    record: SkeletonCandidateRecord
    archive_members: tuple[ArchiveMember, ...] = ()


def _merged_manifest_metadata(setup: _RunSetup, **updates: Any) -> dict[str, Any]:
    return {**dict(setup.ledger._manifest.get("metadata", {}) or {}), **updates}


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
    attachment_fingerprints: list[str] = []
    for item in attachments:
        attachment_path = Path(item)
        if attachment_path.is_file():
            attachment_fingerprints.append(
                hashlib.sha256(attachment_path.read_bytes()).hexdigest()
            )
        else:
            attachment_fingerprints.append(
                hashlib.sha256(
                    str(attachment_path.resolve()).encode("utf-8")
                ).hexdigest()
            )
    digest = hashlib.sha256(
        json.dumps(
            {
                "request_text": str(request_text),
                "attachments": attachment_fingerprints,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return f"dt_builder_research_{digest[:12]}"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bundle_metadata(
    bundle_layout: Mapping[str, Path], prompt_manager: PromptManager
) -> dict[str, Any]:
    bundle_root = Path(bundle_layout["root"]).resolve()
    bundle_manifest_path = (
        Path(bundle_layout["manifests"]) / "bundle_manifest.json"
    ).resolve()
    metadata: dict[str, Any] = {
        "bundle_root": str(bundle_root),
        "developer_instructions_sha256": _sha256_text(
            prompt_manager.developer_instructions
        ),
        "component_authoring_instructions_sha256": _sha256_text(
            prompt_manager.component_authoring_instructions
        ),
        "component_verifier_instructions_sha256": _sha256_text(
            prompt_manager.component_verifier_instructions
        ),
    }
    if bundle_manifest_path.is_file():
        metadata["bundle_manifest_path"] = str(bundle_manifest_path)
        metadata["bundle_manifest_sha256"] = _sha256_file(bundle_manifest_path)
    return metadata


def _candidate_record_kwargs(
    *,
    candidate_index: int,
    ledger: CandidateLedger,
    status: str,
    stage2_seed: int,
    seed_templates: Sequence[SeedTemplate],
    selected_skills: Sequence[SkillDefinition],
    attempts: Sequence[CompileAttemptRecord],
    request_pack_path: Path,
    skeleton_draft_path: Path | None = None,
    design_brief_path: Path | None = None,
    authored_package_path: Path | None = None,
    compiled_package_path: Path | None = None,
    compiled_skeleton_path: Path | None = None,
    compile_report_path: Path | None = None,
) -> dict[str, Any]:
    return {
        "candidate_index": candidate_index,
        "candidate_dir": str(ledger.root),
        "status": status,
        "stage2_seed": int(stage2_seed),
        "seed_names": tuple(seed.name for seed in seed_templates),
        "skill_names": tuple(skill.name for skill in selected_skills),
        "compile_attempts": tuple(attempts),
        "request_pack_path": str(request_pack_path),
        "skeleton_draft_path": (
            str(skeleton_draft_path) if skeleton_draft_path is not None else None
        ),
        "design_brief_path": (
            str(design_brief_path) if design_brief_path is not None else None
        ),
        "authored_package_path": (
            str(authored_package_path) if authored_package_path is not None else None
        ),
        "compiled_package_path": (
            str(compiled_package_path) if compiled_package_path is not None else None
        ),
        "compiled_skeleton_path": (
            str(compiled_skeleton_path) if compiled_skeleton_path is not None else None
        ),
        "compile_report_path": (
            str(compile_report_path) if compile_report_path is not None else None
        ),
    }


def _normalized_worker_label(value: str | None, *, fallback: str) -> str:
    text = str(value or "").strip()
    return text or fallback


def _resolve_agentic_authoring_mode(
    value: str | None, *, enable_custom_runtime: bool
) -> str:
    text = str(value or "").strip()
    if text:
        return text
    return "admit" if bool(enable_custom_runtime) else "off"


def _stage2_redesign_settings(
    *,
    enabled: bool,
    candidate_index: int,
    root: Path,
    redesign_worker_client: WorkerClient | None,
    redesign_worker_name: str,
    redesign_safety_worker_client: WorkerClient | None,
    redesign_safety_worker_name: str,
    agentic_authoring_mode: str,
) -> tuple[WorkerClient | None, dict[str, Any], dict[str, Any]]:
    if not enabled:
        return (
            None,
            {
                "builder": "dt_builder_research",
                "candidate_index": int(candidate_index),
                "stage2_redesign_enabled": False,
                "agentic_authoring_mode": str(agentic_authoring_mode),
            },
            {
                "enable_structural_feedback_loop": False,
                "structural_feedback_use_llm": False,
                "force_structural_redesign": False,
                "agentic_authoring_mode": str(agentic_authoring_mode),
            },
        )
    return (
        redesign_worker_client,
        {
            "builder": "dt_builder_research",
            "candidate_index": int(candidate_index),
            "stage2_redesign_enabled": True,
            "stage2_redesign_worker": str(redesign_worker_name),
            "stage2_redesign_safety_worker": str(redesign_safety_worker_name),
            "worker_name": str(redesign_worker_name),
            "worker_cwd": str(root),
            "verifier_client": redesign_safety_worker_client,
            "verifier_name": str(redesign_safety_worker_name),
            "verifier_cwd": str(root),
            "agentic_authoring_mode": str(agentic_authoring_mode),
        },
        {
            "enable_structural_feedback_loop": True,
            "structural_feedback_use_llm": True,
            "structural_feedback_require_real_llm": True,
            "structural_feedback_strict_llm_redesign": True,
            "force_structural_redesign": False,
            "max_structural_redesigns": 1,
            "stage2_redesign_worker": str(redesign_worker_name),
            "stage2_redesign_safety_worker": str(redesign_safety_worker_name),
            "agentic_authoring_mode": str(agentic_authoring_mode),
        },
    )


def _candidate_reference_summary(
    *, catalog: ReferenceCatalog, request_pack: RequestPack
) -> str:
    reference_summary = catalog.render_summary()
    parameter_surface = catalog.render_parameter_surface(
        request_pack.chain_family_candidates
    )
    if parameter_surface:
        return f"{reference_summary}\n\n{parameter_surface}"
    return reference_summary


def _run_candidate_draft_attempt(
    *,
    candidate_index: int,
    attempt_index: int,
    attachments: Sequence[str],
    request_pack: RequestPack,
    seed_templates: Sequence[SeedTemplate],
    exemplars: Sequence[Mapping[str, Any]],
    feedback_history: Sequence[CandidateFeedbackSummary],
    selected_skills: Sequence[SkillDefinition],
    active_agent: AgentSession,
    thread_id: str,
    prompt_manager: PromptManager,
    catalog: ReferenceCatalog,
    ledger: CandidateLedger,
    root: Path,
    prior_draft: SkeletonDraft | None,
    compile_error: str | None,
    three_axis_mode: str,
) -> tuple[Any, SkeletonDraft, Path]:
    attempt_dir = ledger.attempt_dir(attempt_index)
    design_prompt = prompt_manager.build_skeleton_draft_prompt(
        request_pack=request_pack,
        attachments=attachments,
        skills=selected_skills,
        reference_summary=_candidate_reference_summary(
            catalog=catalog, request_pack=request_pack
        ),
        candidate_index=candidate_index,
        seed_templates=seed_templates,
        exemplars=exemplars,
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
        selected_seed_names=tuple(seed.name for seed in seed_templates),
        three_axis_mode=three_axis_mode,
    )
    skeleton_draft_path = _json_dump(
        attempt_dir / "skeleton_draft.json", current_draft.to_dict()
    )
    return design_turn, current_draft, skeleton_draft_path


def _run_architecture_critic(
    *,
    candidate_index: int,
    request_pack: RequestPack,
    skeleton_draft: SkeletonDraft,
    active_agent: AgentSession,
    thread_id: str,
    prompt_manager: PromptManager,
    ledger: CandidateLedger,
    root: Path,
    committee_mode: str,
) -> None:
    if str(committee_mode).strip().lower() == "off":
        return
    prompt = prompt_manager.build_architecture_critic_prompt(
        request_pack=request_pack,
        skeleton_draft=skeleton_draft.to_dict(),
        candidate_index=candidate_index,
    )
    try:
        result = active_agent.run_structured_turn(
            thread_id=thread_id,
            prompt_pack=prompt,
            skills=(),
            cwd=str(root),
        )
    except Exception as exc:
        ledger.write_json(
            ledger.committee_dir / "architecture_critic.json",
            {"skipped": True, "reason": str(exc)},
        )
        return
    if str(getattr(result, "status", "")).strip().lower() != "completed":
        ledger.write_json(
            ledger.committee_dir / "architecture_critic.json",
            {
                "skipped": True,
                "reason": f"committee_turn_status:{getattr(result, 'status', '')}",
            },
        )
        return
    ledger.write_json(ledger.committee_dir / "architecture_critic.json", result.payload)


def _run_redesign_diagnostician(
    *,
    candidate_index: int,
    request_pack: RequestPack,
    stage2_summary: Mapping[str, Any],
    active_agent: AgentSession,
    thread_id: str,
    prompt_manager: PromptManager,
    ledger: CandidateLedger,
    root: Path,
    committee_mode: str,
) -> None:
    if str(committee_mode).strip().lower() != "full":
        return
    legacy_triggered = bool(
        int(dict(stage2_summary).get("redesign_attempts", 0) or 0) > 0
    )
    prompt = prompt_manager.build_redesign_diagnostician_prompt(
        request_pack=request_pack,
        candidate_index=candidate_index,
        stage2_summary=stage2_summary,
    )
    stage_skills = prompt_manager.skill_registry.list(("redesign-diagnostic-playbook",))
    try:
        result = active_agent.run_structured_turn(
            thread_id=thread_id,
            prompt_pack=prompt,
            skills=stage_skills,
            cwd=str(root),
        )
    except Exception as exc:
        ledger.write_json(
            ledger.committee_dir / "redesign_diagnostician.json",
            {"skipped": True, "reason": str(exc)},
        )
        return
    if str(getattr(result, "status", "")).strip().lower() != "completed":
        ledger.write_json(
            ledger.committee_dir / "redesign_diagnostician.json",
            {
                "skipped": True,
                "reason": f"committee_turn_status:{getattr(result, 'status', '')}",
            },
        )
        return
    payload = dict(result.payload)
    payload["legacy_triggered"] = legacy_triggered
    payload["matches_legacy_trigger"] = bool(
        payload.get("should_trigger_legacy_compatible") is legacy_triggered
    )
    ledger.write_json(ledger.committee_dir / "redesign_diagnostician.json", payload)


def _record_candidate_compile_failure(
    *,
    attempt_dir: Path,
    attempt_index: int,
    request_pack_path: Path,
    skeleton_draft_path: Path,
    turn_id: str,
    error: Exception,
) -> tuple[CompileAttemptRecord, str, str]:
    error_text = str(error)
    traceback_text = traceback.format_exc()
    _json_dump(
        attempt_dir / "compile_error.json",
        {"message": error_text, "traceback": traceback_text},
    )
    return (
        CompileAttemptRecord(
            attempt_index=attempt_index,
            status="compile_failed",
            compile_error=error_text,
            request_pack_path=str(request_pack_path),
            skeleton_draft_path=str(skeleton_draft_path),
            metadata={"turn_id": turn_id, "compile_traceback": traceback_text},
        ),
        error_text,
        traceback_text,
    )


def _persist_candidate_compile_outputs(
    *,
    ledger: CandidateLedger,
    final_compile: Mapping[str, Any],
) -> _CompileArtifactPaths:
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
    parameter_admission_report = dict(
        final_compile["compiled_artifacts"].compile_report.get(
            "parameter_admission_report", {}
        )
        or {}
    )
    if parameter_admission_report:
        _json_dump(
            ledger.package_dir / "parameter_admission_report.json",
            parameter_admission_report,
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
    return _CompileArtifactPaths(
        design_brief_path=design_brief_path,
        authored_package_path=authored_package_path,
        compiled_package_path=compiled_package_path,
        compiled_skeleton_path=compiled_skeleton_path,
        compile_report_path=compile_report_path,
    )


def _candidate_compile_failure_record(
    *,
    candidate_index: int,
    ledger: CandidateLedger,
    stage2_seed: int,
    seed_templates: Sequence[SeedTemplate],
    selected_skills: Sequence[SkillDefinition],
    compile_state: _CandidateCompileState,
    request_pack_path: Path,
    compile_error: str,
    compile_traceback: str,
    enable_custom_runtime: bool,
    archive_prompt_metadata: Mapping[str, Any],
) -> SkeletonCandidateRecord:
    feedback_summary = _feedback_from_compile_failure(
        candidate_index=candidate_index,
        seed_templates=seed_templates,
        skills=selected_skills,
        compile_error=compile_error,
    )
    ledger.write_json("feedback/summary.json", feedback_summary.to_dict())
    record = SkeletonCandidateRecord(
        **_candidate_record_kwargs(
            candidate_index=candidate_index,
            ledger=ledger,
            status="compile_failed",
            stage2_seed=int(stage2_seed),
            seed_templates=seed_templates,
            selected_skills=selected_skills,
            attempts=compile_state.attempts,
            request_pack_path=request_pack_path,
            skeleton_draft_path=compile_state.skeleton_draft_path,
        ),
        feedback_summary=feedback_summary,
        metadata={
            "final_compile_error": _normalized_error_text(compile_error),
            "final_compile_traceback": compile_traceback,
            "enable_custom_runtime": bool(enable_custom_runtime),
            **dict(archive_prompt_metadata or {}),
        },
    )
    ledger.write_json("candidate.json", record.to_dict())
    return record


def _run_candidate_compile_loop(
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
    stage2_seed: int,
    stage2_requirements: Mapping[str, Any],
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    component_synthesis_workers: int,
    worker_client: WorkerClient | None,
    worker_name: str,
    verifier_client: WorkerClient | None,
    verifier_name: str,
    three_axis_mode: str,
    committee_mode: str,
    exemplars: Sequence[Mapping[str, Any]],
    archive_prompt_metadata: Mapping[str, Any],
) -> tuple[
    Sequence[SkillDefinition], _CandidateCompileState, SkeletonCandidateRecord | None
]:
    selected_skills = _candidate_skills_v2(
        registry=registry,
        base_skills=base_design_skills,
        seed_templates=seed_templates,
    )
    compile_state = _CandidateCompileState()
    for attempt_index in range(1, max(1, int(repair_attempts)) + 2):
        attempt_dir = ledger.attempt_dir(attempt_index)
        design_turn, current_draft, compile_state.skeleton_draft_path = (
            _run_candidate_draft_attempt(
                candidate_index=candidate_index,
                attempt_index=attempt_index,
                attachments=attachments,
                request_pack=request_pack,
                seed_templates=seed_templates,
                exemplars=exemplars,
                feedback_history=feedback_history,
                selected_skills=selected_skills,
                active_agent=active_agent,
                thread_id=thread_id,
                prompt_manager=prompt_manager,
                catalog=catalog,
                ledger=ledger,
                root=root,
                prior_draft=compile_state.prior_draft,
                compile_error=(
                    compile_state.attempts[-1].compile_error
                    if compile_state.attempts
                    else None
                ),
                three_axis_mode=three_axis_mode,
            )
        )
        compile_state.prior_draft = current_draft
        _run_architecture_critic(
            candidate_index=candidate_index,
            request_pack=request_pack,
            skeleton_draft=current_draft,
            active_agent=active_agent,
            thread_id=thread_id,
            prompt_manager=prompt_manager,
            ledger=ledger,
            root=root,
            committee_mode=committee_mode,
        )
        try:
            compile_state.final_compile = _compile_package_from_skeleton_draft(
                request_text=request_text,
                attachments=attachments,
                request_pack=request_pack,
                skeleton_draft=current_draft,
                selected_skills=[item.name for item in selected_skills],
                selected_seeds=[seed.name for seed in seed_templates],
                agentic_authoring_mode=agentic_authoring_mode,
                enable_custom_runtime=enable_custom_runtime,
                component_synthesis_workers=component_synthesis_workers,
                worker_client=worker_client,
                worker_name=worker_name,
                verifier_client=verifier_client,
                verifier_name=verifier_name,
                cwd=str(root),
                runtime_requirements=stage2_requirements,
            )
        except Exception as exc:
            attempt, error_text, traceback_text = _record_candidate_compile_failure(
                attempt_dir=attempt_dir,
                attempt_index=attempt_index,
                request_pack_path=request_pack_path,
                skeleton_draft_path=compile_state.skeleton_draft_path,
                turn_id=design_turn.turn_id,
                error=exc,
            )
            compile_state.attempts.append(attempt)
            if attempt_index > int(repair_attempts):
                return (
                    selected_skills,
                    compile_state,
                    _candidate_compile_failure_record(
                        candidate_index=candidate_index,
                        ledger=ledger,
                        stage2_seed=stage2_seed,
                        seed_templates=seed_templates,
                        selected_skills=selected_skills,
                        compile_state=compile_state,
                        request_pack_path=request_pack_path,
                        compile_error=error_text,
                        compile_traceback=traceback_text,
                        enable_custom_runtime=enable_custom_runtime,
                        archive_prompt_metadata=archive_prompt_metadata,
                    ),
                )
            continue
        compile_state.artifacts = _persist_candidate_compile_outputs(
            ledger=ledger,
            final_compile=compile_state.final_compile,
        )
        compile_state.attempts.append(
            CompileAttemptRecord(
                attempt_index=attempt_index,
                status="ok",
                request_pack_path=str(request_pack_path),
                skeleton_draft_path=str(compile_state.skeleton_draft_path),
                design_brief_path=str(compile_state.artifacts.design_brief_path),
                compiled_skeleton_path=str(
                    compile_state.artifacts.compiled_skeleton_path
                ),
                compile_report_path=str(compile_state.artifacts.compile_report_path),
                metadata={"turn_id": design_turn.turn_id},
            )
        )
        break
    return selected_skills, compile_state, None


def _require_candidate_compile_state(
    compile_state: _CandidateCompileState,
) -> tuple[dict[str, Any], Path, _CompileArtifactPaths]:
    if (
        compile_state.final_compile is None
        or compile_state.skeleton_draft_path is None
        or compile_state.artifacts is None
    ):
        raise RuntimeError("candidate_compile_state_incomplete")
    return (
        compile_state.final_compile,
        compile_state.skeleton_draft_path,
        compile_state.artifacts,
    )


def _candidate_stage2_metadata(
    *,
    final_compile: Mapping[str, Any],
    seed_templates: Sequence[SeedTemplate],
    selected_skills: Sequence[SkillDefinition],
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    enable_stage2_redesign: bool,
    redesign_worker_name: str,
    redesign_safety_worker_name: str,
    archive_prompt_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "selected_seed_names": [seed.name for seed in seed_templates],
        "selected_skill_names": [skill.name for skill in selected_skills],
        "agentic_authoring_mode": str(agentic_authoring_mode),
        "enable_custom_runtime": bool(enable_custom_runtime),
        "stage2_redesign_enabled": bool(enable_stage2_redesign),
        "stage2_redesign_worker": str(redesign_worker_name),
        "stage2_redesign_safety_worker": str(redesign_safety_worker_name),
        "custom_component_count": len(final_compile.get("custom_components", ())),
        "custom_component_names": [
            str(getattr(item, "name", ""))
            for item in final_compile.get("custom_components", ())
            if str(getattr(item, "name", "")).strip()
        ],
        **dict(archive_prompt_metadata or {}),
    }


def _archive_frontier_outputs(
    *,
    ledger: CandidateLedger,
    candidate_index: int,
    final_compile: Mapping[str, Any],
    artifacts: _CompileArtifactPaths,
    stage2: Any,
) -> tuple[list[dict[str, Any]], int | None, Path, tuple[ArchiveMember, ...]]:
    frontier, source_iteration_index = extract_stage2_frontier(stage2)
    local_frontier_path = _json_dump(
        ledger.optimize_dir / "local_frontier.json",
        local_frontier_payload(frontier, source_iteration_index=source_iteration_index),
    )
    archive_members = build_archive_members(
        frontier=frontier,
        source_iteration_index=source_iteration_index,
        candidate_index=candidate_index,
        candidate_dir=str(ledger.root),
        compiled_skeleton=final_compile["compiled_skeleton"],
        compiled_scoring_plan=dict(
            getattr(stage2.final_compiled_package, "scoring_plan", {}) or {}
        ),
        source_paths={
            "candidate_json": str(ledger.root / "candidate.json"),
            "local_frontier": str(local_frontier_path),
            "score_report": str(ledger.optimize_dir / "score_report.json"),
            "optimization_summary": str(ledger.optimize_dir / "stage2_summary.json"),
            "compiled_skeleton": str(artifacts.compiled_skeleton_path),
        },
    )
    return frontier, source_iteration_index, local_frontier_path, archive_members


def _stage2_failed_candidate_record(
    *,
    candidate_index: int,
    ledger: CandidateLedger,
    stage2_seed: int,
    seed_templates: Sequence[SeedTemplate],
    selected_skills: Sequence[SkillDefinition],
    compile_state: _CandidateCompileState,
    request_pack_path: Path,
    final_compile: Mapping[str, Any],
    skeleton_draft_path: Path,
    artifacts: _CompileArtifactPaths,
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    enable_stage2_redesign: bool,
    redesign_worker_name: str,
    redesign_safety_worker_name: str,
    stage2_error: Exception,
    archive_prompt_metadata: Mapping[str, Any],
) -> _CandidateBuildOutcome:
    traceback_text = traceback.format_exc()
    stage2_error_path = _json_dump(
        ledger.optimize_dir / "stage2_error.json",
        {"message": str(stage2_error), "traceback": traceback_text},
    )
    feedback_summary = _feedback_from_stage2_failure(
        candidate_index=candidate_index,
        seed_templates=seed_templates,
        skills=selected_skills,
        stage2_error=str(stage2_error),
    )
    ledger.write_json("feedback/summary.json", feedback_summary.to_dict())
    record = SkeletonCandidateRecord(
        **_candidate_record_kwargs(
            candidate_index=candidate_index,
            ledger=ledger,
            status="stage2_failed",
            stage2_seed=int(stage2_seed),
            seed_templates=seed_templates,
            selected_skills=selected_skills,
            attempts=compile_state.attempts,
            request_pack_path=request_pack_path,
            skeleton_draft_path=skeleton_draft_path,
            design_brief_path=artifacts.design_brief_path,
            authored_package_path=artifacts.authored_package_path,
            compiled_package_path=artifacts.compiled_package_path,
            compiled_skeleton_path=artifacts.compiled_skeleton_path,
            compile_report_path=artifacts.compile_report_path,
        ),
        compiled_skeleton=_compiled_skeleton_artifact(
            final_compile["compiled_skeleton"]
        ),
        feedback_summary=feedback_summary,
        metadata={
            **_candidate_stage2_metadata(
                final_compile=final_compile,
                seed_templates=seed_templates,
                selected_skills=selected_skills,
                agentic_authoring_mode=agentic_authoring_mode,
                enable_custom_runtime=enable_custom_runtime,
                enable_stage2_redesign=enable_stage2_redesign,
                redesign_worker_name=redesign_worker_name,
                redesign_safety_worker_name=redesign_safety_worker_name,
                archive_prompt_metadata=archive_prompt_metadata,
            ),
            "stage2_error_path": str(stage2_error_path),
            "final_stage2_error": _normalized_error_text(stage2_error),
            "final_stage2_traceback": traceback_text,
        },
    )
    ledger.write_json("candidate.json", record.to_dict())
    return _CandidateBuildOutcome(record=record)


def _stage2_succeeded_candidate_record(
    *,
    candidate_index: int,
    ledger: CandidateLedger,
    stage2_seed: int,
    seed_templates: Sequence[SeedTemplate],
    selected_skills: Sequence[SkillDefinition],
    compile_state: _CandidateCompileState,
    request_pack_path: Path,
    final_compile: Mapping[str, Any],
    skeleton_draft_path: Path,
    artifacts: _CompileArtifactPaths,
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    enable_stage2_redesign: bool,
    redesign_worker_name: str,
    redesign_safety_worker_name: str,
    stage2: Any,
    archive_prompt_metadata: Mapping[str, Any],
) -> _CandidateBuildOutcome:
    stage2_records = list(getattr(stage2, "records", []) or [])
    redesign_payload_path = _json_dump(
        ledger.optimize_dir / "stage2_redesign.json",
        _stage2_redesign_payload(stage2_records),
    )
    skeleton_journal_path = _json_dump(
        ledger.optimize_dir / "stage2_skeleton_journal.json",
        _stage2_skeleton_journal(stage2_records),
    )
    package_journal_path = _json_dump(
        ledger.optimize_dir / "stage2_package_journal.json",
        _stage2_package_journal(stage2_records),
    )
    feedback_payload_path = _json_dump(
        ledger.optimize_dir / "stage2_feedback_payload.json",
        _stage2_feedback_payload(stage2_records),
    )
    _, _, local_frontier_path, archive_members = _archive_frontier_outputs(
        ledger=ledger,
        candidate_index=candidate_index,
        final_compile=final_compile,
        artifacts=artifacts,
        stage2=stage2,
    )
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
        **_candidate_record_kwargs(
            candidate_index=candidate_index,
            ledger=ledger,
            status="evaluated",
            stage2_seed=int(stage2_seed),
            seed_templates=seed_templates,
            selected_skills=selected_skills,
            attempts=compile_state.attempts,
            request_pack_path=request_pack_path,
            skeleton_draft_path=skeleton_draft_path,
            design_brief_path=artifacts.design_brief_path,
            authored_package_path=artifacts.authored_package_path,
            compiled_package_path=artifacts.compiled_package_path,
            compiled_skeleton_path=artifacts.compiled_skeleton_path,
            compile_report_path=artifacts.compile_report_path,
        ),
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
            **_candidate_stage2_metadata(
                final_compile=final_compile,
                seed_templates=seed_templates,
                selected_skills=selected_skills,
                agentic_authoring_mode=agentic_authoring_mode,
                enable_custom_runtime=enable_custom_runtime,
                enable_stage2_redesign=enable_stage2_redesign,
                redesign_worker_name=redesign_worker_name,
                redesign_safety_worker_name=redesign_safety_worker_name,
                archive_prompt_metadata=archive_prompt_metadata,
            ),
            "stage2_redesign_path": str(redesign_payload_path),
            "stage2_skeleton_journal_path": str(skeleton_journal_path),
            "stage2_package_journal_path": str(package_journal_path),
            "stage2_feedback_payload_path": str(feedback_payload_path),
            "local_frontier_path": str(local_frontier_path),
            "archive_member_count": len(archive_members),
            "archive_bucket_key": (
                archive_members[0].bucket_key if archive_members else None
            ),
            "stage2_redesign_event_count": int(
                stage2.summary.get("redesign_events", 0) or 0
            ),
            "stage2_redesign_attempt_count": int(
                stage2.summary.get("redesign_attempts", 0) or 0
            ),
        },
    )
    ledger.write_json("candidate.json", record.to_dict())
    return _CandidateBuildOutcome(record=record, archive_members=archive_members)


def _evaluate_candidate_stage2(
    *,
    candidate_index: int,
    request_pack_path: Path,
    stage2_max_iterations: int,
    stage2_seed: int,
    seed_templates: Sequence[SeedTemplate],
    selected_skills: Sequence[SkillDefinition],
    ledger: CandidateLedger,
    root: Path,
    compile_state: _CandidateCompileState,
    stage2_requirements: Mapping[str, Any],
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    enable_stage2_redesign: bool,
    redesign_worker_client: WorkerClient | None,
    redesign_worker_name: str,
    redesign_safety_worker_client: WorkerClient | None,
    redesign_safety_worker_name: str,
    archive_prompt_metadata: Mapping[str, Any],
) -> _CandidateBuildOutcome:
    final_compile, skeleton_draft_path, artifacts = _require_candidate_compile_state(
        compile_state
    )
    redesign_worker, redesign_context, redesign_requirements = (
        _stage2_redesign_settings(
            enabled=bool(enable_stage2_redesign),
            candidate_index=candidate_index,
            root=root,
            redesign_worker_client=redesign_worker_client,
            redesign_worker_name=redesign_worker_name,
            redesign_safety_worker_client=redesign_safety_worker_client,
            redesign_safety_worker_name=redesign_safety_worker_name,
            agentic_authoring_mode=agentic_authoring_mode,
        )
    )
    extra_stage2_requirements = {
        **dict(stage2_requirements or {}),
        **dict(redesign_requirements or {}),
    }
    try:
        stage2 = run_stage2_package_pipeline(
            authored_package=final_compile["authored_package"],
            compiled_package=final_compile["compiled_artifacts"].compiled_package,
            baseline_kpis=dict(final_compile.get("baseline_kpis") or {}),
            max_iterations=int(stage2_max_iterations),
            seed=int(stage2_seed),
            redesign_worker=redesign_worker,
            redesign_context=redesign_context,
            extra_requirements=extra_stage2_requirements,
        )
    except Exception as exc:
        return _stage2_failed_candidate_record(
            candidate_index=candidate_index,
            ledger=ledger,
            stage2_seed=stage2_seed,
            seed_templates=seed_templates,
            selected_skills=selected_skills,
            compile_state=compile_state,
            request_pack_path=request_pack_path,
            final_compile=final_compile,
            skeleton_draft_path=skeleton_draft_path,
            artifacts=artifacts,
            agentic_authoring_mode=agentic_authoring_mode,
            enable_custom_runtime=enable_custom_runtime,
            enable_stage2_redesign=enable_stage2_redesign,
            redesign_worker_name=redesign_worker_name,
            redesign_safety_worker_name=redesign_safety_worker_name,
            stage2_error=exc,
            archive_prompt_metadata=archive_prompt_metadata,
        )
    return _stage2_succeeded_candidate_record(
        candidate_index=candidate_index,
        ledger=ledger,
        stage2_seed=stage2_seed,
        seed_templates=seed_templates,
        selected_skills=selected_skills,
        compile_state=compile_state,
        request_pack_path=request_pack_path,
        final_compile=final_compile,
        skeleton_draft_path=skeleton_draft_path,
        artifacts=artifacts,
        agentic_authoring_mode=agentic_authoring_mode,
        enable_custom_runtime=enable_custom_runtime,
        enable_stage2_redesign=enable_stage2_redesign,
        redesign_worker_name=redesign_worker_name,
        redesign_safety_worker_name=redesign_safety_worker_name,
        stage2=stage2,
        archive_prompt_metadata=archive_prompt_metadata,
    )


def _validate_run_build_inputs(
    *,
    candidate_budget: int,
    stage2_max_iterations: int,
    repair_attempts: int,
    component_synthesis_workers: int = 1,
    enable_global_archive: bool = False,
    archive_strategy: str | None = None,
    exemplar_top_k: int | None = None,
) -> None:
    if int(candidate_budget) < 1:
        raise ValueError("candidate_budget_must_be_positive")
    if int(stage2_max_iterations) < 1:
        raise ValueError("stage2_max_iterations_must_be_positive")
    if int(repair_attempts) < 0:
        raise ValueError("repair_attempts_must_be_non_negative")
    if int(component_synthesis_workers) < 1:
        raise ValueError("component_synthesis_workers_must_be_positive")
    if exemplar_top_k is not None and int(exemplar_top_k) < 1:
        raise ValueError("exemplar_top_k_must_be_positive")
    if exemplar_top_k is not None and not bool(enable_global_archive):
        raise ValueError("exemplar_top_k_requires_global_archive")
    if (
        archive_strategy is not None
        and str(archive_strategy) != "legacy_rank"
        and not bool(enable_global_archive)
    ):
        raise ValueError("archive_strategy_requires_global_archive")


def _resolve_archive_config(
    *,
    enable_global_archive: bool,
    archive_strategy: str | None,
    exemplar_top_k: int | None,
) -> _ArchiveConfig:
    if not bool(enable_global_archive):
        return _ArchiveConfig()
    resolved_top_k = 3 if exemplar_top_k is None else int(exemplar_top_k)
    return _ArchiveConfig(
        enabled=True,
        strategy_requested=str(archive_strategy or "top_k"),
        exemplars_enabled=True,
        exemplar_top_k=resolved_top_k,
    )


def _archive_manifest_metadata(
    *,
    archive_config: _ArchiveConfig,
    archive_state: ArchiveState | None = None,
    strategy_effective: str | None = None,
    fallback_reason: str | None = None,
    paths: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    if not archive_config.enabled:
        return None
    metadata: dict[str, Any] = {
        "enabled": True,
        "strategy_requested": str(archive_config.strategy_requested),
        "strategy_effective": str(
            strategy_effective or archive_config.strategy_requested
        ),
        "bucket_count": int(
            archive_state.bucket_count if archive_state is not None else 0
        ),
        "member_count": int(
            archive_state.member_count if archive_state is not None else 0
        ),
        "exemplars_enabled": bool(archive_config.exemplars_enabled),
        "exemplar_top_k": int(archive_config.exemplar_top_k),
    }
    if fallback_reason:
        metadata["fallback_reason"] = str(fallback_reason)
    if paths:
        metadata["paths"] = {str(key): str(value) for key, value in paths.items()}
    return metadata


def _archive_artifact_paths(ledger: RunLedger) -> dict[str, str]:
    return {
        "archive_state": str(ledger.archive_state_path),
        "archive_exemplar_history": str(ledger.exemplar_history_path),
        "archive_selection_summary": str(ledger.selection_summary_path),
        "archive_hypervolume_history": str(ledger.hypervolume_history_path),
    }


def _update_archive_manifest(
    *,
    setup: _RunSetup,
    archive_config: _ArchiveConfig,
    archive_state: ArchiveState,
    archive_paths: Mapping[str, str],
    strategy_effective: str | None = None,
    fallback_reason: str | None = None,
) -> None:
    if not archive_config.enabled:
        return
    setup.ledger.update_manifest(
        metadata=_merged_manifest_metadata(
            setup,
            archive=_archive_manifest_metadata(
                archive_config=archive_config,
                archive_state=archive_state,
                strategy_effective=strategy_effective,
                fallback_reason=fallback_reason,
                paths=archive_paths,
            ),
        )
    )


def _initialize_archive_tracking(
    *,
    setup: _RunSetup,
    archive_config: _ArchiveConfig,
) -> tuple[ArchiveState, dict[str, str], list[dict[str, Any]]]:
    archive_state = new_archive_state(
        enabled=archive_config.enabled,
        strategy_requested=archive_config.strategy_requested,
        exemplars_enabled=archive_config.exemplars_enabled,
        exemplar_top_k=archive_config.exemplar_top_k,
    )
    archive_paths = _archive_artifact_paths(setup.ledger)
    exemplar_history: list[dict[str, Any]] = []
    if archive_config.enabled:
        setup.ledger.save_archive_state(archive_state.to_dict())
        setup.ledger.save_exemplar_history(exemplar_history)
        _update_archive_manifest(
            setup=setup,
            archive_config=archive_config,
            archive_state=archive_state,
            archive_paths=archive_paths,
        )
    return archive_state, archive_paths, exemplar_history


def _candidate_archive_prompt_payload(
    *,
    candidate_index: int,
    candidate_ledger: CandidateLedger,
    archive_state: ArchiveState,
    archive_config: _ArchiveConfig,
) -> tuple[tuple[Mapping[str, Any], ...], dict[str, Any], dict[str, Any] | None]:
    if not archive_config.enabled:
        return tuple(), {}, None
    payload = exemplar_payload(archive_state, top_k=archive_config.exemplar_top_k)
    prompt_exemplars_path = candidate_ledger.write_json(
        candidate_ledger.prompts_dir / "skeleton_draft_exemplars.json",
        payload,
    )
    return (
        tuple(payload.get("members", []) or ()),
        {
            "prompt_exemplars_path": str(prompt_exemplars_path),
            "exemplar_bucket_key": payload.get("selected_bucket_key"),
            "exemplar_fallback_reason": payload.get("fallback_reason"),
        },
        {
            "candidate_index": int(candidate_index),
            "path": str(prompt_exemplars_path),
            **payload,
        },
    )


def _phase3_seed_templates(
    seed_templates: Sequence[SeedTemplate], *, three_axis_mode: str
) -> tuple[SeedTemplate, ...]:
    if str(three_axis_mode).strip().lower() != "off":
        return tuple(seed_templates)
    return tuple(
        seed for seed in seed_templates if str(seed.name) != "evaluation-three-axis"
    )


def _merge_candidate_archive_state(
    *,
    setup: _RunSetup,
    archive_state: ArchiveState,
    archive_members: Sequence[ArchiveMember],
    archive_config: _ArchiveConfig,
    archive_paths: Mapping[str, str],
) -> ArchiveState:
    if not archive_config.enabled or not archive_members:
        return archive_state
    merged_state = merge_archive_state(archive_state, archive_members)
    setup.ledger.save_archive_state(merged_state.to_dict())
    _update_archive_manifest(
        setup=setup,
        archive_config=archive_config,
        archive_state=merged_state,
        archive_paths=archive_paths,
    )
    return merged_state


def _initialize_run_setup(
    *,
    request_text: str,
    attachments: Sequence[str],
    output_dir: str | None,
    bench_output: str | None,
    candidate_budget: int,
    stage2_max_iterations: int,
    seed: int,
    repair_attempts: int,
    model: str,
    enable_custom_runtime: bool,
) -> _RunSetup:
    root = project_root()
    run_dir = _run_dir(output_dir)
    ledger = RunLedger(run_dir)
    bundle_layout = app_bundle_layout(__file__)
    registry = SkillRegistry(bundle_layout["skills"])
    catalog = ReferenceCatalog(root)
    prompt_manager = PromptManager(registry)
    bundle_metadata = _bundle_metadata(bundle_layout, prompt_manager)
    run_manifest_path = ledger.init_manifest(
        RunManifest(
            run_id=_run_id(request_text, attachments),
            run_dir=str(run_dir),
            created_at_utc=utc_now_iso(),
            status="running",
            model=str(model),
            enable_custom_runtime=bool(enable_custom_runtime),
            metadata=bundle_metadata,
            seed=int(seed),
            candidate_budget=int(candidate_budget),
            stage2_max_iterations=int(stage2_max_iterations),
            repair_attempts=int(repair_attempts),
            request_text=str(request_text),
            attachments=tuple(str(Path(item).resolve()) for item in attachments),
        )
    )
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
    telemetry_writer = create_telemetry_writer(
        bench_output,
        default_root=run_dir,
    )
    if telemetry_writer is not None:
        telemetry_writer.emit(
            "research_build_started",
            command="research_build",
            run_dir=str(run_dir),
            bench_root=str(telemetry_writer.root),
            seed=int(seed),
            candidate_budget=int(candidate_budget),
            stage2_max_iterations=int(stage2_max_iterations),
        )
    return _RunSetup(
        root=root,
        run_dir=run_dir,
        ledger=ledger,
        bundle_layout=bundle_layout,
        registry=registry,
        catalog=catalog,
        prompt_manager=prompt_manager,
        run_manifest_path=run_manifest_path,
        bundle_metadata=bundle_metadata,
        telemetry_writer=telemetry_writer,
    )


def _resolve_active_agent(
    *,
    agent: AgentSession | None,
    model: str,
    reasoning_effort: str,
    auth_mode: str,
    root: Path,
) -> tuple[AgentSession, bool]:
    if agent is not None:
        return agent, False
    auth_mode_text = str(auth_mode)
    if auth_mode_text not in {"chatgpt", "api_key", "auto"}:
        auth_mode_text = "chatgpt"
    resolved_auth_mode = cast(
        Literal["chatgpt", "api_key", "auto"],
        auth_mode_text,
    )
    return (
        CodexAppServerAgent(
            AppServerConfig(
                model=model,
                reasoning_effort=str(reasoning_effort),
                runtime_root=str(root / ".runtime"),
                cwd=str(root),
                auth_mode=resolved_auth_mode,
            )
        ),
        True,
    )


def _start_run_session(
    *,
    setup: _RunSetup,
    active_agent: AgentSession,
) -> str:
    thread_id = active_agent.start_thread(
        cwd=str(setup.root),
        developer_instructions=setup.prompt_manager.developer_instructions,
    )
    setup.ledger.update_manifest(thread_id=thread_id)
    setup.ledger.set_stage_status("transport", "ok", thread_id=thread_id)
    setup.ledger.write_json(
        setup.ledger.skills_dir / "discovered_by_app_server.json",
        active_agent.list_available_skills(
            cwd=str(setup.root),
            extra_skill_root=str(setup.bundle_layout["skills"]),
        ),
    )
    return thread_id


def _run_request_pack_phase(
    *,
    setup: _RunSetup,
    active_agent: AgentSession,
    thread_id: str,
    request_text: str,
    attachments: Sequence[str],
    skill_names: Sequence[str] | None,
) -> _RequestPhaseResult:
    intake_skills = setup.registry.select(
        explicit_names=skill_names,
        request_text=request_text,
        attachments=attachments,
    )
    setup.ledger.update_manifest(selected_skills=[item.name for item in intake_skills])
    setup.ledger.write_json(
        setup.ledger.skills_dir / "selected_request_skills.json",
        {"skills": [item.to_dict() for item in intake_skills]},
    )
    request_prompt = setup.prompt_manager.build_request_pack_prompt(
        request_text=request_text,
        attachments=attachments,
        skills=intake_skills,
        reference_summary=setup.catalog.render_summary(),
    )
    setup.ledger.update_manifest(
        metadata=_merged_manifest_metadata(
            setup,
            request_prompt_sha256=_sha256_text(request_prompt.prompt_text),
        )
    )
    setup.ledger.set_stage_status("request_pack", "running")
    request_turn = active_agent.run_structured_turn(
        thread_id=thread_id,
        prompt_pack=request_prompt,
        skills=intake_skills,
        cwd=str(setup.root),
    )
    _write_request_turn_v2(
        ledger=setup.ledger, prompt_pack=request_prompt, turn_result=request_turn
    )
    request_pack = _normalize_request_pack(request_turn.payload, attachments)
    request_pack_path = setup.ledger.write_json(
        setup.ledger.request_dir / "request_pack.json", request_pack.to_dict()
    )
    setup.ledger.set_stage_status(
        "request_pack",
        "ok",
        turn_id=request_turn.turn_id,
        skill_names=[item.name for item in intake_skills],
    )
    if setup.telemetry_writer is not None:
        setup.telemetry_writer.emit(
            "request_pack_completed",
            command="research_build",
            run_dir=str(setup.run_dir),
            request_pack_path=str(request_pack_path),
            selected_skill_count=len(intake_skills),
        )
    base_design_skills = tuple(
        setup.registry.select(
            explicit_names=skill_names,
            request_text=request_text,
            attachments=attachments,
            chain_family_candidates=request_pack.chain_family_candidates,
        )
    )
    setup.ledger.write_json(
        setup.ledger.skills_dir / "selected_design_skills.json",
        {"skills": [item.to_dict() for item in base_design_skills]},
    )
    return _RequestPhaseResult(
        request_pack=request_pack,
        request_pack_path=request_pack_path,
        base_design_skills=base_design_skills,
    )


def _configure_worker_clients(
    *,
    setup: _RunSetup,
    active_agent: AgentSession,
    enable_custom_runtime: bool,
    enable_stage2_redesign: bool,
    stage2_redesign_worker: str,
    stage2_redesign_safety_worker: str,
    reasoning_effort: str,
) -> _WorkerClients:
    writer_worker_client: AppServerWorkerClient | None = None
    verifier_worker_client: AppServerWorkerClient | None = None
    redesign_worker_client: AppServerWorkerClient | None = None
    redesign_safety_worker_client: AppServerWorkerClient | None = None
    if bool(enable_custom_runtime):
        writer_worker_client = AppServerWorkerClient(
            agent=active_agent,  # type: ignore[arg-type]
            developer_instructions=setup.prompt_manager.component_authoring_instructions,
            default_cwd=str(setup.root),
        )
        verifier_worker_client = AppServerWorkerClient(
            agent=active_agent,  # type: ignore[arg-type]
            developer_instructions=setup.prompt_manager.component_verifier_instructions,
            default_cwd=str(setup.root),
        )
    if bool(enable_stage2_redesign):
        redesign_worker_client = AppServerWorkerClient(
            agent=active_agent,  # type: ignore[arg-type]
            developer_instructions=setup.prompt_manager.developer_instructions,
            default_cwd=str(setup.root),
        )
        redesign_safety_worker_client = AppServerWorkerClient(
            agent=active_agent,  # type: ignore[arg-type]
            developer_instructions=setup.prompt_manager.developer_instructions,
            default_cwd=str(setup.root),
        )
    setup.ledger.update_manifest(
        metadata=_merged_manifest_metadata(
            setup,
            enable_custom_runtime=bool(enable_custom_runtime),
            enable_stage2_redesign=bool(enable_stage2_redesign),
            stage2_redesign_worker=str(stage2_redesign_worker),
            stage2_redesign_safety_worker=str(stage2_redesign_safety_worker),
            reasoning_effort=str(reasoning_effort),
            **setup.bundle_metadata,
        )
    )
    return _WorkerClients(
        writer=writer_worker_client,
        verifier=verifier_worker_client,
        redesign=redesign_worker_client,
        redesign_safety=redesign_safety_worker_client,
    )


def _run_candidate_search_phase(
    *,
    setup: _RunSetup,
    active_agent: AgentSession,
    thread_id: str,
    request_text: str,
    attachments: Sequence[str],
    request_phase: _RequestPhaseResult,
    candidate_budget: int,
    stage2_max_iterations: int,
    stage2_requirements: Mapping[str, Any],
    seed: int,
    repair_attempts: int,
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    component_synthesis_workers: int,
    three_axis_mode: str,
    committee_mode: str,
    enable_stage2_redesign: bool,
    worker_clients: _WorkerClients,
    stage2_redesign_worker: str,
    stage2_redesign_safety_worker: str,
    archive_config: _ArchiveConfig,
) -> tuple[list[SkeletonCandidateRecord], ArchiveState]:
    feedback_history: list[CandidateFeedbackSummary] = []
    candidates: list[SkeletonCandidateRecord] = []
    archive_state, archive_paths, exemplar_history = _initialize_archive_tracking(
        setup=setup,
        archive_config=archive_config,
    )
    redesign_worker_name = _normalized_worker_label(
        stage2_redesign_worker, fallback="codex_app_server"
    )
    redesign_safety_worker_name = _normalized_worker_label(
        stage2_redesign_safety_worker, fallback="codex_app_server"
    )
    for candidate_index in range(1, int(candidate_budget) + 1):
        seed_templates = _phase3_seed_templates(
            setup.catalog.bundle_for_candidate(
                request_phase.request_pack,
                candidate_index=candidate_index,
            ),
            three_axis_mode=three_axis_mode,
        )
        setup.ledger.set_stage_status(
            "candidate_search",
            "running",
            candidate_index=candidate_index,
            seed_names=[seed.name for seed in seed_templates],
        )
        candidate_ledger = setup.ledger.candidate(candidate_index)
        exemplars, archive_prompt_metadata, exemplar_history_entry = (
            _candidate_archive_prompt_payload(
                candidate_index=candidate_index,
                candidate_ledger=candidate_ledger,
                archive_state=archive_state,
                archive_config=archive_config,
            )
        )
        if exemplar_history_entry is not None:
            exemplar_history.append(exemplar_history_entry)
            setup.ledger.save_exemplar_history(exemplar_history)
        candidate_inputs = _CandidateBuildInputs(
            request_text=request_text,
            attachments=attachments,
            request_pack=request_phase.request_pack,
            request_pack_path=request_phase.request_pack_path,
            base_design_skills=request_phase.base_design_skills,
            feedback_history=tuple(feedback_history),
            active_agent=active_agent,
            thread_id=thread_id,
            prompt_manager=setup.prompt_manager,
            catalog=setup.catalog,
            registry=setup.registry,
            root=setup.root,
            repair_attempts=int(repair_attempts),
            stage2_max_iterations=int(stage2_max_iterations),
            stage2_requirements=dict(stage2_requirements or {}),
            agentic_authoring_mode=str(agentic_authoring_mode),
            enable_custom_runtime=bool(enable_custom_runtime),
            component_synthesis_workers=int(component_synthesis_workers),
            three_axis_mode=str(three_axis_mode),
            committee_mode=str(committee_mode),
            worker_client=worker_clients.writer,
            worker_name="codex_app_server",
            verifier_client=worker_clients.verifier,
            verifier_name="codex_app_server",
            enable_stage2_redesign=bool(enable_stage2_redesign),
            redesign_worker_client=worker_clients.redesign,
            redesign_worker_name=redesign_worker_name,
            redesign_safety_worker_client=worker_clients.redesign_safety,
            redesign_safety_worker_name=redesign_safety_worker_name,
            exemplars=exemplars,
            archive_prompt_metadata=archive_prompt_metadata,
        )
        candidate_outcome = _build_candidate_v2(
            candidate_index=candidate_index,
            seed_templates=seed_templates,
            ledger=candidate_ledger,
            stage2_seed=_candidate_stage2_seed(
                seed=int(seed), candidate_index=candidate_index
            ),
            inputs=candidate_inputs,
        )
        record = candidate_outcome.record
        candidates.append(record)
        archive_state = _merge_candidate_archive_state(
            setup=setup,
            archive_state=archive_state,
            archive_members=candidate_outcome.archive_members,
            archive_config=archive_config,
            archive_paths=archive_paths,
        )
        if record.feedback_summary is not None:
            feedback_history.append(record.feedback_summary)
        setup.ledger.set_candidates([item.to_summary_dict() for item in candidates])
        setup.ledger.set_stage_status(
            "candidate_search",
            "ok",
            candidate_index=candidate_index,
            candidate_status=record.status,
        )
        if setup.telemetry_writer is not None:
            setup.telemetry_writer.emit(
                "candidate_completed",
                command="research_build",
                run_dir=str(setup.run_dir),
                candidate_index=int(candidate_index),
                status=str(record.status),
            )
    return candidates, archive_state


def _summarize_candidates(
    *,
    candidates: Sequence[SkeletonCandidateRecord],
    winner_index: int,
) -> list[dict[str, Any]]:
    summarized_candidates: list[dict[str, Any]] = []
    for record in candidates:
        summary = record.to_summary_dict()
        summary["selected"] = record.candidate_index == winner_index
        summarized_candidates.append(summary)
    return summarized_candidates


def _exemplar_selection_count(
    candidates: Sequence[SkeletonCandidateRecord],
) -> int:
    return sum(
        1
        for record in candidates
        if (
            record.metadata.get("exemplar_bucket_key") is not None
            and str(record.metadata.get("exemplar_bucket_key")).strip()
        )
    )


def _deliverables_from_mirror(
    *,
    run_manifest_path: Path,
    request_pack_path: Path,
    mirrored: Mapping[str, Path],
    ledger: RunLedger | None = None,
    archive_config: _ArchiveConfig | None = None,
) -> dict[str, str]:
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
    for key in (
        "stage2_redesign",
        "stage2_skeleton_journal",
        "stage2_package_journal",
        "stage2_feedback_payload",
    ):
        if key in mirrored:
            deliverables[key] = str(mirrored[key])
    if ledger is not None and archive_config is not None and archive_config.enabled:
        if ledger.archive_state_path.is_file():
            deliverables["archive_state"] = str(ledger.archive_state_path)
        if ledger.selection_summary_path.is_file():
            deliverables["archive_selection_summary"] = str(
                ledger.selection_summary_path
            )
        if ledger.exemplar_history_path.is_file():
            deliverables["archive_exemplar_history"] = str(ledger.exemplar_history_path)
        if (
            ledger.hypervolume_history_path.is_file()
            and ledger.hypervolume_history_path.read_text(encoding="utf-8").strip()
        ):
            deliverables["archive_hypervolume_history"] = str(
                ledger.hypervolume_history_path
            )
    return deliverables


def _persist_archive_selection_artifacts(
    *,
    setup: _RunSetup,
    archive_config: _ArchiveConfig,
    selection_reasoning: Mapping[str, Any],
    winner: SkeletonCandidateRecord,
) -> Path | None:
    if not archive_config.enabled:
        return None
    selection_summary_path = setup.ledger.save_selection_summary(selection_reasoning)
    if str(selection_reasoning.get("strategy_effective")) == "hypervolume":
        setup.ledger.append_hypervolume_history(
            {
                "winner_index": int(winner.candidate_index),
                "strategy_effective": "hypervolume",
                "candidate_scores": selection_reasoning.get("candidate_scores", []),
                "hypervolume_compute_time_ms": selection_reasoning.get(
                    "hypervolume_compute_time_ms"
                ),
            }
        )
    return selection_summary_path


def _emit_research_build_completed_telemetry(
    *,
    setup: _RunSetup,
    winner: SkeletonCandidateRecord,
    summarized_candidates: Sequence[Mapping[str, Any]],
    archive_state: ArchiveState,
    archive_config: _ArchiveConfig,
    selection_reasoning: Mapping[str, Any],
    candidates: Sequence[SkeletonCandidateRecord],
    three_axis_mode: str,
    committee_mode: str,
) -> None:
    if setup.telemetry_writer is None:
        return
    telemetry_payload: dict[str, Any] = {
        "command": "research_build",
        "run_dir": str(setup.run_dir),
        "bench_root": str(setup.telemetry_writer.root),
        "status": "completed",
        "best_candidate_index": int(winner.candidate_index),
        "event_count": len(summarized_candidates),
        "three_axis_mode": str(three_axis_mode),
        "committee_mode": str(committee_mode),
        "archive_enabled": bool(archive_config.enabled),
    }
    if archive_config.enabled:
        telemetry_payload.update(
            {
                "archive_bucket_count": int(archive_state.bucket_count),
                "archive_member_count": int(archive_state.member_count),
                "strategy_requested": str(archive_config.strategy_requested),
                "strategy_effective": str(
                    selection_reasoning.get("strategy_effective")
                ),
                "exemplar_selection_count": _exemplar_selection_count(candidates),
            }
        )
        hypervolume_compute_time_ms = selection_reasoning.get(
            "hypervolume_compute_time_ms"
        )
        if hypervolume_compute_time_ms is not None:
            telemetry_payload["hypervolume_compute_time_ms"] = float(
                hypervolume_compute_time_ms
            )
    setup.telemetry_writer.emit("research_build_completed", **telemetry_payload)


def _finalize_run_build(
    *,
    setup: _RunSetup,
    request_phase: _RequestPhaseResult,
    candidates: Sequence[SkeletonCandidateRecord],
    archive_state: ArchiveState,
    archive_config: _ArchiveConfig,
    thread_id: str,
    seed: int,
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    three_axis_mode: str,
    committee_mode: str,
) -> BuildResult:
    winner, selection_reasoning = _select_best_candidate_with_reasoning(
        candidates,
        archive_state=archive_state,
        strategy_requested=archive_config.strategy_requested,
    )
    if winner is None:
        raise RuntimeError("research_build_failed:no_compile_valid_candidates")
    archive_metadata = _archive_manifest_metadata(
        archive_config=archive_config,
        archive_state=archive_state,
        strategy_effective=str(selection_reasoning.get("strategy_effective")),
        fallback_reason=(
            str(selection_reasoning.get("fallback_reason"))
            if selection_reasoning.get("fallback_reason")
            else None
        ),
        paths=_archive_artifact_paths(setup.ledger),
    )
    selection_summary_path = _persist_archive_selection_artifacts(
        setup=setup,
        archive_config=archive_config,
        selection_reasoning=selection_reasoning,
        winner=winner,
    )
    summarized_candidates = _summarize_candidates(
        candidates=candidates, winner_index=winner.candidate_index
    )
    candidate_manifest_rows: list[Mapping[str, Any]] = [
        dict(item) for item in summarized_candidates
    ]
    setup.ledger.set_candidates(candidate_manifest_rows)
    manifest_updates: dict[str, Any] = {
        "best_candidate_index": winner.candidate_index,
        "best_candidate_dir": winner.candidate_dir,
    }
    if archive_metadata is not None:
        manifest_updates["metadata"] = _merged_manifest_metadata(
            setup, archive=archive_metadata
        )
    setup.ledger.update_manifest(**manifest_updates)
    mirrored = _mirror_candidate_to_root_v2(ledger=setup.ledger, winner=winner)
    deliverables = _deliverables_from_mirror(
        run_manifest_path=setup.run_manifest_path,
        request_pack_path=request_phase.request_pack_path,
        mirrored=mirrored,
        ledger=setup.ledger,
        archive_config=archive_config,
    )
    deliverables_manifest_path = setup.ledger.save_deliverables_manifest(deliverables)
    setup.ledger.set_deliverables(deliverables)
    setup.ledger.update_manifest(status="completed")
    summary_path = setup.ledger.write_json(
        "run_summary.json",
        {
            "run_dir": str(setup.run_dir),
            "thread_id": thread_id,
            "seed": int(seed),
            "agentic_authoring_mode": str(agentic_authoring_mode),
            "enable_custom_runtime": bool(enable_custom_runtime),
            "request_pack_path": str(request_phase.request_pack_path),
            "best_candidate_index": winner.candidate_index,
            "best_candidate_dir": winner.candidate_dir,
            "candidate_summaries": summarized_candidates,
            "archive": archive_metadata,
            "selection_summary_path": (
                str(selection_summary_path)
                if selection_summary_path is not None
                else None
            ),
        },
    )
    compile_report = json.loads(
        Path(mirrored["compile_report"]).read_text(encoding="utf-8")
    )
    optimization_summary = json.loads(
        Path(mirrored["optimization_summary"]).read_text(encoding="utf-8")
    )
    _emit_research_build_completed_telemetry(
        setup=setup,
        winner=winner,
        summarized_candidates=summarized_candidates,
        archive_state=archive_state,
        archive_config=archive_config,
        selection_reasoning=selection_reasoning,
        candidates=candidates,
        three_axis_mode=three_axis_mode,
        committee_mode=committee_mode,
    )
    return BuildResult(
        run_dir=str(setup.run_dir),
        run_manifest_path=str(setup.run_manifest_path),
        request_pack_path=str(request_phase.request_pack_path),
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


def _build_candidate_v2(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    ledger: CandidateLedger,
    stage2_seed: int,
    inputs: _CandidateBuildInputs,
) -> _CandidateBuildOutcome:
    selected_skills, compile_state, compile_failure = _run_candidate_compile_loop(
        **_candidate_compile_loop_kwargs(
            candidate_index=candidate_index,
            seed_templates=seed_templates,
            ledger=ledger,
            stage2_seed=stage2_seed,
            inputs=inputs,
        )
    )
    if compile_failure is not None:
        return _CandidateBuildOutcome(record=compile_failure)
    return _evaluate_candidate_from_compile_state(
        candidate_index=candidate_index,
        seed_templates=seed_templates,
        ledger=ledger,
        stage2_seed=stage2_seed,
        inputs=inputs,
        selected_skills=selected_skills,
        compile_state=compile_state,
    )


def _candidate_compile_loop_kwargs(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    ledger: CandidateLedger,
    stage2_seed: int,
    inputs: _CandidateBuildInputs,
) -> dict[str, Any]:
    return {
        "candidate_index": candidate_index,
        "request_text": inputs.request_text,
        "attachments": inputs.attachments,
        "request_pack": inputs.request_pack,
        "request_pack_path": inputs.request_pack_path,
        "base_design_skills": inputs.base_design_skills,
        "seed_templates": seed_templates,
        "feedback_history": inputs.feedback_history,
        "active_agent": inputs.active_agent,
        "thread_id": inputs.thread_id,
        "prompt_manager": inputs.prompt_manager,
        "catalog": inputs.catalog,
        "registry": inputs.registry,
        "ledger": ledger,
        "root": inputs.root,
        "repair_attempts": inputs.repair_attempts,
        "stage2_seed": stage2_seed,
        "stage2_requirements": inputs.stage2_requirements,
        "agentic_authoring_mode": inputs.agentic_authoring_mode,
        "enable_custom_runtime": inputs.enable_custom_runtime,
        "component_synthesis_workers": inputs.component_synthesis_workers,
        "three_axis_mode": inputs.three_axis_mode,
        "committee_mode": inputs.committee_mode,
        "worker_client": inputs.worker_client,
        "worker_name": inputs.worker_name,
        "verifier_client": inputs.verifier_client,
        "verifier_name": inputs.verifier_name,
        "exemplars": inputs.exemplars,
        "archive_prompt_metadata": inputs.archive_prompt_metadata,
    }


def _evaluate_candidate_from_compile_state(
    *,
    candidate_index: int,
    seed_templates: Sequence[SeedTemplate],
    ledger: CandidateLedger,
    stage2_seed: int,
    inputs: _CandidateBuildInputs,
    selected_skills: Sequence[SkillDefinition],
    compile_state: _CandidateCompileState,
) -> _CandidateBuildOutcome:
    outcome = _evaluate_candidate_stage2(
        candidate_index=candidate_index,
        request_pack_path=inputs.request_pack_path,
        stage2_max_iterations=inputs.stage2_max_iterations,
        stage2_seed=stage2_seed,
        seed_templates=seed_templates,
        selected_skills=selected_skills,
        ledger=ledger,
        root=inputs.root,
        compile_state=compile_state,
        stage2_requirements=inputs.stage2_requirements,
        agentic_authoring_mode=inputs.agentic_authoring_mode,
        enable_custom_runtime=inputs.enable_custom_runtime,
        enable_stage2_redesign=inputs.enable_stage2_redesign,
        redesign_worker_client=inputs.redesign_worker_client,
        redesign_worker_name=inputs.redesign_worker_name,
        redesign_safety_worker_client=inputs.redesign_safety_worker_client,
        redesign_safety_worker_name=inputs.redesign_safety_worker_name,
        archive_prompt_metadata=inputs.archive_prompt_metadata,
    )
    if outcome.record.status == "evaluated":
        optimization_summary = {}
        if outcome.record.optimization_summary_path:
            optimization_summary = json.loads(
                Path(outcome.record.optimization_summary_path).read_text(
                    encoding="utf-8"
                )
            )
        _run_redesign_diagnostician(
            candidate_index=candidate_index,
            request_pack=inputs.request_pack,
            stage2_summary=optimization_summary,
            active_agent=inputs.active_agent,
            thread_id=inputs.thread_id,
            prompt_manager=inputs.prompt_manager,
            ledger=ledger,
            root=inputs.root,
            committee_mode=inputs.committee_mode,
        )
    return outcome


def _execute_run_build(
    *,
    setup: _RunSetup,
    active_agent: AgentSession,
    owns_agent: bool,
    request_text: str,
    attachments: Sequence[str],
    skill_names: Sequence[str] | None,
    candidate_budget: int,
    stage2_max_iterations: int,
    stage2_requirements: Mapping[str, Any],
    seed: int,
    repair_attempts: int,
    agentic_authoring_mode: str,
    enable_custom_runtime: bool,
    component_synthesis_workers: int,
    three_axis_mode: str,
    committee_mode: str,
    enable_stage2_redesign: bool,
    stage2_redesign_worker: str,
    stage2_redesign_safety_worker: str,
    archive_config: _ArchiveConfig,
    reasoning_effort: str,
) -> BuildResult:
    thread_id = ""
    try:
        thread_id = _start_run_session(setup=setup, active_agent=active_agent)
        manifest_metadata: dict[str, Any] = {
            "three_axis_mode": str(three_axis_mode),
            "agentic_authoring_mode": str(agentic_authoring_mode),
        }
        if str(committee_mode).strip().lower() != "off":
            manifest_metadata["committee_mode"] = str(committee_mode)
        setup.ledger.update_manifest(
            metadata=_merged_manifest_metadata(setup, **manifest_metadata)
        )
        request_phase = _run_request_pack_phase(
            setup=setup,
            active_agent=active_agent,
            thread_id=thread_id,
            request_text=request_text,
            attachments=attachments,
            skill_names=skill_names,
        )
        worker_clients = _configure_worker_clients(
            setup=setup,
            active_agent=active_agent,
            enable_custom_runtime=enable_custom_runtime,
            enable_stage2_redesign=enable_stage2_redesign,
            stage2_redesign_worker=stage2_redesign_worker,
            stage2_redesign_safety_worker=stage2_redesign_safety_worker,
            reasoning_effort=reasoning_effort,
        )
        candidates, archive_state = _run_candidate_search_phase(
            setup=setup,
            active_agent=active_agent,
            thread_id=thread_id,
            request_text=request_text,
            attachments=attachments,
            request_phase=request_phase,
            candidate_budget=candidate_budget,
            stage2_max_iterations=stage2_max_iterations,
            stage2_requirements=stage2_requirements,
            seed=seed,
            repair_attempts=repair_attempts,
            agentic_authoring_mode=agentic_authoring_mode,
            enable_custom_runtime=enable_custom_runtime,
            component_synthesis_workers=component_synthesis_workers,
            three_axis_mode=three_axis_mode,
            committee_mode=committee_mode,
            enable_stage2_redesign=enable_stage2_redesign,
            worker_clients=worker_clients,
            stage2_redesign_worker=stage2_redesign_worker,
            stage2_redesign_safety_worker=stage2_redesign_safety_worker,
            archive_config=archive_config,
        )
        return _finalize_run_build(
            setup=setup,
            request_phase=request_phase,
            candidates=candidates,
            archive_state=archive_state,
            archive_config=archive_config,
            thread_id=thread_id,
            seed=seed,
            agentic_authoring_mode=agentic_authoring_mode,
            enable_custom_runtime=enable_custom_runtime,
            three_axis_mode=three_axis_mode,
            committee_mode=committee_mode,
        )
    except Exception:
        setup.ledger.update_manifest(status="failed")
        raise
    finally:
        if owns_agent:
            active_agent.close()


def _prepare_run_build_execution(
    *,
    request_text: str,
    attachments: Sequence[str],
    output_dir: str | None,
    bench_output: str | None,
    candidate_budget: int,
    stage2_max_iterations: int,
    seed: int,
    repair_attempts: int,
    model: str,
    reasoning_effort: str,
    auth_mode: str,
    enable_custom_runtime: bool,
    component_synthesis_workers: int,
    enable_global_archive: bool,
    disable_global_archive: bool,
    archive_strategy: str | None,
    exemplar_top_k: int | None,
    agent: AgentSession | None,
) -> tuple[_RunSetup, AgentSession, bool, _ArchiveConfig]:
    if bool(enable_global_archive) and bool(disable_global_archive):
        raise ValueError("global_archive_flags_conflict")
    resolved_archive_enabled = (
        bool(enable_global_archive) or not bool(disable_global_archive)
    ) and not bool(disable_global_archive)
    _validate_run_build_inputs(
        candidate_budget=candidate_budget,
        stage2_max_iterations=stage2_max_iterations,
        repair_attempts=repair_attempts,
        component_synthesis_workers=component_synthesis_workers,
        enable_global_archive=resolved_archive_enabled,
        archive_strategy=archive_strategy,
        exemplar_top_k=exemplar_top_k,
    )
    archive_config = _resolve_archive_config(
        enable_global_archive=resolved_archive_enabled,
        archive_strategy=archive_strategy,
        exemplar_top_k=exemplar_top_k,
    )
    setup = _initialize_run_setup(
        request_text=request_text,
        attachments=attachments,
        output_dir=output_dir,
        bench_output=bench_output,
        candidate_budget=candidate_budget,
        stage2_max_iterations=stage2_max_iterations,
        seed=seed,
        repair_attempts=repair_attempts,
        model=model,
        enable_custom_runtime=enable_custom_runtime,
    )
    active_agent, owns_agent = _resolve_active_agent(
        agent=agent,
        model=model,
        reasoning_effort=reasoning_effort,
        auth_mode=auth_mode,
        root=setup.root,
    )
    return setup, active_agent, owns_agent, archive_config


def run_build(
    *,
    request_text: str,
    attachments: Sequence[str] = (),
    output_dir: str | None = None,
    bench_output: str | None = None,
    candidate_budget: int = 1,
    stage2_max_iterations: int = 1,
    stage2_requirements: Mapping[str, Any] | None = None,
    seed: int = 0,
    repair_attempts: int = 1,
    skill_names: Sequence[str] | None = None,
    model: str = "gpt-5.4",
    reasoning_effort: str = "medium",
    auth_mode: str = "chatgpt",
    agentic_authoring_mode: str | None = None,
    enable_custom_runtime: bool = True,
    component_synthesis_workers: int = 1,
    three_axis_mode: str = "always",
    committee_mode: str = "advisory",
    enable_stage2_redesign: bool = True,
    stage2_redesign_worker: str = "codex_app_server",
    stage2_redesign_safety_worker: str = "codex_app_server",
    enable_global_archive: bool = False,
    disable_global_archive: bool = False,
    archive_strategy: str | None = None,
    exemplar_top_k: int | None = None,
    agent: AgentSession | None = None,
) -> BuildResult:
    resolved_agentic_authoring_mode = _resolve_agentic_authoring_mode(
        agentic_authoring_mode,
        enable_custom_runtime=enable_custom_runtime,
    )
    setup, active_agent, owns_agent, archive_config = _prepare_run_build_execution(
        request_text=request_text,
        attachments=attachments,
        output_dir=output_dir,
        bench_output=bench_output,
        candidate_budget=candidate_budget,
        stage2_max_iterations=stage2_max_iterations,
        seed=seed,
        repair_attempts=repair_attempts,
        model=model,
        reasoning_effort=reasoning_effort,
        auth_mode=auth_mode,
        enable_custom_runtime=enable_custom_runtime,
        component_synthesis_workers=component_synthesis_workers,
        enable_global_archive=enable_global_archive,
        disable_global_archive=disable_global_archive,
        archive_strategy=archive_strategy,
        exemplar_top_k=exemplar_top_k,
        agent=agent,
    )
    return _execute_run_build(
        setup=setup,
        active_agent=active_agent,
        owns_agent=owns_agent,
        request_text=request_text,
        attachments=attachments,
        skill_names=skill_names,
        candidate_budget=candidate_budget,
        stage2_max_iterations=stage2_max_iterations,
        stage2_requirements=dict(stage2_requirements or {}),
        seed=seed,
        repair_attempts=repair_attempts,
        agentic_authoring_mode=resolved_agentic_authoring_mode,
        enable_custom_runtime=enable_custom_runtime,
        component_synthesis_workers=component_synthesis_workers,
        three_axis_mode=three_axis_mode,
        committee_mode=committee_mode,
        enable_stage2_redesign=enable_stage2_redesign,
        stage2_redesign_worker=stage2_redesign_worker,
        stage2_redesign_safety_worker=stage2_redesign_safety_worker,
        archive_config=archive_config,
        reasoning_effort=reasoning_effort,
    )
