from __future__ import annotations

import ast
from pathlib import Path

import dt_builder_backend.optimization.mixed_nsga2 as nsga2
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract


def test_run_mixed_nsga2_selects_best_candidate_from_sequence_input() -> None:
    result = nsga2.run_mixed_nsga2(
        [
            {
                "score": 1.0,
                "constraints_satisfied": True,
                "objectives": {"blocksim_fit_error": 1.0},
            },
            {
                "score": 0.5,
                "constraints_satisfied": True,
                "objectives": {"blocksim_fit_error": 0.5},
            },
        ]
    )

    assert result["best_candidate"]["score"] == 0.5
    assert len(result["pareto_frontier"]) >= 1


def test_run_mixed_nsga2_runs_minimal_skeleton_with_monkeypatched_evaluation(
    monkeypatch,
) -> None:
    skeleton = SkeletonContract(
        skeleton_id="s1",
        chain_profile="bitcoin",
        enabled_modules=["network", "mempool", "consensus", "execution", "state", "telemetry"],
        parameter_bounds={"network.latency_ms": (50.0, 50.0)},
        objectives={"blocksim_fit_error": 1.0},
    )

    monkeypatch.setattr(
        nsga2,
        "evaluate_configuration",
        lambda **kwargs: {
            "dt_kpis": {"blocksim_fit_error": 0.25},
            "blocksim_fit_error": 0.25,
        },
    )

    result = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={"population_size": 2, "max_generations": 1, "pareto_size": 2},
    )

    assert result["best_candidate"] is not None
    assert result["summary"]["optimizer_mode"] == "mixed_variable_nsga2"


def test_mixed_nsga2_uses_extracted_helper_modules() -> None:
    assert nsga2._set_path.__module__ == "dt_builder_backend.optimization._genome"
    assert nsga2._sbx_crossover.__module__ == "dt_builder_backend.optimization._operators"
    assert (
        nsga2._fast_non_dominated_sort.__module__
        == "dt_builder_backend.optimization._selection"
    )
    assert (
        nsga2._simulation_lane.__module__
        == "dt_builder_backend.optimization._evaluation"
    )


def test_mixed_nsga2_source_no_longer_defines_extracted_helper_bodies() -> None:
    module = ast.parse(Path(nsga2.__file__).read_text(encoding="utf-8"))
    forbidden = {
        "_set_path",
        "_get_path",
        "_apply_parameter",
        "_apply_discrete_choice",
        "_base_configuration",
        "_bounds_from_mapping",
        "_vector_from_config",
        "_categorical_indices_from_config",
        "_config_from_mixed_genome",
        "_simulation_lane",
        "_duration_ticks",
        "_sbx_crossover",
        "_polynomial_mutation",
        "_uniform_categorical_crossover",
        "_categorical_mutation",
        "_constraint_penalty",
        "_objective_value",
        "_dominates",
        "_fast_non_dominated_sort",
        "_assign_crowding_distance",
        "_annotate_population",
        "_environmental_selection",
        "_crowded_tournament",
    }
    defined = {
        node.name
        for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    assert forbidden.isdisjoint(defined)
