"""Candidate helper utilities for the research builder pipeline."""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any, Sequence

from .contracts import PromptPack, SeedTemplate, SkeletonCandidateRecord
from .run_ledger import RunLedger
from .skills import SkillDefinition, SkillRegistry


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
    mirrored = {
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
    optional_optimize_artifacts = {
        "stage2_redesign": winner.metadata.get("stage2_redesign_path"),
        "stage2_skeleton_journal": winner.metadata.get("stage2_skeleton_journal_path"),
        "stage2_package_journal": winner.metadata.get("stage2_package_journal_path"),
        "stage2_feedback_payload": winner.metadata.get("stage2_feedback_payload_path"),
    }
    for key, source in optional_optimize_artifacts.items():
        if not source:
            continue
        source_path = Path(str(source)).resolve()
        if not source_path.is_file():
            continue
        mirrored[key] = _copy_file_v2(
            source_path, ledger.optimize_dir / source_path.name
        )
    return mirrored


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
