"""Mixed-variable NSGA-II for the bi-level lower search."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

Value = float | int | str
MutationProbability = float | Literal["one_over_dimension"]


@dataclass(frozen=True, slots=True)
class RealVariable:
    name: str
    lower: float
    upper: float

    def __post_init__(self) -> None:
        _check_name(self.name)
        _check_bounds(float(self.lower), float(self.upper), self.name)


@dataclass(frozen=True, slots=True)
class IntegerVariable:
    name: str
    lower: int
    upper: int

    def __post_init__(self) -> None:
        _check_name(self.name)
        if (
            isinstance(self.lower, bool)
            or isinstance(self.upper, bool)
            or not isinstance(self.lower, int)
            or not isinstance(self.upper, int)
        ):
            raise TypeError(f"{self.name} integer bounds must be integers")
        _check_bounds(float(self.lower), float(self.upper), self.name)


@dataclass(frozen=True, slots=True)
class CategoricalVariable:
    name: str
    choices: tuple[str, ...]

    def __post_init__(self) -> None:
        _check_name(self.name)
        if (
            not self.choices
            or any(not isinstance(choice, str) or not choice for choice in self.choices)
            or len(set(self.choices)) != len(self.choices)
        ):
            raise ValueError(f"{self.name} choices must be unique non-empty strings")


Variable = RealVariable | IntegerVariable | CategoricalVariable


class Evaluation(Protocol):
    objectives: Mapping[str, float]
    violations: Sequence[str]


@dataclass(frozen=True, slots=True)
class Candidate:
    parameters: dict[str, Value]
    evaluation: Evaluation


@dataclass(frozen=True, slots=True)
class NSGA2Settings:
    population_size: int
    max_generations: int
    max_evaluations: int
    plateau_patience: int
    minimum_improvement: float
    crossover_probability: float
    mutation_probability: MutationProbability
    categorical_mutation_probability: MutationProbability
    crossover_eta: float
    mutation_eta: float

    def __post_init__(self) -> None:
        for name in (
            "population_size",
            "max_generations",
            "max_evaluations",
            "plateau_patience",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
        if self.population_size < 2:
            raise ValueError("population_size must be at least two")
        if self.max_generations < 1:
            raise ValueError("max_generations must be positive")
        if self.max_evaluations < 1:
            raise ValueError("max_evaluations must be positive")
        if self.plateau_patience < 1:
            raise ValueError("plateau_patience must be positive")
        _check_probability(self.crossover_probability, "crossover_probability")
        _check_mutation_probability(
            self.mutation_probability,
            "mutation_probability",
        )
        _check_mutation_probability(
            self.categorical_mutation_probability,
            "categorical_mutation_probability",
        )
        for name in ("minimum_improvement", "crossover_eta", "mutation_eta"):
            value = float(getattr(self, name))
            if not math.isfinite(value) or value < 0.0:
                raise ValueError(f"{name} must be finite and nonnegative")


@dataclass(frozen=True, slots=True)
class NSGA2Result:
    evaluations: tuple[Candidate, ...]
    frontier: tuple[Candidate, ...]
    stop_reason: str
    generations_completed: int


@dataclass(slots=True)
class _Individual:
    continuous: list[float]
    categorical: list[int]
    candidate: Candidate
    front_rank: int = 0
    crowding_distance: float = 0.0


def _check_name(name: str) -> None:
    if not isinstance(name, str) or not name:
        raise ValueError("variable names must be non-empty strings")


def _check_bounds(lower: float, upper: float, name: str) -> None:
    if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
        raise ValueError(f"{name} has invalid bounds")


def _check_probability(value: float, name: str) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError(f"{name} must be numeric")
    if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
        raise ValueError(f"{name} must be between zero and one")


def _check_mutation_probability(
    value: MutationProbability,
    name: str,
) -> None:
    if value == "one_over_dimension":
        return
    _check_probability(value, name)


def _validate_contract(
    variables: Sequence[Variable],
    objective_names: Sequence[str],
) -> None:
    if not variables:
        raise ValueError("at least one variable is required")
    names = [variable.name for variable in variables]
    if len(set(names)) != len(names):
        raise ValueError("variable names must be unique")
    if (
        not objective_names
        or any(not isinstance(name, str) or not name for name in objective_names)
        or len(set(objective_names)) != len(objective_names)
    ):
        raise ValueError("objective names must be unique non-empty strings")


def _continuous_variables(
    variables: Sequence[Variable],
) -> tuple[RealVariable | IntegerVariable, ...]:
    return tuple(
        variable
        for variable in variables
        if isinstance(variable, (RealVariable, IntegerVariable))
    )


def _categorical_variables(
    variables: Sequence[Variable],
) -> tuple[CategoricalVariable, ...]:
    return tuple(
        variable for variable in variables if isinstance(variable, CategoricalVariable)
    )


def _initial_population(
    size: int,
    continuous: Sequence[RealVariable | IntegerVariable],
    categorical: Sequence[CategoricalVariable],
    rng: random.Random,
) -> list[tuple[list[float], list[int]]]:
    matrix = [[0.0 for _ in continuous] for _ in range(size)]
    for dimension, variable in enumerate(continuous):
        bins = list(range(size))
        rng.shuffle(bins)
        span = float(variable.upper) - float(variable.lower)
        for row in range(size):
            unit = (bins[row] + rng.random()) / float(size)
            matrix[row][dimension] = float(variable.lower) + unit * span
    if continuous:
        matrix[0] = [
            (float(variable.lower) + float(variable.upper)) / 2.0
            for variable in continuous
        ]
    categories = [
        (
            [0 for _ in categorical]
            if row == 0
            else [rng.randrange(len(variable.choices)) for variable in categorical]
        )
        for row in range(size)
    ]
    return list(zip(matrix, categories, strict=True))


def _decode(
    variables: Sequence[Variable],
    continuous_values: Sequence[float],
    categorical_values: Sequence[int],
) -> dict[str, Value]:
    parameters: dict[str, Value] = {}
    continuous_index = 0
    categorical_index = 0
    for variable in variables:
        if isinstance(variable, RealVariable):
            parameters[variable.name] = float(continuous_values[continuous_index])
            continuous_index += 1
        elif isinstance(variable, IntegerVariable):
            rounded = int(round(float(continuous_values[continuous_index])))
            parameters[variable.name] = min(
                variable.upper,
                max(variable.lower, rounded),
            )
            continuous_index += 1
        else:
            index = categorical_values[categorical_index]
            parameters[variable.name] = variable.choices[index]
            categorical_index += 1
    return parameters


def _validate_evaluation(
    evaluation: Evaluation,
    objective_names: Sequence[str],
) -> None:
    if not isinstance(evaluation.objectives, Mapping):
        raise TypeError("evaluation objectives must be a mapping")
    if set(evaluation.objectives) != set(objective_names):
        raise ValueError("evaluation objectives do not match objective_names")
    if any(
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(float(value))
        for value in evaluation.objectives.values()
    ):
        raise ValueError("objective values must be finite numbers")
    if isinstance(evaluation.violations, (str, bytes)) or any(
        not isinstance(item, str) or not item for item in evaluation.violations
    ):
        raise ValueError("violations must be a sequence of non-empty strings")


def _evaluate_population(
    genomes: Sequence[tuple[list[float], list[int]]],
    variables: Sequence[Variable],
    objective_names: Sequence[str],
    evaluator: Callable[[Mapping[str, Value]], Evaluation],
) -> list[_Individual]:
    individuals: list[_Individual] = []
    for continuous, categorical in genomes:
        parameters = _decode(variables, continuous, categorical)
        evaluation = evaluator(parameters)
        _validate_evaluation(evaluation, objective_names)
        individuals.append(
            _Individual(
                continuous=list(continuous),
                categorical=list(categorical),
                candidate=Candidate(parameters, evaluation),
            )
        )
    return individuals


def dominates(
    left: Evaluation,
    right: Evaluation,
    objective_names: Sequence[str],
) -> bool:
    """Return feasibility-aware Pareto dominance under minimized objectives."""

    left_feasible = not left.violations
    right_feasible = not right.violations
    if left_feasible != right_feasible:
        return left_feasible
    if not left_feasible:
        return len(left.violations) < len(right.violations)
    no_worse = all(
        left.objectives[name] <= right.objectives[name] for name in objective_names
    )
    better = any(
        left.objectives[name] < right.objectives[name] for name in objective_names
    )
    return no_worse and better


def _fronts(
    population: Sequence[_Individual],
    objective_names: Sequence[str],
) -> list[list[int]]:
    dominated: list[list[int]] = [[] for _ in population]
    domination_count = [0 for _ in population]
    fronts: list[list[int]] = [[]]
    for left_index in range(len(population)):
        for right_index in range(left_index + 1, len(population)):
            left = population[left_index].candidate.evaluation
            right = population[right_index].candidate.evaluation
            if dominates(left, right, objective_names):
                dominated[left_index].append(right_index)
                domination_count[right_index] += 1
            elif dominates(right, left, objective_names):
                dominated[right_index].append(left_index)
                domination_count[left_index] += 1
    fronts[0] = [index for index, count in enumerate(domination_count) if count == 0]
    current = 0
    while current < len(fronts) and fronts[current]:
        next_front: list[int] = []
        for index in fronts[current]:
            for dominated_index in dominated[index]:
                domination_count[dominated_index] -= 1
                if domination_count[dominated_index] == 0:
                    next_front.append(dominated_index)
        current += 1
        if next_front:
            fronts.append(next_front)
    return fronts


def _assign_crowding(
    population: Sequence[_Individual],
    front: Sequence[int],
    objective_names: Sequence[str],
) -> None:
    for index in front:
        population[index].crowding_distance = 0.0
    if len(front) <= 2:
        for index in front:
            population[index].crowding_distance = float("inf")
        return
    for name in objective_names:
        ordered = sorted(
            front,
            key=lambda index: population[index].candidate.evaluation.objectives[name],
        )
        minimum = population[ordered[0]].candidate.evaluation.objectives[name]
        maximum = population[ordered[-1]].candidate.evaluation.objectives[name]
        span = maximum - minimum
        if span == 0.0:
            continue
        population[ordered[0]].crowding_distance = float("inf")
        population[ordered[-1]].crowding_distance = float("inf")
        for position in range(1, len(ordered) - 1):
            index = ordered[position]
            if math.isinf(population[index].crowding_distance):
                continue
            previous_value = population[
                ordered[position - 1]
            ].candidate.evaluation.objectives[name]
            next_value = population[
                ordered[position + 1]
            ].candidate.evaluation.objectives[name]
            population[index].crowding_distance += (next_value - previous_value) / span


def _annotate(
    population: Sequence[_Individual],
    objective_names: Sequence[str],
) -> list[list[int]]:
    fronts = _fronts(population, objective_names)
    for rank, front in enumerate(fronts):
        for index in front:
            population[index].front_rank = rank
        _assign_crowding(population, front, objective_names)
    return fronts


def _environmental_selection(
    population: Sequence[_Individual],
    size: int,
    objective_names: Sequence[str],
) -> list[_Individual]:
    selected: list[_Individual] = []
    for front in _annotate(population, objective_names):
        candidates = [population[index] for index in front]
        if len(selected) + len(candidates) <= size:
            selected.extend(candidates)
            continue
        candidates.sort(
            key=lambda individual: individual.crowding_distance,
            reverse=True,
        )
        selected.extend(candidates[: size - len(selected)])
        break
    return selected


def _tournament(population: Sequence[_Individual], rng: random.Random) -> _Individual:
    first_index = rng.randrange(len(population))
    second_index = rng.randrange(len(population))
    while second_index == first_index:
        second_index = rng.randrange(len(population))
    first = population[first_index]
    second = population[second_index]
    if first.front_rank != second.front_rank:
        return first if first.front_rank < second.front_rank else second
    if first.crowding_distance != second.crowding_distance:
        return first if first.crowding_distance > second.crowding_distance else second
    return first


def _crossover_continuous(
    first: Sequence[float],
    second: Sequence[float],
    variables: Sequence[RealVariable | IntegerVariable],
    rng: random.Random,
    probability: float,
    eta: float,
) -> tuple[list[float], list[float]]:
    child_one = list(first)
    child_two = list(second)
    if rng.random() > probability:
        return child_one, child_two
    for index, variable in enumerate(variables):
        lower = float(variable.lower)
        upper = float(variable.upper)
        first_value = float(first[index])
        second_value = float(second[index])
        if abs(first_value - second_value) <= 1e-14 or rng.random() > 0.5:
            continue
        low_value = min(first_value, second_value)
        high_value = max(first_value, second_value)
        random_value = rng.random()
        beta = 1.0 + 2.0 * (low_value - lower) / max(
            high_value - low_value,
            1e-14,
        )
        alpha = 2.0 - beta ** (-(eta + 1.0))
        if random_value <= 1.0 / alpha:
            beta_q = (random_value * alpha) ** (1.0 / (eta + 1.0))
        else:
            beta_q = (1.0 / (2.0 - random_value * alpha)) ** (1.0 / (eta + 1.0))
        value_one = 0.5 * ((low_value + high_value) - beta_q * (high_value - low_value))
        beta = 1.0 + 2.0 * (upper - high_value) / max(
            high_value - low_value,
            1e-14,
        )
        alpha = 2.0 - beta ** (-(eta + 1.0))
        if random_value <= 1.0 / alpha:
            beta_q = (random_value * alpha) ** (1.0 / (eta + 1.0))
        else:
            beta_q = (1.0 / (2.0 - random_value * alpha)) ** (1.0 / (eta + 1.0))
        value_two = 0.5 * ((low_value + high_value) + beta_q * (high_value - low_value))
        child_one[index] = min(max(value_one, lower), upper)
        child_two[index] = min(max(value_two, lower), upper)
    return child_one, child_two


def _active_probability(
    probability: MutationProbability,
    dimensions: int,
) -> float:
    return (
        1.0 / float(dimensions) if probability == "one_over_dimension" else probability
    )


def _mutate_continuous(
    values: Sequence[float],
    variables: Sequence[RealVariable | IntegerVariable],
    rng: random.Random,
    probability: MutationProbability,
    eta: float,
) -> list[float]:
    mutated = list(values)
    if not mutated:
        return mutated
    active_probability = _active_probability(probability, len(mutated))
    for index, variable in enumerate(variables):
        if rng.random() > active_probability:
            continue
        lower = float(variable.lower)
        upper = float(variable.upper)
        if abs(upper - lower) <= 1e-14:
            continue
        value = min(max(mutated[index], lower), upper)
        delta_one = (value - lower) / (upper - lower)
        delta_two = (upper - value) / (upper - lower)
        random_value = rng.random()
        power = 1.0 / (eta + 1.0)
        if random_value < 0.5:
            base = 1.0 - delta_one
            term = 2.0 * random_value + (1.0 - 2.0 * random_value) * base ** (eta + 1.0)
            delta = term**power - 1.0
        else:
            base = 1.0 - delta_two
            term = 2.0 * (1.0 - random_value) + 2.0 * (random_value - 0.5) * base ** (
                eta + 1.0
            )
            delta = 1.0 - term**power
        mutated[index] = min(max(value + delta * (upper - lower), lower), upper)
    return mutated


def _crossover_categorical(
    first: Sequence[int],
    second: Sequence[int],
    rng: random.Random,
    probability: float,
) -> tuple[list[int], list[int]]:
    child_one = list(first)
    child_two = list(second)
    if not first or rng.random() > probability:
        return child_one, child_two
    for index in range(len(first)):
        if rng.random() < 0.5:
            child_one[index], child_two[index] = (
                child_two[index],
                child_one[index],
            )
    return child_one, child_two


def _mutate_categorical(
    values: Sequence[int],
    variables: Sequence[CategoricalVariable],
    rng: random.Random,
    probability: MutationProbability,
) -> list[int]:
    mutated = list(values)
    if not mutated:
        return mutated
    active_probability = _active_probability(probability, len(mutated))
    for index, variable in enumerate(variables):
        if len(variable.choices) <= 1:
            mutated[index] = 0
            continue
        if rng.random() > active_probability:
            continue
        next_index = mutated[index]
        while next_index == mutated[index]:
            next_index = rng.randrange(len(variable.choices))
        mutated[index] = next_index
    return mutated


def _frontier(
    evaluations: Sequence[Candidate],
    objective_names: Sequence[str],
) -> tuple[Candidate, ...]:
    feasible = [
        candidate for candidate in evaluations if not candidate.evaluation.violations
    ]
    return tuple(
        candidate
        for index, candidate in enumerate(feasible)
        if not any(
            index != other_index
            and dominates(
                other.evaluation,
                candidate.evaluation,
                objective_names,
            )
            for other_index, other in enumerate(feasible)
        )
    )


def _best_feasible(
    population: Sequence[_Individual],
    first_objective: str,
) -> float:
    values = [
        individual.candidate.evaluation.objectives[first_objective]
        for individual in population
        if not individual.candidate.evaluation.violations
    ]
    return min(values, default=math.inf)


def optimize(
    variables: Sequence[Variable],
    objective_names: Sequence[str],
    evaluator: Callable[[Mapping[str, Value]], Evaluation],
    settings: NSGA2Settings,
    *,
    seed: int,
) -> NSGA2Result:
    """Run one cold-start, all-minimization NSGA-II search.

    Plateau progress is the best feasible value of the first objective across
    all evaluations. It is positive infinity before the first feasible point;
    progress requires a decrease larger than ``minimum_improvement``.
    """

    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an integer")
    _validate_contract(variables, objective_names)
    continuous_variables = _continuous_variables(variables)
    categorical_variables = _categorical_variables(variables)
    rng = random.Random(seed)
    genomes = _initial_population(
        settings.population_size,
        continuous_variables,
        categorical_variables,
        rng,
    )[: settings.max_evaluations]
    population = _evaluate_population(
        genomes,
        variables,
        objective_names,
        evaluator,
    )
    history = list(population)
    generations = 0
    stop_reason = "max_generations"
    best_progress = _best_feasible(history, objective_names[0])
    no_improvement = 0
    for _ in range(settings.max_generations):
        if len(history) >= settings.max_evaluations:
            stop_reason = "max_evaluations"
            break
        _annotate(population, objective_names)
        target = min(
            settings.population_size,
            settings.max_evaluations - len(history),
        )
        offspring: list[tuple[list[float], list[int]]] = []
        while len(offspring) < target:
            first = _tournament(population, rng)
            second = _tournament(population, rng)
            first_continuous, second_continuous = _crossover_continuous(
                first.continuous,
                second.continuous,
                continuous_variables,
                rng,
                settings.crossover_probability,
                settings.crossover_eta,
            )
            first_categorical, second_categorical = _crossover_categorical(
                first.categorical,
                second.categorical,
                rng,
                settings.crossover_probability,
            )
            first_continuous = _mutate_continuous(
                first_continuous,
                continuous_variables,
                rng,
                settings.mutation_probability,
                settings.mutation_eta,
            )
            second_continuous = _mutate_continuous(
                second_continuous,
                continuous_variables,
                rng,
                settings.mutation_probability,
                settings.mutation_eta,
            )
            first_categorical = _mutate_categorical(
                first_categorical,
                categorical_variables,
                rng,
                settings.categorical_mutation_probability,
            )
            second_categorical = _mutate_categorical(
                second_categorical,
                categorical_variables,
                rng,
                settings.categorical_mutation_probability,
            )
            offspring.append((first_continuous, first_categorical))
            if len(offspring) < target:
                offspring.append((second_continuous, second_categorical))
        evaluated = _evaluate_population(
            offspring,
            variables,
            objective_names,
            evaluator,
        )
        history.extend(evaluated)
        population = _environmental_selection(
            [*population, *evaluated],
            settings.population_size,
            objective_names,
        )
        generations += 1
        current_best = _best_feasible(history, objective_names[0])
        if current_best < best_progress - settings.minimum_improvement:
            best_progress = current_best
            no_improvement = 0
        else:
            no_improvement += 1
        if len(history) >= settings.max_evaluations:
            stop_reason = "max_evaluations"
            break
        if no_improvement >= settings.plateau_patience:
            stop_reason = "plateau"
            break
    evaluations = tuple(item.candidate for item in history)
    return NSGA2Result(
        evaluations=evaluations,
        frontier=_frontier(evaluations, objective_names),
        stop_reason=stop_reason,
        generations_completed=generations,
    )


__all__ = [
    "Candidate",
    "CategoricalVariable",
    "Evaluation",
    "IntegerVariable",
    "NSGA2Result",
    "NSGA2Settings",
    "RealVariable",
    "dominates",
    "optimize",
]
