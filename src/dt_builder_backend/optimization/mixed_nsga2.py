"""Mixed-variable NSGA-II optimizer for Stage-2 design loop."""

from __future__ import annotations

import copy
import random
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.evaluation.runner import evaluate_configuration
from dt_builder_backend.packages.scoring import evaluate_scoring_plan
from dt_builder_backend.optimization.constraints import evaluate_constraints
from dt_builder_backend.optimization.objectives import (
    evaluate_objectives,
    objective_directions,
    scalarize_objectives,
)
from dt_builder_backend.optimization.pareto import select_pareto_front


@dataclass(frozen=True)
class DiscreteChoice:
    """Discrete choice configuration item."""

    component: str
    parameter: str
    options: tuple[Any, ...]


@dataclass(frozen=True)
class ArchitectureCandidate:
    """LLM-proposed architecture candidate with config overrides."""

    candidate_id: str
    config: Dict[str, Any]


def _coerce_skeleton(
    skeleton: SkeletonContract | Mapping[str, Any],
) -> SkeletonContract:
    if isinstance(skeleton, SkeletonContract):
        return skeleton.normalize()
    payload = dict(skeleton)
    return SkeletonContract.from_dict(payload)


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _set_path(target: Dict[str, Any], dotted_key: str, value: Any) -> None:
    path = dotted_key.replace("/", ".")
    parts = [part for part in path.split(".") if part]
    if not parts:
        return
    cursor = target
    for part in parts[:-1]:
        existing = cursor.get(part)
        if not isinstance(existing, dict):
            existing = {}
            cursor[part] = existing
        cursor = existing
    cursor[parts[-1]] = value


def _get_path(source: Mapping[str, Any], dotted_key: str) -> Any:
    path = dotted_key.replace("/", ".")
    parts = [part for part in path.split(".") if part]
    if not parts:
        return None
    cursor: Any = source
    for part in parts:
        if not isinstance(cursor, Mapping) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor


def _apply_parameter(target: Dict[str, Any], key: str, value: Any) -> None:
    _set_path(target, f"components.{key}", value)
    _set_path(target, key, value)
    if "." in key:
        _, tail = key.split(".", 1)
        _set_path(target, tail, value)


def _apply_discrete_choice(
    target: Dict[str, Any], choice: DiscreteChoice, option: Any
) -> None:
    _set_path(target, f"components.{choice.component}.{choice.parameter}", option)
    _set_path(target, f"{choice.component}.{choice.parameter}", option)
    _set_path(target, choice.parameter, option)


def _base_configuration(skeleton: SkeletonContract) -> Dict[str, Any]:
    config: Dict[str, Any] = {
        "chain_profile": skeleton.chain_profile,
        "enabled_modules": list(skeleton.enabled_modules),
        "modules": {name: {"enabled": True} for name in skeleton.enabled_modules},
    }
    if isinstance(skeleton.metadata.get("calibration_overrides"), dict):
        calibration = skeleton.metadata.get("calibration_overrides", {})
        if isinstance(calibration, dict):
            for key, value in calibration.items():
                if key not in config:
                    config[key] = value
    return config


def _parse_discrete_choices(raw: Iterable[Mapping[str, Any]]) -> List[DiscreteChoice]:
    choices: List[DiscreteChoice] = []
    for item in raw:
        component = str(item.get("component", "")).strip()
        parameter = str(item.get("parameter", "")).strip()
        options_raw = item.get("options")
        if not component or not parameter or not isinstance(options_raw, list):
            continue
        options = tuple(
            opt for opt in options_raw if opt is not None and str(opt).strip() != ""
        )
        if not options:
            continue
        lowered = parameter.lower()
        if lowered in {"backend", "execution_backend"}:
            continue
        choices.append(
            DiscreteChoice(component=component, parameter=parameter, options=options)
        )
    return choices


def _normalize_enabled_modules(modules: Iterable[Any]) -> List[str]:
    normalized: List[str] = []
    seen: set[str] = set()
    for module in modules:
        text = str(module).strip().lower()
        if not text or text in seen:
            continue
        normalized.append(text)
        seen.add(text)
    return normalized


def _merge_dict(target: Dict[str, Any], source: Mapping[str, Any]) -> Dict[str, Any]:
    for key, value in source.items():
        if (
            isinstance(value, Mapping)
            and isinstance(target.get(key), dict)
            and key in target
        ):
            target[key] = _merge_dict(dict(target[key]), value)
        else:
            target[key] = copy.deepcopy(value)
    return target


def _resolve_architecture_candidate_payloads(
    *,
    skeleton: SkeletonContract,
    requirements: Mapping[str, Any],
) -> List[Mapping[str, Any]]:
    def _coerce_list(value: Any) -> List[Mapping[str, Any]]:
        if not isinstance(value, list):
            return []
        items: List[Mapping[str, Any]] = []
        for item in value:
            if isinstance(item, Mapping):
                items.append(item)
        return items

    for key in ("llm_architecture_candidates", "architecture_candidates"):
        req_items = _coerce_list(requirements.get(key))
        if req_items:
            return req_items

    metadata = skeleton.metadata if isinstance(skeleton.metadata, dict) else {}
    for key in ("llm_architecture_candidates", "architecture_candidates"):
        meta_items = _coerce_list(metadata.get(key))
        if meta_items:
            return meta_items
    return []


def _architecture_configurations(
    base: Dict[str, Any],
    *,
    skeleton: SkeletonContract,
    requirements: Mapping[str, Any],
    max_candidates: int,
) -> List[ArchitectureCandidate]:
    raw = _resolve_architecture_candidate_payloads(
        skeleton=skeleton,
        requirements=requirements,
    )
    if not isinstance(raw, list) or not raw:
        return [
            ArchitectureCandidate(candidate_id="default", config=copy.deepcopy(base))
        ]

    candidates: List[ArchitectureCandidate] = []
    cap = max(1, int(max_candidates))
    for idx, item in enumerate(raw):
        if not isinstance(item, Mapping):
            continue
        cfg = copy.deepcopy(base)
        candidate_id = str(
            item.get("candidate_id")
            or item.get("id")
            or item.get("name")
            or f"llm_candidate_{idx + 1}"
        ).strip()
        if not candidate_id:
            candidate_id = f"llm_candidate_{idx + 1}"

        nested_config = item.get("configuration")
        if isinstance(nested_config, Mapping):
            cfg = _merge_dict(cfg, nested_config)

        enabled_modules = item.get("enabled_modules")
        if isinstance(enabled_modules, list):
            modules = _normalize_enabled_modules(enabled_modules)
            if modules:
                cfg["enabled_modules"] = modules
                cfg["modules"] = {name: {"enabled": True} for name in modules}

        for overrides_key in (
            "fixed_parameters",
            "discrete_overrides",
            "parameter_overrides",
        ):
            overrides = item.get(overrides_key)
            if not isinstance(overrides, Mapping):
                continue
            for key, value in overrides.items():
                key_text = str(key).strip()
                if not key_text:
                    continue
                _apply_parameter(cfg, key_text, copy.deepcopy(value))

        candidates.append(ArchitectureCandidate(candidate_id=candidate_id, config=cfg))
        if len(candidates) >= cap:
            break

    if not candidates:
        return [
            ArchitectureCandidate(candidate_id="default", config=copy.deepcopy(base))
        ]
    return candidates


def _simulation_lane(_: Mapping[str, Any]) -> str:
    return "core"


def _duration_ticks(
    skeleton: SkeletonContract,
    requirements: Mapping[str, Any],
) -> int:
    req_ticks = requirements.get("max_ticks")
    if isinstance(req_ticks, int) and req_ticks > 0:
        return req_ticks
    metadata_ticks = skeleton.metadata.get("duration_ticks")
    if isinstance(metadata_ticks, int) and metadata_ticks > 0:
        return metadata_ticks
    return 100


def _evaluate_candidate(
    config: Dict[str, Any],
    *,
    skeleton: SkeletonContract,
    baseline_kpis: Mapping[str, Any],
    requirements: Mapping[str, Any],
    objective_weights: Mapping[str, Any],
    directions: Mapping[str, str],
    architecture_candidate_id: str = "default",
    package_scoped_runtime: bool = False,
    compiled_custom_components: Sequence[Mapping[str, Any]] | None = None,
) -> Dict[str, Any]:
    duration_ticks = _duration_ticks(skeleton, requirements)
    evaluation_profile = str(requirements.get("execution_profile", "deterministic_opt"))
    compiled_scoring_plan = requirements.get("compiled_scoring_plan")
    final_result = evaluate_configuration(
        config=copy.deepcopy(dict(config)),
        baseline_kpis=dict(baseline_kpis),
        duration_ticks=duration_ticks,
        execution_profile=evaluation_profile,
        metadata={
            "optimization_mode": True,
            "runtime_mode": "core_orchestrated",
            "effective_execution_schema": str(
                requirements.get("effective_execution_schema", "core_block_v1")
            ).strip()
            or "core_block_v1",
            "reference_family": str(requirements.get("reference_family", "")).strip(),
            "resolved_skill_set": list(
                requirements.get("resolved_skill_set", []) or []
            ),
        },
        package_scoped_runtime=bool(package_scoped_runtime),
        compiled_custom_components=compiled_custom_components,
    )
    if isinstance(compiled_scoring_plan, Mapping):
        score_evaluation = evaluate_scoring_plan(
            compiled_scoring_plan=compiled_scoring_plan,
            simulation_result=final_result,
            baseline_kpis=baseline_kpis,
        )
        objective_values = dict(score_evaluation.objective_values)
        objective_values["constraint_satisfaction_ratio"] = float(
            score_evaluation.constraint_ratio
        )
        active_weights = dict(score_evaluation.objective_weights) or dict(
            objective_weights
        )
        active_directions = dict(score_evaluation.objective_directions) or dict(
            directions
        )
        scalar_score = scalarize_objectives(
            objective_values,
            active_weights,
            directions=active_directions,
        )
        constraints_satisfied = bool(score_evaluation.constraints_satisfied)
        violations = list(score_evaluation.violations)
        constraint_ratio = float(score_evaluation.constraint_ratio)
        scoring_artifact = score_evaluation.to_dict()
    else:
        constraints = evaluate_constraints(
            final_result,
            constraints=skeleton.constraints,
        )
        objective_values = evaluate_objectives(
            final_result,
            objective_weights=objective_weights,
            baseline_kpis=baseline_kpis,
        )
        objective_values["constraint_satisfaction_ratio"] = float(
            constraints.get("constraint_ratio", 1.0)
        )
        scalar_score = scalarize_objectives(
            objective_values,
            objective_weights,
            directions=directions,
        )
        constraints_satisfied = bool(constraints.get("constraints_satisfied", True))
        violations = list(constraints.get("violations", []))
        constraint_ratio = float(constraints.get("constraint_ratio", 1.0))
        scoring_artifact = {
            "derived_metrics": {},
            "objective_values": dict(objective_values),
            "objective_weights": dict(objective_weights),
            "objective_directions": dict(directions),
            "constraints_satisfied": constraints_satisfied,
            "violations": list(violations),
            "constraint_ratio": constraint_ratio,
            "acceptance_passed": False,
            "acceptance_active": False,
            "acceptance_details": {
                "require_constraints_satisfied": True,
                "all_of": [],
                "any_of": [],
            },
            "primary_progress_metric": next(
                iter(dict(directions).keys()),
                "blocksim_fit_error",
            ),
            "primary_progress_value": None,
            "metric_values": dict(final_result.get("dt_kpis") or {}),
        }

    return {
        "configuration": copy.deepcopy(dict(config)),
        "objectives": objective_values,
        "constraints_satisfied": constraints_satisfied,
        "violations": violations,
        "constraint_ratio": constraint_ratio,
        "simulation_results": final_result,
        "score": scalar_score,
        "front_rank": 0,
        "crowding_distance": 0.0,
        "architecture_candidate_id": architecture_candidate_id,
        "score_evaluation": scoring_artifact,
    }


def _bounds_from_mapping(
    bounds: Mapping[str, Tuple[float, float]] | Mapping[str, tuple[float, float]],
) -> Tuple[List[str], List[Tuple[float, float]]]:
    keys = sorted(str(key) for key in bounds.keys())
    ranges: List[Tuple[float, float]] = []
    for key in keys:
        value = bounds[key]
        low = float(value[0])
        high = float(value[1])
        if high < low:
            low, high = high, low
        ranges.append((low, high))
    return keys, ranges


def _vector_from_config(
    config: Mapping[str, Any],
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
) -> List[float]:
    vector: List[float] = []
    for key, (low, high) in zip(param_keys, ranges):
        value = _to_float(config.get(key))
        if value is None:
            value = _to_float((config.get("components") or {}).get(key))
        if value is None:
            value = (low + high) / 2.0
        vector.append(min(max(float(value), low), high))
    return vector


def _categorical_indices_from_config(
    config: Mapping[str, Any],
    discrete_choices: Sequence[DiscreteChoice],
) -> List[int]:
    indices: List[int] = []
    for choice in discrete_choices:
        raw_value = _get_path(
            config, f"components.{choice.component}.{choice.parameter}"
        )
        if raw_value is None:
            raw_value = _get_path(config, f"{choice.component}.{choice.parameter}")
        if raw_value is None:
            raw_value = config.get(choice.parameter)

        selected = 0
        for idx, option in enumerate(choice.options):
            if raw_value == option:
                selected = idx
                break
            if str(raw_value) == str(option):
                selected = idx
                break
        indices.append(selected)
    return indices


def _config_from_mixed_genome(
    base_config: Mapping[str, Any],
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
    continuous_vector: Sequence[float],
    discrete_choices: Sequence[DiscreteChoice],
    categorical_indices: Sequence[int],
) -> Dict[str, Any]:
    config = copy.deepcopy(dict(base_config))
    for key, (low, high), value in zip(param_keys, ranges, continuous_vector):
        clamped = min(max(float(value), low), high)
        _apply_parameter(config, key, clamped)

    for choice, raw_idx in zip(discrete_choices, categorical_indices):
        if not choice.options:
            continue
        idx = int(raw_idx)
        if idx < 0:
            idx = 0
        if idx >= len(choice.options):
            idx = len(choice.options) - 1
        option = choice.options[idx]
        _apply_discrete_choice(config, choice, option)

    return config


def _initial_categorical_population(
    population_size: int,
    discrete_choices: Sequence[DiscreteChoice],
    base_indices: Sequence[int],
    rng: random.Random,
) -> List[List[int]]:
    if population_size <= 0:
        return []
    if not discrete_choices:
        return [[] for _ in range(population_size)]

    matrix: List[List[int]] = []
    for row in range(population_size):
        if row == 0:
            matrix.append(list(base_indices))
            continue
        sample: List[int] = []
        for choice in discrete_choices:
            if not choice.options:
                sample.append(0)
                continue
            sample.append(rng.randrange(len(choice.options)))
        matrix.append(sample)
    return matrix


def _mixed_population_seed(
    population_size: int,
    *,
    ranges: Sequence[Tuple[float, float]],
    discrete_choices: Sequence[DiscreteChoice],
    base_config: Mapping[str, Any],
    rng: random.Random,
) -> List[Tuple[List[float], List[int]]]:
    continuous = _latin_hypercube_population(population_size, ranges, rng)
    base_indices = _categorical_indices_from_config(base_config, discrete_choices)
    categorical = _initial_categorical_population(
        population_size,
        discrete_choices,
        base_indices,
        rng,
    )
    return list(zip(continuous, categorical))


def _latin_hypercube_population(
    population_size: int,
    ranges: Sequence[Tuple[float, float]],
    rng: random.Random,
) -> List[List[float]]:
    if population_size <= 0:
        return []
    n_vars = len(ranges)
    if n_vars == 0:
        return [[] for _ in range(population_size)]

    matrix = [[0.0 for _ in range(n_vars)] for _ in range(population_size)]
    for dim, (low, high) in enumerate(ranges):
        bins = list(range(population_size))
        rng.shuffle(bins)
        span = high - low
        for row in range(population_size):
            u = (bins[row] + rng.random()) / float(population_size)
            matrix[row][dim] = low + u * span

    midpoint = [(low + high) / 2.0 for (low, high) in ranges]
    matrix[0] = midpoint
    return matrix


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


def _constraint_penalty(candidate: Mapping[str, Any]) -> Tuple[float, float, float]:
    violations = candidate.get("violations") or []
    violation_count = float(len(violations)) if isinstance(violations, list) else 0.0
    ratio = float(candidate.get("constraint_ratio", 0.0))
    score = float(candidate.get("score", float("inf")))
    return (violation_count, -ratio, score)


def _objective_value(
    candidate: Mapping[str, Any],
    objective_name: str,
    direction: str,
) -> float:
    objectives = candidate.get("objectives") or {}
    if not isinstance(objectives, dict):
        return float("inf") if direction == "min" else float("-inf")
    value = _to_float(objectives.get(objective_name))
    if value is None:
        return float("inf") if direction == "min" else float("-inf")
    return value


def _dominates(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    directions: Mapping[str, str],
) -> bool:
    left_feasible = bool(left.get("constraints_satisfied", True))
    right_feasible = bool(right.get("constraints_satisfied", True))
    if left_feasible and not right_feasible:
        return True
    if right_feasible and not left_feasible:
        return False
    if not left_feasible and not right_feasible:
        return _constraint_penalty(left) < _constraint_penalty(right)

    better_any = False
    for objective_name, direction in directions.items():
        lv = _objective_value(left, objective_name, direction)
        rv = _objective_value(right, objective_name, direction)
        if direction == "min":
            if lv > rv + 1e-12:
                return False
            if lv < rv - 1e-12:
                better_any = True
        else:
            if lv < rv - 1e-12:
                return False
            if lv > rv + 1e-12:
                better_any = True
    if better_any:
        return True
    return float(left.get("score", float("inf"))) < float(
        right.get("score", float("inf"))
    )


def _fast_non_dominated_sort(
    population: Sequence[Dict[str, Any]],
    directions: Mapping[str, str],
) -> List[List[int]]:
    size = len(population)
    if size == 0:
        return []

    dominated: List[List[int]] = [[] for _ in range(size)]
    domination_count = [0 for _ in range(size)]
    fronts: List[List[int]] = [[]]

    for i in range(size):
        for j in range(size):
            if i == j:
                continue
            if _dominates(population[i], population[j], directions):
                dominated[i].append(j)
            elif _dominates(population[j], population[i], directions):
                domination_count[i] += 1
        if domination_count[i] == 0:
            fronts[0].append(i)

    current = 0
    while current < len(fronts) and fronts[current]:
        next_front: List[int] = []
        for idx in fronts[current]:
            for dom_idx in dominated[idx]:
                domination_count[dom_idx] -= 1
                if domination_count[dom_idx] == 0:
                    next_front.append(dom_idx)
        current += 1
        if next_front:
            fronts.append(next_front)

    return fronts


def _assign_crowding_distance(
    population: Sequence[Dict[str, Any]],
    front: Sequence[int],
    directions: Mapping[str, str],
) -> None:
    if not front:
        return

    for idx in front:
        population[idx]["crowding_distance"] = 0.0

    if len(front) <= 2:
        for idx in front:
            population[idx]["crowding_distance"] = float("inf")
        return

    for objective_name, direction in directions.items():
        values = []
        for idx in front:
            values.append(
                (idx, _objective_value(population[idx], objective_name, direction))
            )
        finite_values = [
            value for _, value in values if value not in (float("inf"), float("-inf"))
        ]
        if len(finite_values) < 2:
            continue
        sorted_by_value = sorted(values, key=lambda item: item[1])
        min_value = sorted_by_value[0][1]
        max_value = sorted_by_value[-1][1]
        span = max_value - min_value
        if span <= 1e-14:
            continue
        population[sorted_by_value[0][0]]["crowding_distance"] = float("inf")
        population[sorted_by_value[-1][0]]["crowding_distance"] = float("inf")
        for pos in range(1, len(sorted_by_value) - 1):
            idx = sorted_by_value[pos][0]
            prev_val = sorted_by_value[pos - 1][1]
            next_val = sorted_by_value[pos + 1][1]
            current = float(population[idx].get("crowding_distance", 0.0))
            if current == float("inf"):
                continue
            population[idx]["crowding_distance"] = current + (
                (next_val - prev_val) / span
            )


def _annotate_population(
    population: Sequence[Dict[str, Any]],
    directions: Mapping[str, str],
) -> List[List[int]]:
    fronts = _fast_non_dominated_sort(population, directions)
    for rank, front in enumerate(fronts):
        for idx in front:
            population[idx]["front_rank"] = rank
        _assign_crowding_distance(population, front, directions)
    return fronts


def _environmental_selection(
    population: Sequence[Dict[str, Any]],
    *,
    population_size: int,
    directions: Mapping[str, str],
) -> List[Dict[str, Any]]:
    if not population:
        return []
    fronts = _annotate_population(population, directions)
    selected: List[Dict[str, Any]] = []
    for front in fronts:
        front_candidates = [population[idx] for idx in front]
        if len(selected) + len(front_candidates) <= population_size:
            selected.extend(front_candidates)
            continue
        front_sorted = sorted(
            front_candidates,
            key=lambda cand: (
                float(cand.get("crowding_distance", 0.0)),
                -float(cand.get("score", float("inf"))),
            ),
            reverse=True,
        )
        selected.extend(front_sorted[: population_size - len(selected)])
        break
    return list(selected)


def _crowded_tournament(
    population: Sequence[Dict[str, Any]],
    rng: random.Random,
) -> Dict[str, Any]:
    if len(population) == 1:
        return population[0]
    idx_a = rng.randrange(len(population))
    idx_b = rng.randrange(len(population))
    while idx_b == idx_a and len(population) > 1:
        idx_b = rng.randrange(len(population))
    cand_a = population[idx_a]
    cand_b = population[idx_b]
    rank_a = int(cand_a.get("front_rank", 10**9))
    rank_b = int(cand_b.get("front_rank", 10**9))
    if rank_a < rank_b:
        return cand_a
    if rank_b < rank_a:
        return cand_b
    crowd_a = float(cand_a.get("crowding_distance", 0.0))
    crowd_b = float(cand_b.get("crowding_distance", 0.0))
    if crowd_a > crowd_b:
        return cand_a
    if crowd_b > crowd_a:
        return cand_b
    score_a = float(cand_a.get("score", float("inf")))
    score_b = float(cand_b.get("score", float("inf")))
    if score_a <= score_b:
        return cand_a
    return cand_b


def _requirement_int(requirements: Mapping[str, Any], key: str, default: int) -> int:
    value = requirements.get(key, default)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _requirement_float(
    requirements: Mapping[str, Any],
    key: str,
    default: float,
) -> float:
    value = requirements.get(key, default)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _genome_from_candidate(
    candidate: Mapping[str, Any],
    *,
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
    discrete_choices: Sequence[DiscreteChoice],
) -> Tuple[List[float], List[int]]:
    raw_cont = candidate.get("_continuous_vector")
    if (
        isinstance(raw_cont, list)
        and len(raw_cont) == len(param_keys)
        and all(isinstance(value, (int, float)) for value in raw_cont)
    ):
        continuous = [float(value) for value in raw_cont]
    else:
        config = candidate.get("configuration")
        config_map = config if isinstance(config, Mapping) else {}
        continuous = _vector_from_config(config_map, param_keys, ranges)

    raw_cat = candidate.get("_categorical_indices")
    if (
        isinstance(raw_cat, list)
        and len(raw_cat) == len(discrete_choices)
        and all(isinstance(value, int) for value in raw_cat)
    ):
        categorical = [int(value) for value in raw_cat]
    else:
        config = candidate.get("configuration")
        config_map = config if isinstance(config, Mapping) else {}
        categorical = _categorical_indices_from_config(config_map, discrete_choices)
    return continuous, categorical


def _evaluate_genomes(
    genomes: Sequence[Tuple[Sequence[float], Sequence[int]]],
    *,
    base_config: Mapping[str, Any],
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
    discrete_choices: Sequence[DiscreteChoice],
    skeleton: SkeletonContract,
    baseline_kpis: Mapping[str, Any],
    requirements: Mapping[str, Any],
    objective_weights: Mapping[str, Any],
    directions: Mapping[str, str],
    architecture_candidate_id: str,
    package_scoped_runtime: bool,
    compiled_custom_components: Sequence[Mapping[str, Any]] | None,
) -> List[Dict[str, Any]]:
    evaluated: List[Dict[str, Any]] = []
    for continuous, categorical in genomes:
        candidate_config = _config_from_mixed_genome(
            base_config,
            param_keys,
            ranges,
            continuous,
            discrete_choices,
            categorical,
        )
        candidate = _evaluate_candidate(
            candidate_config,
            skeleton=skeleton,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            objective_weights=objective_weights,
            directions=directions,
            architecture_candidate_id=architecture_candidate_id,
            package_scoped_runtime=package_scoped_runtime,
            compiled_custom_components=compiled_custom_components,
        )
        candidate["_continuous_vector"] = [float(value) for value in continuous]
        candidate["_categorical_indices"] = [int(value) for value in categorical]
        evaluated.append(candidate)
    return evaluated


def _optimize_discrete_configuration(
    base_config: Mapping[str, Any],
    discrete_choices: Sequence[DiscreteChoice],
    *,
    architecture_candidate_id: str,
    skeleton: SkeletonContract,
    baseline_kpis: Mapping[str, Any],
    requirements: Mapping[str, Any],
    objective_weights: Mapping[str, Any],
    directions: Mapping[str, str],
    rng: random.Random,
    population_size: int,
    max_generations: int,
    crossover_probability: float,
    mutation_probability: float | None,
    categorical_mutation_probability: float | None,
    eta_c: float,
    eta_m: float,
    package_scoped_runtime: bool,
    compiled_custom_components: Sequence[Mapping[str, Any]] | None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if not skeleton.parameter_bounds and not discrete_choices:
        single = _evaluate_candidate(
            copy.deepcopy(dict(base_config)),
            skeleton=skeleton,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            objective_weights=objective_weights,
            directions=directions,
            architecture_candidate_id=architecture_candidate_id,
            package_scoped_runtime=package_scoped_runtime,
            compiled_custom_components=compiled_custom_components,
        )
        return [single], [single]

    param_keys, ranges = _bounds_from_mapping(skeleton.parameter_bounds)
    init_genomes = _mixed_population_seed(
        population_size,
        ranges=ranges,
        discrete_choices=discrete_choices,
        base_config=base_config,
        rng=rng,
    )
    population = _evaluate_genomes(
        init_genomes,
        base_config=base_config,
        param_keys=param_keys,
        ranges=ranges,
        discrete_choices=discrete_choices,
        skeleton=skeleton,
        baseline_kpis=baseline_kpis,
        requirements=requirements,
        objective_weights=objective_weights,
        directions=directions,
        architecture_candidate_id=architecture_candidate_id,
        package_scoped_runtime=package_scoped_runtime,
        compiled_custom_components=compiled_custom_components,
    )
    all_evaluations = list(population)

    for _ in range(max_generations):
        _annotate_population(population, directions)
        offspring_genomes: List[Tuple[List[float], List[int]]] = []
        while len(offspring_genomes) < population_size:
            parent1 = _crowded_tournament(population, rng)
            parent2 = _crowded_tournament(population, rng)
            p1_cont, p1_cat = _genome_from_candidate(
                parent1,
                param_keys=param_keys,
                ranges=ranges,
                discrete_choices=discrete_choices,
            )
            p2_cont, p2_cat = _genome_from_candidate(
                parent2,
                param_keys=param_keys,
                ranges=ranges,
                discrete_choices=discrete_choices,
            )

            child1_cont, child2_cont = _sbx_crossover(
                p1_cont,
                p2_cont,
                ranges,
                rng,
                eta_c=eta_c,
                crossover_probability=crossover_probability,
            )
            child1_cat, child2_cat = _uniform_categorical_crossover(
                p1_cat,
                p2_cat,
                rng,
                crossover_probability=crossover_probability,
            )

            child1_cont = _polynomial_mutation(
                child1_cont,
                ranges,
                rng,
                eta_m=eta_m,
                mutation_probability=mutation_probability,
            )
            child2_cont = _polynomial_mutation(
                child2_cont,
                ranges,
                rng,
                eta_m=eta_m,
                mutation_probability=mutation_probability,
            )
            child1_cat = _categorical_mutation(
                child1_cat,
                discrete_choices,
                rng,
                mutation_probability=categorical_mutation_probability,
            )
            child2_cat = _categorical_mutation(
                child2_cat,
                discrete_choices,
                rng,
                mutation_probability=categorical_mutation_probability,
            )

            offspring_genomes.append((child1_cont, child1_cat))
            if len(offspring_genomes) < population_size:
                offspring_genomes.append((child2_cont, child2_cat))

        offspring = _evaluate_genomes(
            offspring_genomes,
            base_config=base_config,
            param_keys=param_keys,
            ranges=ranges,
            discrete_choices=discrete_choices,
            skeleton=skeleton,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            objective_weights=objective_weights,
            directions=directions,
            architecture_candidate_id=architecture_candidate_id,
            package_scoped_runtime=package_scoped_runtime,
            compiled_custom_components=compiled_custom_components,
        )
        all_evaluations.extend(offspring)
        combined = list(population) + offspring
        population = _environmental_selection(
            combined, population_size=population_size, directions=directions
        )

    _annotate_population(population, directions)
    return population, all_evaluations


def run_mixed_nsga2(
    skeleton_contract: SkeletonContract | Mapping[str, Any] | Sequence[Dict[str, Any]],
    *,
    baseline_kpis: Mapping[str, Any] | None = None,
    requirements: Mapping[str, Any] | None = None,
    seed: int = 0,
) -> Dict[str, Any]:
    """Run Stage-2 mixed-variable NSGA-II optimization over skeleton-derived space."""
    if isinstance(skeleton_contract, Sequence) and not isinstance(
        skeleton_contract, (dict, SkeletonContract)
    ):
        candidates = list(skeleton_contract)
        pareto = select_pareto_front(candidates)
        return {
            "pareto_frontier": pareto,
            "best_candidate": pareto[0] if pareto else None,
        }

    baseline_kpis = dict(baseline_kpis or {})
    requirements = dict(requirements or {})
    skeleton = _coerce_skeleton(skeleton_contract)

    compiled_scoring_plan = requirements.get("compiled_scoring_plan")
    if isinstance(compiled_scoring_plan, Mapping):
        objective_weights = {
            str(key): float(value)
            for key, value in dict(
                compiled_scoring_plan.get("objective_weights", {}) or {}
            ).items()
        } or {"blocksim_fit_error": 1.0}
        directions = {
            str(key): str(value)
            for key, value in dict(
                compiled_scoring_plan.get("objective_directions", {}) or {}
            ).items()
        } or objective_directions(objective_weights)
    else:
        objective_weights = dict(skeleton.objectives or {})
        if not objective_weights:
            objective_weights = {"blocksim_fit_error": 1.0}
        directions = objective_directions(objective_weights)

    max_discrete = max(1, _requirement_int(requirements, "max_discrete_configs", 16))
    max_architecture_candidates = max(
        1,
        _requirement_int(requirements, "max_architecture_candidates", max_discrete),
    )
    population_size = max(2, _requirement_int(requirements, "population_size", 12))
    max_generations = max(
        1,
        _requirement_int(
            requirements,
            "max_generations",
            _requirement_int(
                requirements,
                "optimizer_generations",
                _requirement_int(requirements, "ga_generations", 3),
            ),
        ),
    )
    pareto_size = max(1, _requirement_int(requirements, "pareto_size", 20))
    crossover_probability = min(
        1.0, max(0.0, _requirement_float(requirements, "crossover_probability", 0.9))
    )
    raw_mut_prob = requirements.get("mutation_probability")
    mutation_probability = _to_float(raw_mut_prob) if raw_mut_prob is not None else None
    if mutation_probability is not None:
        mutation_probability = min(1.0, max(0.0, mutation_probability))
    raw_cat_mut_prob = requirements.get("categorical_mutation_probability")
    categorical_mutation_probability = (
        _to_float(raw_cat_mut_prob) if raw_cat_mut_prob is not None else None
    )
    if categorical_mutation_probability is not None:
        categorical_mutation_probability = min(
            1.0,
            max(0.0, categorical_mutation_probability),
        )
    eta_c = _requirement_float(requirements, "sbx_eta", 20.0)
    eta_m = _requirement_float(requirements, "mutation_eta", 20.0)
    package_scoped_runtime = bool(requirements.get("package_scoped_runtime", False))
    compiled_custom_components = tuple(
        dict(item)
        for item in requirements.get("compiled_custom_components", []) or []
        if isinstance(item, Mapping)
    )

    rng = random.Random(int(seed))
    base = _base_configuration(skeleton)
    architecture_candidates = _architecture_configurations(
        base,
        skeleton=skeleton,
        requirements=requirements,
        max_candidates=max_architecture_candidates,
    )
    discrete_choices = _parse_discrete_choices(
        item for item in skeleton.discrete_choices if isinstance(item, dict)
    )

    all_candidates: List[Dict[str, Any]] = []
    final_population: List[Dict[str, Any]] = []
    total_discrete_configs = 0
    for arch_idx, arch in enumerate(architecture_candidates):
        total_discrete_configs += 1
        local_rng = random.Random(rng.randint(0, 2**31 - 1) + (arch_idx * 100003))
        pop, history = _optimize_discrete_configuration(
            arch.config,
            discrete_choices,
            architecture_candidate_id=arch.candidate_id,
            skeleton=skeleton,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            objective_weights=objective_weights,
            directions=directions,
            rng=local_rng,
            population_size=population_size,
            max_generations=max_generations,
            crossover_probability=crossover_probability,
            mutation_probability=mutation_probability,
            categorical_mutation_probability=categorical_mutation_probability,
            eta_c=eta_c,
            eta_m=eta_m,
            package_scoped_runtime=package_scoped_runtime,
            compiled_custom_components=compiled_custom_components,
        )
        final_population.extend(pop)
        all_candidates.extend(history)

    selection_pool = all_candidates if all_candidates else final_population
    pareto_frontier = select_pareto_front(
        selection_pool,
        objective_directions=directions,
        max_size=pareto_size,
    )
    best_candidate = pareto_frontier[0] if pareto_frontier else None
    if best_candidate is None and selection_pool:
        selection_sorted = sorted(
            selection_pool, key=lambda item: float(item.get("score", float("inf")))
        )
        best_candidate = selection_sorted[0]

    return {
        "best_candidate": best_candidate,
        "pareto_frontier": pareto_frontier,
        "all_candidates": all_candidates,
        "total_evaluations": len(all_candidates),
        "summary": {
            "architecture_candidates": len(architecture_candidates),
            "discrete_configurations": total_discrete_configs,
            "discrete_variables": len(discrete_choices),
            "population_size": population_size,
            "max_generations": max_generations,
            "crossover_probability": crossover_probability,
            "mutation_probability": mutation_probability,
            "categorical_mutation_probability": categorical_mutation_probability,
            "objective_directions": directions,
            "optimizer_mode": "mixed_variable_nsga2",
            "simulation_lane": _simulation_lane(requirements),
        },
    }


__all__ = ["run_mixed_nsga2", "DiscreteChoice"]
