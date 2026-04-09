from __future__ import annotations

import json
from pathlib import Path

from dt_builder_research.contracts import PromptPack, RunManifest
from dt_builder_research.run_ledger import RunLedger, utc_now_iso


def test_run_ledger_creates_candidate_archive_and_root_mirror_dirs(
    tmp_path: Path,
) -> None:
    ledger = RunLedger(tmp_path / "run")
    manifest = RunManifest(
        run_id="run_1",
        run_dir=str(ledger.run_dir),
        created_at_utc=utc_now_iso(),
        status="running",
        model="gpt-5.4",
        enable_custom_runtime=False,
        seed=7,
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        request_text="Design a Bitcoin twin",
    )
    ledger.init_manifest(manifest)
    candidate = ledger.candidate(2)
    candidate.save_prompt(
        PromptPack(
            stage="skeleton_draft",
            schema_name="SkeletonDraft",
            schema={"type": "object"},
            prompt_text="prompt",
        ),
        label="candidate_prompt",
    )
    assert (
        ledger.candidates_dir / "candidate_02" / "prompts" / "candidate_prompt.md"
    ).is_file()
    assert ledger.package_dir.is_dir()
    assert ledger.optimize_dir.is_dir()
    assert ledger.run_manifest_path.is_file()


def test_run_ledger_can_persist_redesign_deliverable_keys(tmp_path: Path) -> None:
    ledger = RunLedger(tmp_path / "run")
    manifest = RunManifest(
        run_id="run_1",
        run_dir=str(ledger.run_dir),
        created_at_utc=utc_now_iso(),
        status="running",
        model="gpt-5.4",
        enable_custom_runtime=False,
        seed=7,
        candidate_budget=1,
        stage2_max_iterations=2,
        repair_attempts=0,
        request_text="Design an EVM PoW twin",
    )
    ledger.init_manifest(manifest)
    path = ledger.save_deliverables_manifest(
        {
            "compiled_package": "compiled_package.json",
            "stage2_redesign": "optimize/stage2_redesign.json",
            "stage2_package_journal": "optimize/stage2_package_journal.json",
        }
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["stage2_redesign"] == "optimize/stage2_redesign.json"
    assert payload["stage2_package_journal"] == "optimize/stage2_package_journal.json"
