from __future__ import annotations

# ruff: noqa: E402 - script mode must add repo src/ before backend imports.

import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from dt_builder_backend.congestion import (
    congestion_parameters_from_config,
    evaluate_fixture_pack,
    load_fixture_pack,
    validate_congestion_parameter_bounds,
)
from dt_builder_backend.methodology.parameter_surface import (
    ObjectiveParameterSurfaceRequest,
    discover_parameter_surface,
)
from dt_builder_backend.packages.parameter_admission import (
    build_parameter_admission_result,
)
from dt_builder_backend.packages.scoring import evaluate_scoring_plan


PARAMETER_SURFACE = {
    "congestion_traffic_rate_multiplier": [0.5, 2.0],
    "congestion_queue_threshold": [100.0, 5_000.0],
    "congestion_backpressure_coeff": [0.0, 1.0],
    "congestion_elasticity_exponent": [0.5, 3.0],
    "congestion_latency_sensitivity": [0.1, 5.0],
}
VALIDATED_PARAMETER_SURFACE = validate_congestion_parameter_bounds(PARAMETER_SURFACE)


def _load_capability_seed() -> dict[str, Any]:
    return json.loads(
        (_REPO_ROOT / "app_bundle" / "seeds" / "capability-congestion.json").read_text(
            encoding="utf-8"
        )
    )


def _parameter_surface_discovery_report() -> dict[str, Any]:
    return discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            request_text=(
                "Construct a congestion-regime mempool digital twin, calibrate "
                "peak-load breakdown curves, and score throughput, queue-depth "
                "stability, latency explosion, and computational cost."
            ),
            enabled_capabilities=("congestion",),
            enabled_modules=("mempool", "network", "execution"),
            scoring_intent={
                "objectives": [
                    {"name": "J_fit", "metric": "congestion_breakdown_fit"},
                    {"name": "J_stab", "metric": "congestion_queue_depth_txs"},
                    {"name": "J_cost", "metric": "runtime_seconds"},
                ],
                "primary_progress_metric": "congestion_breakdown_fit",
            },
            guardrails=("throughput_floor", "queue_depth_budget", "latency_budget"),
            raw_requested_bounds=PARAMETER_SURFACE,
            capability_seed_payloads=(_load_capability_seed(),),
            discovery_mode="suggest",
        )
    ).to_dict()


def run_part2_congestion(
    *,
    output_dir: str | Path,
    fixture_pack_path: str | Path | None = None,
    traffic_rate_multiplier: float = 1.0,
    queue_threshold: float = 900.0,
    backpressure_coeff: float = 0.45,
    elasticity_exponent: float = 1.25,
    latency_sensitivity: float = 1.0,
) -> dict[str, str]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pack = load_fixture_pack(fixture_pack_path)
    parameter_config = {
        "congestion_traffic_rate_multiplier": float(traffic_rate_multiplier),
        "congestion_queue_threshold": float(queue_threshold),
        "congestion_backpressure_coeff": float(backpressure_coeff),
        "congestion_elasticity_exponent": float(elasticity_exponent),
        "congestion_latency_sensitivity": float(latency_sensitivity),
    }
    parameters = congestion_parameters_from_config(parameter_config)
    evaluation = evaluate_fixture_pack(pack, parameters=parameters)

    request_text = (
        "Construct a congestion-regime mempool digital twin for 2.1a, "
        "calibrate the breakdown curve against deterministic peak-load fixtures, "
        "and score throughput, stability, and computational cost."
    )
    request_pack = {
        "normalized_problem": request_text,
        "experiment_id": "2.1a_congestion_scaling",
        "fixture_pack_path": str(fixture_pack_path or "default_fixture_pack"),
        "requested_outcomes": [
            "congestion-regime architecture",
            "optimizer-visible congestion parameter surface",
            "breakdown curve table",
            "throughput/stability/cost scoring",
        ],
    }
    fixture_summary = {
        "pack_id": pack.pack_id,
        "schema_version": pack.schema_version,
        "scenario_count": len(pack.fixtures),
        "scenario_ids": [fixture.scenario_id for fixture in pack.fixtures],
        "source_root": str(pack.source_root),
        "reference_source": str(pack.reference_source)
        if pack.reference_source
        else None,
    }
    parameter_admission = build_parameter_admission_result(
        raw_requested_parameter_bounds=PARAMETER_SURFACE,
        canonical_parameter_bounds={
            key: (float(bounds[0]), float(bounds[1]))
            for key, bounds in VALIDATED_PARAMETER_SURFACE.items()
        },
        component_manifests=(),
        mode="admit",
        enable_custom_runtime=True,
    )
    parameter_surface_discovery = _parameter_surface_discovery_report()
    architecture = {
        "architecture_name": "deterministic_congestion_breakdown_oracle",
        "target_system": "2.1a_congestion_regime_mempool_twin",
        "parent_template": "part1_blocksim_calibration",
        "policy": "bounded_backpressure_and_queue_breakdown",
        "parameters": {
            "canonical_config": parameter_config,
            "traffic_rate_multiplier": parameters.traffic_rate_multiplier,
            "queue_threshold_txs": parameters.queue_threshold_txs,
            "backpressure_coeff": parameters.backpressure_coeff,
            "elasticity_exponent": parameters.elasticity_exponent,
            "latency_sensitivity": parameters.latency_sensitivity,
        },
    }
    component_contract_report = {
        "runtime_node": "congestion",
        "built_in_evaluator": True,
        "required_runtime_keys": [
            "mempool_capacity_txs",
            "demand_tps",
            "block_capacity_tps",
        ],
        "provided_runtime_keys": [
            "congestion_throughput_tps",
            "congestion_latency_ms",
            "congestion_queue_depth_txs",
            "congestion_backpressure_signal",
            "congestion_eviction_rate",
            "congestion_breakdown_threshold_tps",
            "congestion_rms_throughput_error",
            "congestion_latency_oscillation_variance",
            "congestion_cost_ms",
            "congestion_diverged",
        ],
        "consumed_parameter_keys": sorted(VALIDATED_PARAMETER_SURFACE),
    }
    optimizer_summary = {
        "scenario_count": evaluation.scenario_count,
        "average_rms_throughput_error": evaluation.average_rms_throughput_error,
        "average_latency_oscillation_variance": (
            evaluation.average_latency_oscillation_variance
        ),
        "min_throughput_tps": evaluation.min_throughput_tps,
        "max_queue_depth_txs": evaluation.max_queue_depth_txs,
        "max_eviction_rate": evaluation.max_eviction_rate,
        "breakdown_threshold_tps": evaluation.min_breakdown_threshold_tps,
        "total_cost_ms": evaluation.total_cost_ms,
        "guardrails_satisfied": evaluation.guardrails_satisfied,
        "guardrail_violations": list(evaluation.guardrail_violations),
    }
    score_report = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_fit",
                    "expression": "raw.congestion_rms_throughput_error",
                    "weight": 1.0,
                    "direction": "min",
                },
                {
                    "name": "J_stab",
                    "expression": "raw.congestion_latency_oscillation_variance + raw.congestion_eviction_rate",
                    "weight": 0.75,
                    "direction": "min",
                },
                {
                    "name": "J_cost",
                    "expression": "raw.congestion_cost_ms",
                    "weight": 0.25,
                    "direction": "min",
                },
            ],
            "constraints": [
                {
                    "name": "throughput_min_above_floor",
                    "expression": "raw.congestion_throughput_tps",
                    "operator": ">=",
                    "threshold": 38.0,
                },
                {
                    "name": "queue_depth_within_budget",
                    "expression": "raw.congestion_queue_depth_txs",
                    "operator": "<=",
                    "threshold": 2_200.0,
                },
                {
                    "name": "no_simulation_divergence",
                    "expression": "raw.congestion_diverged",
                    "operator": "==",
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
            "final_telemetry": {"backend_metrics": evaluation.to_runtime_metrics()},
        },
        baseline_kpis={},
    ).to_dict()
    breakdown_curve_table = {
        "experiment_id": "2.1a_congestion_scaling",
        "scenario_thresholds": [
            {
                "scenario_id": result.scenario_id,
                "breakdown_threshold_tps": result.breakdown_threshold_tps,
            }
            for result in evaluation.scenario_results
        ],
        "rows": evaluation.to_table_rows(),
    }
    completion_metadata = {
        "mode": "deterministic_replay",
        "experiment_id": "2.1a_congestion_scaling",
        "agentic_authoring_mode": "admit",
        "enable_custom_runtime": True,
        "status": "ok" if evaluation.guardrails_satisfied else "guardrail_violation",
        "historical_data_used": False,
    }

    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "fixture_summary": fixture_summary,
        "parameter_admission_report": parameter_admission.to_dict(),
        "parameter_surface_discovery_report": parameter_surface_discovery,
        "component_contract_report": component_contract_report,
        "congestion_architecture": architecture,
        "optimizer_summary": optimizer_summary,
        "score_report": score_report,
        "breakdown_curve_table": breakdown_curve_table,
        "completion_metadata": completion_metadata,
    }
    manifest: dict[str, str] = {}
    for name, payload in payloads.items():
        path = out_dir / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        manifest[name] = str(path)
    (out_dir / "artifacts.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Run deterministic Part 2.1a congestion/scaling harness."
    )
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--fixture-pack-path", default=None)
    args = parser.parse_args()
    print(
        json.dumps(
            run_part2_congestion(
                output_dir=args.output_dir,
                fixture_pack_path=args.fixture_pack_path,
            ),
            indent=2,
        )
    )
