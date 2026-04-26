"""Genetic operator helpers for mixed NSGA-II."""

from __future__ import annotations

import random
from typing import List, Sequence, Tuple

from dt_builder_backend.optimization._types import DiscreteChoice


def _sbx_crossover(
    parent1: Sequence[float],
    parent2: Sequence[float],
    ranges: Sequence[Tuple[float, float]],
    rng: random.Random,
    *,
    eta_c: float = 20.0,
    crossover_probability: float = 0.9,
) -> Tuple[List[float], List[float]]:
    child1 = list(parent1)
    child2 = list(parent2)
    if len(parent1) != len(parent2):
        return child1, child2
    if rng.random() > crossover_probability:
        return child1, child2

    for i, (low, high) in enumerate(ranges):
        x1 = float(parent1[i])
        x2 = float(parent2[i])
        if abs(x1 - x2) <= 1e-14:
            continue
        if rng.random() > 0.5:
            continue

        x_low = min(x1, x2)
        x_high = max(x1, x2)

        rand = rng.random()
        beta = 1.0 + (2.0 * (x_low - low) / max(x_high - x_low, 1e-14))
        alpha = 2.0 - beta ** (-(eta_c + 1.0))
        if rand <= 1.0 / alpha:
            betaq = (rand * alpha) ** (1.0 / (eta_c + 1.0))
        else:
            betaq = (1.0 / (2.0 - rand * alpha)) ** (1.0 / (eta_c + 1.0))
        c1 = 0.5 * ((x_low + x_high) - betaq * (x_high - x_low))

        beta = 1.0 + (2.0 * (high - x_high) / max(x_high - x_low, 1e-14))
        alpha = 2.0 - beta ** (-(eta_c + 1.0))
        if rand <= 1.0 / alpha:
            betaq = (rand * alpha) ** (1.0 / (eta_c + 1.0))
        else:
            betaq = (1.0 / (2.0 - rand * alpha)) ** (1.0 / (eta_c + 1.0))
        c2 = 0.5 * ((x_low + x_high) + betaq * (x_high - x_low))

        child1[i] = min(max(c1, low), high)
        child2[i] = min(max(c2, low), high)

    return child1, child2


def _polynomial_mutation(
    vector: Sequence[float],
    ranges: Sequence[Tuple[float, float]],
    rng: random.Random,
    *,
    eta_m: float = 20.0,
    mutation_probability: float | None = None,
) -> List[float]:
    mutated = list(vector)
    n_vars = len(mutated)
    if n_vars == 0:
        return mutated
    prob = mutation_probability
    if prob is None:
        prob = 1.0 / float(n_vars)

    for i, (low, high) in enumerate(ranges):
        if rng.random() > prob:
            continue
        if abs(high - low) <= 1e-14:
            continue

        x = min(max(mutated[i], low), high)
        delta1 = (x - low) / (high - low)
        delta2 = (high - x) / (high - low)
        rand = rng.random()
        mut_pow = 1.0 / (eta_m + 1.0)
        if rand < 0.5:
            xy = 1.0 - delta1
            val = 2.0 * rand + (1.0 - 2.0 * rand) * (xy ** (eta_m + 1.0))
            delta_q = (val**mut_pow) - 1.0
        else:
            xy = 1.0 - delta2
            val = 2.0 * (1.0 - rand) + 2.0 * (rand - 0.5) * (xy ** (eta_m + 1.0))
            delta_q = 1.0 - (val**mut_pow)
        x = x + delta_q * (high - low)
        mutated[i] = min(max(x, low), high)
    return mutated


def _uniform_categorical_crossover(
    parent1: Sequence[int],
    parent2: Sequence[int],
    rng: random.Random,
    *,
    crossover_probability: float = 0.9,
) -> Tuple[List[int], List[int]]:
    child1 = list(parent1)
    child2 = list(parent2)
    if len(parent1) != len(parent2):
        return child1, child2
    if not parent1:
        return child1, child2
    if rng.random() > crossover_probability:
        return child1, child2

    for i in range(len(parent1)):
        if rng.random() < 0.5:
            child1[i], child2[i] = child2[i], child1[i]
    return child1, child2


def _categorical_mutation(
    indices: Sequence[int],
    discrete_choices: Sequence[DiscreteChoice],
    rng: random.Random,
    *,
    mutation_probability: float | None = None,
) -> List[int]:
    mutated = [int(idx) for idx in indices]
    n_vars = len(mutated)
    if n_vars == 0:
        return mutated
    prob = mutation_probability
    if prob is None:
        prob = 1.0 / float(n_vars)

    for i, choice in enumerate(discrete_choices):
        options = choice.options
        if len(options) <= 1:
            mutated[i] = 0
            continue
        idx = int(mutated[i])
        if idx < 0:
            idx = 0
        if idx >= len(options):
            idx = len(options) - 1
        if rng.random() > prob:
            mutated[i] = idx
            continue
        next_idx = idx
        while next_idx == idx:
            next_idx = rng.randrange(len(options))
        mutated[i] = next_idx
    return mutated
