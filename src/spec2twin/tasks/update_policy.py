"""Deterministic non-LLM policy-update evaluation for Part 2.3."""

from __future__ import annotations

import json
import math
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from spec2twin.llm import LlmConfig, LlmResult, run_claude, run_codex
from spec2twin.tasks.inclusion import (
    PARAMETER_LIMITS,
    POLICY_FAMILIES,
    UPDATE_POLICY_FIXTURE_SPEC,
    InclusionScenario,
    evaluate_inclusion,
    load_inclusion_scenarios,
    write_fixtures,
)
from spec2twin.twin import CalibratedTwin
from spec2twin.values import check_parameters, finite_number, required_mapping

NON_LLM_POLICIES = (
    "never_update",
    "rule_based_gsmp_selective",
    "always_update",
)


@dataclass(frozen=True, slots=True)
class DynamicEpisode:
    hour: int
    review_clock: str
    period_label: str
    scenario: InclusionScenario


@dataclass(frozen=True, slots=True)
class UpdatePolicyResult:
    policy_scores: dict[str, dict[str, object]]
    paper_rows: list[dict[str, object]]


@dataclass(frozen=True, slots=True)
class LlmUpdatePolicyResult:
    status: str
    policy_score: dict[str, object] | None
    calls: tuple[LlmResult, ...]
    error: str | None


@dataclass(frozen=True, slots=True)
class _Inputs:
    config: Mapping[str, object]
    llm_name: str
    llm_config: LlmConfig
    path: Mapping[str, object]
    scenarios: Mapping[str, InclusionScenario]


@dataclass(frozen=True, slots=True)
class _Optimization:
    policy: dict[str, float]
    accepted: bool


def _read_object(path: Path) -> Mapping[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return required_mapping(payload, frozenset(), str(path))


def _exact_mapping(
    value: object,
    names: frozenset[str],
    label: str,
) -> Mapping[str, object]:
    mapping = required_mapping(value, names, label)
    unknown = set(mapping) - names
    if unknown:
        raise ValueError(f"{label} has unknown keys: {', '.join(sorted(unknown))}")
    return mapping


def _mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("mean requires at least one value")
    return statistics.fmean(values)


def _validate_nested_config(config: Mapping[str, object]) -> None:
    _exact_mapping(
        config["review"],
        frozenset({"daily_period_hours"}),
        "review",
    )
    _exact_mapping(
        config["validity_bands"],
        frozenset({"base_fee_mean_gwei", "mempool_pressure_mean"}),
        "validity_bands",
    )
    _exact_mapping(
        config["rule_based_controller"],
        frozenset(
            {
                "fast_update_persistence_hours",
                "full_update_persistence_hours",
                "minimum_hours_between_updates",
            }
        ),
        "rule_based_controller",
    )
    optimizer = _exact_mapping(
        config["optimizer"],
        frozenset(
            {
                "calibration_window_hours",
                "candidate_budget_per_invocation",
                "local_candidate_fraction",
                "minimum_improvement",
                "random_seed_salt",
                "local_multiplicative_sigma",
                "local_urgency_sigma",
                "local_retry_sigma",
                "local_horizon_sigma",
                "warm_starts",
            }
        ),
        "optimizer",
    )
    warm_starts = optimizer["warm_starts"]
    if not isinstance(warm_starts, list):
        raise ValueError("optimizer.warm_starts must be an array")
    for index, raw in enumerate(warm_starts):
        warm_start = _exact_mapping(
            raw,
            frozenset({"id", "configuration"}),
            f"optimizer.warm_starts[{index}]",
        )
        parameter_ranges = config["parameter_ranges"]
        if not isinstance(parameter_ranges, Mapping):
            raise ValueError("parameter_ranges must be an object")
        _exact_mapping(
            warm_start["configuration"],
            frozenset(parameter_ranges),
            f"optimizer.warm_starts[{index}].configuration",
        )
    _exact_mapping(
        config["guardrails"],
        frozenset({"maximum_invalid_replacements", "minimum_inclusion_probability"}),
        "guardrails",
    )
    objective = _exact_mapping(
        config["objective"],
        frozenset(
            {
                "soft_inclusion_target",
                "reliability_deficit_weight",
                "target_miss_weight",
                "fee_paid_weight",
                "overpayment_weight",
                "weights",
            }
        ),
        "objective",
    )
    _exact_mapping(
        objective["weights"],
        frozenset({"reliability", "fee", "stability"}),
        "objective.weights",
    )


def _load_inputs(config_path: Path) -> _Inputs:
    top_level = frozenset(
        {
            "kind",
            "llm",
            "policies",
            "seeds",
            "path_file",
            "scenarios",
            "policy_family",
            "starting_policy",
            "parameter_ranges",
            "update_parameters",
            "review",
            "validity_bands",
            "rule_based_controller",
            "optimizer",
            "guardrails",
            "objective",
        }
    )
    config = _exact_mapping(_read_object(config_path), top_level, str(config_path))
    if config["kind"] != "update_policy":
        raise ValueError("kind must be update_policy")
    raw_llm = _exact_mapping(
        config["llm"],
        frozenset({"name", "model", "reasoning_effort", "timeout_seconds"}),
        "llm",
    )
    if raw_llm["name"] not in ("codex", "claude"):
        raise ValueError(f"unknown llm: {raw_llm['name']!r}")
    llm_config = LlmConfig(
        model=raw_llm["model"],
        reasoning_effort=raw_llm["reasoning_effort"],
        timeout_seconds=raw_llm["timeout_seconds"],
    )
    _validate_nested_config(config)
    if tuple(config["policies"]) != NON_LLM_POLICIES:
        raise ValueError("policies must list the three non-LLM arms in order")
    seeds = config["seeds"]
    if (
        not isinstance(seeds, list)
        or not seeds
        or any(not isinstance(seed, int) or isinstance(seed, bool) for seed in seeds)
    ):
        raise ValueError("seeds must be a non-empty integer array")

    groups = _exact_mapping(
        config["update_parameters"],
        frozenset({"fast", "full"}),
        "update_parameters",
    )
    fast_parameters = groups["fast"]
    full_parameters = groups["full"]
    if (
        not isinstance(fast_parameters, list)
        or not isinstance(full_parameters, list)
        or not fast_parameters
        or not full_parameters
        or not all(isinstance(name, str) for name in full_parameters)
        or full_parameters[: len(fast_parameters)] != fast_parameters
        or len(set(full_parameters)) != len(full_parameters)
        or not set(PARAMETER_LIMITS) <= set(full_parameters)
    ):
        raise ValueError("update_parameters must define ordered fast and full sets")
    candidate_parameters = frozenset(full_parameters)
    starting = required_mapping(
        config["starting_policy"],
        candidate_parameters,
        "starting_policy",
    )
    if set(starting) != candidate_parameters:
        raise ValueError("starting_policy must contain every candidate parameter")
    check_parameters(
        {name: starting[name] for name in PARAMETER_LIMITS},
        PARAMETER_LIMITS,
    )
    family = config["policy_family"]
    if not isinstance(family, str) or family not in POLICY_FAMILIES:
        raise ValueError(f"unknown policy family: {family!r}")
    if family == "static_cost_balanced":
        # A static policy is the adaptive-urgency policy with zero urgency gain.
        config = {
            **config,
            "policy_family": "adaptive_urgency",
            "starting_policy": {**starting, "inclusion_urgency_gain": 0.0},
        }
    ranges = required_mapping(
        config["parameter_ranges"],
        candidate_parameters,
        "parameter_ranges",
    )
    if set(ranges) != candidate_parameters:
        raise ValueError("parameter_ranges must contain every candidate parameter")
    for name in full_parameters:
        raw = ranges[name]
        if not isinstance(raw, list) or len(raw) != 2:
            raise ValueError(f"parameter_ranges.{name} must be a two-value array")
        lower = finite_number(raw[0], f"parameter_ranges.{name}[0]")
        upper = finite_number(raw[1], f"parameter_ranges.{name}[1]")
        hard_limits = PARAMETER_LIMITS.get(name)
        if lower > upper or (
            hard_limits is not None
            and (lower < hard_limits[0] or upper > hard_limits[1])
        ):
            raise ValueError(f"parameter_ranges.{name} is outside hard limits")

    raw_scenarios = config["scenarios"]
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        raise ValueError("scenarios must be a non-empty array")
    scenario_paths: list[Path] = []
    classes: list[str] = []
    for index, raw in enumerate(raw_scenarios):
        item = _exact_mapping(
            raw,
            frozenset({"class", "path"}),
            f"scenarios[{index}]",
        )
        scenario_class = item["class"]
        relative_path = item["path"]
        if not isinstance(scenario_class, str) or not scenario_class:
            raise ValueError(f"scenarios[{index}].class must be a non-empty string")
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError(f"scenarios[{index}].path must be a non-empty string")
        if Path(relative_path).is_absolute():
            raise ValueError(f"scenarios[{index}].path must be relative")
        classes.append(scenario_class)
        scenario_paths.append(config_path.parent / relative_path)
    scenarios = load_inclusion_scenarios(tuple(scenario_paths))
    if tuple(item.scenario_class for item in scenarios) != tuple(classes):
        raise ValueError("scenario classes do not match their configured paths")
    if len(set(classes)) != len(classes):
        raise ValueError("scenario classes must be unique")

    path_name = config["path_file"]
    if not isinstance(path_name, str) or not path_name:
        raise ValueError("path_file must be a non-empty string")
    if Path(path_name).is_absolute():
        raise ValueError("path_file must be relative")
    path = _exact_mapping(
        _read_object(config_path.parent / path_name),
        frozenset({"horizon_hours", "periods", "stochastic_variation"}),
        "path data",
    )
    return _Inputs(
        config=config,
        llm_name=str(raw_llm["name"]),
        llm_config=llm_config,
        path=path,
        scenarios=dict(zip(classes, scenarios, strict=True)),
    )


def _period_for_hour(
    hour: int,
    periods: Sequence[Mapping[str, object]],
) -> Mapping[str, object]:
    matches = [
        period
        for period in periods
        if int(period["start_hour"]) <= hour <= int(period["end_hour"])
    ]
    if len(matches) != 1:
        raise ValueError(f"hour {hour} must be covered by exactly one period")
    return matches[0]


def _generate_path(inputs: _Inputs, seed: int) -> tuple[DynamicEpisode, ...]:
    horizon = inputs.path["horizon_hours"]
    if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon <= 0:
        raise ValueError("horizon_hours must be a positive integer")
    periods = inputs.path["periods"]
    if not isinstance(periods, list) or not periods:
        raise ValueError("periods must be a non-empty array")
    variation = required_mapping(
        inputs.path["stochastic_variation"],
        frozenset(
            {
                "base_fee_multiplicative_sigma",
                "pressure_additive_sigma",
                "period_base_fee_scale",
                "period_pressure_shift",
            }
        ),
        "stochastic_variation",
    )
    daily_period = int(
        required_mapping(
            inputs.config["review"],
            frozenset({"daily_period_hours"}),
            "review",
        )["daily_period_hours"]
    )
    rng = random.Random(seed)
    episodes: list[DynamicEpisode] = []
    for hour in range(1, horizon + 1):
        period = _period_for_hour(hour, periods)
        cycle = period["scenario_cycle"]
        if not isinstance(cycle, list) or not cycle:
            raise ValueError("each period needs a non-empty scenario_cycle")
        start_hour = int(period["start_hour"])
        scenario_class = str(cycle[(hour - start_hour) % len(cycle)])
        if scenario_class not in inputs.scenarios:
            raise ValueError(f"unknown path scenario class: {scenario_class}")
        source = inputs.scenarios[scenario_class]
        label = str(period["label"])
        base_sigma = float(variation["base_fee_multiplicative_sigma"])
        pressure_sigma = float(variation["pressure_additive_sigma"])
        base_scale = float(variation["period_base_fee_scale"][label])
        pressure_shift = float(variation["period_pressure_shift"][label])
        base_noise = max(0.85, min(1.15, rng.gauss(1.0, base_sigma)))
        base_trace = tuple(
            max(0.01, value * base_scale * base_noise)
            for value in source.base_fee_gwei_trace
        )
        pressure_trace = tuple(
            max(0.0, min(1.0, value + pressure_shift + rng.gauss(0.0, pressure_sigma)))
            for value in source.mempool_pressure_trace
        )
        scenario = replace(
            source,
            scenario_id=f"{source.scenario_id}_hour_{hour:02d}",
            base_fee_gwei_trace=base_trace,
            mempool_pressure_trace=pressure_trace,
        )
        episodes.append(
            DynamicEpisode(
                hour=hour,
                review_clock="daily" if hour % daily_period == 0 else "hourly",
                period_label=label,
                scenario=scenario,
            )
        )
    return tuple(episodes)


def _minimum_sufficient_fee(scenario: InclusionScenario) -> float:
    required = max(0.8, scenario.min_required_inclusion_prob)
    for point in sorted(
        scenario.reference_inclusion_curve,
        key=lambda item: item.fee_gwei,
    ):
        if point.inclusion_probability >= required:
            return point.fee_gwei
    return max(point.fee_gwei for point in scenario.reference_inclusion_curve)


def _evaluate_policy(
    policy: Mapping[str, float],
    scenario: InclusionScenario,
    family: str,
) -> dict[str, object]:
    result = evaluate_inclusion(
        (scenario,),
        family,
        {name: policy[name] for name in PARAMETER_LIMITS},
    )
    row = dict(result.optimized_rows[0])
    row["fee_budget_cap_gwei"] = scenario.fee_budget_cap_gwei
    row["min_sufficient_fee_gwei"] = _minimum_sufficient_fee(scenario)
    return row


def _operational_score(
    outcomes: Sequence[Mapping[str, object]],
    objective: Mapping[str, object],
) -> dict[str, float]:
    if not outcomes:
        raise ValueError("operational score requires at least one outcome")
    soft_target = float(objective["soft_inclusion_target"])
    reliability_deficits = [
        max(0.0, soft_target - float(row["inclusion_prob_at_horizon"]))
        / max(soft_target, 1e-12)
        for row in outcomes
    ]
    misses = [
        float(
            float(row["inclusion_prob_at_horizon"])
            < float(row["required_inclusion_prob"])
        )
        for row in outcomes
    ]
    reliability = float(objective["reliability_deficit_weight"]) * _mean(
        reliability_deficits
    ) + float(objective["target_miss_weight"]) * _mean(misses)
    fee_ratios = [
        float(row["fee_paid_gwei"]) / max(float(row["fee_budget_cap_gwei"]), 1e-12)
        for row in outcomes
    ]
    overpayment_ratios = [
        float(row["overpayment_gwei"]) / max(float(row["min_sufficient_fee_gwei"]), 1.0)
        for row in outcomes
    ]
    fee = float(objective["fee_paid_weight"]) * _mean(fee_ratios) + float(
        objective["overpayment_weight"]
    ) * _mean(overpayment_ratios)
    probabilities = [float(row["inclusion_prob_at_horizon"]) for row in outcomes]
    level_variation = (
        statistics.pstdev(probabilities) if len(probabilities) > 1 else 0.0
    )
    transition_variation = (
        _mean(
            [
                abs(right - left)
                for left, right in zip(
                    probabilities,
                    probabilities[1:],
                    strict=False,
                )
            ]
        )
        if len(probabilities) > 1
        else 0.0
    )
    stability = 0.5 * level_variation + 0.5 * transition_variation
    weights = objective["weights"]
    total = (
        float(weights["reliability"]) * reliability
        + float(weights["fee"]) * fee
        + float(weights["stability"]) * stability
    )
    return {
        "L_reliability": reliability,
        "L_fee": fee,
        "L_stability": stability,
        "J_operational": total,
    }


def _validity_status(
    episode: DynamicEpisode,
    config: Mapping[str, object],
) -> str:
    bands = required_mapping(
        config["validity_bands"],
        frozenset({"base_fee_mean_gwei", "mempool_pressure_mean"}),
        "validity_bands",
    )
    fee_low, fee_high = bands["base_fee_mean_gwei"]
    pressure_low, pressure_high = bands["mempool_pressure_mean"]
    fee_mean = _mean(episode.scenario.base_fee_gwei_trace)
    pressure_mean = _mean(episode.scenario.mempool_pressure_trace)
    inside = float(fee_low) <= fee_mean <= float(fee_high) and float(
        pressure_low
    ) <= pressure_mean <= float(pressure_high)
    return "inside" if inside else "outside"


def _action(
    policy_name: str,
    episode: DynamicEpisode,
    *,
    status: str,
    outside_hours: int,
    hours_since_update: int,
    config: Mapping[str, object],
) -> str:
    if policy_name == "never_update":
        return "keep"
    if policy_name == "always_update":
        return "full_update" if episode.review_clock == "daily" else "fast_update"
    rule = required_mapping(
        config["rule_based_controller"],
        frozenset(
            {
                "fast_update_persistence_hours",
                "full_update_persistence_hours",
                "minimum_hours_between_updates",
            }
        ),
        "rule_based_controller",
    )
    if status != "outside":
        return "keep"
    if hours_since_update < int(rule["minimum_hours_between_updates"]):
        return "keep"
    if episode.review_clock == "daily" and outside_hours >= int(
        rule["full_update_persistence_hours"]
    ):
        return "full_update"
    if outside_hours >= int(rule["fast_update_persistence_hours"]):
        return "fast_update"
    return "keep"


def _ranges(config: Mapping[str, object]) -> dict[str, tuple[float, float]]:
    raw = config["parameter_ranges"]
    return {name: (float(raw[name][0]), float(raw[name][1])) for name in raw}


def _project_parameter(
    name: str,
    value: float,
    ranges: Mapping[str, tuple[float, float]],
) -> float:
    """Apply the named bounded-random-search projection used by the report."""

    lower, upper = ranges[name]
    projected = min(upper, max(lower, value))
    if name in {
        "inclusion_retry_interval_ms",
        "inclusion_target_horizon_blocks",
    }:
        return float(round(projected))
    return float(projected)


def _sample_candidate(
    *,
    rng: random.Random,
    current: Mapping[str, float],
    active: Sequence[str],
    ranges: Mapping[str, tuple[float, float]],
    optimizer: Mapping[str, object],
    local: bool,
) -> dict[str, float]:
    candidate = dict(current)
    for name in active:
        lower, upper = ranges[name]
        if local:
            if name == "inclusion_urgency_gain":
                value = current[name] + rng.gauss(
                    0.0,
                    float(optimizer["local_urgency_sigma"]),
                )
            elif name == "inclusion_target_horizon_blocks":
                value = current[name] + rng.gauss(
                    0.0,
                    float(optimizer["local_horizon_sigma"]),
                )
            elif name == "inclusion_retry_interval_ms":
                value = current[name] * math.exp(
                    rng.gauss(
                        0.0,
                        float(optimizer["local_retry_sigma"]),
                    )
                )
            else:
                value = current[name] * math.exp(
                    rng.gauss(
                        0.0,
                        float(optimizer["local_multiplicative_sigma"]),
                    )
                )
        else:
            value = rng.uniform(lower, upper)
        # Draw and discard retired dimensions to preserve the reported RNG stream.
        if name not in PARAMETER_LIMITS:
            continue
        candidate[name] = _project_parameter(name, value, ranges)
    return candidate


def _feasible(
    policy: Mapping[str, float],
    outcomes: Sequence[Mapping[str, object]],
    *,
    ranges: Mapping[str, tuple[float, float]],
    guardrails: Mapping[str, object],
) -> bool:
    if any(not ranges[name][0] <= policy[name] <= ranges[name][1] for name in ranges):
        return False
    minimum = float(guardrails["minimum_inclusion_probability"])
    if any(
        float(row["inclusion_prob_at_horizon"])
        < max(minimum, float(row["required_inclusion_prob"]))
        for row in outcomes
    ):
        return False
    if any(
        int(row["replacement_invalid_count"])
        > int(guardrails["maximum_invalid_replacements"])
        for row in outcomes
    ):
        return False
    return not any(
        float(row["fee_paid_gwei"]) > float(row["fee_budget_cap_gwei"]) + 1e-9
        for row in outcomes
    )


def _optimize(
    *,
    current: Mapping[str, float],
    action: str,
    episodes: Sequence[DynamicEpisode],
    config: Mapping[str, object],
    seed: int,
    hour: int,
) -> _Optimization:
    if action == "keep":
        return _Optimization(policy=dict(current), accepted=False)
    optimizer = required_mapping(
        config["optimizer"],
        frozenset(
            {
                "calibration_window_hours",
                "candidate_budget_per_invocation",
                "local_candidate_fraction",
                "minimum_improvement",
                "random_seed_salt",
                "local_multiplicative_sigma",
                "local_urgency_sigma",
                "local_retry_sigma",
                "local_horizon_sigma",
                "warm_starts",
            }
        ),
        "optimizer",
    )
    groups = required_mapping(
        config["update_parameters"],
        frozenset({"fast", "full"}),
        "update_parameters",
    )
    active = tuple(groups["fast"] if action == "fast_update" else groups["full"])
    ranges = _ranges(config)
    starting = {
        name: finite_number(value, f"starting_policy.{name}")
        for name, value in config["starting_policy"].items()
    }
    candidates: list[dict[str, float]] = [dict(current)]
    reported = dict(current)
    for name in active:
        reported[name] = starting[name]
    candidates.append(reported)
    warm_starts = optimizer["warm_starts"]
    if not isinstance(warm_starts, list):
        raise ValueError("optimizer.warm_starts must be an array")
    for index, raw_warm_start in enumerate(warm_starts):
        warm_start = _exact_mapping(
            raw_warm_start,
            frozenset({"id", "configuration"}),
            f"optimizer.warm_starts[{index}]",
        )
        configuration = required_mapping(
            warm_start["configuration"],
            frozenset(ranges),
            f"optimizer.warm_starts[{index}].configuration",
        )
        if set(configuration) != set(ranges):
            raise ValueError("each warm start must contain every candidate parameter")
        warm = dict(current)
        for name in active:
            if name in PARAMETER_LIMITS:
                warm[name] = _project_parameter(
                    name,
                    finite_number(
                        configuration[name],
                        f"optimizer.warm_starts[{index}].configuration.{name}",
                    ),
                    ranges,
                )
        candidates.append(warm)
    budget = int(optimizer["candidate_budget_per_invocation"])
    if budget < len(candidates):
        raise ValueError("candidate budget is smaller than fixed candidates")
    rng = random.Random(
        seed * 1_000_003
        + hour * 10_007
        + int(optimizer["random_seed_salt"])
        + (1 if action == "fast_update" else 2)
    )
    local_count = int(round(budget * float(optimizer["local_candidate_fraction"])))
    while len(candidates) < budget:
        candidates.append(
            _sample_candidate(
                rng=rng,
                current=current,
                active=active,
                ranges=ranges,
                optimizer=optimizer,
                local=len(candidates) < local_count,
            )
        )

    objective = config["objective"]
    guardrails = config["guardrails"]
    evaluated: list[tuple[dict[str, float], float, bool]] = []
    for candidate in candidates:
        outcomes = [
            _evaluate_policy(candidate, episode.scenario, config["policy_family"])
            for episode in episodes
        ]
        score = _operational_score(outcomes, objective)["J_operational"]
        evaluated.append(
            (
                candidate,
                score,
                _feasible(
                    candidate,
                    outcomes,
                    ranges=ranges,
                    guardrails=guardrails,
                ),
            )
        )
    current_score = evaluated[0][1]
    feasible = [row for row in evaluated if row[2]]
    selected = min(feasible, key=lambda row: row[1]) if feasible else evaluated[0]
    accepted = selected[2] and selected[1] < current_score - float(
        optimizer["minimum_improvement"]
    )
    return _Optimization(
        policy=dict(selected[0]) if accepted else dict(current),
        accepted=accepted,
    )


def _run_path(
    policy_name: str,
    seed: int,
    episodes: Sequence[DynamicEpisode],
    config: Mapping[str, object],
) -> dict[str, object]:
    current = {
        name: finite_number(value, f"starting_policy.{name}")
        for name, value in config["starting_policy"].items()
    }
    outcomes: list[dict[str, object]] = []
    observed: list[DynamicEpisode] = []
    outside_hours = 0
    last_update_hour = 0
    launches = 0
    accepted = 0
    window = int(config["optimizer"]["calibration_window_hours"])
    for episode in episodes:
        outcomes.append(
            _evaluate_policy(current, episode.scenario, config["policy_family"])
        )
        observed.append(episode)
        status = _validity_status(episode, config)
        outside_hours = outside_hours + 1 if status == "outside" else 0
        action = _action(
            policy_name,
            episode,
            status=status,
            outside_hours=outside_hours,
            hours_since_update=episode.hour - last_update_hour,
            config=config,
        )
        launches += int(action != "keep")
        optimization = _optimize(
            current=current,
            action=action,
            episodes=tuple(observed[-window:]),
            config=config,
            seed=seed,
            hour=episode.hour,
        )
        if optimization.accepted:
            current = optimization.policy
            accepted += 1
            last_update_hour = episode.hour

    score = _operational_score(outcomes, config["objective"])
    probabilities = [float(row["inclusion_prob_at_horizon"]) for row in outcomes]
    days = len(episodes) / 24.0
    return {
        "score": score,
        "mean_inclusion_probability": _mean(probabilities),
        "minimum_inclusion_probability": min(probabilities),
        "mean_fee_paid_gwei": _mean([float(row["fee_paid_gwei"]) for row in outcomes]),
        "mean_overpayment_gwei": _mean(
            [float(row["overpayment_gwei"]) for row in outcomes]
        ),
        "invalid_replacement_count": sum(
            int(row["replacement_invalid_count"]) for row in outcomes
        ),
        "target_horizon_satisfaction_rate": _mean(
            [float(row["target_horizon_satisfied"]) for row in outcomes]
        ),
        "optimizer_launches_per_day": launches / days,
        "accepted_updates_per_day": accepted / days,
    }


# The LLM arm sees the observable evidence of the most recent hours, never the
# hidden period label.
_RECENT_HOURS = 12


def _hour_evidence(
    episode: DynamicEpisode,
    outcome: Mapping[str, object],
    status: str,
) -> dict[str, object]:
    return {
        "hour": episode.hour,
        "base_fee_mean_gwei": round(_mean(episode.scenario.base_fee_gwei_trace), 4),
        "mempool_pressure_mean": round(
            _mean(episode.scenario.mempool_pressure_trace), 4
        ),
        "validity_status": status,
        "inclusion_probability": round(float(outcome["inclusion_prob_at_horizon"]), 4),
        "required_inclusion_probability": round(
            float(outcome["required_inclusion_prob"]), 4
        ),
        "fee_paid_gwei": round(float(outcome["fee_paid_gwei"]), 4),
        "overpayment_gwei": round(float(outcome["overpayment_gwei"]), 4),
    }


def _llm_action(
    episode: DynamicEpisode,
    current: Mapping[str, float],
    *,
    status: str,
    outside_hours: int,
    hours_since_update: int,
    recent_hours: Sequence[Mapping[str, object]],
    config: Mapping[str, object],
    call: Callable[[str, Mapping[str, object]], LlmResult],
) -> tuple[str | None, LlmResult]:
    schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["keep", "fast_update", "full_update"],
            }
        },
        "required": ["action"],
        "additionalProperties": False,
    }
    window = int(config["optimizer"]["calibration_window_hours"])
    groups = config["update_parameters"]
    prompt = json.dumps(
        {
            "request": "Decide whether to re-optimize the deployed mempool "
            "inclusion policy this hour.",
            "actions": {
                "keep": "leave the deployed policy unchanged",
                "fast_update": f"re-optimize {', '.join(groups['fast'])} on the "
                f"last {window} hours",
                "full_update": f"re-optimize {', '.join(groups['full'])} on the "
                f"last {window} hours",
            },
            "objective": "Lower J_op over the whole run is better: 0.55 reliability "
            "(inclusion probability below 0.90 and hours below the scenario's "
            "required probability), 0.30 fee (fee paid and overpayment) and 0.15 "
            "stability (hour-to-hour variation of the inclusion probability). A "
            f"re-optimization fits the policy to the last {window} hours only, so it "
            "helps when those hours describe the hours ahead and hurts when they "
            "were a passing disturbance. When recent hours alternate between "
            "different conditions, a re-fit on the last few of them can fail the "
            "others.",
            "operator_guidance": "A single hour outside the validity bands is "
            "usually a passing disturbance; do not re-fit during it. Conditions "
            "outside the bands for two or more consecutive hours usually persist. A "
            "re-fit whose window covers both ordinary hours and a recent disturbance "
            "gives a policy that is cheap in ordinary hours and still robust to the "
            "next disturbance, while a re-fit on ordinary hours alone can be too "
            "aggressive. After a persistent change ends and conditions stay inside "
            "the bands, a fast update cuts fees if the deployed policy overpays.",
            "validity_bands": config["validity_bands"],
            "episode": {
                "hour": episode.hour,
                "review_clock": episode.review_clock,
                "validity_status": status,
                "outside_hours": outside_hours,
                "hours_since_update": hours_since_update,
            },
            "recent_hours": list(recent_hours),
            "deployed_policy": dict(current),
            "instruction": "Return exactly one schema-valid action.",
        },
        sort_keys=True,
    )
    result = call(prompt, schema)
    if result.error is not None or result.output is None:
        return None, result
    if set(result.output) != {"action"} or result.output["action"] not in (
        "keep",
        "fast_update",
        "full_update",
    ):
        return None, replace(
            result,
            output=None,
            error="invalid Part 2.3 LLM action",
        )
    return str(result.output["action"]), result


def _run_llm_path(
    seed: int,
    episodes: Sequence[DynamicEpisode],
    config: Mapping[str, object],
    call: Callable[[str, Mapping[str, object]], LlmResult],
) -> tuple[dict[str, object] | None, tuple[LlmResult, ...], str | None]:
    current = {
        name: finite_number(value, f"starting_policy.{name}")
        for name, value in config["starting_policy"].items()
    }
    outcomes: list[dict[str, object]] = []
    observed: list[DynamicEpisode] = []
    evidence: list[dict[str, object]] = []
    calls: list[LlmResult] = []
    outside_hours = 0
    last_update_hour = 0
    launches = 0
    accepted = 0
    window = int(config["optimizer"]["calibration_window_hours"])
    for episode in episodes:
        outcomes.append(
            _evaluate_policy(current, episode.scenario, config["policy_family"])
        )
        observed.append(episode)
        status = _validity_status(episode, config)
        outside_hours = outside_hours + 1 if status == "outside" else 0
        evidence.append(_hour_evidence(episode, outcomes[-1], status))
        action, result = _llm_action(
            episode,
            current,
            status=status,
            outside_hours=outside_hours,
            hours_since_update=episode.hour - last_update_hour,
            recent_hours=evidence[-_RECENT_HOURS:],
            config=config,
            call=call,
        )
        calls.append(result)
        if action is None:
            return None, tuple(calls), result.error
        launches += int(action != "keep")
        optimization = _optimize(
            current=current,
            action=action,
            episodes=tuple(observed[-window:]),
            config=config,
            seed=seed,
            hour=episode.hour,
        )
        if optimization.accepted:
            current = optimization.policy
            accepted += 1
            last_update_hour = episode.hour
    score = _operational_score(outcomes, config["objective"])
    probabilities = [float(row["inclusion_prob_at_horizon"]) for row in outcomes]
    days = len(episodes) / 24.0
    return (
        {
            "score": score,
            "mean_inclusion_probability": _mean(probabilities),
            "minimum_inclusion_probability": min(probabilities),
            "mean_fee_paid_gwei": _mean(
                [float(row["fee_paid_gwei"]) for row in outcomes]
            ),
            "mean_overpayment_gwei": _mean(
                [float(row["overpayment_gwei"]) for row in outcomes]
            ),
            "invalid_replacement_count": sum(
                int(row["replacement_invalid_count"]) for row in outcomes
            ),
            "target_horizon_satisfaction_rate": _mean(
                [float(row["target_horizon_satisfied"]) for row in outcomes]
            ),
            "optimizer_launches_per_day": launches / days,
            "accepted_updates_per_day": accepted / days,
        },
        tuple(calls),
        None,
    )


def _aggregate_paths(per_seed: Sequence[Mapping[str, object]]) -> dict[str, object]:
    return {
        "J_operational": _mean(
            [float(row["score"]["J_operational"]) for row in per_seed]
        ),
        "L_reliability": _mean(
            [float(row["score"]["L_reliability"]) for row in per_seed]
        ),
        "L_fee": _mean([float(row["score"]["L_fee"]) for row in per_seed]),
        "L_stability": _mean([float(row["score"]["L_stability"]) for row in per_seed]),
        "mean_inclusion_probability": _mean(
            [float(row["mean_inclusion_probability"]) for row in per_seed]
        ),
        "minimum_inclusion_probability": min(
            float(row["minimum_inclusion_probability"]) for row in per_seed
        ),
        "mean_fee_paid_gwei": _mean(
            [float(row["mean_fee_paid_gwei"]) for row in per_seed]
        ),
        "mean_overpayment_gwei": _mean(
            [float(row["mean_overpayment_gwei"]) for row in per_seed]
        ),
        "invalid_replacement_count": sum(
            int(row["invalid_replacement_count"]) for row in per_seed
        ),
        "target_horizon_satisfaction_rate": _mean(
            [float(row["target_horizon_satisfaction_rate"]) for row in per_seed]
        ),
        "optimizer_launches_per_day": _mean(
            [float(row["optimizer_launches_per_day"]) for row in per_seed]
        ),
        "accepted_updates_per_day": _mean(
            [float(row["accepted_updates_per_day"]) for row in per_seed]
        ),
        "per_seed_J_operational": [
            float(row["score"]["J_operational"]) for row in per_seed
        ],
    }


def evaluate_update_policies(config_path: Path) -> UpdatePolicyResult:
    """Evaluate the three deterministic Part 2.3 arms from explicit inputs."""

    inputs = _load_inputs(config_path)
    seeds = tuple(int(seed) for seed in inputs.config["seeds"])
    paths = {seed: _generate_path(inputs, seed) for seed in seeds}
    policy_scores: dict[str, dict[str, object]] = {}
    for policy_name in NON_LLM_POLICIES:
        per_seed = [
            _run_path(
                policy_name,
                seed,
                paths[seed],
                inputs.config,
            )
            for seed in seeds
        ]
        policy_scores[policy_name] = _aggregate_paths(per_seed)
    paper_rows = [
        {
            "policy": policy_name,
            **{
                name: value
                for name, value in policy_scores[policy_name].items()
                if name != "per_seed_J_operational"
            },
        }
        for policy_name in NON_LLM_POLICIES
    ]
    return UpdatePolicyResult(
        policy_scores=policy_scores,
        paper_rows=paper_rows,
    )


def evaluate_llm_update_policy(
    config_path: Path,
    *,
    executable: str | None = None,
) -> LlmUpdatePolicyResult:
    """Evaluate the uncommitted LLM arm without fallback decisions.

    The executable defaults to the command named by `llm.name` on PATH.
    """

    inputs = _load_inputs(config_path)
    run = run_codex if inputs.llm_name == "codex" else run_claude
    call = partial(
        run,
        config=inputs.llm_config,
        executable=inputs.llm_name if executable is None else executable,
    )
    calls: list[LlmResult] = []
    per_seed: list[dict[str, object]] = []
    for seed in (int(value) for value in inputs.config["seeds"]):
        summary, seed_calls, error = _run_llm_path(
            seed,
            _generate_path(inputs, seed),
            inputs.config,
            call,
        )
        calls.extend(seed_calls)
        if error is not None or summary is None:
            return LlmUpdatePolicyResult(
                status="failed",
                policy_score=None,
                calls=tuple(calls),
                error=error or "LLM arm did not produce a summary",
            )
        per_seed.append(summary)
    return LlmUpdatePolicyResult(
        status="completed",
        policy_score=_aggregate_paths(per_seed),
        calls=tuple(calls),
        error=None,
    )


def generate_fixtures(twin: CalibratedTwin, experiment_dir: Path) -> None:
    """Write the Part 2.3 stable and shock scenarios under experiment_dir/fixtures.

    The other three scenario classes are the Part 2.2b fixtures.
    """

    directory = experiment_dir / "fixtures"
    directory.mkdir(exist_ok=True)
    write_fixtures(
        twin,
        UPDATE_POLICY_FIXTURE_SPEC,
        {
            directory / f"{scenario['scenario_id']}.json": scenario
            for scenario in UPDATE_POLICY_FIXTURE_SPEC["scenarios"]
        },
    )


__all__ = [
    "LlmUpdatePolicyResult",
    "NON_LLM_POLICIES",
    "UpdatePolicyResult",
    "evaluate_llm_update_policy",
    "evaluate_update_policies",
    "generate_fixtures",
]
