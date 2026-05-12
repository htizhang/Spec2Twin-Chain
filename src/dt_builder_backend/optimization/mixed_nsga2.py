"""Mixed-variable NSGA-II optimizer for Stage-2 design loop."""

from __future__ import annotations

import copy
from concurrent.futures import ProcessPoolExecutor
import random
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Mapping, Sequence, Tuple, cast

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.evaluation.runner import evaluate_configuration
from dt_builder_backend.optimization._telemetry import TelemetryWriter
from dt_builder_backend.packages.scoring import evaluate_scoring_plan
from dt_builder_backend.optimization.constraints import evaluate_constraints
from dt_builder_backend.optimization.objectives import (
    evaluate_objectives,
    objective_directions,
    scalarize_objectives,
)
from dt_builder_backend.optimization.pareto import select_pareto_front

from dt_builder_backend.optimization._evaluation import (
    _duration_ticks,
    _simulation_lane,
)
from dt_builder_backend.optimization._genome import (
    _apply_discrete_choice,
    _apply_parameter,
    _base_configuration,
    _bounds_from_mapping,
    _categorical_indices_from_config,
    _config_from_mixed_genome,
    _get_path,
    _set_path,
    _vector_from_config,
)
from dt_builder_backend.optimization._operators import (
    _categorical_mutation,
    _polynomial_mutation,
    _sbx_crossover,
    _uniform_categorical_crossover,
)
from dt_builder_backend.optimization._types import DiscreteChoice
from dt_builder_backend.optimization._selection import (
    _annotate_population,
    _assign_crowding_distance,
    _constraint_penalty,
    _crowded_tournament,
    _dominates,
    _environmental_selection,
    _fast_non_dominated_sort,
    _objective_value,
)


@dataclass(frozen=True)
class ArchitectureCandidate:
    """LLM-proposed architecture candidate with config overrides."""

    candidate_id: str
    config: Dict[str, Any]


def _telemetry_writer(requirements: Mapping[str, Any]) -> TelemetryWriter | None:
    writer = requirements.get("_telemetry_writer")
    if isinstance(writer, TelemetryWriter):
        return writer
    return None


def _candidate_evaluator(requirements: Mapping[str, Any]) -> Callable[..., Dict[str, Any]]:
    evaluator = requirements.get("_candidate_evaluator")
    if callable(evaluator):
        return cast(Callable[..., Dict[str, Any]], evaluator)
    return _evaluate_candidate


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


def _warm_start_seed_count(population_size: int, fraction: float) -> int:
    if fraction <= 0.0 or population_size <= 0:
        return 0
    return min(population_size, int(population_size * fraction))


def _warm_start_genomes(
    candidates: Sequence[Mapping[str, Any]],
    *,
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
    discrete_choices: Sequence[DiscreteChoice],
) -> List[Tuple[List[float], List[int]]]:
    genomes: List[Tuple[List[float], List[int]]] = []
    seen: set[tuple[tuple[float, ...], tuple[int, ...]]] = set()
    for candidate in candidates:
        continuous, categorical = _genome_from_candidate(
            candidate,
            param_keys=param_keys,
            ranges=ranges,
            discrete_choices=discrete_choices,
        )
        key = (
            tuple(round(float(value), 12) for value in continuous),
            tuple(int(value) for value in categorical),
        )
        if key in seen:
            continue
        seen.add(key)
        genomes.append((continuous, categorical))
    return genomes


def _mixed_population_seed(
    population_size: int,
    *,
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
    discrete_choices: Sequence[DiscreteChoice],
    base_config: Mapping[str, Any],
    rng: random.Random,
    warm_start_candidates: Sequence[Mapping[str, Any]] = (),
    warm_start_fraction: float = 0.0,
) -> tuple[List[Tuple[List[float], List[int]]], int, int]:
    continuous = _latin_hypercube_population(population_size, ranges, rng)
    base_indices = _categorical_indices_from_config(base_config, discrete_choices)
    categorical = _initial_categorical_population(
        population_size,
        discrete_choices,
        base_indices,
        rng,
    )
    population = list(zip(continuous, categorical))

    available_warm_start = _warm_start_genomes(
        warm_start_candidates,
        param_keys=param_keys,
        ranges=ranges,
        discrete_choices=discrete_choices,
    )
    requested_seed_count = _warm_start_seed_count(population_size, warm_start_fraction)
    applied_seed_count = min(
        len(population),
        len(available_warm_start),
        requested_seed_count,
    )
    for idx in range(applied_seed_count):
        population[idx] = available_warm_start[idx]
    return population, len(available_warm_start), applied_seed_count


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


def _requirement_int_alias(
    requirements: Mapping[str, Any],
    keys: Sequence[str],
    default: int,
) -> int:
    for key in keys:
        if key in requirements:
            return _requirement_int(requirements, key, default)
    return default


def _primary_progress_contract(
    requirements: Mapping[str, Any],
    objective_weights: Mapping[str, Any],
    directions: Mapping[str, str],
) -> tuple[str, str]:
    compiled_scoring_plan = requirements.get("compiled_scoring_plan")
    if isinstance(compiled_scoring_plan, Mapping):
        metric = str(
            compiled_scoring_plan.get("primary_progress_metric", "blocksim_fit_error")
        )
        direction = str(
            dict(compiled_scoring_plan.get("objective_directions", {}) or {}).get(
                metric,
                compiled_scoring_plan.get("primary_progress_direction", "min"),
            )
        )
        return metric, direction
    metric = next(iter(dict(objective_weights).keys()), "blocksim_fit_error")
    return str(metric), str(dict(directions).get(metric, "min"))


def _candidate_progress_value(
    candidate: Mapping[str, Any],
    *,
    metric: str,
) -> float | None:
    score_evaluation = candidate.get("score_evaluation")
    if isinstance(score_evaluation, Mapping):
        primary_metric = str(
            score_evaluation.get("primary_progress_metric", metric)
        ).strip()
        primary_value = score_evaluation.get("primary_progress_value")
        if primary_metric == metric and isinstance(primary_value, (int, float)):
            return float(primary_value)
    objectives = candidate.get("objectives")
    if isinstance(objectives, Mapping):
        value = objectives.get(metric)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _best_progress_value(
    candidates: Sequence[Mapping[str, Any]],
    *,
    metric: str,
    direction: str,
) -> float | None:
    values = [
        value
        for value in (
            _candidate_progress_value(candidate, metric=metric)
            for candidate in candidates
        )
        if value is not None
    ]
    if not values:
        return None
    return max(values) if direction == "max" else min(values)


def _progress_improved(
    candidate: float | None,
    previous: float | None,
    *,
    direction: str,
    min_delta: float,
) -> bool:
    if candidate is None:
        return False
    if previous is None:
        return True
    delta = max(0.0, float(min_delta))
    if direction == "max":
        return candidate > previous + delta
    return candidate < previous - delta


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
    parallel_genomes: int = 1,
) -> List[Dict[str, Any]]:
    evaluator = _candidate_evaluator(requirements)
    if int(parallel_genomes) > 1 and len(genomes) > 1:
        max_workers = min(int(parallel_genomes), len(genomes))
        safe_requirements = {
            key: value
            for key, value in dict(requirements).items()
            if key != "_telemetry_writer"
        }
        tasks = [
            (
                [float(value) for value in continuous],
                [int(value) for value in categorical],
                dict(base_config),
                list(param_keys),
                list(ranges),
                list(discrete_choices),
                skeleton,
                dict(baseline_kpis),
                safe_requirements,
                dict(objective_weights),
                dict(directions),
                str(architecture_candidate_id),
                bool(package_scoped_runtime),
                [
                    dict(item)
                    for item in (compiled_custom_components or [])
                    if isinstance(item, Mapping)
                ],
            )
            for continuous, categorical in genomes
        ]
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            return list(executor.map(_evaluate_genome_task, tasks))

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
        candidate = evaluator(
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


def _evaluate_genome_task(task: tuple[Any, ...]) -> Dict[str, Any]:
    (
        continuous,
        categorical,
        base_config,
        param_keys,
        ranges,
        discrete_choices,
        skeleton,
        baseline_kpis,
        requirements,
        objective_weights,
        directions,
        architecture_candidate_id,
        package_scoped_runtime,
        compiled_custom_components,
    ) = task
    evaluator = _candidate_evaluator(requirements)
    candidate_config = _config_from_mixed_genome(
        base_config,
        param_keys,
        ranges,
        continuous,
        discrete_choices,
        categorical,
    )
    candidate = evaluator(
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
    return candidate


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
    parallel_genomes: int,
    warm_start_fraction: float = 0.0,
    warm_start_state: Mapping[str, Any] | None = None,
) -> tuple[
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    Dict[str, Any] | None,
    Dict[str, Any],
]:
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
        return (
            [single],
            [single],
            None,
            {
                "stop_reason": "single_evaluation",
                "generations_completed": 0,
                "max_generations": int(max_generations),
                "evaluations_used": 1,
                "evaluation_budget": 1,
            },
        )

    param_keys, ranges = _bounds_from_mapping(skeleton.parameter_bounds)
    primary_metric, primary_direction = _primary_progress_contract(
        requirements,
        objective_weights,
        directions,
    )
    convergence_patience = max(
        0,
        _requirement_int(requirements, "optimizer_convergence_patience", 0),
    )
    min_delta = max(
        0.0,
        _requirement_float(requirements, "optimizer_min_delta", 0.0),
    )
    max_evaluations = max(
        0,
        _requirement_int_alias(
            requirements,
            (
                "optimizer_max_evaluations",
                "max_evaluations",
                "n_max_evals",
                "n_max_eval",
            ),
            0,
        ),
    )
    warm_start_candidates = []
    if isinstance(warm_start_state, Mapping):
        warm_start_candidates = [
            item
            for item in warm_start_state.get("frontier", []) or []
            if isinstance(item, Mapping)
        ]
    init_genomes, available_seed_count, applied_seed_count = _mixed_population_seed(
        population_size,
        param_keys=param_keys,
        ranges=ranges,
        discrete_choices=discrete_choices,
        base_config=base_config,
        rng=rng,
        warm_start_candidates=warm_start_candidates,
        warm_start_fraction=warm_start_fraction,
    )
    if max_evaluations > 0:
        init_genomes = init_genomes[: max(1, min(len(init_genomes), max_evaluations))]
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
        parallel_genomes=parallel_genomes,
    )
    all_evaluations = list(population)
    generations_completed = 0
    stop_reason = "max_generations"
    best_progress_value = _best_progress_value(
        all_evaluations,
        metric=primary_metric,
        direction=primary_direction,
    )
    no_improvement_generations = 0

    for _ in range(max_generations):
        if max_evaluations > 0 and len(all_evaluations) >= max_evaluations:
            stop_reason = "max_evaluations"
            break
        _annotate_population(population, directions)
        offspring_genomes: List[Tuple[List[float], List[int]]] = []
        offspring_target_count = population_size
        if max_evaluations > 0:
            remaining_evaluations = max(0, max_evaluations - len(all_evaluations))
            offspring_target_count = min(population_size, remaining_evaluations)
        while len(offspring_genomes) < offspring_target_count:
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
            if len(offspring_genomes) < offspring_target_count:
                offspring_genomes.append((child2_cont, child2_cat))

        if not offspring_genomes:
            stop_reason = "max_evaluations"
            break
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
            parallel_genomes=parallel_genomes,
        )
        all_evaluations.extend(offspring)
        combined = list(population) + offspring
        population = _environmental_selection(
            combined, population_size=population_size, directions=directions
        )
        generations_completed += 1
        current_best = _best_progress_value(
            all_evaluations,
            metric=primary_metric,
            direction=primary_direction,
        )
        if _progress_improved(
            current_best,
            best_progress_value,
            direction=primary_direction,
            min_delta=min_delta,
        ):
            best_progress_value = current_best
            no_improvement_generations = 0
        else:
            no_improvement_generations += 1
        if max_evaluations > 0 and len(all_evaluations) >= max_evaluations:
            stop_reason = "max_evaluations"
            break
        if (
            convergence_patience > 0
            and no_improvement_generations >= convergence_patience
        ):
            stop_reason = "plateau"
            break

    _annotate_population(population, directions)
    warm_start_summary = None
    if warm_start_fraction > 0.0:
        warm_start_summary = {
            "fraction": float(warm_start_fraction),
            "requested_seed_count": _warm_start_seed_count(
                population_size, warm_start_fraction
            ),
            "available_seed_count": int(available_seed_count),
            "applied_seed_count": int(applied_seed_count),
            "source": ("previous_frontier" if applied_seed_count > 0 else "cold_start"),
        }
    return (
        population,
        all_evaluations,
        warm_start_summary,
        {
            "stop_reason": stop_reason,
            "generations_completed": int(generations_completed),
            "max_generations": int(max_generations),
            "progress_metric": primary_metric,
            "progress_direction": primary_direction,
            "best_progress_value": best_progress_value,
            "convergence_patience": int(convergence_patience),
            "min_delta": float(min_delta),
            "evaluations_used": len(all_evaluations),
            "evaluation_budget": (
                min(
                    int(max_evaluations),
                    int(population_size) * (int(max_generations) + 1),
                )
                if max_evaluations > 0
                else int(population_size) * (int(max_generations) + 1)
            ),
        },
    )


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
    global_max_evaluations = max(
        0,
        _requirement_int_alias(
            requirements,
            (
                "optimizer_max_evaluations",
                "max_evaluations",
                "n_max_evals",
                "n_max_eval",
            ),
            0,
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
    parallel_genomes = max(1, _requirement_int(requirements, "parallel_genomes", 1))
    warm_start_fraction = min(
        1.0,
        max(0.0, _requirement_float(requirements, "warm_start_fraction", 0.0)),
    )
    warm_start_state = (
        requirements.get("warm_start_state")
        if isinstance(requirements.get("warm_start_state"), dict)
        else None
    )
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
    telemetry_writer = _telemetry_writer(requirements)
    if telemetry_writer is not None:
        telemetry_writer.emit(
            "optimizer_started",
            command="stage2_optimizer",
            seed=int(seed),
            architecture_candidates=len(architecture_candidates),
            population_size=int(population_size),
            max_generations=int(max_generations),
        )
    discrete_choices = _parse_discrete_choices(
        item for item in skeleton.discrete_choices if isinstance(item, dict)
    )

    all_candidates: List[Dict[str, Any]] = []
    final_population: List[Dict[str, Any]] = []
    total_discrete_configs = 0
    warm_start_summary: Dict[str, Any] | None = None
    stop_summaries: List[Dict[str, Any]] = []
    for arch_idx, arch in enumerate(architecture_candidates):
        if (
            global_max_evaluations > 0
            and len(all_candidates) >= global_max_evaluations
        ):
            break
        arch_requirements = requirements
        if global_max_evaluations > 0:
            remaining_evaluations = max(
                0, int(global_max_evaluations) - len(all_candidates)
            )
            if remaining_evaluations <= 0:
                break
            arch_requirements = {
                **dict(requirements),
                "optimizer_max_evaluations": remaining_evaluations,
            }
        total_discrete_configs += 1
        local_rng = random.Random(rng.randint(0, 2**31 - 1) + (arch_idx * 100003))
        pop, history, arch_warm_start_summary, arch_stop_summary = (
            _optimize_discrete_configuration(
                arch.config,
                discrete_choices,
                architecture_candidate_id=arch.candidate_id,
                skeleton=skeleton,
                baseline_kpis=baseline_kpis,
                requirements=arch_requirements,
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
                parallel_genomes=parallel_genomes,
                warm_start_fraction=warm_start_fraction,
                warm_start_state=warm_start_state,
            )
        )
        final_population.extend(pop)
        all_candidates.extend(history)
        stop_summaries.append(
            {
                **dict(arch_stop_summary),
                "architecture_candidate_id": arch.candidate_id,
            }
        )
        if warm_start_summary is None and arch_warm_start_summary is not None:
            warm_start_summary = dict(arch_warm_start_summary)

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
    if warm_start_state is not None and warm_start_fraction > 0.0:
        warm_start_state["frontier"] = [
            copy.deepcopy(item) for item in pareto_frontier if isinstance(item, Mapping)
        ]
        warm_start_state["source"] = "previous_frontier"
    if telemetry_writer is not None:
        telemetry_writer.emit(
            "optimizer_completed",
            command="stage2_optimizer",
            total_evaluations=len(all_candidates),
            architecture_candidates=len(architecture_candidates),
            stop_reason=(
                stop_summaries[0].get("stop_reason")
                if len(stop_summaries) == 1
                else "multiple_architecture_candidates"
            ),
            best_candidate_id=str(
                dict(best_candidate or {}).get("architecture_candidate_id", "default")
            ),
        )

    aggregate_stop_reason = (
        "max_evaluations"
        if global_max_evaluations > 0
        and len(all_candidates) >= global_max_evaluations
        else (
            str(stop_summaries[0].get("stop_reason"))
            if len(stop_summaries) == 1
            else "multiple_architecture_candidates"
        )
    )
    generations_completed = (
        max(int(item.get("generations_completed", 0)) for item in stop_summaries)
        if stop_summaries
        else 0
    )
    evaluation_budget = sum(
        int(item.get("evaluation_budget", 0)) for item in stop_summaries
    )
    if global_max_evaluations > 0:
        evaluation_budget = int(global_max_evaluations)

    result = {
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
            "parallel_genomes": parallel_genomes,
            "stop_reason": aggregate_stop_reason,
            "generations_completed": generations_completed,
            "evaluations_used": len(all_candidates),
            "evaluation_budget": evaluation_budget,
            "architecture_stop_summaries": stop_summaries,
        },
    }
    if warm_start_summary is not None:
        result["summary"]["warm_start"] = warm_start_summary
    return result


__all__ = [
    "run_mixed_nsga2",
    "DiscreteChoice",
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
]
