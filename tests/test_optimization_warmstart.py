from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import dt_builder_backend.optimization.mixed_nsga2 as nsga2
import dt_builder_research.cli as cli_module
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.packages.compiler import (
    build_score_report,
    compile_skeleton_package,
)
from dt_builder_research.cli import _run_build, _run_inspect, create_parser
from dt_builder_research.contracts import RunManifest
from dt_builder_research.run_ledger import RunLedger, utc_now_iso

from tests.conftest import make_minimal_skeleton_package


def _deterministic_candidate_evaluator(
    config,
    *,
    skeleton,
    baseline_kpis,
    requirements,
    objective_weights,
    directions,
    architecture_candidate_id="default",
    package_scoped_runtime=False,
    compiled_custom_components=None,
):
    latency = float(config["network"]["latency_ms"])
    return {
        "configuration": dict(config),
        "score": latency,
        "constraints_satisfied": True,
        "violations": [],
        "constraint_ratio": 1.0,
        "objectives": {
            "blocksim_fit_error": latency,
            "throughput_score": latency,
        },
        "architecture_candidate_id": architecture_candidate_id,
    }


def _warm_start_skeleton() -> SkeletonContract:
    return SkeletonContract(
        skeleton_id="warm-start-skeleton",
        chain_profile="bitcoin",
        enabled_modules=[
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        parameter_bounds={"network.latency_ms": (10.0, 30.0)},
        objectives={"blocksim_fit_error": 1.0},
    )


def test_run_mixed_nsga2_reuses_previous_frontier_when_warm_start_enabled() -> None:
    skeleton = _warm_start_skeleton()
    requirements = {
        "population_size": 6,
        "max_generations": 1,
        "pareto_size": 6,
        "warm_start_fraction": 0.5,
        "warm_start_state": {},
        "compiled_scoring_plan": {
            "objective_weights": {
                "blocksim_fit_error": 1.0,
                "throughput_score": 1.0,
            },
            "objective_directions": {
                "blocksim_fit_error": "min",
                "throughput_score": "max",
            },
            "primary_progress_metric": "blocksim_fit_error",
        },
        "_candidate_evaluator": _deterministic_candidate_evaluator,
    }

    first = nsga2.run_mixed_nsga2(skeleton, requirements=requirements, seed=17)
    second = nsga2.run_mixed_nsga2(skeleton, requirements=requirements, seed=17)

    param_keys, ranges = nsga2._bounds_from_mapping(skeleton.parameter_bounds)
    expected_seeded = [
        nsga2._genome_from_candidate(
            candidate,
            param_keys=param_keys,
            ranges=ranges,
            discrete_choices=(),
        )
        for candidate in first["pareto_frontier"][:3]
    ]
    observed_seeded = [
        (candidate["_continuous_vector"], candidate["_categorical_indices"])
        for candidate in second["all_candidates"][:3]
    ]

    assert second["summary"]["warm_start"]["fraction"] == 0.5
    assert second["summary"]["warm_start"]["requested_seed_count"] == 3
    assert second["summary"]["warm_start"]["applied_seed_count"] == 3
    assert second["summary"]["warm_start"]["source"] == "previous_frontier"
    assert observed_seeded == expected_seeded


def test_warm_start_fraction_zero_matches_cold_start() -> None:
    skeleton = _warm_start_skeleton()
    cold = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={
            "population_size": 6,
            "max_generations": 1,
            "pareto_size": 6,
            "warm_start_state": {},
            "compiled_scoring_plan": {
                "objective_weights": {
                    "blocksim_fit_error": 1.0,
                    "throughput_score": 1.0,
                },
                "objective_directions": {
                    "blocksim_fit_error": "min",
                    "throughput_score": "max",
                },
                "primary_progress_metric": "blocksim_fit_error",
            },
            "_candidate_evaluator": _deterministic_candidate_evaluator,
        },
        seed=23,
    )
    disabled = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={
            "population_size": 6,
            "max_generations": 1,
            "pareto_size": 6,
            "warm_start_fraction": 0.0,
            "warm_start_state": {},
            "compiled_scoring_plan": {
                "objective_weights": {
                    "blocksim_fit_error": 1.0,
                    "throughput_score": 1.0,
                },
                "objective_directions": {
                    "blocksim_fit_error": "min",
                    "throughput_score": "max",
                },
                "primary_progress_metric": "blocksim_fit_error",
            },
            "_candidate_evaluator": _deterministic_candidate_evaluator,
        },
        seed=23,
    )

    assert cold["best_candidate"]["score"] == disabled["best_candidate"]["score"]
    assert [
        (item["_continuous_vector"], item["_categorical_indices"])
        for item in cold["all_candidates"]
    ] == [
        (item["_continuous_vector"], item["_categorical_indices"])
        for item in disabled["all_candidates"]
    ]


def test_warm_start_reporting_surfaces_include_score_report_and_inspect_output(
    tmp_path: Path,
    capsys,
) -> None:
    compiled = compile_skeleton_package(
        make_minimal_skeleton_package()
    ).compiled_package
    best_record = SimpleNamespace(
        best_objectives={"blocksim_fit_error": 12.5},
        constraints_satisfied=True,
        artifacts={
            "optimization_output": {
                "optimization_result": {
                    "summary": {
                        "warm_start": {
                            "fraction": 0.5,
                            "requested_seed_count": 3,
                            "applied_seed_count": 3,
                            "source": "previous_frontier",
                        }
                    }
                },
                "score_evaluation": {
                    "acceptance_passed": True,
                    "acceptance_details": {"all_of": [], "any_of": []},
                    "derived_metrics": {},
                    "constraint_ratio": 1.0,
                },
            }
        },
    )
    report = build_score_report(
        compiled_package=compiled,
        best_record=best_record,
        summary={"best_iteration_index": 1},
    )

    assert report["warm_start"]["applied_seed_count"] == 3

    ledger = RunLedger(tmp_path / "run")
    ledger.init_manifest(
        RunManifest(
            run_id="run-1",
            run_dir=str(ledger.run_dir),
            created_at_utc=utc_now_iso(),
            status="completed",
            model="gpt-5.4",
            enable_custom_runtime=False,
            seed=0,
            candidate_budget=1,
            stage2_max_iterations=1,
            repair_attempts=0,
            request_text="Design a Bitcoin twin",
        )
    )
    ledger.record_warm_start(report["warm_start"])
    ledger.save_deliverables_manifest(
        {"score_report": "deliverables/score_report.json"}
    )

    args = create_parser().parse_args(["inspect-run", str(ledger.run_dir)])
    assert _run_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["warm_start"]["applied_seed_count"] == 3
    assert payload["warm_start"]["source"] == "previous_frontier"


def test_run_build_exports_warm_start_fraction_to_environment(monkeypatch) -> None:
    observed: dict[str, str | None] = {}

    class _DummyResult:
        def to_dict(self) -> dict[str, object]:
            return {"status": "ok"}

    def _fake_run_build(**kwargs):
        observed["warm_start_fraction"] = os.environ.get(
            "DT_BUILDER_WARM_START_FRACTION"
        )
        return _DummyResult()

    monkeypatch.setattr(cli_module, "run_build", _fake_run_build)
    monkeypatch.delenv("DT_BUILDER_WARM_START_FRACTION", raising=False)

    args = create_parser().parse_args(
        [
            "build",
            "--request",
            "Design a twin",
            "--warm-start-fraction",
            "0.25",
        ]
    )

    assert _run_build(args) == 0
    assert observed["warm_start_fraction"] == "0.25"
    assert "DT_BUILDER_WARM_START_FRACTION" not in os.environ


def test_save_deliverables_manifest_promotes_warm_start_metadata(
    tmp_path: Path,
) -> None:
    ledger = RunLedger(tmp_path / "run")
    ledger.init_manifest(
        RunManifest(
            run_id="run-1",
            run_dir=str(ledger.run_dir),
            created_at_utc=utc_now_iso(),
            status="completed",
            model="gpt-5.4",
            enable_custom_runtime=False,
            seed=0,
            candidate_budget=1,
            stage2_max_iterations=1,
            repair_attempts=0,
            request_text="Design a Bitcoin twin",
        )
    )
    score_report_path = ledger.deliverables_dir / "score_report.json"
    score_report_path.write_text(
        json.dumps(
            {
                "warm_start": {
                    "fraction": 0.5,
                    "requested_seed_count": 3,
                    "applied_seed_count": 3,
                    "source": "previous_frontier",
                }
            }
        ),
        encoding="utf-8",
    )

    ledger.save_deliverables_manifest({"score_report": str(score_report_path)})

    payload = json.loads(ledger.run_manifest_path.read_text(encoding="utf-8"))
    assert payload["metadata"]["warm_start"]["applied_seed_count"] == 3
