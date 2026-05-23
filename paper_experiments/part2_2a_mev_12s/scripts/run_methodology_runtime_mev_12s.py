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
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.interfaces import WorkerRequest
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
from dt_builder_backend.mev_pbs import (
    ExactSubsetBudgetExceeded,
    PolicyFamily,
    evaluate_beam_search_policy,
    evaluate_exact_subset_policy,
    evaluate_greedy_policy,
    load_fixture_pack,
)
from dt_builder_backend.optimization.mixed_nsga2 import run_mixed_nsga2

PART2_2A_ROOT = _REPO_ROOT / "paper_experiments" / "part2_2a_mev_12s"
DEFAULT_CONFIG_DIR = PART2_2A_ROOT / "config"
DEFAULT_FIXTURE_PACK = DEFAULT_CONFIG_DIR / "fixture_pack.json"
DEFAULT_RESULTS_DIR = PART2_2A_ROOT / "results" / "latest"

REQUIRED_MEV_SKILLS: tuple[str, ...] = (
    "mev-policy-twin",
    "blockchain-mev-pbs",
    "capability-mev-pbs",
    "blockchain-mempool-modeling",
    "evaluation-normalization",
)
EXPLICIT_SKILL_INVOCATIONS: tuple[str, ...] = tuple(
    f"${name}" for name in REQUIRED_MEV_SKILLS
)

PROPOSAL_MODES: tuple[str, ...] = ("deterministic", "codex")
POLICY_FAMILIES: tuple[str, ...] = tuple(member.value for member in PolicyFamily)

PARAMETER_SURFACE: dict[str, list[float]] = {
    "mev_search_budget_ms": [1000.0, 12000.0],
    "mev_candidate_bundle_limit": [1.0, 16.0],
    "mev_surrogate_fee_weight": [0.25, 2.0],
    "mev_latency_penalty_weight": [0.0, 2.0],
    "mev_conflict_penalty": [0.0, 5.0],
    "mev_timeout_reserve_ms": [0.0, 3000.0],
    "mev_risk_cap_bps": [0.0, 1500.0],
    "mev_beam_search_width": [2.0, 8.0],
    "mev_beam_search_depth": [2.0, 8.0],
    "mev_exact_subset_max_n": [4.0, 8.0],
}
DEFAULT_PARAMETER_CONFIG: dict[str, float] = {
    "mev_search_budget_ms": 12000.0,
    "mev_candidate_bundle_limit": 16.0,
    "mev_surrogate_fee_weight": 1.0,
    "mev_latency_penalty_weight": 0.0,
    "mev_conflict_penalty": 1.0,
    "mev_timeout_reserve_ms": 0.0,
    "mev_risk_cap_bps": 1500.0,
    "mev_beam_search_width": 8.0,
    "mev_beam_search_depth": 8.0,
    "mev_exact_subset_max_n": 8.0,
}
OBJECTIVE_WEIGHTS: dict[str, float] = {"J_fit": 1.0, "J_stab": 0.75, "J_cost": 0.25}
OBJECTIVE_DIRECTIONS: dict[str, str] = {
    "J_fit": "min",
    "J_stab": "min",
    "J_cost": "min",
}
RESOLUTION_TARGET: dict[str, Any] = {
    "J_fit_max": 0.02,
    "mev_capture_rate_min": 1.0,
    "reward_delta_eth_min": 0.0,
    "wall_clock_ms_max": 12000,
    "invalid_conflict_count_max": 0,
    "valid_block_required": True,
    "interpretation": (
        "controlled MEV/PBS target: recover the reference profitable bundle set "
        "inside the 12-second proposer window with no invalid conflicts"
    ),
}
RUNTIME_METRIC_KEYS: tuple[str, ...] = (
    "candidate_txs",
    "mev_available_value",
    "mev_captured_value",
    "mev_capture_rate",
    "mev_baseline_value",
    "mev_reward_delta",
    "mev_bundle_conflicts_seen",
    "mev_bundle_conflicts_resolved",
    "mev_invalid_conflict_count",
    "mev_risk_cap_breaches",
    "mev_wall_clock_ms",
    "mev_timeout_used",
    "mev_valid_block",
)
CANDIDATE_ROLES: tuple[dict[str, str], ...] = (
    {
        "role": "exact_reference_focused",
        "policy_family": PolicyFamily.EXACT_SUBSET.value,
        "instruction": "prioritize exact conflict-free reference capture for the small synthetic slot",
    },
    {
        "role": "beam_conflict_focused",
        "policy_family": PolicyFamily.BEAM_SEARCH.value,
        "instruction": "prioritize scalable conflict-aware beam search with explicit pruning and 12s stopping",
    },
    {
        "role": "greedy_latency_focused",
        "policy_family": PolicyFamily.GREEDY.value,
        "instruction": "prioritize simple value-first greedy selection with low latency and valid-block guarantees",
    },
)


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


def _skill_discovery_report() -> dict[str, Any]:
    bundle_manifest = _worker_runtime._bundle_manifest_payload()
    with tempfile.TemporaryDirectory(prefix="part2_2a_codex_skill_probe_") as tmp:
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
    missing = [name for name in REQUIRED_MEV_SKILLS if name not in discoverable]
    return {
        "skill_delivery_mode": "full_bundle",
        "codex_skill_discovery_mode": "runtime_agents_skills",
        "discoverable_skill_root": "<temporary_codex_runtime>/.agents/skills",
        "discoverable_skill_count": len(discoverable),
        "selected_skill_names": list(REQUIRED_MEV_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "missing_selected_skills": missing,
        "skills_are_runtime_discoverable": not missing,
    }


def build_request_text() -> str:
    skills = ", ".join(EXPLICIT_SKILL_INVOCATIONS)
    return "\n".join(
        [
            "Use the calibrated Ethereum mempool digital twin as an environment substrate for a MEV/PBS application.",
            f"Use selected Codex skills: {skills}.",
            "Target question: can an AI-authored validator-side policy recover a high-value block within the 12-second proposer window?",
            "Upper level chooses policy family, conflict handling, scoring, ordering, and timeout/fallback structure.",
            "Lower level tunes optimizer-visible pruning, scoring, timing, and risk parameters for a fixed policy design.",
            "Report J_fit, J_stab, and J_cost separately; do not collapse reward, validity, and time into one opaque score.",
            "Guardrails: wall-clock <= 12s, valid block, no invalid bundle conflicts, no unavailable information channels.",
            "Do not claim live relay superiority; this is a controlled synthetic or archive-shaped MEV/PBS result.",
        ]
    )


def _candidate_role(candidate_index: int) -> dict[str, str]:
    return dict(CANDIDATE_ROLES[(int(candidate_index) - 1) % len(CANDIDATE_ROLES)])


def _base_architecture(
    parameter_bounds: Mapping[str, Sequence[float]],
    *,
    policy_family: str = PolicyFamily.EXACT_SUBSET.value,
) -> dict[str, Any]:
    normalized_policy = _normalize_policy_family(policy_family)
    return {
        "architecture_name": "mev_12s_validator_policy_twin",
        "target_system": "validator_side_mev_12s_policy_application",
        "substrate": "calibrated_ethereum_mempool_dt",
        "chain_profile": "evm_pos_pbs_synthetic",
        "policy_family": normalized_policy,
        "components": {
            "mempool_view": "synthetic_slot_fixture_over_mempool_substrate",
            "opportunity_extractor": "bundle_candidate_reader_with_reference_outcome",
            "conflict_resolver": "conflict_graph_pruning",
            "ordering_policy": "value_latency_risk_scoring",
            "timeout_policy": "12s_budget_guardrail_with_best_so_far_fallback",
            "telemetry": "reward_capture_conflicts_latency_validity_report",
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
            "wall_clock_within_12s",
            "valid_block_required",
            "no_invalid_bundle_conflicts",
            "positive_reward_delta",
        ],
    }


def _normalize_policy_family(value: Any) -> str:
    text = str(value or "").strip()
    aliases = {
        "greedy": PolicyFamily.GREEDY.value,
        "exact": PolicyFamily.EXACT_SUBSET.value,
        "exact_subset": PolicyFamily.EXACT_SUBSET.value,
        "beam": PolicyFamily.BEAM_SEARCH.value,
        "beam_search": PolicyFamily.BEAM_SEARCH.value,
    }
    if text in POLICY_FAMILIES:
        return text
    if text in aliases:
        return aliases[text]
    return PolicyFamily.EXACT_SUBSET.value


def _codex_proposal_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "architecture_name": {"type": "string"},
            "policy_family": {"type": "string", "enum": list(POLICY_FAMILIES)},
            "components": {
                "type": "object",
                "additionalProperties": {"type": "string"},
            },
            "parameter_bounds": {
                "type": "object",
                "additionalProperties": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
            "guardrails": {"type": "array", "items": {"type": "string"}},
            "strategy_rationale": {"type": "string"},
            "feedback_response": {"type": "string"},
        },
        "required": [
            "architecture_name",
            "policy_family",
            "components",
            "parameter_bounds",
        ],
        "additionalProperties": True,
    }


def _codex_proposal_prompt(
    *,
    request: ProposalRequest,
    candidate_bounds: Mapping[str, Sequence[float]],
    fixture_pack_path: Path,
    candidate_index: int,
    candidate_role: Mapping[str, str],
) -> str:
    history = json.dumps(
        _jsonable(request.methodology_prompt_history or {}), indent=2, sort_keys=True
    )
    exemplars = json.dumps(
        _jsonable(request.methodology_exemplars or {}), indent=2, sort_keys=True
    )
    bounds = json.dumps(_jsonable(candidate_bounds), indent=2, sort_keys=True)
    return "\n".join(
        [
            "You are the upper-level LLM architect for a controlled MEV/PBS 12-second application over a calibrated mempool DT.",
            "Return JSON only. Do not emit prose outside JSON.",
            f"Selected skills: {', '.join(EXPLICIT_SKILL_INVOCATIONS)}",
            f"Candidate role: {candidate_role.get('role')} — {candidate_role.get('instruction')}",
            f"Preferred policy family for this role: {candidate_role.get('policy_family')}",
            f"Fixture pack path: {fixture_pack_path}",
            "Goal: choose a validator-side block-building policy architecture that resolves bundle conflicts and can recover high MEV reward within 12 seconds.",
            "Use one policy_family from: " + ", ".join(POLICY_FAMILIES),
            "Keep all numeric knobs within these optimizer-visible bounds:",
            bounds,
            "Previous methodology feedback and archive context:",
            history,
            "Top-K exemplars:",
            exemplars,
            "Required JSON fields: architecture_name, policy_family, components, parameter_bounds, guardrails, strategy_rationale, feedback_response.",
            "Do not claim live relay data. This is a deterministic fixture / archive-shaped paper application.",
        ]
    )


def _architecture_from_codex_payload(
    payload: Mapping[str, Any],
    *,
    fallback_bounds: Mapping[str, Sequence[float]],
    request: ProposalRequest,
    preferred_policy_family: str,
) -> dict[str, Any]:
    architecture = _base_architecture(
        fallback_bounds,
        policy_family=payload.get("policy_family", preferred_policy_family),
    )
    raw_bounds = payload.get("parameter_bounds")
    if isinstance(raw_bounds, Mapping):
        sanitized: dict[str, list[float]] = {}
        for key, fallback in fallback_bounds.items():
            value = raw_bounds.get(key, fallback)
            if (
                isinstance(value, Sequence)
                and not isinstance(value, (str, bytes))
                and len(value) == 2
            ):
                low = max(float(fallback[0]), float(value[0]))
                high = min(float(fallback[1]), float(value[1]))
                if low > high:
                    low, high = float(fallback[0]), float(fallback[1])
                sanitized[str(key)] = [low, high]
            else:
                sanitized[str(key)] = [float(fallback[0]), float(fallback[1])]
        architecture["parameter_bounds"] = sanitized
    components = payload.get("components")
    if isinstance(components, Mapping) and components:
        architecture["components"] = {str(k): str(v) for k, v in components.items()}
    guardrails = payload.get("guardrails")
    if isinstance(guardrails, list) and guardrails:
        architecture["guardrails"] = [str(item) for item in guardrails]
    architecture.update(
        {
            "architecture_name": str(
                payload.get("architecture_name")
                or architecture.get("architecture_name")
            ),
            "policy_family": _normalize_policy_family(
                payload.get("policy_family", preferred_policy_family)
            ),
            "strategy_rationale": str(payload.get("strategy_rationale", "")),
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
            "codex_mev_12s_proposal_worker_failed:"
            f"{getattr(response, 'metadata', {})}:"
            f"{getattr(response, 'raw_stderr', '')}"
        )
    text = str(getattr(response, "text", "") or "")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"codex_mev_12s_proposal_worker_returned_invalid_json:{exc}"
        ) from exc
    if not isinstance(payload, Mapping):
        raise RuntimeError("codex_mev_12s_proposal_worker_returned_non_object_json")
    return dict(payload)


def _skeleton_from_design(design: Mapping[str, Any]) -> SkeletonContract:
    return SkeletonContract(
        skeleton_id=str(
            design.get("architecture_name", "mev_12s_validator_policy_twin")
        ),
        chain_profile=str(design.get("chain_profile", "evm_pos_pbs_synthetic")),
        enabled_modules=list(
            design.get(
                "enabled_modules", ["mempool", "network", "execution", "telemetry"]
            )
        ),
        interaction_template="mev_pbs_12s_policy_search",
        timeline=[
            "mempool",
            "bundle_extraction",
            "conflict_resolution",
            "block_assembly",
            "telemetry",
        ],
        parameter_bounds={
            key: (float(value[0]), float(value[1]))
            for key, value in dict(design.get("parameter_bounds", {}) or {}).items()
        },
        objectives=dict(OBJECTIVE_WEIGHTS),
        constraints=[
            {"name": "wall_clock_within_12s"},
            {"name": "valid_block_required"},
            {"name": "no_invalid_bundle_conflicts"},
        ],
        metadata={
            "calibration_overrides": {
                **dict(DEFAULT_PARAMETER_CONFIG),
                "policy_family": _normalize_policy_family(design.get("policy_family")),
            }
        },
    )


def _evaluate_mev_candidate(
    config: Mapping[str, Any],
    *,
    skeleton: SkeletonContract,
    baseline_kpis: Mapping[str, Any],
    requirements: Mapping[str, Any],
    objective_weights: Mapping[str, Any],
    directions: Mapping[str, str],
    architecture_candidate_id: str,
    package_scoped_runtime: bool,
    compiled_custom_components: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    del (
        skeleton,
        baseline_kpis,
        objective_weights,
        directions,
        package_scoped_runtime,
        compiled_custom_components,
    )
    fixture_pack_path = Path(
        str(requirements.get("fixture_pack_path") or DEFAULT_FIXTURE_PACK)
    )
    fixture = load_fixture_pack(fixture_pack_path).fixtures[0]
    policy_family = _normalize_policy_family(config.get("policy_family"))
    search_budget_ms = int(round(float(config.get("mev_search_budget_ms", 12000.0))))
    timeout_reserve_ms = int(round(float(config.get("mev_timeout_reserve_ms", 0.0))))
    if policy_family == PolicyFamily.EXACT_SUBSET.value:
        try:
            evaluation = evaluate_exact_subset_policy(
                fixture,
                max_n=int(round(float(config.get("mev_exact_subset_max_n", 8.0)))),
                search_budget_ms=search_budget_ms,
                timeout_reserve_ms=timeout_reserve_ms,
            )
        except ExactSubsetBudgetExceeded:
            evaluation = evaluate_greedy_policy(
                fixture,
                candidate_bundle_limit=int(
                    round(float(config.get("mev_candidate_bundle_limit", 16.0)))
                ),
                search_budget_ms=search_budget_ms,
                timeout_reserve_ms=timeout_reserve_ms,
                value_weight=float(config.get("mev_surrogate_fee_weight", 1.0)),
                latency_penalty_weight=float(
                    config.get("mev_latency_penalty_weight", 0.0)
                ),
                conflict_penalty=float(config.get("mev_conflict_penalty", 1.0)),
                risk_cap_bps=int(round(float(config.get("mev_risk_cap_bps", 1500.0)))),
            )
    elif policy_family == PolicyFamily.BEAM_SEARCH.value:
        evaluation = evaluate_beam_search_policy(
            fixture,
            beam_width=int(round(float(config.get("mev_beam_search_width", 8.0)))),
            beam_depth=int(round(float(config.get("mev_beam_search_depth", 8.0)))),
            search_budget_ms=search_budget_ms,
            timeout_reserve_ms=timeout_reserve_ms,
        )
    else:
        evaluation = evaluate_greedy_policy(
            fixture,
            candidate_bundle_limit=int(
                round(float(config.get("mev_candidate_bundle_limit", 16.0)))
            ),
            search_budget_ms=search_budget_ms,
            timeout_reserve_ms=timeout_reserve_ms,
            value_weight=float(config.get("mev_surrogate_fee_weight", 1.0)),
            latency_penalty_weight=float(config.get("mev_latency_penalty_weight", 0.0)),
            conflict_penalty=float(config.get("mev_conflict_penalty", 1.0)),
            risk_cap_bps=int(round(float(config.get("mev_risk_cap_bps", 1500.0)))),
        )
    metrics = evaluation.to_runtime_metrics()
    reference_delta = float(fixture.reference_outcome.total_value_eth) - float(
        fixture.baseline_outcome.total_value_eth
    )
    reward_delta = float(metrics["mev_reward_delta"])
    j_fit = abs(reward_delta - reference_delta)
    j_stab = float(metrics["mev_invalid_conflict_count"]) * 1000.0
    j_stab += 0.0 if bool(metrics["mev_valid_block"]) else 1000.0
    j_stab += float(metrics["mev_risk_cap_breaches"]) * 10.0
    j_cost = float(metrics["mev_wall_clock_ms"])
    constraints_satisfied = (
        bool(metrics["mev_valid_block"])
        and float(metrics["mev_wall_clock_ms"]) <= 12000.0
        and int(metrics["mev_invalid_conflict_count"]) == 0
        and reward_delta > 0.0
    )
    objectives = {
        "J_fit": float(j_fit),
        "J_stab": float(j_stab),
        "J_cost": float(j_cost),
    }
    score = j_fit + (j_stab * 0.001) + (j_cost * 0.000001)
    return {
        "configuration": dict(config),
        "objectives": objectives,
        "score": float(score),
        "constraints_satisfied": bool(constraints_satisfied),
        "constraint_violations": (
            [] if constraints_satisfied else ["mev_12s_guardrail_failed"]
        ),
        "runtime_metrics": dict(metrics),
        "selected_bundle_ids": list(evaluation.selected_bundle_ids),
        "rejected_bundle_ids": list(evaluation.rejected_bundle_ids),
        "considered_bundle_ids": list(evaluation.considered_bundle_ids),
        "policy_name": evaluation.policy_name,
        "policy_family": policy_family,
        "architecture_candidate_id": str(architecture_candidate_id),
    }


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
    warm_start_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    skeleton = _skeleton_from_design(design)
    requirements: dict[str, Any] = {
        "fixture_pack_path": str(fixture_pack_path),
        "population_size": int(population_size),
        "max_generations": int(max_generations),
        "pareto_size": 16,
        "optimizer_convergence_patience": int(optimizer_convergence_patience),
        "optimizer_min_delta": float(optimizer_min_delta),
        "compiled_scoring_plan": {
            "objective_weights": dict(OBJECTIVE_WEIGHTS),
            "objective_directions": dict(OBJECTIVE_DIRECTIONS),
            "primary_progress_metric": "J_fit",
            "primary_progress_direction": "min",
        },
        "warm_start_fraction": 0.5,
        "warm_start_state": (
            warm_start_state
            if warm_start_state is not None
            else {"frontier": [{"configuration": dict(DEFAULT_PARAMETER_CONFIG)}]}
        ),
        "_candidate_evaluator": _evaluate_mev_candidate,
    }
    if max_evaluations is not None:
        requirements["max_evaluations"] = int(max_evaluations)
    return run_mixed_nsga2(skeleton, requirements=requirements, seed=int(seed))


def _frontier_from_optimization(
    optimization: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    frontier = []
    for item in optimization.get("pareto_frontier", []) or []:
        if not isinstance(item, Mapping):
            continue
        frontier.append(
            {
                "configuration": dict(item.get("configuration", {}) or {}),
                "objectives": dict(item.get("objectives", {}) or {}),
                "constraints_satisfied": bool(item.get("constraints_satisfied", False)),
                "runtime_metrics": dict(item.get("runtime_metrics", {}) or {}),
                "metadata": {
                    "policy_family": item.get("policy_family"),
                    "selected_bundle_ids": list(
                        item.get("selected_bundle_ids", []) or []
                    ),
                },
            }
        )
    return tuple(frontier)


def _best_candidate(optimization: Mapping[str, Any]) -> dict[str, Any]:
    best = optimization.get("best_candidate")
    if isinstance(best, Mapping):
        return dict(best)
    frontier = optimization.get("pareto_frontier", []) or []
    if frontier and isinstance(frontier[0], Mapping):
        return dict(frontier[0])
    return {}


def _score_report(best_candidate: Mapping[str, Any]) -> dict[str, Any]:
    objectives = dict(best_candidate.get("objectives", {}) or {})
    metrics = dict(best_candidate.get("runtime_metrics", {}) or {})
    violations = list(best_candidate.get("constraint_violations", []) or [])
    return {
        "objective_values": {
            key: float(objectives.get(key, math.inf))
            for key in ("J_fit", "J_stab", "J_cost")
        },
        "objective_weights": dict(OBJECTIVE_WEIGHTS),
        "objective_directions": dict(OBJECTIVE_DIRECTIONS),
        "primary_progress_metric": "J_fit",
        "primary_progress_direction": "min",
        "primary_progress_value": float(objectives.get("J_fit", math.inf)),
        "runtime_metrics": dict(metrics),
        "constraints_satisfied": bool(
            best_candidate.get("constraints_satisfied", False)
        ),
        "violations": violations,
    }


def _conflict_resolution_report(best_candidate: Mapping[str, Any]) -> dict[str, Any]:
    metrics = dict(best_candidate.get("runtime_metrics", {}) or {})
    return {
        "policy_family": best_candidate.get("policy_family"),
        "policy_name": best_candidate.get("policy_name"),
        "selected_bundle_ids": list(
            best_candidate.get("selected_bundle_ids", []) or []
        ),
        "rejected_bundle_ids": list(
            best_candidate.get("rejected_bundle_ids", []) or []
        ),
        "considered_bundle_ids": list(
            best_candidate.get("considered_bundle_ids", []) or []
        ),
        "conflicts_seen": int(metrics.get("mev_bundle_conflicts_seen", 0) or 0),
        "conflicts_resolved": int(metrics.get("mev_bundle_conflicts_resolved", 0) or 0),
        "invalid_conflict_count": int(
            metrics.get("mev_invalid_conflict_count", 0) or 0
        ),
        "valid_block": bool(metrics.get("mev_valid_block", False)),
    }


def _mev_boost_comparison(best_candidate: Mapping[str, Any]) -> dict[str, Any]:
    metrics = dict(best_candidate.get("runtime_metrics", {}) or {})
    return {
        "comparison_mode": "controlled_synthetic_mev_boost_like_reference",
        "baseline_value_eth": float(metrics.get("mev_baseline_value", 0.0) or 0.0),
        "captured_value_eth": float(metrics.get("mev_captured_value", 0.0) or 0.0),
        "reward_delta_eth": float(metrics.get("mev_reward_delta", 0.0) or 0.0),
        "capture_rate": float(metrics.get("mev_capture_rate", 0.0) or 0.0),
        "claim_boundary": "synthetic/archive-shaped fixture only; no live relay superiority claim",
    }


def _paper_table(
    score: Mapping[str, Any], conflict: Mapping[str, Any]
) -> dict[str, Any]:
    metrics = dict(score.get("runtime_metrics", {}) or {})
    row = {
        "policy_family": conflict.get("policy_family"),
        "selected_bundles": list(conflict.get("selected_bundle_ids", []) or []),
        "reward_delta_eth": float(metrics.get("mev_reward_delta", 0.0) or 0.0),
        "capture_rate": float(metrics.get("mev_capture_rate", 0.0) or 0.0),
        "wall_clock_ms": float(metrics.get("mev_wall_clock_ms", 0.0) or 0.0),
        "valid_block": bool(metrics.get("mev_valid_block", False)),
        "invalid_conflict_count": int(
            metrics.get("mev_invalid_conflict_count", 0) or 0
        ),
        "J_fit": float(
            dict(score.get("objective_values", {}) or {}).get("J_fit", math.inf)
        ),
        "constraints_satisfied": bool(score.get("constraints_satisfied", False)),
    }
    return {
        "rows": [row],
        "caption": "Controlled Part 2.2a MEV-in-12s application result.",
    }


def _acceptance_checklist(
    *,
    score: Mapping[str, Any],
    run_manifest: Mapping[str, Any],
    conflict_report: Mapping[str, Any],
) -> dict[str, Any]:
    metrics = dict(score.get("runtime_metrics", {}) or {})
    artifacts = list(run_manifest.get("artifacts", []) or [])
    return {
        "valid_block": bool(metrics.get("mev_valid_block", False)),
        "wall_clock_within_12s": float(metrics.get("mev_wall_clock_ms", math.inf))
        <= 12000.0,
        "no_invalid_conflicts": int(metrics.get("mev_invalid_conflict_count", 1)) == 0,
        "positive_reward_delta": float(metrics.get("mev_reward_delta", 0.0)) > 0.0,
        "capture_rate_target": float(metrics.get("mev_capture_rate", 0.0)) >= 1.0,
        "constraints_satisfied": bool(score.get("constraints_satisfied", False)),
        "conflict_report_emitted": bool(conflict_report),
        "real_codex_no_fallback_if_requested": not any(
            item.get("worker_fallback") for item in artifacts
        ),
    }


def run_part2_2a_mev_12s(
    *,
    output_dir: str | Path = DEFAULT_RESULTS_DIR,
    fixture_pack_path: str | Path = DEFAULT_FIXTURE_PACK,
    proposal_mode: str = "deterministic",
    algorithm_iterations: int = 2,
    candidate_budget_per_iteration: int = 3,
    lower_level_max_iterations: int = 8,
    population_size: int = 16,
    max_generations: int | None = None,
    max_evaluations: int | None = None,
    optimizer_convergence_patience: int = 4,
    optimizer_min_delta: float = 1e-9,
    seed: int = 17,
    worker_timeout_seconds: int = 900,
) -> dict[str, str]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    fixture_pack = Path(fixture_pack_path)
    request_text = build_request_text()
    selected_skills = _skill_discovery_report()
    active_proposal_mode = str(proposal_mode or "deterministic").strip().lower()
    if active_proposal_mode not in PROPOSAL_MODES:
        raise ValueError(f"unknown proposal_mode={proposal_mode!r}")
    active_worker_runtime = (
        _worker_runtime.create_worker_runtime("codex")
        if active_proposal_mode == "codex"
        else None
    )
    runtime_inputs = MethodologyRuntimeInputs(
        request_text=request_text,
        attachments=(str(fixture_pack),),
        requirements={
            "target_system": "validator_side_mev_12s_policy_application",
            "objective_vector": ["J_fit", "J_stab", "J_cost"],
            "parameter_surface": dict(PARAMETER_SURFACE),
            "resolution_target": dict(RESOLUTION_TARGET),
        },
        baseline_kpis={},
        metadata={
            "experiment_id": "2.2a_mev_12s",
            "pipeline_surface": "packaged_methodology_runtime",
            "selected_skill_names": list(REQUIRED_MEV_SKILLS),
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
    warm_start_state: dict[str, Any] = {
        "frontier": [{"configuration": dict(DEFAULT_PARAMETER_CONFIG)}]
    }

    def proposal_runner(request: ProposalRequest) -> ProposalResult:
        iter_dir = output / f"iter_{request.iteration_index:03d}"
        iter_dir.mkdir(parents=True, exist_ok=True)
        candidates: list[ProposalCandidate] = []
        for candidate_index in range(1, max(1, int(request.candidate_budget)) + 1):
            candidate_dir = (
                iter_dir
                if int(request.candidate_budget) == 1
                else iter_dir / f"candidate_{candidate_index:02d}"
            )
            candidate_dir.mkdir(parents=True, exist_ok=True)
            role = _candidate_role(candidate_index)
            bounds = {
                key: [float(v[0]), float(v[1])] for key, v in PARAMETER_SURFACE.items()
            }
            worker_response_payload: dict[str, Any] | None = None
            worker_error: str | None = None
            worker_fallback = False
            if active_proposal_mode == "codex":
                if active_worker_runtime is None:
                    raise RuntimeError("codex_proposal_mode_requires_worker_runtime")
                worker_request = WorkerRequest(
                    worker="codex",
                    task_id=(
                        "part2_2a_mev_12s_proposal_"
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
                    ),
                    metadata={
                        "experiment_id": "2.2a_mev_12s",
                        "pipeline_surface": "packaged_methodology_runtime",
                        "proposal_mode": "codex",
                        "iteration_index": int(request.iteration_index),
                        "candidate_index": candidate_index,
                        "candidate_role": role["role"],
                    },
                )
                try:
                    worker_response = active_worker_runtime.client.invoke(
                        worker_request
                    )
                    worker_payload = _worker_response_json(worker_response)
                    architecture = _architecture_from_codex_payload(
                        worker_payload,
                        fallback_bounds=bounds,
                        request=request,
                        preferred_policy_family=role["policy_family"],
                    )
                    worker_response_payload = {
                        "success": bool(getattr(worker_response, "success", False)),
                        "session_id": getattr(worker_response, "session_id", None),
                        "metadata": dict(
                            getattr(worker_response, "metadata", {}) or {}
                        ),
                        "payload_hash": stable_hash(worker_payload),
                    }
                except RuntimeError as exc:
                    worker_error = str(exc)
                    worker_fallback = True
                    architecture = _base_architecture(
                        bounds, policy_family=role["policy_family"]
                    )
                    architecture.update(
                        {
                            "proposal_mode": "codex_fallback",
                            "iteration_index": int(request.iteration_index),
                            "feedback_consumed": bool(
                                request.methodology_prompt_history
                            ),
                            "worker_fallback_reason": worker_error,
                        }
                    )
                    worker_response_payload = {
                        "success": False,
                        "session_id": None,
                        "metadata": {
                            "transport_status": "fallback_after_worker_failure"
                        },
                        "payload_hash": None,
                        "error": worker_error,
                        "fallback": True,
                    }
            else:
                architecture = _base_architecture(
                    bounds, policy_family=role["policy_family"]
                )
                architecture.update(
                    {
                        "proposal_mode": "deterministic",
                        "iteration_index": int(request.iteration_index),
                        "feedback_consumed": bool(request.methodology_prompt_history),
                    }
                )
            architecture["candidate_index"] = candidate_index
            architecture["candidate_role"] = role["role"]
            architecture["candidate_role_instruction"] = role["instruction"]
            architecture["compiled_package_hash"] = stable_hash(architecture)
            proposal_payload = {
                "request_text": request_text,
                "candidate_role": role,
                "methodology_prompt_history": dict(
                    request.methodology_prompt_history or {}
                ),
                "methodology_exemplars": dict(request.methodology_exemplars or {}),
                "selected_skill_names": list(REQUIRED_MEV_SKILLS),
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
                    "prompt_history_input_hash": request.methodology_prompt_history_hash,
                    "proposal_mode": active_proposal_mode,
                    "worker_response": worker_response_payload is not None,
                    "worker_session_id": (
                        worker_response_payload.get("session_id")
                        if worker_response_payload
                        else None
                    ),
                    "worker_fallback": worker_fallback,
                    "worker_error": worker_error,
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
        optimization = _stage2_for_design(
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
            warm_start_state=warm_start_state,
        )
        frontier = _frontier_from_optimization(optimization)
        best = _best_candidate(optimization)
        stage2_runs[(int(request.iteration_index), int(request.candidate_index))] = {
            "optimization": optimization,
            "frontier": frontier,
            "best_candidate": best,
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
            "selected_bundle_ids": list(best.get("selected_bundle_ids", []) or []),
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
    score = _score_report(best_candidate)
    conflict_report = _conflict_resolution_report(best_candidate)
    mev_boost = _mev_boost_comparison(best_candidate)
    paper_table = _paper_table(score, conflict_report)
    architecture = dict(
        candidate_architectures.get(best_key) or _base_architecture(PARAMETER_SURFACE)
    )
    architecture.update(
        {
            "selected_iteration": best_iteration,
            "selected_candidate_index": best_candidate_index,
            "selected_skill_names": list(REQUIRED_MEV_SKILLS),
        }
    )
    calibrated_parameters = {
        "best_configuration": dict(
            best_candidate.get("configuration", {}) or DEFAULT_PARAMETER_CONFIG
        ),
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
        "selected_bundle_ids": list(
            best_candidate.get("selected_bundle_ids", []) or []
        ),
        "policy_family": best_candidate.get("policy_family"),
    }
    request_pack = {
        "experiment_id": "2.2a_mev_12s",
        "classification": "dt_enabled_application",
        "target_system": "validator_side_mev_12s_policy_application",
        "request_text": request_text,
        "fixture_pack_path": str(fixture_pack),
        "selected_skill_names": list(REQUIRED_MEV_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "objective_vector": ["J_fit", "J_stab", "J_cost"],
        "resolution_target": dict(RESOLUTION_TARGET),
    }
    run_manifest = {
        "experiment_id": "2.2a_mev_12s",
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
            "slot_wall_clock_budget_ms": 12000,
        },
        "worker": selected_skills
        | {
            "proposal_mode": active_proposal_mode,
            "worker_runtime_persistence": (
                "ephemeral_tempdir" if active_worker_runtime else None
            ),
            "worker_runtime_root": (
                str(getattr(active_worker_runtime, "runtime_root", ""))
                if active_worker_runtime
                else None
            ),
        },
        "artifacts": iteration_artifacts,
        "candidate_roles": [item["role"] for item in CANDIDATE_ROLES],
    }
    feedback_trace = {
        "iterations": runtime_payload.get("iterations", []),
        "outer_loop_interpretation": "outer iterations revise the LLM-authored MEV policy architecture; inner NSGA-II tunes numeric policy parameters under a 12s slot guardrail",
    }
    checklist = _acceptance_checklist(
        score=score, run_manifest=run_manifest, conflict_report=conflict_report
    )
    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "selected_skills": selected_skills,
        "run_manifest": run_manifest,
        "runtime_result": runtime_payload,
        "candidate_architecture": architecture,
        "calibrated_parameters": calibrated_parameters,
        "optimizer_summary": optimizer_summary,
        "score_report": score,
        "conflict_resolution_report": conflict_report,
        "mev_boost_comparison": mev_boost,
        "paper_table_mev_12s": paper_table,
        "feedback_trace": feedback_trace,
        "resolution_target": RESOLUTION_TARGET,
        "acceptance_checklist": checklist,
    }
    manifest: dict[str, str] = {}
    for name, payload in payloads.items():
        manifest[name] = _write_json(output / f"{name}.json", payload)
    manifest["artifacts"] = _write_json(output / "artifacts.json", manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Part 2.2a MEV/PBS 12s packaged-runtime experiment."
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument("--fixture-pack-path", default=str(DEFAULT_FIXTURE_PACK))
    parser.add_argument(
        "--proposal-mode", choices=PROPOSAL_MODES, default="deterministic"
    )
    parser.add_argument("--algorithm-iterations", type=int, default=2)
    parser.add_argument("--candidate-budget-per-iteration", type=int, default=3)
    parser.add_argument("--lower-level-max-iterations", type=int, default=8)
    parser.add_argument("--population-size", type=int, default=16)
    parser.add_argument("--max-generations", type=int, default=None)
    parser.add_argument("--max-evaluations", type=int, default=None)
    parser.add_argument("--optimizer-convergence-patience", type=int, default=4)
    parser.add_argument("--optimizer-min-delta", type=float, default=1e-9)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--worker-timeout-seconds", type=int, default=900)
    args = parser.parse_args()
    print(json.dumps(run_part2_2a_mev_12s(**vars(args)), indent=2))


if __name__ == "__main__":
    main()
