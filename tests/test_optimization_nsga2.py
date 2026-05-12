from __future__ import annotations

import ast
from pathlib import Path
import typing

import dt_builder_backend.optimization.mixed_nsga2 as nsga2
import pytest
from dt_builder_backend.optimization import _selection
from dt_builder_backend.optimization import _evaluation, _genome, _operators
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract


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
        "objectives": {"blocksim_fit_error": latency},
        "architecture_candidate_id": architecture_candidate_id,
    }


def _fit_error_skeleton() -> SkeletonContract:
    return SkeletonContract(
        skeleton_id="fit-stop-s1",
        chain_profile="bitcoin",
        enabled_modules=[
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        parameter_bounds={"network.latency_ms": (1.0, 2.0)},
        objectives={"blocksim_fit_error": 1.0},
    )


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
        enabled_modules=[
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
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


def test_run_mixed_nsga2_does_not_stop_on_absolute_objective_target() -> None:
    calls = 0

    def evaluator(config, **kwargs):
        nonlocal calls
        calls += 1
        return {
            "configuration": dict(config),
            "score": 0.02,
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "objectives": {"blocksim_fit_error": 0.02},
            "score_evaluation": {
                "primary_progress_metric": "blocksim_fit_error",
                "primary_progress_value": 0.02,
                "constraint_ratio": 1.0,
                "acceptance_passed": True,
                "metric_values": {},
            },
        }

    result = nsga2.run_mixed_nsga2(
        _fit_error_skeleton(),
        requirements={
            "population_size": 4,
            "max_generations": 2,
            "optimizer_target_threshold": 0.05,
            "_candidate_evaluator": evaluator,
        },
        seed=3,
    )

    assert result["summary"]["stop_reason"] == "max_generations"
    assert "target_threshold" not in result["summary"]
    assert result["summary"]["generations_completed"] == 2
    assert result["summary"]["evaluation_budget"] == 12
    assert result["total_evaluations"] == 12
    assert calls == 12


def test_run_mixed_nsga2_does_not_treat_stage2_fit_threshold_as_optimizer_target() -> (
    None
):
    calls = 0

    def evaluator(config, **kwargs):
        nonlocal calls
        calls += 1
        return {
            "configuration": dict(config),
            "score": 0.02,
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "objectives": {"blocksim_fit_error": 0.02},
        }

    result = nsga2.run_mixed_nsga2(
        _fit_error_skeleton(),
        requirements={
            "population_size": 4,
            "max_generations": 2,
            "fit_error_threshold": 0.05,
            "_candidate_evaluator": evaluator,
        },
        seed=13,
    )

    assert result["summary"]["stop_reason"] == "max_generations"
    assert "target_threshold" not in result["summary"]
    assert result["summary"]["generations_completed"] == 2
    assert result["summary"]["evaluation_budget"] == 12
    assert result["total_evaluations"] == 12
    assert calls == 12


def test_run_mixed_nsga2_stops_inside_optimizer_when_frontier_plateaus() -> None:
    calls = 0

    def evaluator(config, **kwargs):
        nonlocal calls
        calls += 1
        return {
            "configuration": dict(config),
            "score": 0.5,
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "objectives": {"blocksim_fit_error": 0.5},
        }

    result = nsga2.run_mixed_nsga2(
        _fit_error_skeleton(),
        requirements={
            "population_size": 4,
            "max_generations": 10,
            "optimizer_convergence_patience": 2,
            "optimizer_min_delta": 0.0,
            "_candidate_evaluator": evaluator,
        },
        seed=5,
    )

    assert result["summary"]["stop_reason"] == "plateau"
    assert result["summary"]["generations_completed"] == 2
    assert result["summary"]["evaluation_budget"] == 44
    assert result["total_evaluations"] == 12
    assert calls == 12


def test_run_mixed_nsga2_honors_standard_max_evaluations_stop() -> None:
    calls = 0

    def evaluator(config, **kwargs):
        nonlocal calls
        calls += 1
        return {
            "configuration": dict(config),
            "score": 0.5,
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "objectives": {"blocksim_fit_error": 0.5},
        }

    result = nsga2.run_mixed_nsga2(
        _fit_error_skeleton(),
        requirements={
            "population_size": 4,
            "max_generations": 10,
            "optimizer_max_evaluations": 12,
            "_candidate_evaluator": evaluator,
        },
        seed=8,
    )

    assert result["summary"]["stop_reason"] == "max_evaluations"
    assert result["summary"]["generations_completed"] == 2
    assert result["summary"]["evaluation_budget"] == 12
    assert result["total_evaluations"] == 12
    assert calls == 12


def test_run_mixed_nsga2_treats_max_evaluations_as_hard_initial_budget() -> None:
    calls = 0

    def evaluator(config, **kwargs):
        nonlocal calls
        calls += 1
        return {
            "configuration": dict(config),
            "score": 0.5,
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "objectives": {"blocksim_fit_error": 0.5},
        }

    result = nsga2.run_mixed_nsga2(
        _fit_error_skeleton(),
        requirements={
            "population_size": 4,
            "max_generations": 10,
            "optimizer_max_evaluations": 2,
            "_candidate_evaluator": evaluator,
        },
        seed=8,
    )

    assert result["summary"]["stop_reason"] == "max_evaluations"
    assert result["summary"]["generations_completed"] == 0
    assert result["summary"]["evaluation_budget"] == 2
    assert result["total_evaluations"] == 2
    assert calls == 2


def test_run_mixed_nsga2_applies_max_evaluations_across_architectures() -> None:
    calls = 0

    def evaluator(config, **kwargs):
        nonlocal calls
        calls += 1
        return {
            "configuration": dict(config),
            "score": 0.5,
            "constraints_satisfied": True,
            "violations": [],
            "constraint_ratio": 1.0,
            "objectives": {"blocksim_fit_error": 0.5},
        }

    result = nsga2.run_mixed_nsga2(
        _fit_error_skeleton(),
        requirements={
            "population_size": 4,
            "max_generations": 10,
            "optimizer_max_evaluations": 2,
            "architecture_candidates": [
                {"candidate_id": "arch-a", "parameter_overrides": {"x": 0.1}},
                {"candidate_id": "arch-b", "parameter_overrides": {"x": 0.2}},
            ],
            "_candidate_evaluator": evaluator,
        },
        seed=8,
    )

    assert result["summary"]["stop_reason"] == "max_evaluations"
    assert result["summary"]["evaluation_budget"] == 2
    assert result["summary"]["evaluations_used"] == 2
    assert result["summary"]["discrete_configurations"] == 1
    assert result["total_evaluations"] == 2
    assert calls == 2


class _SerialProcessPool:
    def __init__(self, *, max_workers: int) -> None:
        self.max_workers = max_workers

    def __enter__(self) -> "_SerialProcessPool":
        return self

    def __exit__(self, *_: object) -> bool:
        return False

    def map(self, fn, items):
        return [fn(item) for item in items]


@pytest.mark.phase1_parallel_genomes
def test_evaluate_genomes_parallel_uses_process_pool_and_preserves_input_order(
    monkeypatch,
) -> None:
    captured: dict[str, int] = {}

    class _CapturedPool(_SerialProcessPool):
        def __init__(self, *, max_workers: int) -> None:
            super().__init__(max_workers=max_workers)
            captured["max_workers"] = max_workers

    monkeypatch.setattr(nsga2, "ProcessPoolExecutor", _CapturedPool)
    monkeypatch.setattr(
        nsga2,
        "_evaluate_candidate",
        lambda config, **kwargs: {
            "configuration": dict(config),
            "score": float(config["network"]["latency_ms"]),
            "constraints_satisfied": True,
            "objectives": {
                "blocksim_fit_error": float(config["network"]["latency_ms"])
            },
        },
    )
    skeleton = SkeletonContract(
        skeleton_id="parallel-s1",
        chain_profile="bitcoin",
        enabled_modules=[
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        parameter_bounds={"network.latency_ms": (1.0, 3.0)},
        objectives={"blocksim_fit_error": 1.0},
    )
    param_keys, ranges = nsga2._bounds_from_mapping(skeleton.parameter_bounds)
    results = nsga2._evaluate_genomes(
        [([1.0], []), ([2.0], []), ([3.0], [])],
        base_config=nsga2._base_configuration(skeleton),
        param_keys=param_keys,
        ranges=ranges,
        discrete_choices=(),
        skeleton=skeleton,
        baseline_kpis={},
        requirements={},
        objective_weights={"blocksim_fit_error": 1.0},
        directions={"blocksim_fit_error": "min"},
        architecture_candidate_id="default",
        package_scoped_runtime=False,
        compiled_custom_components=None,
        parallel_genomes=2,
    )

    assert captured["max_workers"] == 2
    assert [item["_continuous_vector"] for item in results] == [[1.0], [2.0], [3.0]]
    assert [item["objectives"]["blocksim_fit_error"] for item in results] == [
        1.0,
        2.0,
        3.0,
    ]


@pytest.mark.phase1_parallel_genomes
def test_run_mixed_nsga2_parallel_genomes_preserves_same_seed_results(
    monkeypatch,
) -> None:
    monkeypatch.setattr(nsga2, "ProcessPoolExecutor", _SerialProcessPool)
    monkeypatch.setattr(
        nsga2,
        "evaluate_configuration",
        lambda **kwargs: {
            "dt_kpis": {"blocksim_fit_error": 0.25},
            "blocksim_fit_error": 0.25,
        },
    )
    skeleton = SkeletonContract(
        skeleton_id="parallel-s2",
        chain_profile="bitcoin",
        enabled_modules=[
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        parameter_bounds={"network.latency_ms": (50.0, 50.0)},
        objectives={"blocksim_fit_error": 1.0},
    )

    serial = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={
            "population_size": 2,
            "max_generations": 1,
            "pareto_size": 2,
            "parallel_genomes": 1,
        },
        seed=7,
    )
    parallel = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={
            "population_size": 2,
            "max_generations": 1,
            "pareto_size": 2,
            "parallel_genomes": 2,
        },
        seed=7,
    )

    assert parallel["summary"]["parallel_genomes"] == 2
    assert (
        serial["best_candidate"]["objectives"]
        == parallel["best_candidate"]["objectives"]
    )
    assert serial["best_candidate"]["score"] == parallel["best_candidate"]["score"]
    assert [item["objectives"] for item in serial["all_candidates"]] == [
        item["objectives"] for item in parallel["all_candidates"]
    ]


@pytest.mark.phase1_parallel_genomes
def test_run_mixed_nsga2_real_parallel_genomes_preserves_same_seed_results() -> None:
    skeleton = SkeletonContract(
        skeleton_id="parallel-real",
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

    serial = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={
            "population_size": 4,
            "max_generations": 2,
            "pareto_size": 4,
            "parallel_genomes": 1,
            "_candidate_evaluator": _deterministic_candidate_evaluator,
        },
        seed=11,
    )
    parallel = nsga2.run_mixed_nsga2(
        skeleton,
        requirements={
            "population_size": 4,
            "max_generations": 2,
            "pareto_size": 4,
            "parallel_genomes": 2,
            "_candidate_evaluator": _deterministic_candidate_evaluator,
        },
        seed=11,
    )

    assert parallel["summary"]["parallel_genomes"] == 2
    assert (
        serial["best_candidate"]["objectives"]
        == parallel["best_candidate"]["objectives"]
    )
    assert serial["best_candidate"]["score"] == parallel["best_candidate"]["score"]
    assert [
        (
            item["objectives"],
            item["_continuous_vector"],
            item["_categorical_indices"],
        )
        for item in serial["all_candidates"]
    ] == [
        (
            item["objectives"],
            item["_continuous_vector"],
            item["_categorical_indices"],
        )
        for item in parallel["all_candidates"]
    ]


def test_mixed_nsga2_uses_extracted_helper_modules() -> None:
    assert nsga2._set_path.__module__ == "dt_builder_backend.optimization._genome"
    assert (
        nsga2._sbx_crossover.__module__ == "dt_builder_backend.optimization._operators"
    )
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


@pytest.mark.parametrize(
    "func",
    (
        _genome._apply_discrete_choice,
        _genome._base_configuration,
        _genome._vector_from_config,
        _genome._categorical_indices_from_config,
        _genome._config_from_mixed_genome,
        _operators._categorical_mutation,
        _evaluation._duration_ticks,
    ),
)
def test_optimization_helper_annotations_resolve(func) -> None:
    typing.get_type_hints(func)


def _reference_fast_non_dominated_sort(population, directions):
    size = len(population)
    if size == 0:
        return []

    dominated = [[] for _ in range(size)]
    domination_count = [0 for _ in range(size)]
    fronts = [[]]

    for i in range(size):
        for j in range(size):
            if i == j:
                continue
            if _selection._dominates(population[i], population[j], directions):
                dominated[i].append(j)
            elif _selection._dominates(population[j], population[i], directions):
                domination_count[i] += 1
        if domination_count[i] == 0:
            fronts[0].append(i)

    current = 0
    while current < len(fronts) and fronts[current]:
        next_front = []
        for idx in fronts[current]:
            for dominated_idx in dominated[idx]:
                domination_count[dominated_idx] -= 1
                if domination_count[dominated_idx] == 0:
                    next_front.append(dominated_idx)
        current += 1
        if next_front:
            fronts.append(next_front)
    return fronts


def test_fast_non_dominated_sort_matches_reference_full_pair_scan() -> None:
    directions = {"latency": "min", "throughput": "max"}
    population = [
        {
            "score": 3.0,
            "constraints_satisfied": True,
            "objectives": {"latency": 10.0, "throughput": 100.0},
        },
        {
            "score": 2.0,
            "constraints_satisfied": True,
            "objectives": {"latency": 10.0, "throughput": 100.0},
        },
        {
            "score": 1.0,
            "constraints_satisfied": True,
            "objectives": {"latency": 8.0, "throughput": 95.0},
        },
        {
            "score": 5.0,
            "constraints_satisfied": False,
            "violations": ["latency", "throughput"],
            "constraint_ratio": 0.4,
            "objectives": {"latency": 5.0, "throughput": 110.0},
        },
        {
            "score": 4.0,
            "constraints_satisfied": False,
            "violations": ["latency"],
            "constraint_ratio": 0.8,
            "objectives": {"latency": 7.0, "throughput": 98.0},
        },
        {
            "score": 0.5,
            "constraints_satisfied": True,
            "objectives": {"latency": 12.0, "throughput": 120.0},
        },
    ]

    expected = _reference_fast_non_dominated_sort(population, directions)

    assert _selection._fast_non_dominated_sort(population, directions) == expected


def test_fast_non_dominated_sort_preserves_expected_fronts_for_mixed_population() -> (
    None
):
    directions = {"error": "min", "cost": "min"}
    population = [
        {
            "score": 0.5,
            "constraints_satisfied": True,
            "objectives": {"error": 1.0, "cost": 10.0},
        },
        {
            "score": 1.0,
            "constraints_satisfied": True,
            "objectives": {"error": 1.0, "cost": 10.0},
        },
        {
            "score": 0.75,
            "constraints_satisfied": True,
            "objectives": {"error": 0.9, "cost": 12.0},
        },
        {
            "score": 2.0,
            "constraints_satisfied": False,
            "violations": ["a", "b"],
            "constraint_ratio": 0.2,
        },
        {
            "score": 1.5,
            "constraints_satisfied": False,
            "violations": ["a"],
            "constraint_ratio": 0.8,
        },
        {
            "score": 0.4,
            "constraints_satisfied": True,
            "objectives": {"error": 1.2, "cost": 9.0},
        },
    ]

    fronts = _selection._fast_non_dominated_sort(population, directions)

    assert fronts == [[0, 1, 2, 5], [4], [3]]


def test_equal_objective_candidates_share_front_but_score_breaks_later_selection() -> (
    None
):
    directions = {"blocksim_fit_error": "min"}
    population = [
        {
            "score": 2.0,
            "constraints_satisfied": True,
            "objectives": {"blocksim_fit_error": 1.0},
        },
        {
            "score": 0.5,
            "constraints_satisfied": True,
            "objectives": {"blocksim_fit_error": 1.0},
        },
    ]

    fronts = _selection._fast_non_dominated_sort(population, directions)

    assert fronts == [[0, 1]]

    selected = _selection._environmental_selection(
        population,
        population_size=1,
        directions=directions,
    )

    assert len(selected) == 1
    assert selected[0]["score"] == 0.5
