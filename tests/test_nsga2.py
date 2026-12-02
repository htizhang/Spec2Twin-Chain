from __future__ import annotations

from collections.abc import Mapping

from spec2twin.nsga2 import (
    CategoricalVariable,
    IntegerVariable,
    NSGA2Settings,
    RealVariable,
    dominates,
    optimize,
)
from spec2twin.tasks.interface import TaskEvaluation


def _settings(
    *,
    population_size: int = 8,
    max_generations: int = 4,
    max_evaluations: int = 40,
    plateau_patience: int = 5,
) -> NSGA2Settings:
    return NSGA2Settings(
        population_size=population_size,
        max_generations=max_generations,
        max_evaluations=max_evaluations,
        plateau_patience=plateau_patience,
        minimum_improvement=0.0,
        crossover_probability=0.9,
        mutation_probability="one_over_dimension",
        categorical_mutation_probability="one_over_dimension",
        crossover_eta=20.0,
        mutation_eta=20.0,
    )


def _tradeoff(parameters: Mapping[str, float | int | str]) -> TaskEvaluation:
    value = float(parameters["x"])
    return TaskEvaluation(
        objectives={"f1": value**2, "f2": (value - 2.0) ** 2},
        violations=(),
        diagnostics={},
    )


def _constant(parameters: Mapping[str, float | int | str]) -> TaskEvaluation:
    del parameters
    return TaskEvaluation(
        objectives={"f1": 1.0},
        violations=(),
        diagnostics={},
    )


def test_same_seed_reproduces_the_evaluation_sequence() -> None:
    arguments = (
        (RealVariable("x", -5.0, 5.0),),
        ("f1", "f2"),
        _tradeoff,
        _settings(),
    )

    first = optimize(*arguments, seed=29)
    second = optimize(*arguments, seed=29)

    assert [candidate.parameters for candidate in first.evaluations] == [
        candidate.parameters for candidate in second.evaluations
    ]
    assert [candidate.evaluation.objectives for candidate in first.evaluations] == [
        candidate.evaluation.objectives for candidate in second.evaluations
    ]


def test_evaluation_budget_stop() -> None:
    result = optimize(
        (RealVariable("x", -1.0, 1.0),),
        ("f1",),
        _constant,
        _settings(
            population_size=4,
            max_generations=10,
            max_evaluations=6,
            plateau_patience=10,
        ),
        seed=3,
    )

    assert result.stop_reason == "max_evaluations"
    assert result.generations_completed == 1
    assert len(result.evaluations) == 6


def test_generation_stop() -> None:
    result = optimize(
        (RealVariable("x", -1.0, 1.0),),
        ("f1",),
        _constant,
        _settings(
            population_size=4,
            max_generations=2,
            max_evaluations=100,
            plateau_patience=10,
        ),
        seed=3,
    )

    assert result.stop_reason == "max_generations"
    assert result.generations_completed == 2
    assert len(result.evaluations) == 12


def test_plateau_tracks_the_best_feasible_first_objective() -> None:
    result = optimize(
        (RealVariable("x", -1.0, 1.0),),
        ("f1",),
        _constant,
        _settings(
            population_size=4,
            max_generations=10,
            max_evaluations=100,
            plateau_patience=2,
        ),
        seed=3,
    )

    assert result.stop_reason == "plateau"
    assert result.generations_completed == 2
    assert len(result.evaluations) == 12


def test_feasible_point_dominates_infeasible_point() -> None:
    feasible = TaskEvaluation({"f1": 100.0}, (), {})
    infeasible = TaskEvaluation({"f1": 0.0}, ("guardrail",), {})

    assert dominates(feasible, infeasible, ("f1",))
    assert not dominates(infeasible, feasible, ("f1",))


def test_frontier_matches_brute_force_filter_in_evaluation_order() -> None:
    result = optimize(
        (RealVariable("x", -5.0, 5.0),),
        ("f1", "f2"),
        _tradeoff,
        _settings(),
        seed=11,
    )
    feasible = [
        candidate
        for candidate in result.evaluations
        if not candidate.evaluation.violations
    ]
    expected = tuple(
        candidate
        for index, candidate in enumerate(feasible)
        if not any(
            index != other_index
            and all(
                other.evaluation.objectives[name]
                <= candidate.evaluation.objectives[name]
                for name in ("f1", "f2")
            )
            and any(
                other.evaluation.objectives[name]
                < candidate.evaluation.objectives[name]
                for name in ("f1", "f2")
            )
            for other_index, other in enumerate(feasible)
        )
    )

    assert result.frontier == expected


def test_integer_and_categorical_values_are_valid() -> None:
    def evaluate(
        parameters: Mapping[str, float | int | str],
    ) -> TaskEvaluation:
        return TaskEvaluation(
            objectives={"f1": float(parameters["units"])},
            violations=(),
            diagnostics={},
        )

    result = optimize(
        (
            IntegerVariable("units", 2, 5),
            CategoricalVariable("mode", ("a", "b", "c")),
        ),
        ("f1",),
        evaluate,
        _settings(),
        seed=17,
    )

    assert all(
        isinstance(candidate.parameters["units"], int)
        and 2 <= candidate.parameters["units"] <= 5
        and candidate.parameters["mode"] in {"a", "b", "c"}
        for candidate in result.evaluations
    )


def test_two_objective_frontier_converges_to_the_analytic_interval() -> None:
    margin = 0.35
    result = optimize(
        (RealVariable("x", -5.0, 5.0),),
        ("f1", "f2"),
        _tradeoff,
        _settings(
            population_size=24,
            max_generations=30,
            max_evaluations=744,
            plateau_patience=31,
        ),
        seed=23,
    )

    assert result.frontier
    assert all(
        -margin <= float(candidate.parameters["x"]) <= 2.0 + margin
        for candidate in result.frontier
    )
