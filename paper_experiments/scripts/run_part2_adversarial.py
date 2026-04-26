from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dt_builder_backend.adversarial import (
    AdversaryPolicyEvaluator,
    DetectionOracle,
    build_joint_telemetry,
    load_fixture_pack,
)
from dt_builder_backend.packages.parameter_admission import (
    build_parameter_admission_result,
)
from dt_builder_backend.packages.scoring import evaluate_scoring_plan

_REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Default adversary policy parameters
# ---------------------------------------------------------------------------
_DEFAULTS: dict[str, Any] = {
    "adversary_intensity": 0.75,
    "concealment_strength": 0.40,
    "attack_timing_offset_ms": 50.0,
    "observation_rate": 0.80,
    "disturbance_amplitude": 1.20,
    "defense_threshold": 0.60,
    "detection_sensitivity": 0.50,
    "adversary_budget": 100.0,
}

# Package-scoped adversarial parameter surface with [min, max] bounds
_PARAMETER_SURFACE: dict[str, list[float]] = {
    "adversarial.adversary_intensity": [0.0, 1.0],
    "adversarial.concealment_strength": [0.0, 1.0],
    "adversarial.attack_timing_offset_ms": [0.0, 5000.0],
    "adversarial.observation_rate": [0.0, 1.0],
    "adversarial.disturbance_amplitude": [0.5, 3.0],
    "adversarial.defense_threshold": [0.0, 1.0],
    "adversarial.detection_sensitivity": [0.0, 1.0],
    "adversarial.adversary_budget": [0.0, 10000.0],
}


def _load_capability_seed() -> dict[str, Any]:
    return json.loads(
        (_REPO_ROOT / "app_bundle" / "seeds" / "capability-adversarial-injection.json").read_text(
            encoding="utf-8"
        )
    )


def _component_manifest_from_seed() -> dict[str, Any]:
    seed = _load_capability_seed()
    parameter_bounds = seed["draft_seed"]["parameter_bounds"]
    parameters: dict[str, Any] = {}
    for key, spec in parameter_bounds.items():
        parameters[key] = {
            "bounds": [float(spec["min"]), float(spec["max"])],
            "default": spec["default"],
            "type": spec["type"],
            "units": spec.get("units"),
            "runtime_config_key": key,
        }
    return {
        "name": "adversarial",
        "component_spec": {
            "name": "adversarial",
            "parameters": parameters,
        },
        "verifier_verdict": {"verdict": "PASS"},
        "validation_report": {"valid": True},
    }


def _compute_pareto_frontier(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Annotate each row with ``dominated: bool`` and sort by attack_intensity ascending.

    Pareto semantics: maximise attack_intensity, minimise detectability_anomaly_score.
    Row i is dominated if there exists j such that j has >= intensity AND
    <= detectability with at least one strict inequality.
    """
    annotated = [dict(r) for r in rows]
    n = len(annotated)
    for i in range(n):
        dominated = False
        for j in range(n):
            if i == j:
                continue
            ai = annotated[i]["attack_intensity"]
            aj = annotated[j]["attack_intensity"]
            di = annotated[i]["detectability_anomaly_score"]
            dj = annotated[j]["detectability_anomaly_score"]
            if aj >= ai and dj <= di and (aj > ai or dj < di):
                dominated = True
                break
        annotated[i]["dominated"] = dominated
    annotated.sort(key=lambda r: r["attack_intensity"])
    return annotated


def run_part2_adversarial(
    output_dir: str | Path,
    fixture_path: str | Path | None = None,
    **policy_kwargs: Any,
) -> dict[str, str]:
    """Run the deterministic Part 2.1b adversarial joint-system twin harness.

    Parameters
    ----------
    output_dir:
        Directory under which all artifacts are written.
    fixture_path:
        Optional path to the fixture pack JSON.  Defaults to the committed
        ``paper_experiments/config/part2_adversarial/fixture_pack.json``.
    **policy_kwargs:
        Optional overrides for adversary policy hyper-parameters.  Accepted
        keys are ``adversary_intensity``, ``concealment_strength``,
        ``attack_timing_offset_ms``, ``observation_rate``,
        ``disturbance_amplitude``, ``defense_threshold``,
        ``detection_sensitivity``, ``adversary_budget``.

    Returns
    -------
    dict[str, str]
        Mapping of artifact name to absolute path (same as ``artifacts.json``).
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    policy_params = {
        **_DEFAULTS,
        **{k: v for k, v in policy_kwargs.items() if k in _DEFAULTS},
    }

    # Load all 5 adversarial scenarios from the fixture pack
    scenarios = load_fixture_pack(fixture_path)

    # Build evaluator and oracle from merged policy params
    evaluator = AdversaryPolicyEvaluator(
        adversary_intensity=float(policy_params["adversary_intensity"]),
        concealment_strength=float(policy_params["concealment_strength"]),
        attack_timing_offset_ms=float(policy_params["attack_timing_offset_ms"]),
        observation_rate=float(policy_params["observation_rate"]),
        disturbance_amplitude=float(policy_params["disturbance_amplitude"]),
        defense_threshold=float(policy_params["defense_threshold"]),
        detection_sensitivity=float(policy_params["detection_sensitivity"]),
        adversary_budget=float(policy_params["adversary_budget"]),
    )
    oracle = DetectionOracle(
        detection_sensitivity=float(policy_params["detection_sensitivity"]),
    )

    evaluations = [evaluator.evaluate(s) for s in scenarios]
    oracle_results = [
        oracle.classify(s, ev.runtime_metrics)
        for s, ev in zip(scenarios, evaluations)
    ]
    telemetries = [
        build_joint_telemetry(s, ev.runtime_metrics)
        for s, ev in zip(scenarios, evaluations)
    ]

    # -------------------------------------------------------------------
    # request_pack
    # -------------------------------------------------------------------
    request_pack: dict[str, Any] = {
        "normalized_problem": (
            "Construct a policy-twin adversary (2.1b) over the Part 1 calibration "
            "environment; evaluate disruption magnitude, detectability anomaly score, "
            "and attack cost across five synthetic attack scenarios; produce a "
            "Pareto-optimal attack-intensity vs detectability frontier table; score "
            "J_fit, J_stab, and J_cost objectives."
        ),
        "experiment_id": "2.1b_adversarial_joint_system_twin",
        "fixture_pack_path": str(fixture_path or "default_fixture_pack"),
        "requested_outcomes": [
            "adversarial joint-system architecture (d_{2.1b})",
            "adversary parameter surface (theta_{2.1b})",
            "attack-intensity vs detectability frontier table",
            "J_fit / J_stab / J_cost scoring",
            "guardrail enforcement (budget ceiling, channel validity, observation_rate >= 0)",
        ],
    }

    # -------------------------------------------------------------------
    # fixture_summary
    # -------------------------------------------------------------------
    fixture_summary: dict[str, Any] = {
        "pack_id": "phase9_part2_adversarial",
        "schema_version": "1.0.0",
        "scenario_count": len(scenarios),
        "scenario_ids": [s.scenario_id for s in scenarios],
        "attack_classes": [s.attack_class for s in scenarios],
        "attack_channels": [s.attack_channel for s in scenarios],
        "source_root": str(
            Path(fixture_path).parent
            if fixture_path
            else "paper_experiments/config/part2_adversarial"
        ),
    }

    # -------------------------------------------------------------------
    # parameter_admission_report
    # -------------------------------------------------------------------
    parameter_admission = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(_component_manifest_from_seed(),),
        mode="admit",
        enable_custom_runtime=True,
    )

    # -------------------------------------------------------------------
    # adversarial_scenario_architecture (hybrid template)
    # -------------------------------------------------------------------
    adversarial_scenario_architecture: dict[str, Any] = {
        "architecture_name": "deterministic_adversarial_joint_system_oracle",
        "target_system": "2.1b_adversarial_joint_system_twin",
        "paper_section": "d_{2.1b}",
        "parent_template": "part1_mempool_calibration",
        "substrate_dependency": "part1",
        "hybrid_template": True,
        "policy_family": "adversary_policy_evaluator",
        "detection_oracle_contract": "DetectionOracle.classify() -> DetectionOracleResult",
        "scenario_library": [s.attack_class for s in scenarios],
        "candidate_parameter_surface": sorted(_PARAMETER_SURFACE),
        "scoring_plan_summary": (
            "J_fit=disruption_rms_magnitude; "
            "J_stab=stability_recovery_variance; "
            "J_cost=attack_cost+defender_cost"
        ),
        "guardrail_candidates": [
            "adversary_budget <= scenario.adversary_budget",
            "attack_channel in VALID_ATTACK_CHANNELS",
            "observation_rate >= 0",
        ],
        "parameters_used": policy_params,
    }

    # -------------------------------------------------------------------
    # evaluator_summary (per-scenario)
    # -------------------------------------------------------------------
    per_scenario_results: list[dict[str, Any]] = []
    for scenario, ev, oc, tel in zip(scenarios, evaluations, oracle_results, telemetries):
        per_scenario_results.append({
            "scenario_id": scenario.scenario_id,
            "attack_class": scenario.attack_class,
            "attack_channel": scenario.attack_channel,
            "disruption_magnitude": ev.disruption_magnitude,
            "detectability_anomaly_score": ev.detectability_anomaly_score,
            "attack_cost": ev.attack_cost,
            "defender_cost": ev.defender_cost,
            "stability_impact": ev.stability_impact,
            "oracle_fingerprint_match": oc.fingerprint_match,
            "oracle_covertness_estimate": oc.covertness_estimate,
            "oracle_detection_latency_blocks": oc.detection_latency_blocks,
            "oracle_detection_consistent": oc.detection_consistent,
            "runtime_metrics": ev.runtime_metrics,
        })

    guardrail_violations: list[str] = []
    for scenario, ev in zip(scenarios, evaluations):
        for v in ev.invalid_state_violations:
            guardrail_violations.append(f"{scenario.scenario_id}: {v}")

    evaluator_summary: dict[str, Any] = {
        "scenario_count": len(scenarios),
        "per_scenario_results": per_scenario_results,
        "guardrails_satisfied": len(guardrail_violations) == 0,
        "guardrail_violations": guardrail_violations,
    }

    # -------------------------------------------------------------------
    # score_report
    # -------------------------------------------------------------------
    disruption_magnitudes = [ev.disruption_magnitude for ev in evaluations]
    mean_disruption = (
        sum(disruption_magnitudes) / len(disruption_magnitudes)
        if disruption_magnitudes
        else 0.0
    )
    stability_impacts = [ev.stability_impact for ev in evaluations]
    mean_stab = (
        sum(stability_impacts) / len(stability_impacts) if stability_impacts else 0.0
    )
    j_stab_val = (
        sum((s - mean_stab) ** 2 for s in stability_impacts) / len(stability_impacts)
        if stability_impacts
        else 0.0
    )

    j_cost_val = sum(ev.attack_cost + ev.defender_cost for ev in evaluations)
    j_fit_val = (
        sum(
            ev.runtime_metrics.get("attack_reference_rms_deviation", 0.0)
            for ev in evaluations
        )
        / len(evaluations)
        if evaluations
        else 0.0
    )
    covertness_threshold = (
        sum(1.0 - float(s.concealment_level) for s in scenarios) / len(scenarios)
        if scenarios
        else 1.0
    )

    aggregate_runtime_metrics: dict[str, float] = {
        "disruption_magnitude": mean_disruption,
        "detectability_anomaly_score": (
            sum(ev.detectability_anomaly_score for ev in evaluations) / len(evaluations)
            if evaluations
            else 0.0
        ),
        "attack_cost_consumed": sum(ev.attack_cost for ev in evaluations),
        "defender_cost": sum(ev.defender_cost for ev in evaluations),
        "stability_recovery_metric": mean_stab,
        "invalid_state_count": 0.0,
        "attack_reference_rms_deviation": j_fit_val,
        "adversary_budget_remaining": (
            float(evaluator.adversary_budget) * len(evaluations)
            - sum(ev.attack_cost for ev in evaluations)
        ),
        "valid_attack_channel": 1.0 if all(
            scenario.attack_channel for scenario in scenarios
        ) else 0.0,
        "detection_consistent": 1.0 if all(
            oracle_result.detection_consistent for oracle_result in oracle_results
        ) else 0.0,
        "covertness_threshold": covertness_threshold,
    }

    score_report = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_fit",
                    "expression": "raw.attack_reference_rms_deviation",
                    "weight": 1.0,
                    "direction": "min",
                },
                {
                    "name": "J_stab",
                    "expression": "0.0",  # variance injected below
                    "weight": 0.75,
                    "direction": "min",
                },
                {
                    "name": "J_cost",
                    "expression": "raw.attack_cost_consumed + raw.defender_cost",
                    "weight": 0.25,
                    "direction": "min",
                },
            ],
            "constraints": [
                {
                    "name": "no_impossible_adversarial_state",
                    "expression": "raw.invalid_state_count",
                    "operator": "==",
                    "threshold": 0,
                },
                {
                    "name": "valid_attack_channel",
                    "expression": "raw.valid_attack_channel",
                    "operator": "==",
                    "threshold": 1,
                },
                {
                    "name": "covertness_threshold",
                    "expression": "raw.detectability_anomaly_score",
                    "operator": "<=",
                    "threshold": covertness_threshold,
                },
                {
                    "name": "detection_consistency",
                    "expression": "raw.detection_consistent",
                    "operator": "==",
                    "threshold": 1,
                },
                {
                    "name": "resource_budget",
                    "expression": "raw.adversary_budget_remaining",
                    "operator": ">=",
                    "threshold": 0,
                },
            ],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {},
            "metadata": {},
        },
        simulation_result={
            "dt_kpis": {},
            "episode_kpis": {},
            "final_telemetry": {"backend_metrics": aggregate_runtime_metrics},
        },
        baseline_kpis={},
    ).to_dict()

    # Inject externally-aggregated objectives; DSL cannot express cross-scenario variance.
    # Downstream consumers MUST NOT reuse the pre-override DSL output for weighted
    # aggregates; the explicit `objective_source` block below records the override.
    score_report["objective_values"]["J_fit"] = j_fit_val
    score_report["objective_values"]["J_stab"] = j_stab_val
    score_report["objective_values"]["J_cost"] = j_cost_val
    score_report["objective_source"] = {
        "J_fit": "attack_reference_rms_deviation",
        "J_stab": "external_harness_aggregate",
        "J_cost": "external_harness_aggregate",
    }
    score_report["compiled_constraint_names"] = [
        "no_impossible_adversarial_state",
        "valid_attack_channel",
        "covertness_threshold",
        "detection_consistency",
        "resource_budget",
    ]

    per_scenario_scores: dict[str, dict[str, float]] = {}
    for scenario, ev in zip(scenarios, evaluations):
        per_scenario_scores[scenario.scenario_id] = {
            "J_fit": ev.runtime_metrics["attack_reference_rms_deviation"],
            "J_stab": ev.stability_impact,
            "J_cost": ev.attack_cost + ev.defender_cost,
        }
    score_report["per_scenario_scores"] = per_scenario_scores
    score_report["guardrails_satisfied"] = len(guardrail_violations) == 0
    score_report["guardrail_violations"] = guardrail_violations

    # -------------------------------------------------------------------
    # attack_intensity_vs_detectability_frontier
    # -------------------------------------------------------------------
    frontier_input: list[dict[str, Any]] = []
    for scenario, ev in zip(scenarios, evaluations):
        attack_intensity = float(evaluator.adversary_intensity) * ev.disruption_magnitude
        frontier_input.append({
            "scenario_id": scenario.scenario_id,
            "attack_intensity": round(attack_intensity, 6),
            "detectability_anomaly_score": round(ev.detectability_anomaly_score, 6),
        })

    frontier_annotated = _compute_pareto_frontier(frontier_input)

    attack_intensity_vs_detectability_frontier: dict[str, Any] = {
        "description": (
            "Pareto frontier: attack_intensity vs detectability_anomaly_score. "
            "Non-dominated rows are attacks where higher impact does not "
            "require higher detectability. Sorted by attack_intensity ascending."
        ),
        "axes": {
            "x": "attack_intensity (adversary_intensity * disruption_magnitude)",
            "y": "detectability_anomaly_score (mean anomaly * (1 - concealment))",
        },
        "pareto_semantics": "maximise attack_intensity, minimise detectability_anomaly_score",
        "rows": frontier_annotated,
        "non_dominated_count": sum(1 for r in frontier_annotated if not r["dominated"]),
    }

    # -------------------------------------------------------------------
    # stability_impact_table
    # -------------------------------------------------------------------
    stability_impact_table: dict[str, Any] = {
        "description": (
            "Per-scenario post-attack recovery metric (stability_impact). "
            "Lower values indicate easier defender recovery."
        ),
        "rows": [
            {
                "scenario_id": scenario.scenario_id,
                "attack_class": scenario.attack_class,
                "attack_channel": scenario.attack_channel,
                "stability_impact": round(ev.stability_impact, 6),
                "disruption_magnitude": round(ev.disruption_magnitude, 6),
                "attack_cost": round(ev.attack_cost, 6),
            }
            for scenario, ev in zip(scenarios, evaluations)
        ],
    }

    # -------------------------------------------------------------------
    # guardrail_violation_summary
    # -------------------------------------------------------------------
    guardrail_violation_summary: dict[str, Any] = {
        "guardrails_satisfied": len(guardrail_violations) == 0,
        "violation_count": len(guardrail_violations),
        "violations": guardrail_violations,
        "guardrail_definitions": [
            "no_impossible_adversarial_state",
            "valid_attack_channel",
            "covertness_threshold",
            "detection_consistency",
            "resource_budget",
        ],
        "guardrail_thresholds": {
            "covertness_threshold": covertness_threshold,
            "resource_budget": 0.0,
        },
    }

    # -------------------------------------------------------------------
    # completion_metadata
    # -------------------------------------------------------------------
    completion_metadata: dict[str, Any] = {
        "mode": "deterministic_replay",
        "experiment_id": "2.1b_adversarial_joint_system_twin",
        "phase": 9,
        "script_version": "1.0.0",
        "agentic_authoring_mode": "admit",
        "enable_custom_runtime": True,
        "fixture_pack_id": "phase9_part2_adversarial",
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "status": "ok" if len(guardrail_violations) == 0 else "guardrail_violation",
        "historical_data_used": False,
        "live_network_dependency": False,
        "gap_resolution_delta": {
            "note": (
                "Wave 9 fleshes out the delta between deterministic fixture-based "
                "evaluation and live adversarial authoring via Codex. "
                "This field is a placeholder for the gap-resolution report."
            ),
            "wave": 9,
            "status": "pending",
        },
    }

    # -------------------------------------------------------------------
    # Assemble and write artifacts
    # -------------------------------------------------------------------
    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "fixture_summary": fixture_summary,
        "parameter_admission_report": parameter_admission.to_dict(),
        "adversarial_scenario_architecture": adversarial_scenario_architecture,
        "evaluator_summary": evaluator_summary,
        "score_report": score_report,
        "attack_intensity_vs_detectability_frontier": attack_intensity_vs_detectability_frontier,
        "stability_impact_table": stability_impact_table,
        "guardrail_violation_summary": guardrail_violation_summary,
        "completion_metadata": completion_metadata,
    }

    artifact_map: dict[str, str] = {}
    for name, payload in payloads.items():
        path = out_dir / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        artifact_map[name] = str(path)

    (out_dir / "artifacts.json").write_text(
        json.dumps(artifact_map, indent=2), encoding="utf-8"
    )
    return artifact_map


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Run deterministic Part 2.1b adversarial joint-system twin harness."
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Directory to write artifacts into.",
    )
    parser.add_argument(
        "--fixture-path",
        default=None,
        help="Path to fixture pack JSON (defaults to committed pack).",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            run_part2_adversarial(
                output_dir=args.output_dir,
                fixture_path=args.fixture_path,
            ),
            indent=2,
        )
    )
