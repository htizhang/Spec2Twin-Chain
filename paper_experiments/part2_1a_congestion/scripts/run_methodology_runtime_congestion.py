from __future__ import annotations

# ruff: noqa: E402 - script mode must add repo src/ before backend imports.

import argparse
import json
import math
import shutil
import sys
import tempfile
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from dt_builder_backend.app.commands import _worker_runtime
from dt_builder_backend.congestion import (
    CONGESTION_PARAMETER_BOUNDS,
    congestion_parameters_from_config,
    evaluate_fixture_pack,
    load_fixture_pack,
    validate_congestion_parameter_bounds,
)
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.methodology import (
    MethodologyRuntimeConfig,
    MethodologyRuntimeInputs,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    Stage2Request,
    run_methodology_runtime,
    runtime_result_payload,
)
from dt_builder_backend.methodology.hashing import stable_hash
from dt_builder_backend.optimization.mixed_nsga2 import run_mixed_nsga2
from dt_builder_backend.interfaces import WorkerRequest

PART2_1A_ROOT = _REPO_ROOT / "paper_experiments" / "part2_1a_congestion"
DEFAULT_CONFIG_DIR = PART2_1A_ROOT / "config"
DEFAULT_FIXTURE_PACK = DEFAULT_CONFIG_DIR / "fixture_pack.json"
DEFAULT_RESULTS_DIR = PART2_1A_ROOT / "results" / "latest"

REQUIRED_CONGESTION_SKILLS: tuple[str, ...] = (
    "congestion-regime-modeling",
    "blockchain-mempool-modeling",
    "evaluation-normalization",
    "blockchain-component-catalog",
)

EXPLICIT_SKILL_INVOCATIONS: tuple[str, ...] = tuple(
    f"${name}" for name in REQUIRED_CONGESTION_SKILLS
)

PARAMETER_SURFACE: dict[str, list[float]] = {
    key: [float(bounds[0]), float(bounds[1])]
    for key, bounds in CONGESTION_PARAMETER_BOUNDS.items()
}

DEFAULT_PARAMETER_CONFIG: dict[str, float] = {
    "congestion_traffic_rate_multiplier": 1.0,
    "congestion_queue_threshold": 900.0,
    "congestion_backpressure_coeff": 0.45,
    "congestion_elasticity_exponent": 1.25,
    "congestion_latency_sensitivity": 1.0,
}

PROPOSAL_MODES: tuple[str, ...] = ("deterministic", "codex")
OBJECTIVE_WEIGHTS: dict[str, float] = {"J_fit": 1.0, "J_stab": 0.75, "J_cost": 0.25}
OBJECTIVE_DIRECTIONS: dict[str, str] = {
    "J_fit": "min",
    "J_stab": "min",
    "J_cost": "min",
}
RUNTIME_METRIC_KEYS: tuple[str, ...] = (
    "congestion_throughput_tps",
    "congestion_latency_ms",
    "congestion_queue_depth_txs",
    "congestion_backpressure_signal",
    "congestion_eviction_rate",
    "congestion_rms_throughput_error",
    "congestion_latency_oscillation_variance",
    "congestion_cost_ms",
    "congestion_diverged",
)

CANDIDATE_ROLES: tuple[dict[str, str], ...] = (
    {
        "role": "fit_focused",
        "instruction": "prioritize preserving the previous zero throughput-fit error while keeping admitted bounds optimizer-visible",
    },
    {
        "role": "stability_focused",
        "instruction": "prioritize lower latency oscillation and distinguish genuine congestion stress from numerical artifact",
    },
    {
        "role": "interpretation_focused",
        "instruction": "prioritize clear normal/onset/saturated/recovery breakdown-knee telemetry and bottleneck explanation",
    },
)

IMPROVEMENT_CONTEXT: dict[str, Any] = {
    "enabled": True,
    "design_doc": "paper_experiments/docs/part2_1ab_high_budget_context_improvement_design.md",
    "previous_result": {
        "artifact_dir": "paper_experiments/part2_1a_congestion/results/live_codex_high_budget_20260516_211538",
        "J_fit": 0.0,
        "J_stab": 1613.7229534327032,
        "J_cost": 84.436627,
        "breakdown_threshold_tps": 76.0,
        "stop_reason": "plateau",
        "evaluations_used": 288,
    },
    "targets": {
        "J_fit_max": 0.02,
        "stability_goal": "reduce or explain latency oscillation without erasing congestion onset",
        "frontier_goal": "emit stable/onset/saturated/recovery load-regime evidence",
    },
}


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _jsonable(to_dict())
    return str(value)


def _write_json(path: Path, payload: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_jsonable(payload), indent=2, sort_keys=True), encoding="utf-8"
    )
    return str(path)


def _copy_static_config(output_dir: Path) -> str:
    destination = output_dir / "config_snapshot"
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(DEFAULT_CONFIG_DIR, destination)
    return str(destination)


def _skill_discovery_report(output_dir: Path) -> dict[str, Any]:
    del output_dir
    bundle_manifest = _worker_runtime._bundle_manifest_payload()
    with tempfile.TemporaryDirectory(prefix="part2_1a_codex_skill_probe_") as tmp:
        runtime_root = Path(tmp)
        _worker_runtime._seed_codex_runtime_surface(
            bundle_manifest.get("bundle_paths", {}),
            runtime_root,
            copy_root_children=False,
        )
        discoverable_root = runtime_root / ".agents" / "skills"
        discoverable = (
            sorted(
                child.name
                for child in discoverable_root.iterdir()
                if child.is_dir() and (child / "SKILL.md").is_file()
            )
            if discoverable_root.is_dir()
            else []
        )
    missing = [name for name in REQUIRED_CONGESTION_SKILLS if name not in discoverable]
    return {
        "skill_delivery_mode": "full_bundle",
        "codex_skill_discovery_mode": "runtime_agents_skills",
        "discoverable_skill_root": "<temporary_codex_runtime>/.agents/skills",
        "discoverable_skill_count": len(discoverable),
        "selected_skill_names": list(REQUIRED_CONGESTION_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "missing_selected_skills": missing,
        "skills_are_runtime_discoverable": not missing,
    }


def build_request_text() -> str:
    skills = ", ".join(EXPLICIT_SKILL_INVOCATIONS)
    return "\n".join(
        [
            "Construct a congestion-regime Ethereum mempool digital twin under peak load.",
            f"Use the selected Codex skills: {skills}.",
            "Target behavior: elevated arrival rates, fee competition, queue/eviction dynamics, backpressure, and throughput-collapse regions.",
            "Upper level must propose load-profile, queue, backpressure, bottleneck, and telemetry architecture.",
            "Lower level must calibrate optimizer-visible congestion parameters with NSGA-II over a fixed candidate design.",
            "Report J_fit, J_stab, and J_cost separately; do not collapse them into one opaque score.",
            "Guardrails: throughput floor, queue-depth budget, and no simulation divergence.",
            "Output paper-facing breakdown curves plus calibrated parameters.",
        ]
    )


def _candidate_role(candidate_index: int) -> dict[str, str]:
    return dict(CANDIDATE_ROLES[(int(candidate_index) - 1) % len(CANDIDATE_ROLES)])


def _improvement_context_payload(enabled: bool) -> dict[str, Any]:
    if not enabled:
        return {"enabled": False}
    return json.loads(json.dumps(IMPROVEMENT_CONTEXT, sort_keys=True))


def _improvement_context_text(enabled: bool) -> str:
    if not enabled:
        return ""
    return "\n".join(
        [
            "Improvement context: previous run already matched throughput with J_fit = 0.0.",
            "Focus this run on stability, richer breakdown frontiers, and interpretable bottleneck evidence.",
            "Previous result summary: J_stab = 1613.7229534327032, conservative breakdown threshold = 76 TPS, stop_reason = plateau after 288 evaluations.",
            "Separate genuine congestion stress from unrealistic numerical oscillation.",
            "Preserve normal, onset, saturated, and recovery regime labels in the architecture/telemetry plan.",
        ]
    )


def _base_architecture(
    parameter_bounds: Mapping[str, Sequence[float]],
) -> dict[str, Any]:
    return {
        "architecture_name": "congestion_regime_breakdown_twin",
        "target_system": "congestion_regime_mempool_twin",
        "chain_profile": "evm_pow",
        "components": {
            "load_profile": "synthetic_peak_load_fixture_pack",
            "queue": "bounded_mempool_queue_with_capacity_budget",
            "backpressure": "elastic_backpressure_controller",
            "bottleneck": "capacity_adjusted_block_throughput",
            "telemetry": "throughput_latency_queue_backpressure_curve",
        },
        "enabled_modules": ["mempool", "network", "execution", "telemetry"],
        "parameter_bounds": {
            key: [float(value[0]), float(value[1])]
            for key, value in parameter_bounds.items()
        },
        "objectives": dict(OBJECTIVE_WEIGHTS),
        "objective_directions": dict(OBJECTIVE_DIRECTIONS),
        "primary_progress_metric": "J_fit",
        "primary_progress_direction": "min",
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "guardrails": [
            "throughput_min_above_floor",
            "queue_depth_within_budget",
            "no_simulation_divergence",
        ],
    }


def _codex_proposal_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "architecture_name": {"type": "string"},
            "components": {
                "type": "object",
                "properties": {
                    "load_profile": {"type": "string"},
                    "queue": {"type": "string"},
                    "backpressure": {"type": "string"},
                    "bottleneck": {"type": "string"},
                    "telemetry": {"type": "string"},
                },
                "required": [
                    "load_profile",
                    "queue",
                    "backpressure",
                    "bottleneck",
                    "telemetry",
                ],
                "additionalProperties": True,
            },
            "enabled_modules": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
            },
            "parameter_bounds": {
                "type": "object",
                "properties": {
                    key: {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 2,
                        "maxItems": 2,
                    }
                    for key in PARAMETER_SURFACE
                },
                "required": list(PARAMETER_SURFACE),
                "additionalProperties": False,
            },
            "bottleneck_hypothesis": {"type": "string"},
            "telemetry_plan": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
            },
            "guardrails": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
            },
            "feedback_response": {"type": "string"},
        },
        "required": [
            "architecture_name",
            "components",
            "enabled_modules",
            "parameter_bounds",
            "bottleneck_hypothesis",
            "telemetry_plan",
            "guardrails",
            "feedback_response",
        ],
        "additionalProperties": False,
    }


def _codex_proposal_prompt(
    *,
    request: ProposalRequest,
    candidate_bounds: Mapping[str, Sequence[float]],
    fixture_pack_path: Path,
    candidate_index: int = 1,
    candidate_role: Mapping[str, str] | None = None,
    improvement_context_enabled: bool = False,
) -> str:
    role = dict(candidate_role or _candidate_role(candidate_index))
    return "\n\n".join(
        [
            "You are the upper-level LLM architect in the METHODOLOGY.md bi-level runtime.",
            build_request_text(),
            "Return a congestion-regime candidate architecture for the fixed lower-level NSGA-II calibrator.",
            "Do not tune numeric parameters directly; define the architecture and admissible parameter bounds.",
            "The lower-level optimizer will calibrate every parameter in parameter_bounds.",
            f"Iteration index: {request.iteration_index}",
            f"Candidate index: {candidate_index} of {request.candidate_budget}",
            f"Candidate role: {role.get('role', '')}",
            f"Candidate role instruction: {role.get('instruction', '')}",
            f"Fixture pack path: {fixture_pack_path}",
            f"Selected skills: {', '.join(EXPLICIT_SKILL_INVOCATIONS)}",
            "Candidate parameter bounds currently admitted by the runtime:\n"
            f"{json.dumps(_jsonable(candidate_bounds), indent=2, sort_keys=True)}",
            _improvement_context_text(improvement_context_enabled),
            "methodology_prompt_history:\n"
            f"{json.dumps(_jsonable(request.methodology_prompt_history or {}), indent=2, sort_keys=True)}",
            "methodology_exemplars:\n"
            f"{json.dumps(_jsonable(request.methodology_exemplars or {}), indent=2, sort_keys=True)}",
            "Paper-facing goal: produce a model that can support congestion curves, bottleneck explanation, and breakdown threshold reporting.",
            "Use only generic skill concepts; do not introduce paper-specific or experiment-specific skill names.",
        ]
    )


def _coerce_proposed_bounds(
    raw_bounds: Mapping[str, Any],
    *,
    fallback_bounds: Mapping[str, Sequence[float]],
) -> dict[str, list[float]]:
    coerced: dict[str, list[float]] = {}
    for key, fallback in fallback_bounds.items():
        global_low, global_high = PARAMETER_SURFACE[key]
        fallback_low, fallback_high = float(fallback[0]), float(fallback[1])
        raw_value = raw_bounds.get(key)
        try:
            proposed_low = float(raw_value[0])
            proposed_high = float(raw_value[1])
        except (TypeError, ValueError, IndexError, KeyError):
            proposed_low, proposed_high = fallback_low, fallback_high
        low = max(float(global_low), min(proposed_low, proposed_high))
        high = min(float(global_high), max(proposed_low, proposed_high))
        if not low < high:
            low, high = fallback_low, fallback_high
        coerced[key] = [float(low), float(high)]
    return coerced


def _architecture_from_codex_payload(
    payload: Mapping[str, Any],
    *,
    fallback_bounds: Mapping[str, Sequence[float]],
    request: ProposalRequest,
) -> dict[str, Any]:
    bounds = _coerce_proposed_bounds(
        dict(payload.get("parameter_bounds", {}) or {}),
        fallback_bounds=fallback_bounds,
    )
    architecture = _base_architecture(bounds)
    components = dict(payload.get("components", {}) or {})
    architecture.update(
        {
            "architecture_name": str(
                payload.get("architecture_name") or architecture["architecture_name"]
            ),
            "components": {
                **dict(architecture.get("components", {}) or {}),
                **{str(key): str(value) for key, value in components.items()},
            },
            "enabled_modules": [
                str(item)
                for item in list(payload.get("enabled_modules", []) or [])
                if str(item).strip()
            ]
            or list(architecture.get("enabled_modules", []) or []),
            "bottleneck_hypothesis": str(payload.get("bottleneck_hypothesis", "")),
            "telemetry_plan": [
                str(item)
                for item in list(payload.get("telemetry_plan", []) or [])
                if str(item).strip()
            ],
            "guardrails": [
                str(item)
                for item in list(payload.get("guardrails", []) or [])
                if str(item).strip()
            ]
            or list(architecture.get("guardrails", []) or []),
            "feedback_response": str(payload.get("feedback_response", "")),
            "proposal_mode": "codex",
            "iteration_index": int(request.iteration_index),
            "feedback_consumed": bool(request.methodology_prompt_history),
        }
    )
    architecture["compiled_package_hash"] = stable_hash(architecture)
    return architecture


def _worker_response_json(response: Any) -> dict[str, Any]:
    if not bool(getattr(response, "success", False)):
        raise RuntimeError(
            "codex_proposal_worker_failed:"
            f"{getattr(response, 'metadata', {})}:"
            f"{getattr(response, 'raw_stderr', '')}"
        )
    text = str(getattr(response, "text", "") or "")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"codex_proposal_worker_returned_invalid_json:{exc}"
        ) from exc
    if not isinstance(payload, Mapping):
        raise RuntimeError("codex_proposal_worker_returned_non_object_json")
    return dict(payload)


def _adapt_bounds_for_feedback(
    *,
    base_bounds: Mapping[str, Sequence[float]],
    request: ProposalRequest,
) -> dict[str, list[float]]:
    bounds = {
        key: [float(value[0]), float(value[1])] for key, value in base_bounds.items()
    }
    if not request.methodology_prompt_history:
        return bounds
    # Feedback-consuming second and later iterations focus the search near the
    # stable reference regime while still leaving every congestion key tunable.
    focus = DEFAULT_PARAMETER_CONFIG
    for key, center in focus.items():
        low, high = bounds[key]
        width = max((high - low) * 0.35, 1e-9)
        bounds[key] = [max(low, center - width / 2.0), min(high, center + width / 2.0)]
    return bounds


def _skeleton_from_design(design: Mapping[str, Any]) -> SkeletonContract:
    return SkeletonContract(
        skeleton_id=str(
            design.get("architecture_name", "congestion_regime_breakdown_twin")
        ),
        chain_profile=str(design.get("chain_profile", "evm_pow")),
        enabled_modules=list(design.get("enabled_modules", [])),
        interaction_template="congestion_breakdown_curve",
        timeline=["load", "queue", "backpressure", "throughput", "telemetry"],
        parameter_bounds={
            key: (float(value[0]), float(value[1]))
            for key, value in dict(design.get("parameter_bounds", {}) or {}).items()
        },
        objectives=dict(OBJECTIVE_WEIGHTS),
        constraints=[
            {"name": "throughput_min_above_floor"},
            {"name": "queue_depth_within_budget"},
            {"name": "no_simulation_divergence"},
        ],
        metadata={"calibration_overrides": dict(DEFAULT_PARAMETER_CONFIG)},
    )


def _objective_values(metrics: Mapping[str, Any]) -> dict[str, float]:
    return {
        "J_fit": float(metrics["congestion_rms_throughput_error"]),
        "J_stab": float(metrics["congestion_latency_oscillation_variance"])
        + float(metrics["congestion_eviction_rate"]),
        "J_cost": float(metrics["congestion_cost_ms"]),
    }


def _scalar_score(objectives: Mapping[str, float]) -> float:
    return (
        float(objectives["J_fit"]) * OBJECTIVE_WEIGHTS["J_fit"]
        + float(objectives["J_stab"]) * OBJECTIVE_WEIGHTS["J_stab"]
        + float(objectives["J_cost"]) * 0.001 * OBJECTIVE_WEIGHTS["J_cost"]
    )


def _congestion_candidate_evaluator(pack: Any):
    def evaluator(
        config: Mapping[str, Any],
        *,
        skeleton: Any,
        baseline_kpis: Mapping[str, Any],
        requirements: Mapping[str, Any],
        objective_weights: Mapping[str, Any],
        directions: Mapping[str, str],
        architecture_candidate_id: str = "default",
        package_scoped_runtime: bool = False,
        compiled_custom_components: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        del (
            skeleton,
            baseline_kpis,
            requirements,
            package_scoped_runtime,
            compiled_custom_components,
        )
        parameters = congestion_parameters_from_config(config)
        evaluation = evaluate_fixture_pack(pack, parameters=parameters)
        metrics = evaluation.to_runtime_metrics()
        objectives = _objective_values(metrics)
        constraints_satisfied = bool(evaluation.guardrails_satisfied)
        constraint_ratio = 1.0 if constraints_satisfied else 0.0
        return {
            "configuration": {
                key: float(config[key]) for key in PARAMETER_SURFACE if key in config
            },
            "score": _scalar_score(objectives),
            "objectives": objectives,
            "objective_directions": dict(directions),
            "constraints_satisfied": constraints_satisfied,
            "violations": list(evaluation.guardrail_violations),
            "constraint_ratio": constraint_ratio,
            "architecture_candidate_id": architecture_candidate_id,
            "runtime_metrics": metrics,
            "score_evaluation": {
                "objective_weights": dict(objective_weights),
                "objective_directions": dict(directions),
                "primary_progress_metric": "J_fit",
                "primary_progress_direction": "min",
                "primary_progress_value": float(objectives["J_fit"]),
                "constraint_ratio": constraint_ratio,
                "acceptance_passed": constraints_satisfied,
                "metric_values": dict(metrics),
            },
        }

    return evaluator


def _stage2_for_design(
    *,
    design: Mapping[str, Any],
    fixture_pack_path: Path,
    population_size: int,
    max_generations: int,
    max_evaluations: int | None,
    optimizer_convergence_patience: int,
    optimizer_min_delta: float,
    seed: int,
) -> tuple[dict[str, Any], Any]:
    pack = load_fixture_pack(fixture_pack_path)
    skeleton = _skeleton_from_design(design)
    warm_start_state = {
        "frontier": [
            {
                "configuration": dict(DEFAULT_PARAMETER_CONFIG),
                "objectives": {"J_fit": 0.0, "J_stab": 0.0, "J_cost": 0.0},
                "constraints_satisfied": True,
            }
        ]
    }
    requirements: dict[str, Any] = {
        "population_size": max(2, int(population_size)),
        "max_generations": max(1, int(max_generations)),
        "pareto_size": 12,
        "optimizer_convergence_patience": max(0, int(optimizer_convergence_patience)),
        "optimizer_min_delta": max(0.0, float(optimizer_min_delta)),
        "warm_start_fraction": 0.5,
        "warm_start_state": warm_start_state,
        "compiled_scoring_plan": {
            "objective_weights": dict(OBJECTIVE_WEIGHTS),
            "objective_directions": dict(OBJECTIVE_DIRECTIONS),
            "primary_progress_metric": "J_fit",
            "primary_progress_direction": "min",
        },
        "_candidate_evaluator": _congestion_candidate_evaluator(pack),
    }
    if max_evaluations is not None:
        requirements["optimizer_max_evaluations"] = max(1, int(max_evaluations))
    optimization = run_mixed_nsga2(
        skeleton,
        baseline_kpis={},
        requirements=requirements,
        seed=int(seed),
    )
    return optimization, pack


def _frontier_from_optimization(
    optimization: Mapping[str, Any],
) -> list[dict[str, Any]]:
    frontier: list[dict[str, Any]] = []
    for item in list(optimization.get("pareto_frontier", []) or []):
        if not isinstance(item, Mapping):
            continue
        frontier.append(
            {
                "configuration": dict(item.get("configuration", {}) or {}),
                "objectives": dict(item.get("objectives", {}) or {}),
                "constraints_satisfied": bool(item.get("constraints_satisfied", True)),
                "constraint_ratio": float(item.get("constraint_ratio", 1.0) or 0.0),
                "violations": list(item.get("violations", []) or []),
                "score_evaluation": dict(item.get("score_evaluation", {}) or {}),
                "runtime_metrics": dict(item.get("runtime_metrics", {}) or {}),
            }
        )
    return frontier


def _best_candidate(optimization: Mapping[str, Any]) -> dict[str, Any]:
    candidates = [
        dict(item)
        for item in list(optimization.get("all_candidates", []) or [])
        if isinstance(item, Mapping)
    ]
    if not candidates:
        candidates = [
            dict(item)
            for item in list(optimization.get("pareto_frontier", []) or [])
            if isinstance(item, Mapping)
        ]
    if not candidates and isinstance(optimization.get("best_candidate"), Mapping):
        candidates = [dict(optimization["best_candidate"])]
    if not candidates:
        return {}

    def rank(candidate: Mapping[str, Any]) -> tuple[int, float, float, float]:
        objectives = dict(candidate.get("objectives", {}) or {})
        return (
            0 if bool(candidate.get("constraints_satisfied", False)) else 1,
            float(objectives.get("J_fit", math.inf)),
            float(objectives.get("J_stab", math.inf)),
            float(objectives.get("J_cost", math.inf)),
        )

    return min(candidates, key=rank)


def _score_report(best: Mapping[str, Any]) -> dict[str, Any]:
    objectives = dict(best.get("objectives", {}) or {})
    metrics = dict(best.get("runtime_metrics", {}) or {})
    return {
        "objective_values": {
            key: float(objectives.get(key, math.inf)) for key in OBJECTIVE_WEIGHTS
        },
        "objective_weights": dict(OBJECTIVE_WEIGHTS),
        "objective_directions": dict(OBJECTIVE_DIRECTIONS),
        "primary_progress_metric": "J_fit",
        "primary_progress_direction": "min",
        "primary_progress_value": float(objectives.get("J_fit", math.inf)),
        "constraints_satisfied": bool(best.get("constraints_satisfied", False)),
        "violations": list(best.get("violations", []) or []),
        "constraint_ratio": float(best.get("constraint_ratio", 0.0) or 0.0),
        "runtime_metrics": metrics,
    }


def _breakdown_curve_table(pack: Any, best_config: Mapping[str, Any]) -> dict[str, Any]:
    evaluation = evaluate_fixture_pack(
        pack,
        parameters=congestion_parameters_from_config(best_config),
    )
    return {
        "experiment_id": "2.1a_congestion_scaling",
        "scenario_thresholds": [
            {
                "scenario_id": item.scenario_id,
                "breakdown_threshold_tps": item.breakdown_threshold_tps,
                "min_throughput_tps": item.min_throughput_tps,
                "max_queue_depth_txs": item.max_queue_depth_txs,
            }
            for item in evaluation.scenario_results
        ],
        "rows": evaluation.to_table_rows(),
    }


def _paper_table(
    score_report: Mapping[str, Any], curve_table: Mapping[str, Any]
) -> dict[str, Any]:
    thresholds = list(curve_table.get("scenario_thresholds", []) or [])
    min_threshold = (
        min(
            float(item.get("breakdown_threshold_tps", 0.0))
            for item in thresholds
            if isinstance(item, Mapping)
        )
        if thresholds
        else 0.0
    )
    objectives = dict(score_report.get("objective_values", {}) or {})
    return {
        "table_id": "table_2_1a_congestion",
        "rows": [
            {
                "run_label": "packaged_runtime_congestion_latest",
                "target_system": "congestion_regime_mempool_twin",
                "J_fit": float(objectives.get("J_fit", math.inf)),
                "J_stab": float(objectives.get("J_stab", math.inf)),
                "J_cost": float(objectives.get("J_cost", math.inf)),
                "breakdown_threshold_tps": min_threshold,
                "guardrails_satisfied": bool(
                    score_report.get("constraints_satisfied", False)
                ),
                "architecture": "load/queue/backpressure/bottleneck/telemetry",
            }
        ],
    }


def _acceptance_checklist(
    *,
    runtime_payload: Mapping[str, Any],
    score_report: Mapping[str, Any],
    architecture: Mapping[str, Any],
    selected_skills: Mapping[str, Any],
    curve_table: Mapping[str, Any],
    paper_table: Mapping[str, Any],
) -> dict[str, Any]:
    objective_keys = set(dict(score_report.get("objective_values", {}) or {}))
    components = set(dict(architecture.get("components", {}) or {}))
    items = [
        (
            "uses_packaged_methodology_runtime",
            runtime_payload.get("status") == "complete",
        ),
        (
            "selected_skills_runtime_discoverable",
            bool(selected_skills.get("skills_are_runtime_discoverable")),
        ),
        (
            "architecture_has_congestion_components",
            {"load_profile", "queue", "backpressure", "telemetry"}.issubset(components),
        ),
        (
            "optimizer_visible_congestion_surface",
            set(PARAMETER_SURFACE).issubset(
                set(dict(architecture.get("parameter_bounds", {}) or {}))
            ),
        ),
        (
            "reports_J_fit_J_stab_J_cost",
            objective_keys == {"J_fit", "J_stab", "J_cost"},
        ),
        ("guardrails_satisfied", bool(score_report.get("constraints_satisfied"))),
        (
            "emits_breakdown_curve_summary",
            bool(curve_table.get("rows"))
            and bool(curve_table.get("scenario_thresholds")),
        ),
        ("emits_paper_table", bool(paper_table.get("rows"))),
        (
            "outer_feedback_present_for_multi_iteration",
            len(runtime_payload.get("iterations", []) or []) <= 1
            or bool(runtime_payload["iterations"][1].get("prompt_history_consumed")),
        ),
        (
            "no_paper_specific_skill_added",
            not any(
                "part2" in name or "experiment" in name
                for name in REQUIRED_CONGESTION_SKILLS
            ),
        ),
    ]
    payload_items = [{"name": name, "passed": bool(passed)} for name, passed in items]
    return {
        "status": "pass" if all(item["passed"] for item in payload_items) else "fail",
        "items": payload_items,
    }


def run_part2_1a_congestion(
    *,
    output_dir: str | Path = DEFAULT_RESULTS_DIR,
    fixture_pack_path: str | Path | None = None,
    proposal_mode: str = "deterministic",
    worker_runtime: Any | None = None,
    worker_model: str | None = None,
    worker_reasoning_effort: str | None = None,
    worker_timeout_seconds: int = 900,
    algorithm_iterations: int = 2,
    candidate_budget_per_iteration: int = 1,
    lower_level_max_iterations: int = 4,
    population_size: int = 8,
    max_generations: int | None = None,
    max_evaluations: int | None = None,
    optimizer_convergence_patience: int = 2,
    optimizer_min_delta: float = 1e-9,
    seed: int = 11,
    improvement_context_enabled: bool = False,
) -> dict[str, str]:
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    fixture_pack = Path(fixture_pack_path or DEFAULT_FIXTURE_PACK).resolve()
    validate_congestion_parameter_bounds(PARAMETER_SURFACE)
    active_proposal_mode = str(proposal_mode or "deterministic").strip().lower()
    if active_proposal_mode not in PROPOSAL_MODES:
        raise ValueError(f"unsupported_proposal_mode:{proposal_mode}")
    active_worker_runtime = worker_runtime
    ephemeral_worker_runtime_root: tempfile.TemporaryDirectory[str] | None = None
    if active_proposal_mode == "codex" and active_worker_runtime is None:
        ephemeral_worker_runtime_root = tempfile.TemporaryDirectory(
            prefix="part2_1a_codex_runtime_"
        )
        active_worker_runtime = _worker_runtime.create_worker_runtime(
            "codex",
            runtime_root=ephemeral_worker_runtime_root.name,
            model=worker_model,
            reasoning_effort=worker_reasoning_effort,
        )

    selected_skills = _skill_discovery_report(output)
    selected_skills.update(
        {
            "proposal_mode": active_proposal_mode,
            "worker_runtime_persistence": (
                "ephemeral_tempdir"
                if ephemeral_worker_runtime_root is not None
                else (
                    "external_or_injected" if active_worker_runtime is not None else ""
                )
            ),
            "worker_runtime_root": (
                str(getattr(active_worker_runtime, "runtime_root", ""))
                if active_worker_runtime is not None
                else ""
            ),
            "worker_name": (
                str(getattr(active_worker_runtime, "worker_name", ""))
                if active_worker_runtime is not None
                else ""
            ),
        }
    )
    request_text = build_request_text()
    improvement_context = _improvement_context_payload(improvement_context_enabled)
    candidate_roles = [
        _candidate_role(index)
        for index in range(1, max(1, int(candidate_budget_per_iteration)) + 1)
    ]
    requirements = {
        "parameter_bounds": dict(PARAMETER_SURFACE),
        "selected_skill_names": list(REQUIRED_CONGESTION_SKILLS),
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "primary_progress_metric": "J_fit",
        "primary_progress_direction": "min",
        "objective_weights": dict(OBJECTIVE_WEIGHTS),
        "objective_directions": dict(OBJECTIVE_DIRECTIONS),
        "improvement_context": improvement_context,
        "candidate_roles": candidate_roles,
    }
    runtime_inputs = MethodologyRuntimeInputs(
        request_text=request_text,
        attachments=(str(fixture_pack),),
        requirements=requirements,
        baseline_kpis={},
        metadata={
            "experiment_id": "2.1a_congestion_scaling",
            "pipeline_surface": "packaged_methodology_runtime",
            "selected_skill_names": list(REQUIRED_CONGESTION_SKILLS),
            "improvement_context_enabled": bool(improvement_context_enabled),
        },
    )
    config = MethodologyRuntimeConfig(
        algorithm_iterations=max(1, int(algorithm_iterations)),
        candidate_budget_per_iteration=max(1, int(candidate_budget_per_iteration)),
        lower_level_max_iterations=max(1, int(lower_level_max_iterations)),
        archive_enabled=True,
        exemplars_enabled=True,
        exemplar_top_k=3,
        seed=int(seed),
        parameter_surface_discovery_enabled=True,
        discovery_mode="suggest",
    )

    iteration_artifacts: list[dict[str, Any]] = []
    stage2_runs: dict[tuple[int, int], dict[str, Any]] = {}
    candidate_architectures: dict[tuple[int, int], dict[str, Any]] = {}

    def proposal_runner(request: ProposalRequest) -> ProposalResult:
        iter_dir = output / f"iter_{request.iteration_index:03d}"
        iter_dir.mkdir(parents=True, exist_ok=True)
        bounds = _adapt_bounds_for_feedback(
            base_bounds=PARAMETER_SURFACE, request=request
        )
        candidates: list[ProposalCandidate] = []
        for candidate_index in range(1, max(1, int(request.candidate_budget)) + 1):
            candidate_dir = (
                iter_dir
                if int(request.candidate_budget) == 1
                else iter_dir / f"candidate_{candidate_index:02d}"
            )
            candidate_dir.mkdir(parents=True, exist_ok=True)
            role = _candidate_role(candidate_index)
            worker_response_payload: dict[str, Any] | None = None
            if active_proposal_mode == "codex":
                if active_worker_runtime is None:
                    raise RuntimeError("codex_proposal_mode_requires_worker_runtime")
                worker_request = WorkerRequest(
                    worker="codex",
                    task_id=(
                        "part2_1a_congestion_proposal_"
                        f"{request.iteration_index:03d}_{candidate_index:02d}"
                    ),
                    task_kind="methodology_upper_level_proposal",
                    cwd=str(_REPO_ROOT),
                    timeout_seconds=max(1, int(worker_timeout_seconds)),
                    bundle_manifest_path=str(
                        getattr(active_worker_runtime, "bundle_manifest_path", "") or ""
                    )
                    or None,
                    bundle_paths=tuple(
                        str(item)
                        for item in getattr(active_worker_runtime, "bundle_paths", ())
                    ),
                    output_schema=_codex_proposal_schema(),
                    prompt=_codex_proposal_prompt(
                        request=request,
                        candidate_bounds=bounds,
                        fixture_pack_path=fixture_pack,
                        candidate_index=candidate_index,
                        candidate_role=role,
                        improvement_context_enabled=improvement_context_enabled,
                    ),
                    metadata={
                        "experiment_id": "2.1a_congestion_scaling",
                        "pipeline_surface": "packaged_methodology_runtime",
                        "proposal_mode": "codex",
                        "iteration_index": int(request.iteration_index),
                        "candidate_index": candidate_index,
                        "candidate_role": role["role"],
                    },
                )
                worker_response = active_worker_runtime.client.invoke(worker_request)
                worker_payload = _worker_response_json(worker_response)
                architecture = _architecture_from_codex_payload(
                    worker_payload,
                    fallback_bounds=bounds,
                    request=request,
                )
                worker_response_payload = {
                    "success": bool(getattr(worker_response, "success", False)),
                    "session_id": getattr(worker_response, "session_id", None),
                    "metadata": dict(getattr(worker_response, "metadata", {}) or {}),
                    "payload_hash": stable_hash(worker_payload),
                }
            else:
                architecture = _base_architecture(bounds)
                architecture["iteration_index"] = int(request.iteration_index)
                architecture["feedback_consumed"] = bool(
                    request.methodology_prompt_history
                )
                architecture["proposal_mode"] = "deterministic"
            architecture["candidate_index"] = candidate_index
            architecture["candidate_role"] = role["role"]
            architecture["candidate_role_instruction"] = role["instruction"]
            architecture["improvement_context_enabled"] = bool(
                improvement_context_enabled
            )
            architecture["compiled_package_hash"] = stable_hash(architecture)
            proposal_payload = {
                "request_text": request_text,
                "improvement_context": improvement_context,
                "candidate_role": role,
                "methodology_prompt_history": dict(
                    request.methodology_prompt_history or {}
                ),
                "methodology_exemplars": dict(request.methodology_exemplars or {}),
                "selected_skill_names": list(REQUIRED_CONGESTION_SKILLS),
                "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
                "candidate_architecture": architecture,
                "worker_response": worker_response_payload,
            }
            proposal_path = Path(
                _write_json(candidate_dir / "proposal_request.json", proposal_payload)
            )
            architecture_path = Path(
                _write_json(candidate_dir / "candidate_architecture.json", architecture)
            )
            candidate_architectures[(int(request.iteration_index), candidate_index)] = (
                dict(architecture)
            )
            iteration_artifacts.append(
                {
                    "iteration_index": int(request.iteration_index),
                    "candidate_index": candidate_index,
                    "candidate_role": role["role"],
                    "proposal_request": str(proposal_path),
                    "candidate_architecture": str(architecture_path),
                    "prompt_history_input_hash": (
                        request.methodology_prompt_history_hash
                    ),
                    "proposal_mode": active_proposal_mode,
                    "worker_response": worker_response_payload is not None,
                    "worker_session_id": (
                        worker_response_payload.get("session_id")
                        if worker_response_payload
                        else None
                    ),
                }
            )
            candidates.append(
                ProposalCandidate(
                    design=architecture,
                    metadata={
                        "candidate_dir": str(candidate_dir),
                        "candidate_parameter_surface": {"parameter_bounds": bounds},
                        "compiled_scoring_plan": {
                            "objective_weights": dict(OBJECTIVE_WEIGHTS),
                            "objective_directions": dict(OBJECTIVE_DIRECTIONS),
                            "primary_progress_metric": "J_fit",
                            "primary_progress_direction": "min",
                        },
                        "source_paths": {
                            "proposal_request": str(proposal_path),
                            "candidate_architecture": str(architecture_path),
                        },
                    },
                )
            )
        consumed_hash = (
            request.methodology_prompt_history_hash
            if request.methodology_prompt_history
            else None
        )
        return ProposalResult(
            candidates=tuple(candidates), consumed_prompt_history_hash=consumed_hash
        )

    def stage2_runner(request: Stage2Request) -> MethodologyStage2Result:
        optimization, pack = _stage2_for_design(
            design=request.candidate.design,
            fixture_pack_path=fixture_pack,
            population_size=population_size,
            max_generations=max_generations or request.lower_level_max_iterations,
            max_evaluations=max_evaluations,
            optimizer_convergence_patience=optimizer_convergence_patience,
            optimizer_min_delta=optimizer_min_delta,
            seed=(
                int(seed)
                + (
                    (int(request.iteration_index) - 1)
                    * int(config.candidate_budget_per_iteration)
                )
                + int(request.candidate_index)
                - 1
            ),
        )
        frontier = _frontier_from_optimization(optimization)
        best = _best_candidate(optimization)
        stage2_runs[(int(request.iteration_index), int(request.candidate_index))] = {
            "optimization": optimization,
            "frontier": frontier,
            "best_candidate": best,
            "pack": pack,
            "feedback_context_hash": request.methodology_feedback_context_hash,
        }
        feedback = {
            "primary_progress_metric": "J_fit",
            "primary_progress_direction": "min",
            "fit_error": float(
                dict(best.get("objectives", {}) or {}).get("J_fit", math.inf)
            ),
            "objective_values": dict(best.get("objectives", {}) or {}),
            "guardrails_satisfied": bool(best.get("constraints_satisfied", False)),
            "optimizer_summary": dict(optimization.get("summary", {}) or {}),
        }
        return MethodologyStage2Result(
            frontier=tuple(frontier),
            feedback=feedback,
            consumed_methodology_feedback_context_hash=request.methodology_feedback_context_hash,
        )

    runtime_result = run_methodology_runtime(
        config=config,
        inputs=runtime_inputs,
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )
    runtime_payload = runtime_result_payload(runtime_result)
    if not stage2_runs:
        raise RuntimeError(
            f"methodology_runtime_produced_no_stage2_runs:{runtime_payload}"
        )
    best_key = min(
        stage2_runs,
        key=lambda key: (
            float(
                dict(
                    stage2_runs[key]["best_candidate"].get("objectives", {}) or {}
                ).get("J_fit", math.inf)
            ),
            float(
                dict(
                    stage2_runs[key]["best_candidate"].get("objectives", {}) or {}
                ).get("J_stab", math.inf)
            ),
            float(
                dict(
                    stage2_runs[key]["best_candidate"].get("objectives", {}) or {}
                ).get("J_cost", math.inf)
            ),
        ),
    )
    best_iteration, best_candidate_index = best_key
    best_run = stage2_runs[best_key]
    best_candidate = dict(best_run["best_candidate"])
    best_config = dict(
        best_candidate.get("configuration", {}) or DEFAULT_PARAMETER_CONFIG
    )
    score = _score_report(best_candidate)
    curve_table = _breakdown_curve_table(best_run["pack"], best_config)
    paper_table = _paper_table(score, curve_table)
    architecture = dict(
        candidate_architectures.get(best_key) or _base_architecture(PARAMETER_SURFACE)
    )
    architecture.update(
        {
            "target_system": "congestion_regime_mempool_twin",
            "selected_iteration": best_iteration,
            "selected_candidate_index": best_candidate_index,
            "selected_skill_names": list(REQUIRED_CONGESTION_SKILLS),
        }
    )
    calibrated_parameters = {
        "best_configuration": best_config,
        "parameter_bounds": dict(PARAMETER_SURFACE),
        "optimizer": dict(best_run["optimization"].get("summary", {}) or {}),
        "pareto_frontier_size": len(
            best_run["optimization"].get("pareto_frontier", []) or []
        ),
    }
    optimizer_summary = {
        **dict(best_run["optimization"].get("summary", {}) or {}),
        "best_objectives": dict(best_candidate.get("objectives", {}) or {}),
        "total_evaluations": int(
            best_run["optimization"].get("total_evaluations", 0) or 0
        ),
    }
    request_pack = {
        "experiment_id": "2.1a_congestion_scaling",
        "target_system": "congestion_regime_mempool_twin",
        "request_text": request_text,
        "improvement_context": improvement_context,
        "candidate_roles": candidate_roles,
        "fixture_pack_path": str(fixture_pack),
        "selected_skill_names": list(REQUIRED_CONGESTION_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "objective_vector": ["J_fit", "J_stab", "J_cost"],
    }
    run_manifest = {
        "experiment_id": "2.1a_congestion_scaling",
        "pipeline_surface": "packaged_methodology_runtime",
        "config_snapshot": _copy_static_config(output),
        "runtime": {
            "algorithm_iterations": int(config.algorithm_iterations),
            "candidate_budget_per_iteration": int(
                config.candidate_budget_per_iteration
            ),
            "lower_level_max_iterations": int(config.lower_level_max_iterations),
            "lower_level_optimizer": "mixed_variable_nsga2",
            "population_size": int(population_size),
            "max_generations": int(max_generations or lower_level_max_iterations),
            "max_evaluations": (
                int(max_evaluations) if max_evaluations is not None else None
            ),
            "optimizer_convergence_patience": max(
                0, int(optimizer_convergence_patience)
            ),
            "optimizer_min_delta": max(0.0, float(optimizer_min_delta)),
            "seed": int(seed),
        },
        "worker": selected_skills,
        "artifacts": iteration_artifacts,
        "improvement_context": improvement_context,
        "candidate_roles": [item["role"] for item in candidate_roles],
    }
    feedback_trace = {
        "iterations": runtime_payload.get("iterations", []),
        "outer_loop_interpretation": "outer iterations revise the LLM-authored congestion architecture and parameter surface; inner NSGA-II calibrates numeric parameters for a fixed design",
    }
    checklist = _acceptance_checklist(
        runtime_payload=runtime_payload,
        score_report=score,
        architecture=architecture,
        selected_skills=selected_skills,
        curve_table=curve_table,
        paper_table=paper_table,
    )

    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "selected_skills": selected_skills,
        "run_manifest": run_manifest,
        "runtime_result": runtime_payload,
        "improvement_context": improvement_context,
        "candidate_role_summary": {
            "candidate_budget_per_iteration": int(
                config.candidate_budget_per_iteration
            ),
            "roles": [dict(role) for role in candidate_roles],
            "enabled": bool(improvement_context_enabled),
        },
        "candidate_architecture": architecture,
        "calibrated_parameters": calibrated_parameters,
        "optimizer_summary": optimizer_summary,
        "score_report": score,
        "breakdown_curve_table": curve_table,
        "paper_table_congestion": paper_table,
        "feedback_trace": feedback_trace,
        "acceptance_checklist": checklist,
    }
    manifest: dict[str, str] = {}
    for name, payload in payloads.items():
        manifest[name] = _write_json(output / f"{name}.json", payload)
    manifest["artifacts"] = _write_json(output / "artifacts.json", manifest)
    if ephemeral_worker_runtime_root is not None:
        ephemeral_worker_runtime_root.cleanup()
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Part 2.1a congestion via the packaged methodology runtime."
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument("--fixture-pack-path", default=None)
    parser.add_argument(
        "--proposal-mode",
        choices=PROPOSAL_MODES,
        default="deterministic",
        help="Upper-level proposal source: deterministic fixture or real Codex worker.",
    )
    parser.add_argument("--worker-model", default=None)
    parser.add_argument("--worker-reasoning-effort", default=None)
    parser.add_argument("--worker-timeout-seconds", type=int, default=900)
    parser.add_argument("--algorithm-iterations", type=int, default=2)
    parser.add_argument("--candidate-budget-per-iteration", type=int, default=1)
    parser.add_argument("--lower-level-max-iterations", type=int, default=4)
    parser.add_argument("--population-size", type=int, default=8)
    parser.add_argument("--max-generations", type=int, default=None)
    parser.add_argument("--max-evaluations", type=int, default=None)
    parser.add_argument("--optimizer-convergence-patience", type=int, default=2)
    parser.add_argument("--optimizer-min-delta", type=float, default=1e-9)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument(
        "--improvement-context",
        action="store_true",
        help="include previous-result diagnostics and candidate-role guidance",
    )
    args = parser.parse_args(argv)
    manifest = run_part2_1a_congestion(
        output_dir=args.output_dir,
        fixture_pack_path=args.fixture_pack_path,
        proposal_mode=args.proposal_mode,
        worker_model=args.worker_model,
        worker_reasoning_effort=args.worker_reasoning_effort,
        worker_timeout_seconds=args.worker_timeout_seconds,
        algorithm_iterations=args.algorithm_iterations,
        candidate_budget_per_iteration=args.candidate_budget_per_iteration,
        lower_level_max_iterations=args.lower_level_max_iterations,
        population_size=args.population_size,
        max_generations=args.max_generations,
        max_evaluations=args.max_evaluations,
        optimizer_convergence_patience=args.optimizer_convergence_patience,
        optimizer_min_delta=args.optimizer_min_delta,
        seed=args.seed,
        improvement_context_enabled=args.improvement_context,
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
