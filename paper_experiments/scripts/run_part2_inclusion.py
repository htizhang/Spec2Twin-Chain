from __future__ import annotations

# ruff: noqa: E402 - script mode must add repo src/ before backend imports.

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from dt_builder_backend.inclusion import (
    FeeCurveScorer,
    SenderPolicyEvaluator,
    load_fixture_pack,
)
from dt_builder_backend.methodology.parameter_surface import (
    ObjectiveParameterSurfaceRequest,
    discover_parameter_surface,
)
from dt_builder_backend.packages.parameter_admission import (
    build_parameter_admission_result,
)
from dt_builder_backend.packages.scoring import evaluate_scoring_plan


# Default policy parameter surface (from capability-inclusion-policy.json defaults)
_PARAMETER_SURFACE: dict[str, list[float]] = {
    "inclusion_base_fee_multiplier": [1.0, 10.0],
    "inclusion_urgency_threshold": [0.0, 1.0],
    "inclusion_retry_interval_ms": [1000.0, 60000.0],
    "inclusion_replacement_bump_pct": [10.0, 100.0],
    "inclusion_target_horizon_blocks": [1.0, 32.0],
    "inclusion_fee_cap_eth": [0.001, 1.0],
}

# Default policy hyper-parameter values (from capability seed defaults)
_DEFAULTS: dict[str, Any] = {
    "base_fee_multiplier": 2.0,
    "urgency_threshold": 0.5,
    "retry_interval_ms": 12000,
    "replacement_bump_pct": 15.0,
    "target_horizon_blocks": 6,
    "fee_cap_gwei": 50_000_000.0,  # 0.05 ETH in gwei
}


def _load_capability_seed() -> dict[str, Any]:
    return json.loads(
        (
            _REPO_ROOT / "app_bundle" / "seeds" / "capability-inclusion-policy.json"
        ).read_text(encoding="utf-8")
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
        "name": "inclusion_policy",
        "component_spec": {
            "name": "inclusion_policy",
            "parameters": parameters,
        },
        "verifier_verdict": {"verdict": "PASS"},
        "validation_report": {"valid": True},
    }


def _parameter_surface_discovery_report() -> dict[str, Any]:
    return discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            request_text=(
                "Optimize sender-side inclusion policy with fee bidding, replacement "
                "strategy, urgency tiers, target-horizon inclusion probability, "
                "replacement validity, and fee cost guardrails."
            ),
            enabled_capabilities=("inclusion_policy",),
            enabled_modules=("mempool", "network", "execution"),
            scoring_intent={
                "objectives": [
                    {"name": "J_fit", "metric": "inclusion_prob_final"},
                    {"name": "J_stab", "metric": "replacement_invalid_count"},
                    {"name": "J_cost", "metric": "fee_paid_gwei"},
                ],
                "primary_progress_metric": "inclusion_prob_final",
            },
            guardrails=(
                "target_horizon_blocks",
                "replacement_invalid_count",
                "fee_cap",
            ),
            component_manifests=(_component_manifest_from_seed(),),
            capability_seed_payloads=(_load_capability_seed(),),
            discovery_mode="audit",
        )
    ).to_dict()


def run_part2_inclusion(
    output_dir: str | Path,
    fixture_path: str | Path | None = None,
    **policy_kwargs: Any,
) -> dict[str, str]:
    """Run the deterministic Part 2.2b inclusion policy smoke harness.

    Parameters
    ----------
    output_dir:
        Directory under which all artifacts are written.
    fixture_path:
        Optional path to the fixture pack JSON.  Defaults to the committed
        ``paper_experiments/config/part2_inclusion/fixture_pack.json``.
    **policy_kwargs:
        Optional overrides for policy hyper-parameters.  Accepted keys are
        ``base_fee_multiplier``, ``urgency_threshold``, ``retry_interval_ms``,
        ``replacement_bump_pct``, ``target_horizon_blocks``, ``fee_cap_gwei``.

    Returns
    -------
    dict[str, str]
        Mapping of artifact name to absolute path (same as ``artifacts.json``).
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Merge defaults with any caller overrides
    policy_params = {
        **_DEFAULTS,
        **{k: v for k, v in policy_kwargs.items() if k in _DEFAULTS},
    }

    # Load fixture pack
    scenarios = load_fixture_pack(fixture_path)

    # Build evaluator from merged policy params
    evaluator = SenderPolicyEvaluator(
        base_fee_multiplier=float(policy_params["base_fee_multiplier"]),
        urgency_threshold=float(policy_params["urgency_threshold"]),
        retry_interval_ms=int(policy_params["retry_interval_ms"]),
        replacement_bump_pct=float(policy_params["replacement_bump_pct"]),
        target_horizon_blocks=int(policy_params["target_horizon_blocks"]),
        fee_cap_gwei=float(policy_params["fee_cap_gwei"]),
    )

    # Evaluate all scenarios
    evaluations = [evaluator.evaluate(s) for s in scenarios]

    # --- request_pack ---
    request_pack: dict[str, Any] = {
        "normalized_problem": (
            "Construct a sender-side fee-and-timing policy twin (2.2b) over the calibrated "
            "mempool substrate; calibrate the inclusion-probability curve against deterministic "
            "synthetic fixtures; score fit, regime-stability, and computational cost."
        ),
        "experiment_id": "2.2b_inclusion_policy_twin",
        "fixture_pack_path": str(fixture_path or "default_fixture_pack"),
        "requested_outcomes": [
            "sender-policy architecture (d_{2.2b})",
            "optimizer-visible inclusion parameter surface (theta_{2.2b})",
            "fee-vs-inclusion curve table",
            "J_fit / J_stab / J_cost scoring",
            "guardrail enforcement (fee cap, N-block floor, replacement validity)",
        ],
    }

    # --- fixture_summary ---
    fixture_summary: dict[str, Any] = {
        "pack_id": "phase8_part2_inclusion",
        "schema_version": "1.0.0",
        "scenario_count": len(scenarios),
        "scenario_ids": [s.scenario_id for s in scenarios],
        "scenario_classes": [s.scenario_class for s in scenarios],
        "time_horizons": [s.time_horizon_blocks for s in scenarios],
        "source_root": str(
            Path(fixture_path).parent
            if fixture_path
            else "paper_experiments/config/part2_inclusion"
        ),
    }

    # --- parameter_admission_report ---
    parameter_admission = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(_component_manifest_from_seed(),),
        mode="admit",
        enable_custom_runtime=True,
    )
    parameter_surface_discovery = _parameter_surface_discovery_report()

    # --- component_contract_report ---
    component_contract_report: dict[str, Any] = {
        "runtime_node": "inclusion",
        "built_in_evaluator": True,
        "policy_family": "sender_policy_evaluator",
        "required_runtime_keys": [
            "base_fee_gwei_trace",
            "mempool_pressure_trace",
            "reference_inclusion_curve",
        ],
        "provided_runtime_keys": [
            "inclusion_prob_final",
            "inclusion_prob_at_horizon",
            "fee_paid_gwei",
            "overpayment_gwei",
            "replacement_attempts",
            "replacement_invalid_count",
            "target_horizon_blocks",
            "inclusion_reference_ks_distance",
        ],
        "consumed_parameter_keys": sorted(_PARAMETER_SURFACE),
    }

    # --- sender_policy_architecture ---
    sender_policy_architecture: dict[str, Any] = {
        "architecture_name": "deterministic_sender_inclusion_policy_oracle",
        "target_system": "2.2b_sender_policy_twin",
        "paper_section": "d_{2.2b}",
        "parent_template": "part1_mempool_calibration",
        "substrate_dependency": "part1",
        "policy": "static_fee_multiplier_with_replacement",
        "fee_bidding_strategy": "base_fee_multiplier_scaled",
        "replacement_strategy": "urgency_triggered_bump",
        "urgency_tier_architecture": "threshold_based",
        "congestion_awareness": True,
        "candidate_parameter_surface": sorted(_PARAMETER_SURFACE),
        "scoring_plan_summary": "J_fit=inclusion_curve_ks; J_stab=regime_variance; J_cost=fee_paid+overpayment+sweep",
        "guardrail_candidates": [
            "min_inclusion_prob_over_N >= 0.9",
            "fee_paid_gwei <= fee_cap",
            "replacement_invalid_count == 0",
            "target_horizon_blocks >= 1",
        ],
        "parameters_used": policy_params,
    }

    # --- optimizer_summary (per-scenario evaluation) ---
    per_scenario: list[dict[str, Any]] = []
    for scenario, ev in zip(scenarios, evaluations):
        per_scenario.append(
            {
                "scenario_id": scenario.scenario_id,
                "scenario_class": scenario.scenario_class,
                "time_horizon_blocks": scenario.time_horizon_blocks,
                "inclusion_probability_over_n_blocks": ev.inclusion_probability_over_n_blocks,
                "total_fee_paid_gwei": ev.total_fee_paid_gwei,
                "overpayment_gwei": ev.overpayment_gwei,
                "invalid_replacement_count": ev.invalid_replacement_count,
                "target_horizon_satisfied": ev.target_horizon_satisfied,
                "runtime_metrics": ev.runtime_metrics,
            }
        )

    guardrail_violations: list[str] = []
    for scenario, ev in zip(scenarios, evaluations):
        if ev.invalid_replacement_count > 0:
            guardrail_violations.append(
                f"{scenario.scenario_id}: invalid_replacement_count={ev.invalid_replacement_count}"
            )
        if not ev.target_horizon_satisfied:
            guardrail_violations.append(
                f"{scenario.scenario_id}: target_horizon_not_satisfied"
            )

    guardrails_satisfied = len(guardrail_violations) == 0

    optimizer_summary: dict[str, Any] = {
        "scenario_count": len(scenarios),
        "per_scenario_results": per_scenario,
        "guardrails_satisfied": guardrails_satisfied,
        "guardrail_violations": guardrail_violations,
    }

    # --- score_report (aggregate across scenarios) ---
    # Fee-curve scorer: score achieved vs reference for each scenario
    scorer = FeeCurveScorer()
    ks_distances: list[float] = []
    for scenario, ev in zip(scenarios, evaluations):
        ref_curve = [
            {
                "fee_gwei": float(p.fee_gwei),
                "inclusion_probability": float(p.inclusion_probability),
            }
            for p in scenario.reference_inclusion_curve
        ]
        initial_fee = (
            float(scenario.base_fee_gwei_trace[0]) * evaluator.base_fee_multiplier
        )
        achieved_curve = [
            {
                "fee_gwei": min(initial_fee, float(scenario.fee_budget_cap_gwei)),
                "inclusion_probability": (
                    max(ev.inclusion_probability_over_n_blocks)
                    if ev.inclusion_probability_over_n_blocks
                    else 0.0
                ),
            }
        ]
        ks = scorer.score(achieved_curve, ref_curve)
        ks_distances.append(ks.ks_distance)

    # J_fit: average KS distance across scenarios (lower is better)
    j_fit_val = sum(ks_distances) / len(ks_distances) if ks_distances else 0.0

    # J_stab: variance of final inclusion probability across scenarios
    final_probs = [
        ev.inclusion_probability_over_n_blocks[-1]
        if ev.inclusion_probability_over_n_blocks
        else 0.0
        for ev in evaluations
    ]
    mean_prob = sum(final_probs) / len(final_probs) if final_probs else 0.0
    j_stab_val = (
        sum((p - mean_prob) ** 2 for p in final_probs) / len(final_probs)
        if final_probs
        else 0.0
    )

    # J_cost: total fee paid + overpayment across all scenarios
    j_cost_val = sum(ev.total_fee_paid_gwei + ev.overpayment_gwei for ev in evaluations)

    # Aggregate runtime metrics for the scoring DSL
    aggregate_runtime_metrics: dict[str, float] = {
        "inclusion_prob_final": sum(
            ev.runtime_metrics.get("inclusion_prob_final", 0.0) for ev in evaluations
        )
        / len(evaluations)
        if evaluations
        else 0.0,
        "inclusion_prob_at_horizon": sum(
            ev.runtime_metrics.get("inclusion_prob_at_horizon", 0.0)
            for ev in evaluations
        )
        / len(evaluations)
        if evaluations
        else 0.0,
        "fee_paid_gwei": sum(ev.total_fee_paid_gwei for ev in evaluations),
        "overpayment_gwei": sum(ev.overpayment_gwei for ev in evaluations),
        "replacement_attempts": sum(
            ev.runtime_metrics.get("replacement_attempts", 0.0) for ev in evaluations
        ),
        "replacement_invalid_count": float(
            sum(ev.invalid_replacement_count for ev in evaluations)
        ),
        "target_horizon_blocks": float(evaluator.target_horizon_blocks),
        "inclusion_reference_ks_distance": j_fit_val,
    }

    score_report = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_fit",
                    "expression": "raw.inclusion_reference_ks_distance",
                    "weight": 1.0,
                    "direction": "min",
                },
                {
                    "name": "J_stab",
                    "expression": "0.0",  # variance computed externally; injected below
                    "weight": 0.75,
                    "direction": "min",
                },
                {
                    "name": "J_cost",
                    "expression": "raw.fee_paid_gwei + raw.overpayment_gwei",
                    "weight": 0.25,
                    "direction": "min",
                },
            ],
            "constraints": [
                {
                    "name": "min_inclusion_prob_over_N",
                    "expression": "raw.inclusion_prob_at_horizon",
                    "operator": ">=",
                    "threshold": 0.9,
                },
                {
                    "name": "no_invalid_replacement",
                    "expression": "raw.replacement_invalid_count",
                    "operator": "==",
                    "threshold": 0,
                },
                {
                    "name": "target_horizon_valid",
                    "expression": "raw.target_horizon_blocks",
                    "operator": ">=",
                    "threshold": 1,
                },
                {
                    "name": "fee_cap_gwei",
                    "expression": "raw.fee_paid_gwei",
                    "operator": "<=",
                    "threshold": float(policy_params["fee_cap_gwei"]),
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

    # Inject the externally-computed J_stab and J_cost. The scoring DSL
    # cannot express cross-scenario variance in a single expression, so the
    # DSL placeholder ("0.0" for J_stab, per-scenario sum for J_cost) is
    # overridden here with the harness-aggregated values. Downstream consumers
    # MUST NOT reuse the pre-override DSL output for weighted aggregates; the
    # explicit `objective_source` block below records the override.
    score_report["objective_values"]["J_stab"] = j_stab_val
    score_report["objective_values"]["J_cost"] = j_cost_val
    score_report["objective_source"] = {
        "J_fit": "dsl",
        "J_stab": "external_harness_aggregate",
        "J_cost": "external_harness_aggregate",
    }
    score_report["compiled_constraint_names"] = [
        item["name"]
        for item in (
            {
                "name": "min_inclusion_prob_over_N",
            },
            {
                "name": "no_invalid_replacement",
            },
            {
                "name": "target_horizon_valid",
            },
            {
                "name": "fee_cap_gwei",
            },
        )
    ]
    # Also surface individual KS distances and guardrail summary
    score_report["per_scenario_ks_distances"] = {
        s.scenario_id: ks for s, ks in zip(scenarios, ks_distances)
    }
    score_report["guardrails_satisfied"] = guardrails_satisfied
    score_report["guardrail_violations"] = guardrail_violations

    # --- completion_metadata ---
    completion_metadata: dict[str, Any] = {
        "mode": "deterministic_replay",
        "experiment_id": "2.2b_inclusion_policy_twin",
        "phase": 8,
        "script_version": "1.0.0",
        "agentic_authoring_mode": "admit",
        "enable_custom_runtime": True,
        "fixture_pack_id": "phase8_part2_inclusion",
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "status": "ok" if guardrails_satisfied else "guardrail_violation",
        "historical_data_used": False,
        "live_network_dependency": False,
    }

    # --- assemble and write artifacts ---
    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "fixture_summary": fixture_summary,
        "parameter_admission_report": parameter_admission.to_dict(),
        "parameter_surface_discovery_report": parameter_surface_discovery,
        "component_contract_report": component_contract_report,
        "sender_policy_architecture": sender_policy_architecture,
        "optimizer_summary": optimizer_summary,
        "score_report": score_report,
        "completion_metadata": completion_metadata,
    }
    artifact_map: dict[str, str] = {}
    for name, payload in payloads.items():
        path = out_dir / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        artifact_map[name] = str(path)

    try:
        from paper_experiments.scripts.extract_part2_inclusion_results import (
            extract_part2_inclusion_results,
        )
    except ModuleNotFoundError:  # pragma: no cover - script execution path
        from extract_part2_inclusion_results import (  # type: ignore
            extract_part2_inclusion_results,
        )

    extraction_summary = extract_part2_inclusion_results(out_dir)
    artifact_map["paper_table_inclusion_curve"] = extraction_summary["paper_table_path"]

    (out_dir / "artifacts.json").write_text(
        json.dumps(artifact_map, indent=2), encoding="utf-8"
    )
    return artifact_map


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Run deterministic Part 2.2b inclusion policy harness."
    )
    parser.add_argument(
        "--output-dir", required=True, help="Directory to write artifacts into."
    )
    parser.add_argument(
        "--fixture-path",
        default=None,
        help="Path to fixture pack JSON (defaults to committed pack).",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            run_part2_inclusion(
                output_dir=args.output_dir,
                fixture_path=args.fixture_path,
            ),
            indent=2,
        )
    )
