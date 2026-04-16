"""Agent-orchestrated request-native build pipeline for the research prototype."""

from __future__ import annotations

import ast
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import traceback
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

from .pipeline_candidates import (
    _candidate_skills_v2,
    _copy_file_v2,
    _mirror_candidate_to_root_v2,
    _write_request_turn_v2,
)
from .pipeline_compile import (
    _compile_package_from_skeleton_draft,
    _design_brief_from_skeleton_draft,
)
from .pipeline_ranking import (
    _candidate_rank_key,
    _candidate_stage2_seed,
    _compiled_skeleton_artifact,
    _feedback_from_compile_failure,
    _feedback_from_stage2,
    _feedback_from_stage2_failure,
    _normalized_error_text,
    _score_summary_from_stage2,
    _select_best_candidate,
)
from .pipeline_request import _normalize_request_pack
from .pipeline_skeleton import (
    _normalize_skeleton_draft,
    _request_has_numeric_target_evidence,
)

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
from dt_builder_backend.app.commands._command_common import (
    stage2_feedback_payload as _stage2_feedback_payload,
    stage2_package_journal as _stage2_package_journal,
    stage2_redesign_payload as _stage2_redesign_payload,
    stage2_skeleton_journal as _stage2_skeleton_journal,
)
from dt_builder_backend._paths import app_bundle_layout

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
    attachment_fingerprints: list[str] = []
    for item in attachments:
        attachment_path = Path(item)
        if attachment_path.is_file():
            attachment_fingerprints.append(
                hashlib.sha256(attachment_path.read_bytes()).hexdigest()
            )
        else:
            attachment_fingerprints.append(
                hashlib.sha256(str(attachment_path.resolve()).encode("utf-8")).hexdigest()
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


def _stage2_redesign_settings(
    *,
    enabled: bool,
    candidate_index: int,
    root: Path,
    redesign_worker_client: WorkerClient | None,
    redesign_worker_name: str,
    redesign_safety_worker_client: WorkerClient | None,
    redesign_safety_worker_name: str,
) -> tuple[WorkerClient | None, dict[str, Any], dict[str, Any]]:
    if not enabled:
        return (
            None,
            {
                "builder": "dt_builder_research",
                "candidate_index": int(candidate_index),
                "stage2_redesign_enabled": False,
            },
            {
                "enable_structural_feedback_loop": False,
                "structural_feedback_use_llm": False,
                "force_structural_redesign": False,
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
        },
    )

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
    enable_stage2_redesign: bool,
    redesign_worker_client: WorkerClient | None,
    redesign_worker_name: str,
    redesign_safety_worker_client: WorkerClient | None,
    redesign_safety_worker_name: str,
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
        reference_summary = catalog.render_summary()
        parameter_surface = catalog.render_parameter_surface(
            request_pack.chain_family_candidates
        )
        if parameter_surface:
            reference_summary = f"{reference_summary}\n\n{parameter_surface}"
        design_prompt = prompt_manager.build_skeleton_draft_prompt(
            request_pack=request_pack,
            attachments=attachments,
            skills=selected_skills,
            reference_summary=reference_summary,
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
            traceback_text = traceback.format_exc()
            _json_dump(
                attempt_dir / "compile_error.json",
                {"message": error_text, "traceback": traceback_text},
            )
            attempts.append(
                CompileAttemptRecord(
                    attempt_index=attempt_index,
                    status="compile_failed",
                    compile_error=error_text,
                    request_pack_path=str(request_pack_path),
                    skeleton_draft_path=str(skeleton_draft_path),
                    metadata={
                        "turn_id": design_turn.turn_id,
                        "compile_traceback": traceback_text,
                    },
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
                    **_candidate_record_kwargs(
                        candidate_index=candidate_index,
                        ledger=ledger,
                        status="compile_failed",
                        stage2_seed=int(stage2_seed),
                        seed_templates=seed_templates,
                        selected_skills=selected_skills,
                        attempts=attempts,
                        request_pack_path=request_pack_path,
                        skeleton_draft_path=skeleton_draft_path,
                    ),
                    feedback_summary=feedback_summary,
                    metadata={
                        "final_compile_error": _normalized_error_text(error_text),
                        "final_compile_traceback": traceback_text,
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

    redesign_worker, redesign_context, redesign_requirements = _stage2_redesign_settings(
        enabled=bool(enable_stage2_redesign),
        candidate_index=candidate_index,
        root=root,
        redesign_worker_client=redesign_worker_client,
        redesign_worker_name=redesign_worker_name,
        redesign_safety_worker_client=redesign_safety_worker_client,
        redesign_safety_worker_name=redesign_safety_worker_name,
    )

    try:
        stage2 = run_stage2_package_pipeline(
            authored_package=final_compile["authored_package"],
            compiled_package=final_compile["compiled_artifacts"].compiled_package,
            max_iterations=int(stage2_max_iterations),
            seed=int(stage2_seed),
            redesign_worker=redesign_worker,
            redesign_context=redesign_context,
            extra_requirements=redesign_requirements,
        )
    except Exception as exc:
        traceback_text = traceback.format_exc()
        stage2_error_path = _json_dump(
            ledger.optimize_dir / "stage2_error.json",
            {"message": str(exc), "traceback": traceback_text},
        )
        feedback_summary = _feedback_from_stage2_failure(
            candidate_index=candidate_index,
            seed_templates=seed_templates,
            skills=selected_skills,
            stage2_error=str(exc),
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
                attempts=attempts,
                request_pack_path=request_pack_path,
                skeleton_draft_path=skeleton_draft_path,
                design_brief_path=design_brief_path,
                authored_package_path=authored_package_path,
                compiled_package_path=compiled_package_path,
                compiled_skeleton_path=compiled_skeleton_path,
                compile_report_path=compile_report_path,
            ),
            compiled_skeleton=_compiled_skeleton_artifact(
                final_compile["compiled_skeleton"]
            ),
            feedback_summary=feedback_summary,
            metadata={
                "selected_seed_names": [seed.name for seed in seed_templates],
                "selected_skill_names": [skill.name for skill in selected_skills],
                "stage2_error_path": str(stage2_error_path),
                "final_stage2_error": _normalized_error_text(exc),
                "final_stage2_traceback": traceback_text,
                "enable_custom_runtime": bool(enable_custom_runtime),
                "stage2_redesign_enabled": bool(enable_stage2_redesign),
                "stage2_redesign_worker": str(redesign_worker_name),
                "stage2_redesign_safety_worker": str(redesign_safety_worker_name),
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
    stage2_records = list(getattr(stage2, "records", []) or [])
    redesign_payload = _stage2_redesign_payload(stage2_records)
    redesign_payload_path = _json_dump(
        ledger.optimize_dir / "stage2_redesign.json", redesign_payload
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
            attempts=attempts,
            request_pack_path=request_pack_path,
            skeleton_draft_path=skeleton_draft_path,
            design_brief_path=design_brief_path,
            authored_package_path=authored_package_path,
            compiled_package_path=compiled_package_path,
            compiled_skeleton_path=compiled_skeleton_path,
            compile_report_path=compile_report_path,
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
            "selected_seed_names": [seed.name for seed in seed_templates],
            "selected_skill_names": [skill.name for skill in selected_skills],
            "enable_custom_runtime": bool(enable_custom_runtime),
            "stage2_redesign_enabled": bool(enable_stage2_redesign),
            "stage2_redesign_worker": str(redesign_worker_name),
            "stage2_redesign_safety_worker": str(redesign_safety_worker_name),
            "stage2_redesign_path": str(redesign_payload_path),
            "stage2_skeleton_journal_path": str(skeleton_journal_path),
            "stage2_package_journal_path": str(package_journal_path),
            "stage2_feedback_payload_path": str(feedback_payload_path),
            "stage2_redesign_event_count": int(
                stage2.summary.get("redesign_events", 0) or 0
            ),
            "stage2_redesign_attempt_count": int(
                stage2.summary.get("redesign_attempts", 0) or 0
            ),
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
    enable_stage2_redesign: bool = True,
    stage2_redesign_worker: str = "codex_app_server",
    stage2_redesign_safety_worker: str = "codex_app_server",
    agent: AgentSession | None = None,
) -> BuildResult:
    if int(candidate_budget) < 1:
        raise ValueError("candidate_budget_must_be_positive")
    if int(stage2_max_iterations) < 1:
        raise ValueError("stage2_max_iterations_must_be_positive")
    if int(repair_attempts) < 0:
        raise ValueError("repair_attempts_must_be_non_negative")

    root = project_root()
    run_dir = _run_dir(output_dir)
    ledger = RunLedger(run_dir)
    bundle_layout = app_bundle_layout(__file__)
    registry = SkillRegistry(bundle_layout["skills"])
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
        metadata={
            "enable_stage2_redesign": bool(enable_stage2_redesign),
            "stage2_redesign_worker": str(stage2_redesign_worker),
            "stage2_redesign_safety_worker": str(stage2_redesign_safety_worker),
        },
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
                runtime_root=str(root / ".runtime"),
                cwd=str(root),
                auth_mode=str(auth_mode),
            )
        )
    )
    writer_worker_client: AppServerWorkerClient | None = None
    verifier_worker_client: AppServerWorkerClient | None = None
    redesign_worker_client: AppServerWorkerClient | None = None
    redesign_safety_worker_client: AppServerWorkerClient | None = None

    try:
        thread_id = active_agent.start_thread(
            cwd=str(root),
            developer_instructions=prompt_manager.developer_instructions,
        )
        ledger.update_manifest(thread_id=thread_id)
        ledger.set_stage_status("transport", "ok", thread_id=thread_id)

        discovered_skills = active_agent.list_available_skills(
            cwd=str(root),
            extra_skill_root=str(bundle_layout["skills"]),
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
        if bool(enable_stage2_redesign):
            redesign_worker_client = AppServerWorkerClient(
                agent=active_agent,  # type: ignore[arg-type]
                developer_instructions=prompt_manager.developer_instructions,
                default_cwd=str(root),
            )
            redesign_safety_worker_client = AppServerWorkerClient(
                agent=active_agent,  # type: ignore[arg-type]
                developer_instructions=prompt_manager.developer_instructions,
                default_cwd=str(root),
            )
        ledger.update_manifest(
            metadata={
                **dict(ledger._manifest.get("metadata", {}) or {}),
                "enable_custom_runtime": bool(enable_custom_runtime),
                "enable_stage2_redesign": bool(enable_stage2_redesign),
                "stage2_redesign_worker": str(stage2_redesign_worker),
                "stage2_redesign_safety_worker": str(stage2_redesign_safety_worker),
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
                enable_stage2_redesign=bool(enable_stage2_redesign),
                redesign_worker_client=redesign_worker_client,
                redesign_worker_name=_normalized_worker_label(
                    stage2_redesign_worker, fallback="codex_app_server"
                ),
                redesign_safety_worker_client=redesign_safety_worker_client,
                redesign_safety_worker_name=_normalized_worker_label(
                    stage2_redesign_safety_worker, fallback="codex_app_server"
                ),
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
        for key in (
            "stage2_redesign",
            "stage2_skeleton_journal",
            "stage2_package_journal",
            "stage2_feedback_payload",
        ):
            if key in mirrored:
                deliverables[key] = str(mirrored[key])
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
