from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

try:  # pragma: no cover
    from .part1_matrix import read_json, resolve_repo_path, write_json
    from .part1_v3_request_builder import (
        DEFAULT_RESULTS_ROOT,
        TIER_ORDER,
        build_request_plan,
    )
    from .proposal_delta import compute_proposal_delta
except ImportError:  # pragma: no cover
    from part1_matrix import read_json, resolve_repo_path, write_json
    from part1_v3_request_builder import (
        DEFAULT_RESULTS_ROOT,
        TIER_ORDER,
        build_request_plan,
    )
    from proposal_delta import compute_proposal_delta

DEFAULT_MATRIX = DEFAULT_RESULTS_ROOT / "sweep_matrix.json"


def _run_build(**kwargs):  # pragma: no cover - exercised via integration/runtime
    from dt_builder_research.pipeline import run_build

    return run_build(**kwargs)


def load_sweep_matrix(path: str | Path = DEFAULT_MATRIX) -> dict[str, Any]:
    matrix_path = resolve_repo_path(path)
    payload = read_json(matrix_path)
    payload["_matrix_path"] = str(matrix_path.resolve())
    return payload


def iter_sweep_runs(matrix: Mapping[str, Any], *, phase: str) -> list[dict[str, Any]]:
    phase_defaults = dict(
        dict(matrix.get("phase_defaults", {}) or {}).get(str(phase), {}) or {}
    )
    tiers = [str(item) for item in list(phase_defaults.get("tiers", []) or [])]
    seeds = [int(item) for item in list(phase_defaults.get("seeds", []) or [])]
    rows: list[dict[str, Any]] = []
    for config_row in list(matrix.get("configs", []) or []):
        if not isinstance(config_row, Mapping):
            continue
        config_id = str(config_row.get("config_id", "")).strip()
        config_path = str(config_row.get("config_path", "")).strip()
        if not config_id or not config_path:
            continue
        for tier in tiers:
            for seed in seeds:
                rows.append(
                    {
                        "config_id": config_id,
                        "config_path": config_path,
                        "phase": str(phase),
                        "tier": tier,
                        "seed": int(seed),
                    }
                )
    rows.sort(
        key=lambda item: (
            str(item["config_id"]),
            TIER_ORDER.index(str(item["tier"])),
            int(item["seed"]),
        )
    )
    return rows


def _build_run_root(results_root: Path, row: Mapping[str, Any]) -> Path:
    return (
        results_root
        / str(row["phase"])
        / "runs"
        / str(row["config_id"])
        / str(row["tier"])
        / f"seed_{int(row['seed'])}"
    )


def _recover_existing_entry(run_root: Path) -> dict[str, Any] | None:
    entry_path = run_root / "run_record.json"
    if not entry_path.exists():
        return None
    payload = read_json(entry_path)
    if str(payload.get("status", "")) != "completed":
        return None
    return payload


def _entry_fit(entry: Mapping[str, Any]) -> float:
    value = entry.get("blocksim_fit_error")
    if value is None:
        return float("inf")
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("inf")


def _discover_prior_run_root(
    results_root: Path, *, phase: str, config_id: str, seed: int, tier: str
) -> Path | None:
    try:
        current_index = TIER_ORDER.index(str(tier))
    except ValueError:
        return None
    candidates: list[tuple[float, Path]] = []
    for prior_tier in TIER_ORDER[:current_index]:
        prior_root = (
            results_root / phase / "runs" / config_id / prior_tier / f"seed_{int(seed)}"
        )
        payload = _recover_existing_entry(prior_root)
        if payload is None:
            continue
        candidates.append((_entry_fit(payload), prior_root))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], str(item[1])))
    return candidates[0][1]


def _selected_candidate(run_manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    candidates = list(run_manifest.get("candidates", []) or [])
    for candidate in candidates:
        if isinstance(candidate, Mapping) and bool(candidate.get("selected", False)):
            return dict(candidate)
    if candidates and isinstance(candidates[0], Mapping):
        return dict(candidates[0])
    return {}


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _compiled_baseline_kpis(build_run_dir: Path) -> dict[str, Any]:
    compiled_package_path = build_run_dir / "package" / "compiled_package.json"
    if not compiled_package_path.exists():
        return {}
    payload = read_json(compiled_package_path)
    return dict(payload.get("baseline_kpis", {}) or {})


def _non_comparable_reasons(
    *,
    baseline_kpis: Mapping[str, Any],
    fit_error_metrics_compared: int,
    blocksim_fit_error: Any,
) -> list[str]:
    reasons: list[str] = []
    if not dict(baseline_kpis):
        reasons.append("compiled_baseline_kpis_empty")
    if int(fit_error_metrics_compared) <= 0:
        reasons.append("fit_error_metrics_compared_zero")
    fit_value = _to_float(blocksim_fit_error)
    if fit_value == 0.0 and int(fit_error_metrics_compared) <= 0:
        reasons.append("zero_fit_from_no_kpi_overlap")
    return reasons


def _reject_non_comparable_part1_run(entry: Mapping[str, Any]) -> None:
    reasons = [
        str(item) for item in list(entry.get("invalid_reasons", []) or []) if str(item)
    ]
    if not reasons:
        return
    raise ValueError(
        "non_comparable_part1_v3_run:"
        + str(entry.get("config_id", ""))
        + ":"
        + str(entry.get("tier", ""))
        + ":seed_"
        + str(entry.get("seed", ""))
        + ":"
        + ",".join(reasons)
    )


def _execute_one(
    row: Mapping[str, Any], results_root: Path, *, force: bool = False
) -> dict[str, Any]:
    run_root = _build_run_root(results_root, row)
    run_root.mkdir(parents=True, exist_ok=True)
    if not force:
        existing = _recover_existing_entry(run_root)
        if existing is not None:
            return existing

    prior_run_root = _discover_prior_run_root(
        results_root,
        phase=str(row["phase"]),
        config_id=str(row["config_id"]),
        seed=int(row["seed"]),
        tier=str(row["tier"]),
    )
    request_dir = run_root / "request"
    request_dir.mkdir(parents=True, exist_ok=True)
    plan = build_request_plan(
        str(row["config_path"]),
        str(row["tier"]),
        seed=int(row["seed"]),
        phase=str(row["phase"]),
        request_dir=request_dir,
        prior_run_root=prior_run_root,
    )
    plan_path = write_json(request_dir / "request_plan.json", plan)

    started = time.perf_counter()
    result = _run_build(
        request_text=str(plan["request_text"]),
        attachments=tuple(
            str(item) for item in list(plan.get("attachments", []) or [])
        ),
        output_dir=str((run_root / "run").resolve()),
        candidate_budget=int(plan["candidate_budget"]),
        stage2_max_iterations=int(plan["stage2_max_iterations"]),
        stage2_requirements=dict(plan.get("stage2_requirements", {}) or {}),
        seed=int(row["seed"]),
        repair_attempts=int(plan["repair_attempts"]),
        skill_names=tuple(
            str(item) for item in list(plan.get("skill_names", []) or [])
        ),
        model=str(plan.get("model", "gpt-5.4")),
        reasoning_effort=str(plan.get("reasoning_effort", "medium")),
        enable_stage2_redesign=bool(plan.get("enable_stage2_redesign", False)),
    )
    wall_clock_sec = time.perf_counter() - started
    build_run_dir = Path(str(getattr(result, "run_dir", run_root / "run"))).resolve()
    run_manifest_path = Path(
        str(getattr(result, "run_manifest_path", build_run_dir / "run.json"))
    )
    run_manifest = read_json(run_manifest_path)
    selected_candidate = _selected_candidate(run_manifest)
    optimization_summary = dict(getattr(result, "optimization_summary", {}) or {})
    best_objectives = dict(optimization_summary.get("best_objectives", {}) or {})
    best_simulation_path = build_run_dir / "optimize" / "best_simulation.json"
    best_simulation = (
        read_json(best_simulation_path) if best_simulation_path.exists() else {}
    )
    baseline_kpis = _compiled_baseline_kpis(build_run_dir)
    blocksim_fit_error = best_simulation.get(
        "blocksim_fit_error",
        best_objectives.get(
            "blocksim_fit_error", selected_candidate.get("primary_progress_value")
        ),
    )
    fit_error_metrics_compared = int(
        best_simulation.get(
            "fit_error_metrics_compared",
            optimization_summary.get("fit_error_metrics_compared", 0),
        )
        or 0
    )
    invalid_reasons = _non_comparable_reasons(
        baseline_kpis=baseline_kpis,
        fit_error_metrics_compared=fit_error_metrics_compared,
        blocksim_fit_error=blocksim_fit_error,
    )
    proposal_delta_path = None
    compiled_package_path = build_run_dir / "package" / "compiled_package.json"
    compiled_skeleton_path = build_run_dir / "package" / "compiled_skeleton.json"
    design_brief_path = build_run_dir / "package" / "design_brief.json"
    if (
        compiled_package_path.exists()
        and compiled_skeleton_path.exists()
        and design_brief_path.exists()
    ):
        proposal_delta_path = compute_proposal_delta(
            build_run_dir, run_root / "proposal_delta.json"
        )
    entry = {
        "config_id": str(row["config_id"]),
        "config_path": str(resolve_repo_path(str(row["config_path"])).resolve()),
        "phase": str(row["phase"]),
        "tier": str(row["tier"]),
        "seed": int(row["seed"]),
        "status": "invalid" if invalid_reasons else "completed",
        "invalid_run": bool(invalid_reasons),
        "invalid_reasons": invalid_reasons,
        "request_plan_path": str(plan_path.resolve()),
        "request_text_path": str((request_dir / "request_text.md").resolve()),
        "build_run_dir": str(build_run_dir),
        "build_run_manifest_path": str(run_manifest_path.resolve()),
        "best_simulation_path": (
            str(best_simulation_path.resolve())
            if best_simulation_path.exists()
            else None
        ),
        "proposal_delta_path": (
            str(Path(proposal_delta_path).resolve()) if proposal_delta_path else None
        ),
        "blocksim_fit_error": blocksim_fit_error,
        "fit_error_metrics_compared": fit_error_metrics_compared,
        "compiled_baseline_kpi_count": len(baseline_kpis),
        "wall_clock_sec": wall_clock_sec,
        "candidate_budget": int(plan["candidate_budget"]),
        "stage2_max_iterations": int(plan["stage2_max_iterations"]),
        "repair_attempts": int(plan["repair_attempts"]),
        "reasoning_effort": str(plan.get("reasoning_effort", "")),
        "enable_stage2_redesign": bool(plan.get("enable_stage2_redesign", False)),
        "selected_skill_names": list(
            run_manifest.get("selected_skills", [])
            or list(plan.get("skill_names", []) or [])
        ),
        "selected_seed_names": list(selected_candidate.get("seed_names", []) or []),
        "prior_run_root": (
            str(prior_run_root.resolve()) if prior_run_root is not None else None
        ),
    }
    write_json(run_root / "run_record.json", entry)
    _reject_non_comparable_part1_run(entry)
    return entry


def run_sweep(
    matrix_path: str | Path = DEFAULT_MATRIX,
    *,
    results_root: str | Path = DEFAULT_RESULTS_ROOT,
    phase: str = "exploratory",
    force: bool = False,
) -> dict[str, Any]:
    matrix = load_sweep_matrix(matrix_path)
    root = resolve_repo_path(results_root)
    root.mkdir(parents=True, exist_ok=True)
    entries = [
        _execute_one(row, root, force=force)
        for row in iter_sweep_runs(matrix, phase=str(phase))
    ]
    summary = {
        "matrix_path": str(Path(str(matrix["_matrix_path"])).resolve()),
        "results_root": str(root.resolve()),
        "phase": str(phase),
        "force": bool(force),
        "run_count": len(entries),
        "entries": entries,
    }
    write_json(root / f"sweep_execution_{phase}.json", summary)
    return summary


def run_single(
    config_path_or_id: str | Path,
    tier: str,
    *,
    seed: int,
    phase: str = "smoke",
    results_root: str | Path = DEFAULT_RESULTS_ROOT,
    force: bool = False,
) -> dict[str, Any]:
    root = resolve_repo_path(results_root)
    row = {
        "config_id": (
            Path(str(config_path_or_id)).stem
            if Path(str(config_path_or_id)).suffix.lower() == ".json"
            else str(config_path_or_id)
        ),
        "config_path": str(config_path_or_id),
        "phase": str(phase),
        "tier": str(tier),
        "seed": int(seed),
    }
    return _execute_one(row, root, force=force)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the Part 1 v3 request-native sweep."
    )
    parser.add_argument("--matrix", default=str(DEFAULT_MATRIX))
    parser.add_argument("--results-root", default=str(DEFAULT_RESULTS_ROOT))
    parser.add_argument(
        "--phase", choices=("exploratory", "confirmatory"), default="exploratory"
    )
    parser.add_argument("--force", action="store_true", default=False)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_sweep(
        args.matrix,
        results_root=args.results_root,
        phase=str(args.phase),
        force=bool(args.force),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
