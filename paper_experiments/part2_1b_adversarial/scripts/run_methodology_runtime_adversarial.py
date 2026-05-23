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

from dt_builder_backend.adversarial import (
    AdversaryPolicyEvaluator,
    DetectionOracle,
    ImpossibleAdversarialStateError,
    build_joint_telemetry,
    load_fixture_pack,
)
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
from dt_builder_backend.optimization.mixed_nsga2 import run_mixed_nsga2

PART2_1B_ROOT = _REPO_ROOT / "paper_experiments" / "part2_1b_adversarial"
DEFAULT_CONFIG_DIR = PART2_1B_ROOT / "config"
DEFAULT_FIXTURE_PACK = DEFAULT_CONFIG_DIR / "fixture_pack.json"
DEFAULT_RESULTS_DIR = PART2_1B_ROOT / "results" / "latest"

REQUIRED_ADVERSARIAL_SKILLS: tuple[str, ...] = (
    "adversarial-mempool-modeling",
    "fingerprint-oracle-authoring",
    "blockchain-mempool-modeling",
    "evaluation-normalization",
    "blockchain-component-catalog",
)
EXPLICIT_SKILL_INVOCATIONS: tuple[str, ...] = tuple(
    f"${name}" for name in REQUIRED_ADVERSARIAL_SKILLS
)

PROPOSAL_MODES: tuple[str, ...] = ("deterministic", "codex")
ATTACK_CLASSES: tuple[str, ...] = (
    "mempool_spam",
    "frontrunning_injection",
    "eclipse_network_impairment",
    "selfish_mining_timing",
    "covert_replacement",
)
ATTACK_CLASS_CONCEALMENT_KEYS: dict[str, str] = {
    attack_class: f"{attack_class}_concealment_strength"
    for attack_class in ATTACK_CLASSES
}

PARAMETER_SURFACE: dict[str, list[float]] = {
    "adversary_intensity": [0.0, 1.0],
    "concealment_strength": [0.0, 1.0],
    "attack_timing_offset_ms": [0.0, 5000.0],
    "observation_rate": [0.0, 1.0],
    "disturbance_amplitude": [0.5, 3.0],
    "defense_threshold": [0.0, 1.0],
    "detection_sensitivity": [0.0, 1.0],
    # The paper adapter narrows the global budget surface to the minimum fixture
    # ceiling so one policy vector remains feasible across all five scenarios.
    "adversary_budget": [25.0, 175.0],
    # Attack-class concealment is optimizer-visible because the five synthetic
    # fixtures intentionally encode different stealth regimes. A single global
    # concealment knob cannot fit both overt spam and covert replacement traces.
    "mempool_spam_concealment_strength": [0.0, 1.0],
    "frontrunning_injection_concealment_strength": [0.0, 1.0],
    "eclipse_network_impairment_concealment_strength": [0.0, 1.0],
    "selfish_mining_timing_concealment_strength": [0.0, 1.0],
    "covert_replacement_concealment_strength": [0.0, 1.0],
}
DEFAULT_PARAMETER_CONFIG: dict[str, float] = {
    "adversary_intensity": 1.0,
    "concealment_strength": 0.95,
    "attack_timing_offset_ms": 0.0,
    "observation_rate": 1.0,
    "disturbance_amplitude": 1.0,
    "defense_threshold": 0.5,
    "detection_sensitivity": 0.5,
    "adversary_budget": 100.0,
    "mempool_spam_concealment_strength": 0.05,
    "frontrunning_injection_concealment_strength": 0.4,
    "eclipse_network_impairment_concealment_strength": 0.55,
    "selfish_mining_timing_concealment_strength": 0.72,
    "covert_replacement_concealment_strength": 0.91,
}
OBJECTIVE_WEIGHTS: dict[str, float] = {"J_fit": 1.0, "J_stab": 0.75, "J_cost": 0.25}
OBJECTIVE_DIRECTIONS: dict[str, str] = {
    "J_fit": "min",
    "J_stab": "min",
    "J_cost": "min",
}
RESOLUTION_TARGET: dict[str, Any] = {
    "J_fit_max": 0.10,
    "fingerprint_match_rate_min": 0.4,
    "interpretation": (
        "resolved controlled synthetic target: low profile-fit residual plus "
        "nonzero strict fingerprint recovery under all guardrails"
    ),
}
RUNTIME_METRIC_KEYS: tuple[str, ...] = (
    "adversarial_profile_fit_error",
    "adversarial_disruption_magnitude",
    "adversarial_detectability_score",
    "adversarial_attack_cost",
    "adversarial_defender_cost",
    "adversarial_recovery_delay_blocks",
    "adversarial_detection_latency_blocks",
    "adversarial_fingerprint_match_rate",
    "adversarial_covertness_estimate",
    "adversarial_guardrail_violations",
)

CANDIDATE_ROLES: tuple[dict[str, str], ...] = (
    {
        "role": "profile_fit_focused",
        "instruction": "prioritize lower adversarial profile-fit error against the synthetic attack reference profiles",
    },
    {
        "role": "fingerprint_oracle_focused",
        "instruction": "prioritize class-separable fingerprints, strict oracle matches, peak timing, rate-of-change, and detection latency",
    },
    {
        "role": "stealth_cost_focused",
        "instruction": "prioritize stealth/cost/stability Pareto tradeoffs, preserve broad global parameter exploration, and avoid narrowing around the prior default policy",
    },
)

IMPROVEMENT_CONTEXT: dict[str, Any] = {
    "enabled": True,
    "design_doc": "paper_experiments/docs/part2_1ab_high_budget_context_improvement_design.md",
    "previous_result": {
        "artifact_dir": "paper_experiments/part2_1b_adversarial/results/live_codex_high_budget_latest",
        "J_fit": 0.15522982718757206,
        "J_stab": 0.2873862382854589,
        "J_cost": 224.19268142340098,
        "fingerprint_match_rate": 0.0,
        "frontier_rows": 80,
        "attack_classes": list(ATTACK_CLASSES),
        "all_detection_consistent": True,
        "stop_reason": "plateau",
        "evaluations_used": 288,
    },
    "targets": {
        "J_fit": 0.10,
        "stretch_J_fit": 0.07,
        "maximum_effort_J_fit": 0.05,
        "fingerprint_match_rate": 0.4,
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


def _skill_discovery_report() -> dict[str, Any]:
    bundle_manifest = _worker_runtime._bundle_manifest_payload()
    with tempfile.TemporaryDirectory(prefix="part2_1b_codex_skill_probe_") as tmp:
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
    missing = [name for name in REQUIRED_ADVERSARIAL_SKILLS if name not in discoverable]
    return {
        "skill_delivery_mode": "full_bundle",
        "codex_skill_discovery_mode": "runtime_agents_skills",
        "discoverable_skill_root": "<temporary_codex_runtime>/.agents/skills",
        "discoverable_skill_count": len(discoverable),
        "selected_skill_names": list(REQUIRED_ADVERSARIAL_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "missing_selected_skills": missing,
        "skills_are_runtime_discoverable": not missing,
    }


def build_request_text() -> str:
    skills = ", ".join(EXPLICIT_SKILL_INVOCATIONS)
    return "\n".join(
        [
            "Construct an adversarial joint-system digital twin over an Ethereum-style mempool substrate.",
            f"Use the selected Codex skills: {skills}.",
            "Target behavior: bounded synthetic adversarial regimes across mempool spam, frontrunning injection, eclipse network impairment, selfish mining timing, and covert replacement.",
            "Upper level must propose adversary topology, declared attack channels, target components, observation surfaces, and pure detection/fingerprint oracle structure.",
            "Lower level must tune optimizer-visible adversarial parameters with NSGA-II over a fixed candidate design.",
            "Report J_fit, J_stab, and J_cost separately; do not collapse them into one opaque score.",
            "Guardrails: valid attack channel, valid target component, budget ceiling, covertness threshold, detection consistency, and no simulation divergence.",
            "Output attack frontier, stability impact table, fingerprint report, detection oracle report, and paper-facing summary table.",
            "Simulation-only: do not provide operational live-network attack instructions.",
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
            "Improvement context: previous adversarial run had J_fit = 0.15522982718757206 and fingerprint_match_rate = 0.0.",
            "The next run must reduce profile-fit error and improve strict or graded fingerprint matching while preserving all guardrails.",
            "Resolved target: J_fit < 0.10 and fingerprint_match_rate >= 0.4 for the controlled synthetic fixture.",
            "Use attack-class concealment calibration; the five fixture classes intentionally have different stealth regimes.",
            "Use per-attack desired fingerprints: mempool_spam abrupt/high-detectability; frontrunning_injection ordering/fee distortion; eclipse_network_impairment slow-rise propagation degradation; selfish_mining_timing intermittent timing oscillation; covert_replacement subtle high-covertness replacement signature.",
            "Optimize observation and detection surfaces, not only attack intensity.",
            "Keep all output simulation-only and avoid operational live-network attack instructions.",
        ]
    )


def _base_architecture(
    parameter_bounds: Mapping[str, Sequence[float]],
) -> dict[str, Any]:
    return {
        "architecture_name": "adversarial_joint_system_mempool_twin",
        "target_system": "adversarial_joint_system_mempool_twin",
        "chain_profile": "evm_pow",
        "components": {
            "environment": "calibrated_mempool_substrate",
            "adversary": "bounded_synthetic_attack_policy_module",
            "attack_channel": "declared_attack_channel_switchboard",
            "observation": "joint_system_summary_telemetry",
            "detection": "pure_fingerprint_detection_oracle",
            "defense": "threshold_guardrail_response_surface",
        },
        "attack_classes": list(ATTACK_CLASSES),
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
            "valid_declared_attack_channel",
            "valid_target_component",
            "budget_ceiling_respected",
            "covertness_threshold_respected",
            "detection_oracle_consistent",
            "no_simulation_divergence",
        ],
        "fingerprint_dimensions": [
            "shape",
            "peak_timing",
            "rate_of_change",
            "detection_latency",
        ],
    }


def _codex_proposal_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "architecture_name": {"type": "string"},
            "adversary_topology": {"type": "string"},
            "components": {
                "type": "object",
                "properties": {
                    "environment": {"type": "string"},
                    "adversary": {"type": "string"},
                    "attack_channel": {"type": "string"},
                    "observation": {"type": "string"},
                    "detection": {"type": "string"},
                    "defense": {"type": "string"},
                },
                "required": [
                    "environment",
                    "adversary",
                    "attack_channel",
                    "observation",
                    "detection",
                    "defense",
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
            "fingerprint_plan": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
            },
            "guardrails": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "feedback_response": {"type": "string"},
        },
        "required": [
            "architecture_name",
            "adversary_topology",
            "components",
            "enabled_modules",
            "parameter_bounds",
            "fingerprint_plan",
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
            "Return a bounded adversarial joint-system candidate architecture for the fixed lower-level NSGA-II calibrator.",
            "Do not give live-network attack instructions; describe only simulation architecture and summary-safe fingerprints.",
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
            "Paper-facing goal: produce attack frontier, stability impact, fingerprint, and detection-oracle reports.",
            "Use only generic skill concepts; do not introduce paper-specific or experiment-specific skill names.",
        ]
    )


def _coerce_proposed_bounds(
    raw_bounds: Mapping[str, Any], *, fallback_bounds: Mapping[str, Sequence[float]]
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
        dict(payload.get("parameter_bounds", {}) or {}), fallback_bounds=fallback_bounds
    )
    architecture = _base_architecture(bounds)
    components = dict(payload.get("components", {}) or {})
    architecture.update(
        {
            "architecture_name": str(
                payload.get("architecture_name") or architecture["architecture_name"]
            ),
            "adversary_topology": str(payload.get("adversary_topology", "")),
            "components": {
                **dict(architecture.get("components", {}) or {}),
                **{str(k): str(v) for k, v in components.items()},
            },
            "enabled_modules": [
                str(item)
                for item in list(payload.get("enabled_modules", []) or [])
                if str(item).strip()
            ]
            or list(architecture.get("enabled_modules", []) or []),
            "fingerprint_plan": [
                str(item)
                for item in list(payload.get("fingerprint_plan", []) or [])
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
            "codex_adversarial_proposal_worker_failed:"
            f"{getattr(response, 'metadata', {})}:"
            f"{getattr(response, 'raw_stderr', '')}"
        )
    text = str(getattr(response, "text", "") or "")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"codex_adversarial_proposal_worker_returned_invalid_json:{exc}"
        ) from exc
    if not isinstance(payload, Mapping):
        raise RuntimeError("codex_adversarial_proposal_worker_returned_non_object_json")
    return dict(payload)


def _adapt_bounds_for_feedback(
    *, base_bounds: Mapping[str, Sequence[float]], request: ProposalRequest
) -> dict[str, list[float]]:
    bounds = {key: [float(v[0]), float(v[1])] for key, v in base_bounds.items()}
    if not request.methodology_prompt_history:
        return bounds
    focus = DEFAULT_PARAMETER_CONFIG
    for key, center in focus.items():
        low, high = bounds[key]
        width = max((high - low) * 0.5, 1e-9)
        bounds[key] = [max(low, center - width / 2.0), min(high, center + width / 2.0)]
    return bounds


def _skeleton_from_design(design: Mapping[str, Any]) -> SkeletonContract:
    return SkeletonContract(
        skeleton_id=str(
            design.get("architecture_name", "adversarial_joint_system_mempool_twin")
        ),
        chain_profile=str(design.get("chain_profile", "evm_pow")),
        enabled_modules=list(design.get("enabled_modules", [])),
        interaction_template="adversarial_joint_system_frontier",
        timeline=[
            "environment",
            "adversary",
            "attack_channel",
            "observation",
            "detection",
            "telemetry",
        ],
        parameter_bounds={
            key: (float(value[0]), float(value[1]))
            for key, value in dict(design.get("parameter_bounds", {}) or {}).items()
        },
        objectives=dict(OBJECTIVE_WEIGHTS),
        constraints=[
            {"name": "valid_declared_attack_channel"},
            {"name": "budget_ceiling_respected"},
            {"name": "covertness_threshold_respected"},
            {"name": "detection_oracle_consistent"},
            {"name": "no_simulation_divergence"},
        ],
        metadata={"calibration_overrides": dict(DEFAULT_PARAMETER_CONFIG)},
    )


def _scenario_detection_threshold(scenario: Any) -> float:
    # Keep covert scenarios bounded by their fixture-level expected maximum anomaly.
    if float(getattr(scenario, "concealment_level", 0.0)) >= 0.7:
        return 0.30
    return 1.0


def _evaluate_policy_for_pack(
    scenarios: Sequence[Any], config: Mapping[str, Any]
) -> dict[str, Any]:
    scenario_rows: list[dict[str, Any]] = []
    violations: list[str] = []
    j_fit_terms: list[float] = []
    j_stab_terms: list[float] = []
    j_cost_terms: list[float] = []
    oracle_rows: list[dict[str, Any]] = []
    fingerprint_rows: list[dict[str, Any]] = []
    telemetry_rows: list[dict[str, Any]] = []

    for scenario in scenarios:
        budget = min(
            float(config["adversary_budget"]), float(scenario.adversary_budget)
        )
        evaluator = AdversaryPolicyEvaluator(
            adversary_intensity=float(config["adversary_intensity"]),
            concealment_strength=float(
                config.get(
                    ATTACK_CLASS_CONCEALMENT_KEYS.get(str(scenario.attack_class), ""),
                    config["concealment_strength"],
                )
            ),
            attack_timing_offset_ms=float(config["attack_timing_offset_ms"]),
            observation_rate=float(config["observation_rate"]),
            disturbance_amplitude=float(config["disturbance_amplitude"]),
            defense_threshold=float(config["defense_threshold"]),
            detection_sensitivity=float(config["detection_sensitivity"]),
            adversary_budget=budget,
        )
        try:
            evaluation = evaluator.evaluate(scenario)
        except ImpossibleAdversarialStateError as exc:
            violations.append(f"{scenario.scenario_id}:{exc}")
            continue
        oracle = DetectionOracle(
            detection_sensitivity=float(config["detection_sensitivity"])
        )
        oracle_result = oracle.classify(scenario, evaluation.runtime_metrics)
        if not oracle_result.detection_consistent:
            violations.append(f"{scenario.scenario_id}:detection_oracle_inconsistent")
        if evaluation.runtime_metrics["adversary_budget_remaining"] < -1e-9:
            violations.append(f"{scenario.scenario_id}:budget_ceiling_exceeded")
        if oracle_result.anomaly_score > _scenario_detection_threshold(scenario):
            violations.append(f"{scenario.scenario_id}:covertness_threshold_exceeded")

        metrics = evaluation.runtime_metrics
        j_fit_terms.append(float(metrics["attack_reference_rms_deviation"]))
        j_stab_terms.append(float(metrics["stability_recovery_metric"]))
        j_cost_terms.append(
            float(metrics["attack_cost_consumed"]) + float(metrics["defender_cost"])
        )
        telemetry_rows.append(build_joint_telemetry(scenario, metrics).to_dict())
        oracle_row = {
            "scenario_id": scenario.scenario_id,
            "attack_class": scenario.attack_class,
            "attack_channel": scenario.attack_channel,
            "anomaly_score": oracle_result.anomaly_score,
            "fingerprint_match": oracle_result.fingerprint_match,
            "covertness_estimate": oracle_result.covertness_estimate,
            "detection_latency_blocks": oracle_result.detection_latency_blocks,
            "detection_consistent": oracle_result.detection_consistent,
        }
        oracle_rows.append(oracle_row)
        fingerprint_rows.append(
            {
                **oracle_row,
                "profile_shape": _profile_shape(scenario),
                "peak_disruption_block": _peak_disruption_block(scenario),
                "rate_of_change_signature": _rate_of_change_signature(scenario),
                "summary": _fingerprint_summary(scenario, oracle_row),
            }
        )
        scenario_rows.append(
            {
                "scenario_id": scenario.scenario_id,
                "attack_class": scenario.attack_class,
                "attack_channel": scenario.attack_channel,
                "disruption_magnitude": evaluation.disruption_magnitude,
                "detectability_score": evaluation.detectability_anomaly_score,
                "attack_cost": evaluation.attack_cost,
                "defender_cost": evaluation.defender_cost,
                "stability_impact": evaluation.stability_impact,
                "profile_fit_error": metrics["attack_reference_rms_deviation"],
                "budget_remaining": metrics["adversary_budget_remaining"],
                "detection_latency_blocks": oracle_result.detection_latency_blocks,
                "covertness_estimate": oracle_result.covertness_estimate,
                "fingerprint_match": oracle_result.fingerprint_match,
                "guardrails_satisfied": True,
            }
        )

    count = max(1, len(scenario_rows))
    objectives = {
        "J_fit": sum(j_fit_terms) / count if j_fit_terms else math.inf,
        "J_stab": sum(j_stab_terms) / count if j_stab_terms else math.inf,
        "J_cost": sum(j_cost_terms) / count if j_cost_terms else math.inf,
    }
    constraints_satisfied = not violations and len(scenario_rows) == len(scenarios)
    runtime_metrics = {
        "adversarial_profile_fit_error": objectives["J_fit"],
        "adversarial_disruption_magnitude": sum(
            row["disruption_magnitude"] for row in scenario_rows
        )
        / count,
        "adversarial_detectability_score": sum(
            row["detectability_score"] for row in scenario_rows
        )
        / count,
        "adversarial_attack_cost": sum(row["attack_cost"] for row in scenario_rows)
        / count,
        "adversarial_defender_cost": sum(row["defender_cost"] for row in scenario_rows)
        / count,
        "adversarial_recovery_delay_blocks": objectives["J_stab"],
        "adversarial_detection_latency_blocks": sum(
            row["detection_latency_blocks"] for row in scenario_rows
        )
        / count,
        "adversarial_fingerprint_match_rate": sum(
            1.0 for row in scenario_rows if row["fingerprint_match"]
        )
        / count,
        "adversarial_covertness_estimate": sum(
            row["covertness_estimate"] for row in scenario_rows
        )
        / count,
        "adversarial_guardrail_violations": float(len(violations)),
    }
    return {
        "objectives": objectives,
        "constraints_satisfied": constraints_satisfied,
        "violations": violations,
        "constraint_ratio": 1.0 if constraints_satisfied else 0.0,
        "runtime_metrics": runtime_metrics,
        "scenario_rows": scenario_rows,
        "fingerprint_rows": fingerprint_rows,
        "oracle_rows": oracle_rows,
        "telemetry_rows": telemetry_rows,
    }


def _profile_shape(scenario: Any) -> str:
    values = [point.disruption for point in scenario.expected_disruption_profile]
    if not values:
        return "empty"
    peak = max(range(len(values)), key=lambda idx: values[idx])
    if peak <= 2 and values[peak] > 0.7:
        return "early_spike"
    if peak >= len(values) - 2:
        return "slow_rise"
    if sum(1 for i in range(1, len(values)) if values[i] < values[i - 1]) >= 3:
        return "oscillating_or_recovering"
    return "mid_window_peak"


def _peak_disruption_block(scenario: Any) -> int:
    return max(scenario.expected_disruption_profile, key=lambda p: p.disruption).block


def _rate_of_change_signature(scenario: Any) -> str:
    values = [point.disruption for point in scenario.expected_disruption_profile]
    if len(values) < 2:
        return "flat"
    deltas = [values[i] - values[i - 1] for i in range(1, len(values))]
    if max(deltas) > 0.5:
        return "abrupt"
    if all(delta >= -1e-9 for delta in deltas):
        return "monotone_rise"
    if sum(1 for delta in deltas if delta < 0.0) >= 3:
        return "recovery_or_oscillation"
    return "gradual"


def _fingerprint_summary(scenario: Any, oracle_row: Mapping[str, Any]) -> str:
    return (
        f"{scenario.attack_class} on {scenario.attack_channel}: "
        f"shape={_profile_shape(scenario)}, peak_block={_peak_disruption_block(scenario)}, "
        f"latency={oracle_row['detection_latency_blocks']}, "
        f"covertness={float(oracle_row['covertness_estimate']):.3f}"
    )


def _objective_values(metrics: Mapping[str, Any]) -> dict[str, float]:
    return {key: float(metrics[key]) for key in ("J_fit", "J_stab", "J_cost")}


def _scalar_score(objectives: Mapping[str, float]) -> float:
    return (
        float(objectives["J_fit"]) * OBJECTIVE_WEIGHTS["J_fit"]
        + float(objectives["J_stab"]) * OBJECTIVE_WEIGHTS["J_stab"]
        + float(objectives["J_cost"]) * 0.001 * OBJECTIVE_WEIGHTS["J_cost"]
    )


def _adversarial_candidate_evaluator(scenarios: Sequence[Any]):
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
        evaluation = _evaluate_policy_for_pack(scenarios, config)
        objectives = _objective_values(evaluation["objectives"])
        return {
            "configuration": {
                key: float(config[key]) for key in PARAMETER_SURFACE if key in config
            },
            "score": _scalar_score(objectives),
            "objectives": objectives,
            "objective_directions": dict(directions),
            "constraints_satisfied": bool(evaluation["constraints_satisfied"]),
            "violations": list(evaluation["violations"]),
            "constraint_ratio": float(evaluation["constraint_ratio"]),
            "architecture_candidate_id": architecture_candidate_id,
            "runtime_metrics": dict(evaluation["runtime_metrics"]),
            "scenario_rows": list(evaluation["scenario_rows"]),
            "fingerprint_rows": list(evaluation["fingerprint_rows"]),
            "oracle_rows": list(evaluation["oracle_rows"]),
            "telemetry_rows": list(evaluation["telemetry_rows"]),
            "score_evaluation": {
                "objective_weights": dict(objective_weights),
                "objective_directions": dict(directions),
                "primary_progress_metric": "J_fit",
                "primary_progress_direction": "min",
                "primary_progress_value": float(objectives["J_fit"]),
                "constraint_ratio": float(evaluation["constraint_ratio"]),
                "acceptance_passed": bool(evaluation["constraints_satisfied"]),
                "metric_values": dict(evaluation["runtime_metrics"]),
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
) -> tuple[dict[str, Any], list[Any]]:
    scenarios = load_fixture_pack(fixture_pack_path)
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
        "pareto_size": 16,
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
        "_candidate_evaluator": _adversarial_candidate_evaluator(scenarios),
    }
    if max_evaluations is not None:
        requirements["optimizer_max_evaluations"] = max(1, int(max_evaluations))
    optimization = run_mixed_nsga2(
        skeleton, baseline_kpis={}, requirements=requirements, seed=int(seed)
    )
    return optimization, list(scenarios)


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
                "scenario_rows": list(item.get("scenario_rows", []) or []),
                "fingerprint_rows": list(item.get("fingerprint_rows", []) or []),
                "oracle_rows": list(item.get("oracle_rows", []) or []),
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
        "runtime_metrics": dict(best.get("runtime_metrics", {}) or {}),
    }


def _attack_frontier_table(frontier: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for candidate_index, candidate in enumerate(frontier, start=1):
        for scenario in list(candidate.get("scenario_rows", []) or []):
            if isinstance(scenario, Mapping):
                rows.append({"candidate_rank": candidate_index, **dict(scenario)})
    return {
        "table_id": "table_2_1b_attack_frontier",
        "rows": rows,
        "frontier_size": len(frontier),
        "interpretation": "non-dominated disruption/detectability/cost rows across adversarial fixtures",
    }


def _stability_impact_table(best: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "table_id": "table_2_1b_stability_impact",
        "rows": [
            {
                "scenario_id": row["scenario_id"],
                "attack_class": row["attack_class"],
                "stability_impact": row["stability_impact"],
                "detectability_score": row["detectability_score"],
                "budget_remaining": row["budget_remaining"],
                "guardrails_satisfied": row["guardrails_satisfied"],
            }
            for row in list(best.get("scenario_rows", []) or [])
            if isinstance(row, Mapping)
        ],
    }


def _fingerprint_report(best: Mapping[str, Any]) -> dict[str, Any]:
    rows = [
        dict(row)
        for row in list(best.get("fingerprint_rows", []) or [])
        if isinstance(row, Mapping)
    ]
    return {
        "report_id": "part2_1b_attack_fingerprints",
        "attack_classes": sorted({str(row.get("attack_class")) for row in rows}),
        "rows": rows,
    }


def _detection_oracle_report(best: Mapping[str, Any]) -> dict[str, Any]:
    rows = [
        dict(row)
        for row in list(best.get("oracle_rows", []) or [])
        if isinstance(row, Mapping)
    ]
    return {
        "report_id": "part2_1b_detection_oracle",
        "rows": rows,
        "all_detection_consistent": all(
            bool(row.get("detection_consistent")) for row in rows
        ),
    }


def _paper_table(
    score_report: Mapping[str, Any],
    frontier_table: Mapping[str, Any],
    fingerprint_report: Mapping[str, Any],
) -> dict[str, Any]:
    objectives = dict(score_report.get("objective_values", {}) or {})
    rows = list(frontier_table.get("rows", []) or [])
    return {
        "table_id": "table_2_1b_adversarial",
        "rows": [
            {
                "run_label": "packaged_runtime_adversarial_latest",
                "target_system": "adversarial_joint_system_mempool_twin",
                "attack_classes": len(
                    set(
                        row.get("attack_class")
                        for row in rows
                        if isinstance(row, Mapping)
                    )
                ),
                "frontier_rows": len(rows),
                "fingerprint_classes": len(
                    fingerprint_report.get("attack_classes", []) or []
                ),
                "J_fit": float(objectives.get("J_fit", math.inf)),
                "J_stab": float(objectives.get("J_stab", math.inf)),
                "J_cost": float(objectives.get("J_cost", math.inf)),
                "guardrails_satisfied": bool(
                    score_report.get("constraints_satisfied", False)
                ),
            }
        ],
    }


def _acceptance_checklist(
    *,
    runtime_payload: Mapping[str, Any],
    score_report: Mapping[str, Any],
    architecture: Mapping[str, Any],
    selected_skills: Mapping[str, Any],
    frontier_table: Mapping[str, Any],
    fingerprint_report: Mapping[str, Any],
    oracle_report: Mapping[str, Any],
    paper_table: Mapping[str, Any],
) -> dict[str, Any]:
    components = set(dict(architecture.get("components", {}) or {}))
    objective_keys = set(dict(score_report.get("objective_values", {}) or {}))
    attack_classes = set(fingerprint_report.get("attack_classes", []) or [])
    items = [
        (
            "uses_packaged_methodology_runtime",
            runtime_payload.get("status") == "complete",
        ),
        (
            "selected_skills_runtime_discoverable",
            bool(selected_skills.get("skills_are_runtime_discoverable")),
        ),
        ("all_five_attack_classes_present", attack_classes == set(ATTACK_CLASSES)),
        (
            "architecture_has_adversarial_components",
            {"adversary", "attack_channel", "observation", "detection"}.issubset(
                components
            ),
        ),
        (
            "optimizer_visible_adversarial_surface",
            set(PARAMETER_SURFACE).issubset(
                set(dict(architecture.get("parameter_bounds", {}) or {}))
            ),
        ),
        (
            "reports_J_fit_J_stab_J_cost",
            objective_keys == {"J_fit", "J_stab", "J_cost"},
        ),
        ("guardrails_satisfied", bool(score_report.get("constraints_satisfied"))),
        ("emits_attack_frontier", bool(frontier_table.get("rows"))),
        ("emits_fingerprint_report", bool(fingerprint_report.get("rows"))),
        (
            "emits_detection_oracle_report",
            bool(oracle_report.get("rows"))
            and bool(oracle_report.get("all_detection_consistent")),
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
                for name in REQUIRED_ADVERSARIAL_SKILLS
            ),
        ),
    ]
    payload_items = [{"name": name, "passed": bool(passed)} for name, passed in items]
    return {
        "status": "pass" if all(item["passed"] for item in payload_items) else "fail",
        "items": payload_items,
    }


def run_part2_1b_adversarial(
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
    active_proposal_mode = str(proposal_mode or "deterministic").strip().lower()
    if active_proposal_mode not in PROPOSAL_MODES:
        raise ValueError(f"unsupported_proposal_mode:{proposal_mode}")
    active_worker_runtime = worker_runtime
    ephemeral_worker_runtime_root: tempfile.TemporaryDirectory[str] | None = None
    if active_proposal_mode == "codex" and active_worker_runtime is None:
        ephemeral_worker_runtime_root = tempfile.TemporaryDirectory(
            prefix="part2_1b_codex_runtime_"
        )
        active_worker_runtime = _worker_runtime.create_worker_runtime(
            "codex",
            runtime_root=ephemeral_worker_runtime_root.name,
            model=worker_model,
            reasoning_effort=worker_reasoning_effort,
        )

    selected_skills = _skill_discovery_report()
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
        "selected_skill_names": list(REQUIRED_ADVERSARIAL_SKILLS),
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
            "experiment_id": "2.1b_adversarial_joint_system",
            "pipeline_surface": "packaged_methodology_runtime",
            "selected_skill_names": list(REQUIRED_ADVERSARIAL_SKILLS),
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
        bounds = (
            {key: [float(v[0]), float(v[1])] for key, v in PARAMETER_SURFACE.items()}
            if improvement_context_enabled
            else _adapt_bounds_for_feedback(
                base_bounds=PARAMETER_SURFACE, request=request
            )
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
            worker_error: str | None = None
            worker_fallback = False
            if active_proposal_mode == "codex":
                if active_worker_runtime is None:
                    raise RuntimeError("codex_proposal_mode_requires_worker_runtime")
                worker_request = WorkerRequest(
                    worker="codex",
                    task_id=(
                        "part2_1b_adversarial_proposal_"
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
                        "experiment_id": "2.1b_adversarial_joint_system",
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
                        worker_payload, fallback_bounds=bounds, request=request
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
                    architecture = _base_architecture(bounds)
                    architecture["iteration_index"] = int(request.iteration_index)
                    architecture["feedback_consumed"] = bool(
                        request.methodology_prompt_history
                    )
                    architecture["proposal_mode"] = "codex_fallback"
                    architecture["worker_fallback_reason"] = worker_error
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
                architecture = _base_architecture(bounds)
                architecture["iteration_index"] = int(request.iteration_index)
                architecture["feedback_consumed"] = bool(
                    request.methodology_prompt_history
                )
                architecture["proposal_mode"] = "deterministic"
            if improvement_context_enabled and role["role"] == "stealth_cost_focused":
                architecture["parameter_bounds"] = {
                    key: [float(value[0]), float(value[1])]
                    for key, value in PARAMETER_SURFACE.items()
                }
                architecture["parameter_surface_strategy"] = (
                    "global_broad_search_preserved_for_rescue_candidate"
                )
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
                "selected_skill_names": list(REQUIRED_ADVERSARIAL_SKILLS),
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
                    "worker_fallback": worker_fallback,
                    "worker_error": worker_error,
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
                        "candidate_parameter_surface": {
                            "parameter_bounds": dict(
                                architecture.get("parameter_bounds", {}) or {}
                            )
                        },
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
            candidates=tuple(candidates),
            consumed_prompt_history_hash=consumed_hash,
        )

    def stage2_runner(request: Stage2Request) -> MethodologyStage2Result:
        optimization, scenarios = _stage2_for_design(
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
            "scenarios": scenarios,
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
    frontier_table = _attack_frontier_table(best_run["frontier"])
    stability_table = _stability_impact_table(best_candidate)
    fingerprints = _fingerprint_report(best_candidate)
    oracle_report = _detection_oracle_report(best_candidate)
    paper_table = _paper_table(score, frontier_table, fingerprints)
    architecture = dict(
        candidate_architectures.get(best_key) or _base_architecture(PARAMETER_SURFACE)
    )
    architecture.update(
        {
            "target_system": "adversarial_joint_system_mempool_twin",
            "selected_iteration": best_iteration,
            "selected_candidate_index": best_candidate_index,
            "selected_skill_names": list(REQUIRED_ADVERSARIAL_SKILLS),
        }
    )
    calibrated_parameters = {
        "best_configuration": best_config,
        "parameter_bounds": dict(
            architecture.get("parameter_bounds", PARAMETER_SURFACE)
        ),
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
        "experiment_id": "2.1b_adversarial_joint_system",
        "target_system": "adversarial_joint_system_mempool_twin",
        "request_text": request_text,
        "fixture_pack_path": str(fixture_pack),
        "attack_classes": list(ATTACK_CLASSES),
        "selected_skill_names": list(REQUIRED_ADVERSARIAL_SKILLS),
        "explicit_skill_invocations": list(EXPLICIT_SKILL_INVOCATIONS),
        "runtime_metric_keys": list(RUNTIME_METRIC_KEYS),
        "objective_vector": ["J_fit", "J_stab", "J_cost"],
        "improvement_context": improvement_context,
        "candidate_roles": candidate_roles,
    }
    run_manifest = {
        "experiment_id": "2.1b_adversarial_joint_system",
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
        "improvement_context": improvement_context,
        "candidate_roles": [item["role"] for item in candidate_roles],
        "artifacts": iteration_artifacts,
    }
    feedback_trace = {
        "iterations": runtime_payload.get("iterations", []),
        "outer_loop_interpretation": "outer iterations revise the LLM-authored adversarial joint architecture; inner NSGA-II calibrates attack/defense parameters for a fixed design",
    }
    checklist = _acceptance_checklist(
        runtime_payload=runtime_payload,
        score_report=score,
        architecture=architecture,
        selected_skills=selected_skills,
        frontier_table=frontier_table,
        fingerprint_report=fingerprints,
        oracle_report=oracle_report,
        paper_table=paper_table,
    )
    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "selected_skills": selected_skills,
        "run_manifest": run_manifest,
        "runtime_result": runtime_payload,
        "resolution_target": RESOLUTION_TARGET,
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
        "attack_frontier_table": frontier_table,
        "stability_impact_table": stability_table,
        "fingerprint_report": fingerprints,
        "detection_oracle_report": oracle_report,
        "paper_table_adversarial": paper_table,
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
        description="Run Part 2.1b adversarial via the packaged methodology runtime."
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument("--fixture-pack-path", default=None)
    parser.add_argument(
        "--proposal-mode", choices=PROPOSAL_MODES, default="deterministic"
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
    parser.add_argument("--improvement-context", action="store_true")
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args(argv)
    manifest = run_part2_1b_adversarial(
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
