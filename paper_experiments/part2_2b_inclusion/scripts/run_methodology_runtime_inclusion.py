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
from dt_builder_backend.inclusion import InclusionScenario, SenderPolicyEvaluator, load_fixture_pack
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
from dt_builder_backend.optimization.mixed_nsga2 import run_mixed_nsga2

PART2_2B_ROOT = _REPO_ROOT / "paper_experiments" / "part2_2b_inclusion"
DEFAULT_CONFIG_DIR = PART2_2B_ROOT / "config"
DEFAULT_FIXTURE_PACK = DEFAULT_CONFIG_DIR / "fixture_pack.json"
DEFAULT_RESULTS_DIR = PART2_2B_ROOT / "results" / "latest"

REQUIRED_INCLUSION_SKILLS: tuple[str, ...] = (
    "inclusion-policy-twin",
    "blockchain-mempool-modeling",
    "evaluation-normalization",
)
EXPLICIT_SKILL_INVOCATIONS: tuple[str, ...] = tuple(
    f"${name}" for name in REQUIRED_INCLUSION_SKILLS
)
PROPOSAL_MODES: tuple[str, ...] = ("deterministic", "codex")
POLICY_FAMILIES: tuple[str, ...] = (
    "static_cost_balanced",
    "adaptive_urgency",
    "replacement_aware",
)
PARAMETER_SURFACE: dict[str, list[float]] = {
    "inclusion_base_fee_multiplier": [1.0, 10.0],
    "inclusion_urgency_threshold": [0.0, 1.0],
    "inclusion_retry_interval_ms": [1000.0, 60000.0],
    "inclusion_replacement_bump_pct": [10.0, 100.0],
    "inclusion_target_horizon_blocks": [1.0, 32.0],
    "inclusion_fee_cap_eth": [0.001, 1.0],
}
DEFAULT_PARAMETER_CONFIG: dict[str, float] = {
    "inclusion_base_fee_multiplier": 1.45,
    "inclusion_urgency_threshold": 0.0,
    "inclusion_retry_interval_ms": 12000.0,
    "inclusion_replacement_bump_pct": 20.0,
    "inclusion_target_horizon_blocks": 6.0,
    "inclusion_fee_cap_eth": 0.05,
}
OBJECTIVE_WEIGHTS: dict[str, float] = {"J_fit": 1.0, "J_stab": 1.0, "J_cost": 0.01}
OBJECTIVE_DIRECTIONS: dict[str, str] = {
    "J_fit": "min",
    "J_stab": "min",
    "J_cost": "min",
}
RESOLUTION_TARGET: dict[str, Any] = {
    "min_inclusion_prob_at_horizon": 0.8,
    "target_horizon_satisfied_rate": 1.0,
    "replacement_invalid_count_total": 0,
    "optimized_fee_lt_conservative": True,
    "optimized_overpayment_lt_conservative": True,
    "interpretation": (
        "controlled sender-side inclusion policy target: preserve N-block "
        "reliability while paying less than a conservative high-fee baseline"
    ),
}
RUNTIME_METRIC_KEYS: tuple[str, ...] = (
    "min_inclusion_prob_at_horizon",
    "mean_inclusion_prob_at_horizon",
    "target_horizon_satisfied_rate",
    "replacement_invalid_count_total",
    "optimized_fee_paid_gwei",
    "optimized_overpayment_gwei",
    "conservative_baseline_fee_paid_gwei",
    "conservative_baseline_overpayment_gwei",
    "naive_baseline_min_inclusion_prob_at_horizon",
    "inclusion_reference_ks_distance_mean",
)
CANDIDATE_ROLES: tuple[dict[str, str], ...] = (
    {
        "role": "adaptive_urgency_cost_balanced",
        "policy_family": "adaptive_urgency",
        "instruction": "adapt fee premium to congestion while minimizing overpayment after reliability is feasible",
    },
    {
        "role": "static_reliable_cost_floor",
        "policy_family": "static_cost_balanced",
        "instruction": "find the lowest static premium that satisfies every target horizon",
    },
    {
        "role": "replacement_horizon_guarded",
        "policy_family": "replacement_aware",
        "instruction": "use valid replacement bumps and target-horizon scheduling under EIP-1559 constraints",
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
    path.write_text(json.dumps(_jsonable(payload), indent=2, sort_keys=True), encoding="utf-8")
    return str(path)


def _write_text(path: Path, payload: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8")
    return str(path)


def _copy_static_config(output_dir: Path) -> str:
    destination = output_dir / "config_snapshot"
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(DEFAULT_CONFIG_DIR, destination)
    return str(destination)


def _skill_discovery_report() -> dict[str, Any]:
    bundle_manifest = _worker_runtime._bundle_manifest_payload()
    with tempfile.TemporaryDirectory(prefix="part2_2b_codex_skill_probe_") as tmp:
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
    missing = [name for name in REQUIRED_INCLUSION_SKILLS if name not in discoverable]
    return {
        "skill_delivery_mode": "full_bundle",
        "codex_skill_discovery_mode": "runtime_agents_skills",
        "discoverable_skill_root": "<temporary_codex_runtime>/.agents/skills",
        "discoverable_skill_count": len(discoverable),
        "selected_skill_names": list(REQUIRED_INCLUSION_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "missing_selected_skills": missing,
        "skills_are_runtime_discoverable": not missing,
    }


def build_request_text() -> str:
    base = (DEFAULT_CONFIG_DIR / "request_inclusion.md").read_text(encoding="utf-8")
    skills = ", ".join(EXPLICIT_SKILL_INVOCATIONS)
    return "\n".join(
        [
            base.strip(),
            "",
            f"Use selected Codex skills: {skills}.",
            "Target system: sender-side transaction inclusion policy; the mempool DT is the evaluation substrate.",
            "Upper level chooses fee-policy architecture: static/adaptive, replacement-aware, urgency/horizon-aware.",
            "Lower level tunes inclusion_* numeric knobs with NSGA-II for the fixed policy architecture.",
            "Report J_fit, J_stab, and J_cost separately; preserve hard guardrails before optimizing fee cost.",
            "Desired outcome: reliable inclusion within N blocks at lower fee and overpayment than a conservative high-fee baseline, with no invalid replacement behavior.",
            "Do not claim evidence about real Ethereum attacks or live mempool superiority; this is a controlled DT-enabled sender-policy application.",
        ]
    )


def _candidate_role(candidate_index: int) -> dict[str, str]:
    return dict(CANDIDATE_ROLES[(int(candidate_index) - 1) % len(CANDIDATE_ROLES)])


def _bounds_for_iteration(
    request: ProposalRequest,
    role: Mapping[str, str],
) -> dict[str, list[float]]:
    bounds = {key: [float(v[0]), float(v[1])] for key, v in PARAMETER_SURFACE.items()}
    if not request.methodology_prompt_history:
        return bounds
    # The deterministic proposal runner models a feedback-consuming upper-level
    # rewrite by narrowing the next architecture's search surface around the
    # reliable-but-not-conservative sender-policy region found in iteration 1.
    bounds["inclusion_base_fee_multiplier"] = [1.0, 4.0]
    bounds["inclusion_replacement_bump_pct"] = [12.5, 60.0]
    bounds["inclusion_target_horizon_blocks"] = [4.0, 8.0]
    bounds["inclusion_fee_cap_eth"] = [0.001, 0.1]
    if role.get("policy_family") == "static_cost_balanced":
        bounds["inclusion_urgency_threshold"] = [0.0, 0.35]
    return bounds


def _normalize_policy_family(value: Any) -> str:
    text = str(value or "").strip()
    aliases = {
        "adaptive": "adaptive_urgency",
        "adaptive_fee": "adaptive_urgency",
        "static": "static_cost_balanced",
        "replacement": "replacement_aware",
        "replacement_resubmission": "replacement_aware",
    }
    if text in POLICY_FAMILIES:
        return text
    return aliases.get(text, "adaptive_urgency")


def _base_architecture(
    parameter_bounds: Mapping[str, Sequence[float]],
    *,
    policy_family: str = "adaptive_urgency",
) -> dict[str, Any]:
    normalized_policy = _normalize_policy_family(policy_family)
    return {
        "architecture_name": "sender_inclusion_policy_twin",
        "target_system": "sender_side_inclusion_policy_application",
        "substrate": "calibrated_ethereum_mempool_dt",
        "chain_profile": "evm_eip1559_synthetic_inclusion",
        "policy_family": normalized_policy,
        "components": {
            "mempool_view": "synthetic_inclusion_fixture_over_mempool_substrate",
            "fee_rule": "base_fee_multiplier_with_urgency_adjustment",
            "replacement_rule": "eip1559_minimum_bump_guarded_resubmission",
            "horizon_policy": "target_N_block_reliability_guardrail",
            "cost_control": "fee_cap_and_overpayment_minimization",
            "telemetry": "inclusion_probability_fee_overpayment_replacement_report",
        },
        "enabled_modules": ["mempool", "network", "execution", "telemetry"],
        "parameter_bounds": {
            key: [float(value[0]), float(value[1])] for key, value in parameter_bounds.items()
        },
        "objectives": dict(OBJECTIVE_WEIGHTS),
        "objective_directions": dict(OBJECTIVE_DIRECTIONS),
        "primary_progress_metric": "J_cost",
        "primary_progress_direction": "min",
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "guardrails": [
            "min_inclusion_prob_at_horizon_ge_0_8",
            "target_horizon_satisfied_all_scenarios",
            "no_invalid_replacements",
            "lower_fee_than_conservative_baseline",
        ],
        "strategy_rationale": (
            "Model sender-side bidding as a reusable policy twin: the LLM chooses "
            "the policy family, while NSGA-II searches fee and replacement parameters."
        ),
    }


def _codex_proposal_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "architecture_name": {"type": "string"},
            "policy_family": {"type": "string", "enum": list(POLICY_FAMILIES)},
            "components": {"type": "object", "additionalProperties": {"type": "string"}},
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
        "required": ["architecture_name", "policy_family", "components", "parameter_bounds"],
        "additionalProperties": True,
    }


def _codex_proposal_prompt(
    *,
    request: ProposalRequest,
    candidate_bounds: Mapping[str, Sequence[float]],
    fixture_pack_path: Path,
    candidate_role: Mapping[str, str],
) -> str:
    history = json.dumps(_jsonable(request.methodology_prompt_history or {}), indent=2, sort_keys=True)
    exemplars = json.dumps(_jsonable(request.methodology_exemplars or {}), indent=2, sort_keys=True)
    bounds = json.dumps(_jsonable(candidate_bounds), indent=2, sort_keys=True)
    return "\n".join(
        [
            "You are the upper-level LLM architect for a controlled sender-side Ethereum transaction inclusion application over a calibrated mempool DT.",
            "Return JSON only. Do not emit prose outside JSON.",
            f"Selected skills: {', '.join(EXPLICIT_SKILL_INVOCATIONS)}",
            f"Candidate role: {candidate_role.get('role')} — {candidate_role.get('instruction')}",
            f"Preferred policy family for this role: {candidate_role.get('policy_family')}",
            f"Fixture pack path: {fixture_pack_path}",
            "Goal: choose a sender policy architecture that reaches inclusion within target N-block horizons while reducing fee and overpayment versus a conservative high-fee baseline.",
            "Use one policy_family from: " + ", ".join(POLICY_FAMILIES),
            "Keep all numeric knobs within these optimizer-visible bounds:",
            bounds,
            "Previous methodology feedback and archive context:",
            history,
            "Top-K exemplars:",
            exemplars,
            "Required JSON fields: architecture_name, policy_family, components, parameter_bounds, guardrails, strategy_rationale, feedback_response.",
            "Do not claim live-chain attack evidence. This is a deterministic fixture / DT-enabled sender-policy result.",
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
            if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) and len(value) == 2:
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
            "architecture_name": str(payload.get("architecture_name") or architecture.get("architecture_name")),
            "policy_family": _normalize_policy_family(payload.get("policy_family", preferred_policy_family)),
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
            "codex_inclusion_proposal_worker_failed:"
            f"{getattr(response, 'metadata', {})}:"
            f"{getattr(response, 'raw_stderr', '')}"
        )
    text = str(getattr(response, "text", "") or "")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"codex_inclusion_proposal_worker_returned_invalid_json:{exc}") from exc
    if not isinstance(payload, Mapping):
        raise RuntimeError("codex_inclusion_proposal_worker_returned_non_object_json")
    return dict(payload)


def _skeleton_from_design(design: Mapping[str, Any]) -> SkeletonContract:
    return SkeletonContract(
        skeleton_id=str(design.get("architecture_name", "sender_inclusion_policy_twin")),
        chain_profile=str(design.get("chain_profile", "evm_eip1559_synthetic_inclusion")),
        enabled_modules=list(design.get("enabled_modules", ["mempool", "network", "execution", "telemetry"])),
        interaction_template="sender_inclusion_policy_search",
        timeline=["mempool", "fee_bid", "replacement", "inclusion", "telemetry"],
        parameter_bounds={
            key: (float(value[0]), float(value[1]))
            for key, value in dict(design.get("parameter_bounds", {}) or {}).items()
        },
        objectives=dict(OBJECTIVE_WEIGHTS),
        constraints=[
            {"name": "min_inclusion_prob_at_horizon_ge_0_8"},
            {"name": "target_horizon_satisfied_all_scenarios"},
            {"name": "no_invalid_replacements"},
        ],
        metadata={
            "calibration_overrides": {
                **dict(DEFAULT_PARAMETER_CONFIG),
                "policy_family": _normalize_policy_family(design.get("policy_family")),
            }
        },
    )


def _float_config(config: Mapping[str, Any], key: str, default: float) -> float:
    try:
        return float(config.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _effective_multiplier(config: Mapping[str, Any], scenario: InclusionScenario, policy_family: str) -> float:
    base = _float_config(config, "inclusion_base_fee_multiplier", DEFAULT_PARAMETER_CONFIG["inclusion_base_fee_multiplier"])
    urgency = max(0.0, min(1.0, _float_config(config, "inclusion_urgency_threshold", 0.0)))
    mean_pressure = sum(float(v) for v in scenario.mempool_pressure_trace) / max(1, len(scenario.mempool_pressure_trace))
    family = _normalize_policy_family(policy_family)
    if family == "adaptive_urgency":
        return base * (1.0 + urgency * max(0.0, mean_pressure - 0.5) * 0.40)
    if family == "replacement_aware" and scenario.scenario_class in {"replacement", "target_horizon"}:
        return base * (1.0 + urgency * 0.12)
    return base


def _evaluate_policy_config(
    config: Mapping[str, Any],
    *,
    scenarios: Sequence[InclusionScenario],
    policy_family: str,
) -> dict[str, Any]:
    scenario_rows: list[dict[str, Any]] = []
    total_fee = 0.0
    total_overpayment = 0.0
    total_invalid = 0
    satisfied_count = 0
    min_prob = math.inf
    ks_values: list[float] = []
    stability_values: list[float] = []
    for scenario in scenarios:
        target_horizon = int(round(_float_config(config, "inclusion_target_horizon_blocks", 6.0)))
        target_horizon = max(1, min(target_horizon, int(scenario.time_horizon_blocks)))
        fee_cap_gwei = _float_config(config, "inclusion_fee_cap_eth", 0.05) * 1_000_000_000.0
        evaluator = SenderPolicyEvaluator(
            base_fee_multiplier=_effective_multiplier(config, scenario, policy_family),
            urgency_threshold=_float_config(config, "inclusion_urgency_threshold", 0.0),
            retry_interval_ms=int(round(_float_config(config, "inclusion_retry_interval_ms", 12000.0))),
            replacement_bump_pct=_float_config(config, "inclusion_replacement_bump_pct", 20.0),
            target_horizon_blocks=target_horizon,
            fee_cap_gwei=fee_cap_gwei,
        )
        evaluation = evaluator.evaluate(scenario)
        metrics = dict(evaluation.runtime_metrics)
        prob_at_horizon = float(metrics.get("inclusion_prob_at_horizon", 0.0))
        final_prob = float(metrics.get("inclusion_prob_final", 0.0))
        min_prob = min(min_prob, prob_at_horizon)
        total_fee += float(metrics.get("fee_paid_gwei", 0.0))
        total_overpayment += float(metrics.get("overpayment_gwei", 0.0))
        total_invalid += int(metrics.get("replacement_invalid_count", 0.0))
        satisfied = bool(prob_at_horizon >= max(0.8, float(scenario.min_required_inclusion_prob)))
        satisfied_count += int(satisfied)
        ks_values.append(float(metrics.get("inclusion_reference_ks_distance", 0.0)))
        stability_values.append(abs(final_prob - prob_at_horizon))
        scenario_rows.append(
            {
                "scenario_id": scenario.scenario_id,
                "scenario_class": scenario.scenario_class,
                "target_horizon_blocks": target_horizon,
                "required_inclusion_prob": max(0.8, float(scenario.min_required_inclusion_prob)),
                "inclusion_prob_at_horizon": prob_at_horizon,
                "inclusion_prob_final": final_prob,
                "fee_paid_gwei": float(metrics.get("fee_paid_gwei", 0.0)),
                "overpayment_gwei": float(metrics.get("overpayment_gwei", 0.0)),
                "replacement_invalid_count": int(metrics.get("replacement_invalid_count", 0.0)),
                "target_horizon_satisfied": satisfied,
                "ks_distance": float(metrics.get("inclusion_reference_ks_distance", 0.0)),
                "effective_base_fee_multiplier": evaluator.base_fee_multiplier,
            }
        )
    count = max(1, len(scenario_rows))
    return {
        "scenario_rows": scenario_rows,
        "min_inclusion_prob_at_horizon": float(min_prob if math.isfinite(min_prob) else 0.0),
        "mean_inclusion_prob_at_horizon": float(sum(row["inclusion_prob_at_horizon"] for row in scenario_rows) / count),
        "target_horizon_satisfied_rate": float(satisfied_count / count),
        "replacement_invalid_count_total": int(total_invalid),
        "optimized_fee_paid_gwei": float(total_fee),
        "optimized_overpayment_gwei": float(total_overpayment),
        "inclusion_reference_ks_distance_mean": float(sum(ks_values) / count),
        "stability_gap_mean": float(sum(stability_values) / count),
    }


def _baseline_config(kind: str) -> dict[str, float]:
    config = dict(DEFAULT_PARAMETER_CONFIG)
    if kind == "naive_low_fee":
        config.update(
            {
                "inclusion_base_fee_multiplier": 1.0,
                "inclusion_urgency_threshold": 0.0,
                "inclusion_replacement_bump_pct": 20.0,
                "inclusion_target_horizon_blocks": 5.0,
            }
        )
    elif kind == "conservative_high_fee":
        config.update(
            {
                "inclusion_base_fee_multiplier": 4.0,
                "inclusion_urgency_threshold": 0.0,
                "inclusion_replacement_bump_pct": 30.0,
                "inclusion_target_horizon_blocks": 6.0,
            }
        )
    return config


def _evaluate_inclusion_candidate(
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
    del skeleton, baseline_kpis, objective_weights, directions, package_scoped_runtime, compiled_custom_components
    fixture_pack_path = Path(str(requirements.get("fixture_pack_path") or DEFAULT_FIXTURE_PACK))
    scenarios = load_fixture_pack(fixture_pack_path)
    policy_family = _normalize_policy_family(config.get("policy_family"))
    optimized = _evaluate_policy_config(config, scenarios=scenarios, policy_family=policy_family)
    naive = _evaluate_policy_config(_baseline_config("naive_low_fee"), scenarios=scenarios, policy_family="static_cost_balanced")
    conservative = _evaluate_policy_config(_baseline_config("conservative_high_fee"), scenarios=scenarios, policy_family="static_cost_balanced")
    min_prob = float(optimized["min_inclusion_prob_at_horizon"])
    target_rate = float(optimized["target_horizon_satisfied_rate"])
    invalid = int(optimized["replacement_invalid_count_total"])
    optimized_fee = float(optimized["optimized_fee_paid_gwei"])
    optimized_overpay = float(optimized["optimized_overpayment_gwei"])
    conservative_fee = float(conservative["optimized_fee_paid_gwei"])
    conservative_overpay = float(conservative["optimized_overpayment_gwei"])
    reliability_deficit = max(0.0, 0.8 - min_prob) + max(0.0, 1.0 - target_rate)
    replacement_penalty = float(invalid) * 10.0
    baseline_dominance_penalty = 0.0
    if optimized_fee >= conservative_fee:
        baseline_dominance_penalty += (optimized_fee - conservative_fee) / 100.0
    if optimized_overpay >= conservative_overpay:
        baseline_dominance_penalty += (optimized_overpay - conservative_overpay) / 100.0
    objectives = {
        "J_fit": float(reliability_deficit + optimized["inclusion_reference_ks_distance_mean"] * 0.01),
        "J_stab": float(optimized["stability_gap_mean"] + replacement_penalty),
        "J_cost": float(optimized_fee + optimized_overpay + baseline_dominance_penalty * 1000.0),
    }
    constraints_satisfied = (
        min_prob >= 0.8
        and target_rate >= 1.0
        and invalid == 0
        and optimized_fee < conservative_fee
        and optimized_overpay < conservative_overpay
    )
    violations: list[str] = []
    if min_prob < 0.8:
        violations.append("min_inclusion_prob_below_target")
    if target_rate < 1.0:
        violations.append("target_horizon_not_satisfied_all_scenarios")
    if invalid != 0:
        violations.append("invalid_replacements_present")
    if optimized_fee >= conservative_fee:
        violations.append("optimized_fee_not_below_conservative")
    if optimized_overpay >= conservative_overpay:
        violations.append("optimized_overpayment_not_below_conservative")
    runtime_metrics = {
        **{key: optimized[key] for key in RUNTIME_METRIC_KEYS if key in optimized},
        "conservative_baseline_fee_paid_gwei": conservative_fee,
        "conservative_baseline_overpayment_gwei": conservative_overpay,
        "naive_baseline_min_inclusion_prob_at_horizon": float(naive["min_inclusion_prob_at_horizon"]),
        "naive_baseline_fee_paid_gwei": float(naive["optimized_fee_paid_gwei"]),
        "naive_baseline_overpayment_gwei": float(naive["optimized_overpayment_gwei"]),
    }
    score = (
        (0.0 if constraints_satisfied else 10_000.0)
        + objectives["J_cost"]
        + objectives["J_fit"] * 100.0
        + objectives["J_stab"] * 10.0
    )
    return {
        "configuration": dict(config),
        "objectives": objectives,
        "score": float(score),
        "constraints_satisfied": bool(constraints_satisfied),
        "constraint_ratio": float(max(0.0, 1.0 - len(violations) / 5.0)),
        "violations": violations,
        "constraint_violations": list(violations),
        "runtime_metrics": runtime_metrics,
        "scenario_rows": list(optimized["scenario_rows"]),
        "baseline_results": {"naive_low_fee": naive, "conservative_high_fee": conservative},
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
        "pareto_size": 24,
        "optimizer_convergence_patience": int(optimizer_convergence_patience),
        "optimizer_min_delta": float(optimizer_min_delta),
        "primary_progress_metric": "J_cost",
        "primary_progress_direction": "min",
        "compiled_scoring_plan": {
            "objective_weights": dict(OBJECTIVE_WEIGHTS),
            "objective_directions": dict(OBJECTIVE_DIRECTIONS),
            "primary_progress_metric": "J_cost",
            "primary_progress_direction": "min",
        },
        "warm_start_fraction": 0.5,
        "warm_start_state": warm_start_state
        if warm_start_state is not None
        else {"frontier": [{"configuration": dict(DEFAULT_PARAMETER_CONFIG)}]},
        "_candidate_evaluator": _evaluate_inclusion_candidate,
    }
    if max_evaluations is not None:
        requirements["max_evaluations"] = int(max_evaluations)
    return run_mixed_nsga2(skeleton, requirements=requirements, seed=int(seed))


def _frontier_from_optimization(optimization: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    frontier: list[dict[str, Any]] = []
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
                    "scenario_count": len(item.get("scenario_rows", []) or []),
                },
            }
        )
    return tuple(frontier)


def _best_candidate(optimization: Mapping[str, Any]) -> dict[str, Any]:
    candidates = [item for item in optimization.get("all_candidates", []) or [] if isinstance(item, Mapping)]
    if not candidates:
        best = optimization.get("best_candidate")
        return dict(best) if isinstance(best, Mapping) else {}
    return dict(
        min(
            candidates,
            key=lambda item: (
                not bool(item.get("constraints_satisfied", False)),
                float(dict(item.get("objectives", {}) or {}).get("J_cost", math.inf)),
                float(dict(item.get("objectives", {}) or {}).get("J_fit", math.inf)),
                float(dict(item.get("objectives", {}) or {}).get("J_stab", math.inf)),
            ),
        )
    )


def _score_report(best_candidate: Mapping[str, Any]) -> dict[str, Any]:
    objectives = dict(best_candidate.get("objectives", {}) or {})
    metrics = dict(best_candidate.get("runtime_metrics", {}) or {})
    violations = list(best_candidate.get("constraint_violations", best_candidate.get("violations", [])) or [])
    return {
        "objective_values": {key: float(objectives.get(key, math.inf)) for key in ("J_fit", "J_stab", "J_cost")},
        "objective_weights": dict(OBJECTIVE_WEIGHTS),
        "objective_directions": dict(OBJECTIVE_DIRECTIONS),
        "primary_progress_metric": "J_cost",
        "primary_progress_direction": "min",
        "primary_progress_value": float(objectives.get("J_cost", math.inf)),
        "runtime_metrics": dict(metrics),
        "constraints_satisfied": bool(best_candidate.get("constraints_satisfied", False)),
        "violations": violations,
    }


def _inclusion_comparison_report(best_candidate: Mapping[str, Any]) -> dict[str, Any]:
    baseline = dict(best_candidate.get("baseline_results", {}) or {})
    return {
        "comparison_mode": "controlled_sender_side_inclusion_policy_fixture_pack",
        "optimized_policy_family": best_candidate.get("policy_family"),
        "optimized_scenarios": list(best_candidate.get("scenario_rows", []) or []),
        "naive_low_fee": baseline.get("naive_low_fee", {}),
        "conservative_high_fee": baseline.get("conservative_high_fee", {}),
        "claim_boundary": "controlled synthetic fixture pack; not real-chain inclusion prediction",
    }


def _paper_table(score: Mapping[str, Any], comparison: Mapping[str, Any]) -> dict[str, Any]:
    metrics = dict(score.get("runtime_metrics", {}) or {})
    naive = dict(comparison.get("naive_low_fee", {}) or {})
    conservative = dict(comparison.get("conservative_high_fee", {}) or {})
    rows = [
        {
            "policy": "Naive low-fee sender",
            "inclusion_at_N_min": float(naive.get("min_inclusion_prob_at_horizon", 0.0)),
            "fee_paid_gwei": float(naive.get("optimized_fee_paid_gwei", 0.0)),
            "overpayment_gwei": float(naive.get("optimized_overpayment_gwei", 0.0)),
            "invalid_replacements": int(naive.get("replacement_invalid_count_total", 0)),
            "interpretation": "cheap but unreliable under congestion/target horizons",
        },
        {
            "policy": "Conservative high-fee sender",
            "inclusion_at_N_min": float(conservative.get("min_inclusion_prob_at_horizon", 0.0)),
            "fee_paid_gwei": float(conservative.get("optimized_fee_paid_gwei", 0.0)),
            "overpayment_gwei": float(conservative.get("optimized_overpayment_gwei", 0.0)),
            "invalid_replacements": int(conservative.get("replacement_invalid_count_total", 0)),
            "interpretation": "reliable but wasteful",
        },
        {
            "policy": "Codex + NSGA-II optimized sender",
            "inclusion_at_N_min": float(metrics.get("min_inclusion_prob_at_horizon", 0.0)),
            "fee_paid_gwei": float(metrics.get("optimized_fee_paid_gwei", 0.0)),
            "overpayment_gwei": float(metrics.get("optimized_overpayment_gwei", 0.0)),
            "invalid_replacements": int(metrics.get("replacement_invalid_count_total", 0)),
            "interpretation": "reliable and cost-efficient under hard guardrails",
        },
    ]
    return {
        "rows": rows,
        "caption": "Controlled Part 2.2b sender-side inclusion optimization result.",
    }


def _paper_table_text(table: Mapping[str, Any]) -> str:
    rows = list(table.get("rows", []) or [])
    lines = [
        "Policy | Inclusion @ N (min) | Fee paid (gwei) | Overpayment (gwei) | Invalid replacements | Interpretation",
        "--- | ---: | ---: | ---: | ---: | ---",
    ]
    for row in rows:
        lines.append(
            " | ".join(
                [
                    str(row.get("policy", "")),
                    f"{float(row.get('inclusion_at_N_min', 0.0)):.6f}",
                    f"{float(row.get('fee_paid_gwei', 0.0)):.4f}",
                    f"{float(row.get('overpayment_gwei', 0.0)):.4f}",
                    str(int(row.get("invalid_replacements", 0))),
                    str(row.get("interpretation", "")),
                ]
            )
        )
    return "\n".join(lines) + "\n"


def _acceptance_checklist(*, score: Mapping[str, Any], run_manifest: Mapping[str, Any]) -> dict[str, Any]:
    metrics = dict(score.get("runtime_metrics", {}) or {})
    artifacts = list(run_manifest.get("artifacts", []) or [])
    proposal_mode = dict(run_manifest.get("worker", {}) or {}).get("proposal_mode")
    return {
        "constraints_satisfied": bool(score.get("constraints_satisfied", False)),
        "min_inclusion_prob_at_horizon_ge_0_8": float(metrics.get("min_inclusion_prob_at_horizon", 0.0)) >= 0.8,
        "target_horizon_satisfied_rate_1_0": float(metrics.get("target_horizon_satisfied_rate", 0.0)) >= 1.0,
        "no_invalid_replacements": int(metrics.get("replacement_invalid_count_total", 1)) == 0,
        "fee_below_conservative": float(metrics.get("optimized_fee_paid_gwei", math.inf)) < float(metrics.get("conservative_baseline_fee_paid_gwei", 0.0)),
        "overpayment_below_conservative": float(metrics.get("optimized_overpayment_gwei", math.inf)) < float(metrics.get("conservative_baseline_overpayment_gwei", 0.0)),
        "skills_runtime_discoverable": bool(dict(run_manifest.get("worker", {}) or {}).get("skills_are_runtime_discoverable", False)),
        "real_codex_no_fallback_if_requested": proposal_mode != "codex" or not any(item.get("worker_fallback") for item in artifacts),
    }


def run_part2_2b_inclusion(
    *,
    output_dir: str | Path = DEFAULT_RESULTS_DIR,
    fixture_pack_path: str | Path = DEFAULT_FIXTURE_PACK,
    proposal_mode: str = "deterministic",
    algorithm_iterations: int = 2,
    candidate_budget_per_iteration: int = 3,
    lower_level_max_iterations: int = 8,
    population_size: int = 18,
    max_generations: int | None = None,
    max_evaluations: int | None = None,
    optimizer_convergence_patience: int = 4,
    optimizer_min_delta: float = 1e-9,
    seed: int = 23,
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
    active_worker_runtime = _worker_runtime.create_worker_runtime("codex") if active_proposal_mode == "codex" else None
    runtime_inputs = MethodologyRuntimeInputs(
        request_text=request_text,
        attachments=(str(fixture_pack),),
        requirements={
            "target_system": "sender_side_inclusion_policy_application",
            "objective_vector": ["J_fit", "J_stab", "J_cost"],
            "parameter_surface": dict(PARAMETER_SURFACE),
            "resolution_target": dict(RESOLUTION_TARGET),
        },
        baseline_kpis={},
        metadata={
            "experiment_id": "2.2b_inclusion",
            "pipeline_surface": "packaged_methodology_runtime",
            "selected_skill_names": list(REQUIRED_INCLUSION_SKILLS),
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
    warm_start_state: dict[str, Any] = {"frontier": [{"configuration": dict(DEFAULT_PARAMETER_CONFIG)}]}

    def proposal_runner(request: ProposalRequest) -> ProposalResult:
        iter_dir = output / f"iter_{request.iteration_index:03d}"
        iter_dir.mkdir(parents=True, exist_ok=True)
        candidates: list[ProposalCandidate] = []
        for candidate_index in range(1, max(1, int(request.candidate_budget)) + 1):
            candidate_dir = iter_dir if int(request.candidate_budget) == 1 else iter_dir / f"candidate_{candidate_index:02d}"
            candidate_dir.mkdir(parents=True, exist_ok=True)
            role = _candidate_role(candidate_index)
            bounds = _bounds_for_iteration(request, role)
            worker_response_payload: dict[str, Any] | None = None
            worker_error: str | None = None
            worker_fallback = False
            if active_proposal_mode == "codex":
                if active_worker_runtime is None:
                    raise RuntimeError("codex_proposal_mode_requires_worker_runtime")
                worker_request = WorkerRequest(
                    worker="codex",
                    task_id=f"part2_2b_inclusion_proposal_{request.iteration_index:03d}_{candidate_index:02d}",
                    task_kind="methodology_upper_level_proposal",
                    cwd=str(_REPO_ROOT),
                    timeout_seconds=max(1, int(worker_timeout_seconds)),
                    bundle_manifest_path=str(getattr(active_worker_runtime, "bundle_manifest_path", "") or "") or None,
                    bundle_paths=tuple(str(item) for item in getattr(active_worker_runtime, "bundle_paths", ())),
                    output_schema=_codex_proposal_schema(),
                    prompt=_codex_proposal_prompt(
                        request=request,
                        candidate_bounds=bounds,
                        fixture_pack_path=fixture_pack,
                        candidate_role=role,
                    ),
                    metadata={
                        "experiment_id": "2.2b_inclusion",
                        "pipeline_surface": "packaged_methodology_runtime",
                        "proposal_mode": "codex",
                        "iteration_index": int(request.iteration_index),
                        "candidate_index": candidate_index,
                        "candidate_role": role["role"],
                    },
                )
                try:
                    worker_response = active_worker_runtime.client.invoke(worker_request)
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
                        "metadata": dict(getattr(worker_response, "metadata", {}) or {}),
                        "payload_hash": stable_hash(worker_payload),
                    }
                except RuntimeError as exc:
                    worker_error = str(exc)
                    worker_fallback = True
                    architecture = _base_architecture(bounds, policy_family=role["policy_family"])
                    architecture.update(
                        {
                            "proposal_mode": "codex_fallback",
                            "iteration_index": int(request.iteration_index),
                            "feedback_consumed": bool(request.methodology_prompt_history),
                            "worker_fallback_reason": worker_error,
                        }
                    )
                    worker_response_payload = {
                        "success": False,
                        "session_id": None,
                        "metadata": {"transport_status": "fallback_after_worker_failure"},
                        "payload_hash": None,
                        "error": worker_error,
                        "fallback": True,
                    }
            else:
                architecture = _base_architecture(bounds, policy_family=role["policy_family"])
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
                "methodology_prompt_history": dict(request.methodology_prompt_history or {}),
                "methodology_exemplars": dict(request.methodology_exemplars or {}),
                "selected_skill_names": list(REQUIRED_INCLUSION_SKILLS),
                "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
                "candidate_architecture": architecture,
                "worker_response": worker_response_payload,
            }
            proposal_path = Path(_write_json(candidate_dir / "proposal_request.json", proposal_payload))
            architecture_path = Path(_write_json(candidate_dir / "candidate_architecture.json", architecture))
            candidate_architectures[(int(request.iteration_index), candidate_index)] = dict(architecture)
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
                    "worker_session_id": worker_response_payload.get("session_id") if worker_response_payload else None,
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
                            "primary_progress_metric": "J_cost",
                            "primary_progress_direction": "min",
                        },
                        "source_paths": {
                            "proposal_request": str(proposal_path),
                            "candidate_architecture": str(architecture_path),
                        },
                    },
                )
            )
        consumed_hash = request.methodology_prompt_history_hash if request.methodology_prompt_history else None
        return ProposalResult(candidates=tuple(candidates), consumed_prompt_history_hash=consumed_hash)

    def stage2_runner(request: Stage2Request) -> MethodologyStage2Result:
        optimization = _stage2_for_design(
            design=request.candidate.design,
            fixture_pack_path=fixture_pack,
            population_size=population_size,
            max_generations=max_generations or request.lower_level_max_iterations,
            max_evaluations=max_evaluations,
            optimizer_convergence_patience=optimizer_convergence_patience,
            optimizer_min_delta=optimizer_min_delta,
            seed=int(seed) + ((int(request.iteration_index) - 1) * int(config.candidate_budget_per_iteration)) + int(request.candidate_index) - 1,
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
            "primary_progress_metric": "J_cost",
            "primary_progress_direction": "min",
            "fit_error": float(dict(best.get("objectives", {}) or {}).get("J_fit", math.inf)),
            "objective_values": dict(best.get("objectives", {}) or {}),
            "guardrails_satisfied": bool(best.get("constraints_satisfied", False)),
            "optimizer_summary": dict(optimization.get("summary", {}) or {}),
            "min_inclusion_prob_at_horizon": float(dict(best.get("runtime_metrics", {}) or {}).get("min_inclusion_prob_at_horizon", 0.0)),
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
        raise RuntimeError(f"methodology_runtime_produced_no_stage2_runs:{runtime_payload}")
    best_key = min(
        stage2_runs,
        key=lambda key: (
            not bool(stage2_runs[key]["best_candidate"].get("constraints_satisfied", False)),
            float(dict(stage2_runs[key]["best_candidate"].get("objectives", {}) or {}).get("J_cost", math.inf)),
            float(dict(stage2_runs[key]["best_candidate"].get("objectives", {}) or {}).get("J_fit", math.inf)),
        ),
    )
    best_iteration, best_candidate_index = best_key
    best_run = stage2_runs[best_key]
    best_candidate = dict(best_run["best_candidate"])
    score = _score_report(best_candidate)
    comparison = _inclusion_comparison_report(best_candidate)
    paper_table = _paper_table(score, comparison)
    architecture = dict(candidate_architectures.get(best_key) or _base_architecture(PARAMETER_SURFACE))
    architecture.update(
        {
            "selected_iteration": best_iteration,
            "selected_candidate_index": best_candidate_index,
            "selected_skill_names": list(REQUIRED_INCLUSION_SKILLS),
        }
    )
    calibrated_parameters = {
        "best_configuration": dict(best_candidate.get("configuration", {}) or DEFAULT_PARAMETER_CONFIG),
        "parameter_bounds": dict(PARAMETER_SURFACE),
        "optimizer": dict(best_run["optimization"].get("summary", {}) or {}),
        "pareto_frontier_size": len(best_run["optimization"].get("pareto_frontier", []) or []),
    }
    optimizer_summary = {
        **dict(best_run["optimization"].get("summary", {}) or {}),
        "best_objectives": dict(best_candidate.get("objectives", {}) or {}),
        "total_evaluations": int(best_run["optimization"].get("total_evaluations", 0) or 0),
        "policy_family": best_candidate.get("policy_family"),
        "min_inclusion_prob_at_horizon": dict(best_candidate.get("runtime_metrics", {}) or {}).get("min_inclusion_prob_at_horizon"),
    }
    request_pack = {
        "experiment_id": "2.2b_inclusion",
        "classification": "dt_enabled_application",
        "target_system": "sender_side_inclusion_policy_application",
        "request_text": request_text,
        "fixture_pack_path": str(fixture_pack),
        "selected_skill_names": list(REQUIRED_INCLUSION_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "objective_vector": ["J_fit", "J_stab", "J_cost"],
        "resolution_target": dict(RESOLUTION_TARGET),
    }
    run_manifest = {
        "experiment_id": "2.2b_inclusion",
        "pipeline_surface": "packaged_methodology_runtime",
        "config_snapshot": _copy_static_config(output),
        "runtime": {
            "algorithm_iterations": int(config.algorithm_iterations),
            "candidate_budget_per_iteration": int(config.candidate_budget_per_iteration),
            "lower_level_max_iterations": int(config.lower_level_max_iterations),
            "lower_level_optimizer": "mixed_variable_nsga2",
            "population_size": int(population_size),
            "max_generations": int(max_generations or lower_level_max_iterations),
            "max_evaluations": int(max_evaluations) if max_evaluations is not None else None,
            "optimizer_convergence_patience": max(0, int(optimizer_convergence_patience)),
            "optimizer_min_delta": max(0.0, float(optimizer_min_delta)),
            "seed": int(seed),
        },
        "worker": selected_skills
        | {
            "proposal_mode": active_proposal_mode,
            "worker_runtime_persistence": "ephemeral_tempdir" if active_worker_runtime else None,
            "worker_runtime_root": str(getattr(active_worker_runtime, "runtime_root", "")) if active_worker_runtime else None,
        },
        "artifacts": iteration_artifacts,
        "candidate_roles": [item["role"] for item in CANDIDATE_ROLES],
    }
    feedback_trace = {
        "iterations": runtime_payload.get("iterations", []),
        "outer_loop_interpretation": "outer iterations revise the LLM-authored sender inclusion policy architecture; inner NSGA-II tunes numeric fee/replacement parameters",
    }
    checklist = _acceptance_checklist(score=score, run_manifest=run_manifest)
    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "selected_skills": selected_skills,
        "run_manifest": run_manifest,
        "runtime_result": runtime_payload,
        "candidate_architecture": architecture,
        "calibrated_parameters": calibrated_parameters,
        "optimizer_summary": optimizer_summary,
        "score_report": score,
        "inclusion_comparison_report": comparison,
        "paper_table_inclusion": paper_table,
        "feedback_trace": feedback_trace,
        "resolution_target": RESOLUTION_TARGET,
        "acceptance_checklist": checklist,
    }
    manifest: dict[str, str] = {}
    for name, payload in payloads.items():
        manifest[name] = _write_json(output / f"{name}.json", payload)
    manifest["paper_table_inclusion_txt"] = _write_text(
        output / "paper_table_inclusion.txt",
        _paper_table_text(paper_table),
    )
    manifest["artifacts"] = _write_json(output / "artifacts.json", manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Part 2.2b inclusion packaged-runtime experiment.")
    parser.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument("--fixture-pack-path", default=str(DEFAULT_FIXTURE_PACK))
    parser.add_argument("--proposal-mode", choices=PROPOSAL_MODES, default="deterministic")
    parser.add_argument("--algorithm-iterations", type=int, default=2)
    parser.add_argument("--candidate-budget-per-iteration", type=int, default=3)
    parser.add_argument("--lower-level-max-iterations", type=int, default=8)
    parser.add_argument("--population-size", type=int, default=18)
    parser.add_argument("--max-generations", type=int, default=None)
    parser.add_argument("--max-evaluations", type=int, default=None)
    parser.add_argument("--optimizer-convergence-patience", type=int, default=4)
    parser.add_argument("--optimizer-min-delta", type=float, default=1e-9)
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--worker-timeout-seconds", type=int, default=900)
    args = parser.parse_args()
    print(json.dumps(run_part2_2b_inclusion(**vars(args)), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
