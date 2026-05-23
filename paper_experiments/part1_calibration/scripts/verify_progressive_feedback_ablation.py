#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SUMMARY_PATH = (
    PROJECT_ROOT
    / "paper_experiments"
    / "part1_calibration"
    / "progressive_feedback_ablation.json"
)


def _fail(message: str) -> None:
    raise SystemExit(
        f"part1_progressive_feedback_ablation_verification_failed: {message}"
    )


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _fail(f"missing_json:{path}")
    except json.JSONDecodeError as exc:
        _fail(f"invalid_json:{path}:{exc}")
    if not isinstance(payload, dict):
        _fail(f"json_object_required:{path}")
    return payload


def _require(condition: bool, message: str) -> None:
    if not condition:
        _fail(message)


def main(argv: list[str] | None = None) -> int:
    argv = list(argv or sys.argv[1:])
    allow_missing_raw = "--allow-missing-raw" in argv
    summary = _load_json(SUMMARY_PATH)
    run = dict(summary.get("progressive_feedback_run", {}) or {})
    progress = list(run.get("iteration_progress", []) or [])

    _require(
        summary.get("experiment_id") == "part1_progressive_feedback_ablation",
        "bad_experiment_id",
    )
    _require(
        summary.get("paper_role") == "progressive_feedback_stress_test",
        "bad_paper_role",
    )
    _require(run.get("real_llm_worker") is True, "run_not_real_llm")
    _require(
        dict(run.get("worker", {}) or {}).get("name") == "codex", "worker_not_codex"
    )
    _require(run.get("mode") == "author", "mode_not_author")
    _require(
        run.get("pipeline_surface") == "methodology_runtime",
        "not_packaged_runtime",
    )
    _require(run.get("runtime_status") == "complete", "runtime_not_complete")
    _require(run.get("feedback_curriculum") == "progressive", "not_progressive")
    _require(
        run.get("request_detail_profile") == "diagnostic_downgraded",
        "wrong_request_detail_profile",
    )
    _require(run.get("evidence_guided_bounds") is False, "bounds_not_downgraded")
    _require(int(run.get("algorithm_iterations", 0)) >= 6, "outer_budget_not_generous")
    _require(
        int(run.get("stage2_max_iterations", 0)) >= 20, "stage2_budget_not_generous"
    )
    _require(
        int(run.get("optimizer_population_size", 0)) >= 160,
        "population_budget_not_generous",
    )
    _require(
        int(run.get("optimizer_generations", 0)) >= 80,
        "generation_budget_not_generous",
    )
    _require(
        len(progress) == int(run.get("algorithm_iterations", 0)),
        "progress_length_mismatch",
    )

    fits = [float(item.get("fit_error", 1.0)) for item in progress]
    _require(
        [int(item.get("iteration_index", 0)) for item in progress]
        == [1, 2, 3, 4, 5, 6],
        "bad_iteration_indices",
    )
    _require(fits[0] > 0.25, "initial_not_degraded")
    _require(fits[1] > 0.25, "score_only_recovered_too_fast")
    _require(0.05 < fits[2] < 0.15, "top1_phase_not_intermediate")
    _require(0.05 < fits[3] < 0.15, "top3_phase_not_intermediate")
    _require(min(fits) < 0.05, "best_not_below_target")
    _require(int(run.get("best_iteration_index", 0)) == 5, "best_not_iteration_5")
    _require(run.get("one_step_recovery") is False, "one_step_recovery_not_false")
    _require(
        float(run.get("fit_error_relative_reduction", 0.0)) > 0.9,
        "reduction_too_small",
    )
    _require(
        [item.get("feedback_curriculum_level") for item in progress]
        == [
            "score_only",
            "top_1_residual",
            "top_3_residuals_with_hints",
            "full",
            "full",
            "full",
        ],
        "bad_feedback_level_sequence",
    )
    _require(
        [int(item.get("released_signal_count", -1)) for item in progress]
        == [0, 1, 6, 10, 10, 10],
        "bad_released_signal_counts",
    )

    for item in progress[1:]:
        _require(
            bool(item.get("prompt_history_input_hash")), "missing_prompt_history_hash"
        )
        _require(
            bool(item.get("methodology_feedback_context_input_hash")),
            "missing_feedback_context_hash",
        )
        _require(
            item.get("feedback_consumed_by_stage2") is True, "feedback_not_consumed"
        )

    raw_root = PROJECT_ROOT / str(run.get("raw_run_root", ""))
    if not allow_missing_raw:
        _require(raw_root.is_dir(), f"missing_raw_run_root:{raw_root}")
        manifest = _load_json(raw_root / "run_manifest.json")
        runtime = _load_json(raw_root / "runtime_result.json")
        _require(
            manifest.get("runtime_status") == "complete", "raw_manifest_not_complete"
        )
        _require(runtime.get("status") == "complete", "raw_runtime_not_complete")
        _require(manifest.get("mode") == "author", "raw_mode_not_author")
        _require(
            manifest.get("pipeline_surface") == "methodology_runtime",
            "raw_not_packaged_runtime",
        )
        _require(
            manifest.get("feedback_curriculum") == "progressive", "raw_not_progressive"
        )
        _require(
            float(manifest.get("best_fit_error", 1.0))
            == float(run.get("best_fit_error", 1.0)),
            "raw_best_fit_mismatch",
        )
        for item in progress:
            for key in (
                "proposal_request_path",
                "stage2_feedback_path",
                "best_simulation_path",
            ):
                _require(
                    (PROJECT_ROOT / str(item[key])).is_file(),
                    f"missing_raw_artifact:{item[key]}",
                )

    print(
        json.dumps(
            {
                "ok": True,
                "summary": str(SUMMARY_PATH.relative_to(PROJECT_ROOT)),
                "fit_errors": fits,
                "best_fit_error": run.get("best_fit_error"),
                "best_iteration_index": run.get("best_iteration_index"),
                "raw_checked": not allow_missing_raw,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
