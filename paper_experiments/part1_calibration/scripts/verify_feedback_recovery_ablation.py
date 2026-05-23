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
    / "feedback_recovery_ablation.json"
)


def _fail(message: str) -> None:
    raise SystemExit(f"part1_feedback_recovery_ablation_verification_failed: {message}")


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
    control = dict(summary.get("full_evidence_control", {}) or {})
    partial = dict(summary.get("partial_evidence_feedback_recovery", {}) or {})
    progress = list(partial.get("iteration_progress", []) or [])

    _require(
        summary.get("experiment_id") == "part1_feedback_recovery_ablation",
        "bad_experiment_id",
    )
    _require(
        float(control.get("best_fit_error", 1.0)) < 0.05, "control_not_below_target"
    )
    _require(
        int(control.get("best_iteration_index", 0)) == 1, "control_best_not_iteration_1"
    )

    _require(partial.get("real_llm_worker") is True, "partial_not_real_llm")
    _require(
        dict(partial.get("worker", {}) or {}).get("name") == "codex",
        "partial_worker_not_codex",
    )
    _require(partial.get("mode") == "author", "partial_mode_not_author")
    _require(
        partial.get("pipeline_surface") == "methodology_runtime",
        "partial_not_packaged_runtime",
    )
    _require(
        partial.get("runtime_status") == "complete", "partial_runtime_not_complete"
    )
    _require(
        partial.get("request_detail_profile") == "diagnostic_downgraded",
        "wrong_request_detail_profile",
    )
    _require(
        partial.get("evidence_guided_bounds") is False, "partial_bounds_not_downgraded"
    )
    _require(
        int(partial.get("algorithm_iterations", 0)) >= 4, "outer_budget_not_generous"
    )
    _require(
        int(partial.get("stage2_max_iterations", 0)) >= 20, "stage2_budget_not_generous"
    )
    _require(
        int(partial.get("optimizer_population_size", 0)) >= 160,
        "population_budget_not_generous",
    )
    _require(
        int(partial.get("optimizer_generations", 0)) >= 80,
        "generation_budget_not_generous",
    )

    initial = float(partial.get("initial_fit_error", 0.0))
    best = float(partial.get("best_fit_error", 1.0))
    _require(initial > 0.1, "initial_condition_not_degraded")
    _require(best < 0.05, "best_not_recovered_below_target")
    _require(partial.get("best_iteration_after_first") is True, "best_not_after_first")
    _require(
        float(partial.get("fit_error_relative_reduction", 0.0)) > 0.9,
        "improvement_too_small",
    )
    _require(
        len(progress) == int(partial.get("algorithm_iterations", 0)),
        "progress_length_mismatch",
    )
    _require(
        float(progress[1]["fit_error"]) < float(progress[0]["fit_error"]),
        "iteration_2_did_not_improve",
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
        _require(
            item.get("request_has_methodology_context") is True,
            "methodology_context_not_in_request",
        )

    raw_root = PROJECT_ROOT / str(partial.get("raw_run_root", ""))
    if not allow_missing_raw:
        _require(raw_root.is_dir(), f"missing_raw_run_root:{raw_root}")
        manifest = _load_json(raw_root / "run_manifest.json")
        runtime = _load_json(raw_root / "runtime_result.json")
        _require(
            manifest.get("runtime_status") == "complete",
            "raw_manifest_runtime_not_complete",
        )
        _require(runtime.get("status") == "complete", "raw_runtime_not_complete")
        _require(manifest.get("mode") == "author", "raw_mode_not_author")
        _require(
            manifest.get("pipeline_surface") == "methodology_runtime",
            "raw_not_packaged_runtime",
        )
        _require(float(manifest.get("best_fit_error")) == best, "raw_best_fit_mismatch")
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
                "initial_fit_error": initial,
                "best_fit_error": best,
                "best_iteration_index": partial.get("best_iteration_index"),
                "relative_reduction": partial.get("fit_error_relative_reduction"),
                "raw_checked": not allow_missing_raw,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
