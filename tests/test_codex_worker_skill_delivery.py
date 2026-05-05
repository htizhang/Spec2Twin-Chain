from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.app.commands import _worker_runtime
from paper_experiments.scripts import run_part1_calibration as part1


PART1_SKILLS = (
    "part1-evm-pow-calibration",
    "reference-family-evm-pow",
    "blockchain-mempool-modeling",
    "blockchain-component-catalog",
    "evaluation-normalization",
)


def test_codex_runtime_seeds_app_bundle_skills_as_discoverable_agent_skills(
    tmp_path: Path,
) -> None:
    """Codex workers must see app-bundle skills via documented discovery paths."""
    runtime_root = tmp_path / "codex-runtime"
    bundle_manifest = _worker_runtime._bundle_manifest_payload()

    _worker_runtime._seed_codex_runtime_surface(
        bundle_manifest.get("bundle_paths", {}),
        runtime_root,
        copy_root_children=False,
    )

    discoverable_root = runtime_root / ".agents" / "skills"
    assert discoverable_root.is_dir()
    for skill_name in PART1_SKILLS:
        skill_file = discoverable_root / skill_name / "SKILL.md"
        assert skill_file.is_file(), skill_file
        assert f"name: {skill_name}" in skill_file.read_text(encoding="utf-8")


def test_part1_stage1_request_explicitly_invokes_codex_skills() -> None:
    request_text = part1._stage1_request_text(
        resolved_requirements={"paper_context": {}},
        duration=33,
        mode="author",
        skip_calibration=False,
    )

    for skill_name in PART1_SKILLS:
        assert f"${skill_name}" in request_text


def test_part1_request_manifest_records_selected_codex_skills(tmp_path: Path) -> None:
    request_text = part1._stage1_request_text(
        resolved_requirements={"paper_context": {}},
        duration=33,
        mode="author",
        skip_calibration=False,
    )
    manifest_path = part1._build_request_manifest(
        adapter_result={
            "blocksim_spec_path": tmp_path / "blocksim_spec.json",
            "inputs_config_path": tmp_path / "inputs_config.json",
            "trace_path": tmp_path / "trace.jsonl",
            "baseline_kpis_path": tmp_path / "baseline_kpis.json",
        },
        requirements_path=tmp_path / "resolved_requirements.json",
        attachments=(str(tmp_path / "blocksim_spec.json"),),
        request_text=request_text,
        mode="author",
        output_dir=tmp_path,
        duration=33,
        skip_calibration=False,
    )

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert tuple(payload["selected_skill_names"]) == PART1_SKILLS
    assert tuple(payload["explicit_skill_invocations"]) == tuple(
        f"${skill_name}" for skill_name in PART1_SKILLS
    )
