from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts import extract_part1_v3_results


def _write_run(root: Path, phase: str, config_id: str, tier: str, seed: int, fit: float) -> None:
    run_root = root / phase / "runs" / config_id / tier / f"seed_{seed}"
    (run_root / "request").mkdir(parents=True, exist_ok=True)
    (run_root / "run" / "optimize").mkdir(parents=True, exist_ok=True)
    (run_root / "request" / "request_plan.json").write_text(
        json.dumps(
            {
                "config_id": config_id,
                "tier": tier,
                "phase": phase,
                "seed": seed,
                "attachments": ["baseline_kpis.json", "blocksim_spec.json"],
                "reasoning_effort": "high",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (run_root / "run" / "run.json").write_text(
        json.dumps(
            {
                "selected_skills": ["reference-family-evm-pow"],
                "candidates": [{"candidate_index": 1, "selected": True, "seed_names": ["family-evm-pow"]}],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (run_root / "run_record.json").write_text(
        json.dumps(
            {
                "config_id": config_id,
                "tier": tier,
                "phase": phase,
                "seed": seed,
                "status": "completed",
                "blocksim_fit_error": fit,
                "fit_error_metrics_compared": 10,
                "wall_clock_sec": 12.5 + seed,
                "candidate_budget": 1 if tier != "T6" else 5,
                "build_run_manifest_path": str((run_root / "run" / "run.json").resolve()),
                "request_plan_path": str((run_root / "request" / "request_plan.json").resolve()),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def test_extract_results_writes_summary_and_prompt_audit_from_persisted_runs(tmp_path: Path) -> None:
    _write_run(tmp_path, "exploratory", "baseline", "T1", 0, 0.31)
    _write_run(tmp_path, "exploratory", "baseline", "T6", 1, 0.12)
    _write_run(tmp_path, "confirmatory", "baseline", "T6", 100, 0.10)

    result = extract_part1_v3_results.extract_results(tmp_path)

    assert result["run_count"] == 3
    payload = json.loads((tmp_path / "sweep_results.json").read_text(encoding="utf-8"))
    assert len(payload["runs"]) == 3
    summary = (tmp_path / "tables" / "summary_by_tier.csv").read_text(encoding="utf-8")
    confirmatory = (tmp_path / "tables" / "summary_confirmatory.csv").read_text(encoding="utf-8")
    prompt_audit = (tmp_path / "tables" / "prompt_audit.csv").read_text(encoding="utf-8")
    assert "exploratory,T1,baseline,1,0.31" in summary
    assert "confirmatory,T6,baseline,1,0.1" in confirmatory
    assert "reference-family-evm-pow" in prompt_audit
