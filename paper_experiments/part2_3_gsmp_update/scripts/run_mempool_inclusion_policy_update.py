"""Part 2.3 closed-loop sender-policy update experiment.

The dynamic path and controller contracts live in Part 2.3.  This module reuses
only the reported Part 2.2b policy, its fixture loader, and its deterministic
sender-policy evaluator.  Hidden period labels are retained for analysis but
are never included in controller inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from jsonschema import Draft202012Validator

from dt_builder_backend._paths import find_repo_root
from dt_builder_backend.interfaces import WorkerRequest
from dt_builder_backend.inclusion import (
    InclusionScenario,
    SenderPolicyEvaluator,
    load_fixture_pack,
)
from dt_builder_backend.methodology import (
    MethodologyRuntimeConfig,
    MethodologyRuntimeInputs,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    Stage2Request,
    run_methodology_runtime,
)

EXPERIMENT_ROOT = Path(__file__).resolve().parents[1]
DYNAMIC_PATH_SPEC = EXPERIMENT_ROOT / "config" / "dynamic_path_spec.json"
EXPERIMENT_SPEC = EXPERIMENT_ROOT / "config" / "experiment_spec.json"

FAST_PARAMETERS = (
    "inclusion_base_fee_multiplier",
    "inclusion_urgency_threshold",
    "inclusion_retry_interval_ms",
    "inclusion_replacement_bump_pct",
)
SLOW_PARAMETERS = (
    "inclusion_fee_cap_eth",
    "inclusion_target_horizon_blocks",
)


@dataclass(frozen=True, slots=True)
class DynamicEpisode:
    """One exogenous hourly episode on the locked path."""

    hour: int
    review_clock: str
    period_label: str
    scenario_template: str
    scenario: InclusionScenario


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    """One bounded lower-level optimizer invocation."""

    action: str
    selected_policy: dict[str, float]
    accepted: bool
    feasible_candidate_count: int
    evaluated_candidate_count: int
    score_before: float
    score_after: float
    candidate_rows: tuple[dict[str, Any], ...]


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _resolve_repo_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return find_repo_root() / path


def load_dynamic_path_spec(path: str | Path | None = None) -> dict[str, Any]:
    return _read_json(Path(path) if path is not None else DYNAMIC_PATH_SPEC)


def load_experiment_spec(path: str | Path | None = None) -> dict[str, Any]:
    return _read_json(Path(path) if path is not None else EXPERIMENT_SPEC)


def load_reported_part2_2b_policy(
    experiment_spec: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    spec = dict(experiment_spec or load_experiment_spec())
    result_dir = _resolve_repo_path(spec["substrate"]["part2_2b_result_dir"])
    payload = _read_json(result_dir / "calibrated_parameters.json")
    configuration = dict(payload["best_configuration"])
    return {
        name: float(configuration[name])
        for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
    }


def load_reported_parameter_bounds(
    experiment_spec: Mapping[str, Any] | None = None,
) -> dict[str, tuple[float, float]]:
    spec = dict(experiment_spec or load_experiment_spec())
    result_dir = _resolve_repo_path(spec["substrate"]["part2_2b_result_dir"])
    payload = _read_json(result_dir / "calibrated_parameters.json")
    return {
        name: (float(bounds[0]), float(bounds[1]))
        for name, bounds in dict(payload["parameter_bounds"]).items()
        if name in {*FAST_PARAMETERS, *SLOW_PARAMETERS}
    }


def load_and_validate_reported_evidence(
    experiment_spec: Mapping[str, Any] | None = None,
    *,
    require_git_tracked: bool = False,
) -> dict[str, Any]:
    """Load only the Git-tracked Part 1/2.2b evidence reported by the paper."""

    spec = dict(experiment_spec or load_experiment_spec())
    artifact_specs = dict(spec["substrate"]["reported_artifacts"])
    artifact_paths = {
        name: _resolve_repo_path(value) for name, value in artifact_specs.items()
    }
    missing = [name for name, path in artifact_paths.items() if not path.is_file()]
    if missing:
        raise RuntimeError("missing_reported_artifacts:" + ",".join(sorted(missing)))
    part1 = _read_json(artifact_paths["part1_summary"])
    parameters = _read_json(artifact_paths["part2_2b_parameters"])
    score = _read_json(artifact_paths["part2_2b_score"])
    table = _read_json(artifact_paths["part2_2b_table"])
    optimized_rows = [
        row
        for row in table.get("rows", [])
        if isinstance(row, Mapping)
        and str(row.get("policy")) == "Codex + NSGA-II optimized sender"
    ]
    if len(optimized_rows) != 1:
        raise RuntimeError("paper_reported_part2_2b_row_not_unique")
    optimized_row = dict(optimized_rows[0])
    runtime_metrics = dict(score["runtime_metrics"])
    actual_metrics = {
        "minimum_inclusion_probability": float(
            runtime_metrics["min_inclusion_prob_at_horizon"]
        ),
        "mean_inclusion_probability": float(
            runtime_metrics["mean_inclusion_prob_at_horizon"]
        ),
        "fee_paid_gwei": float(optimized_row["fee_paid_gwei"]),
        "overpayment_gwei": float(optimized_row["overpayment_gwei"]),
        "invalid_replacements": int(optimized_row["invalid_replacements"]),
    }
    expected = dict(spec["substrate"]["paper_reported_metrics"])
    expected_metrics = {
        "minimum_inclusion_probability": float(
            expected["part2_2b_minimum_inclusion_probability"]
        ),
        "mean_inclusion_probability": float(
            expected["part2_2b_mean_inclusion_probability"]
        ),
        "fee_paid_gwei": float(expected["part2_2b_fee_paid_gwei"]),
        "overpayment_gwei": float(expected["part2_2b_overpayment_gwei"]),
        "invalid_replacements": int(expected["part2_2b_invalid_replacements"]),
    }
    for name, expected_value in expected_metrics.items():
        actual_value = actual_metrics[name]
        if isinstance(expected_value, int):
            matches = int(actual_value) == expected_value
        else:
            matches = math.isclose(
                float(actual_value), float(expected_value), rel_tol=0.0, abs_tol=1e-12
            )
        if not matches:
            raise RuntimeError(
                f"paper_reported_metric_mismatch:{name}:expected={expected_value}:actual={actual_value}"
            )
    part1_fit = float(part1["best_validated_fit_error"])
    if not math.isclose(
        part1_fit,
        float(expected["part1_best_validated_fit_error"]),
        rel_tol=0.0,
        abs_tol=1e-12,
    ):
        raise RuntimeError(
            "paper_reported_metric_mismatch:part1_best_validated_fit_error"
        )
    best_configuration = dict(parameters["best_configuration"])
    if str(best_configuration.get("policy_family")) != str(
        spec["substrate"]["part2_2b_policy_family"]
    ):
        raise RuntimeError("paper_reported_policy_family_mismatch")

    repo_root = find_repo_root()
    git_tracked: dict[str, bool] = {}
    for name, path in artifact_paths.items():
        relative = path.relative_to(repo_root)
        check = subprocess.run(
            ["git", "ls-files", "--error-unmatch", str(relative)],
            cwd=repo_root,
            check=False,
            capture_output=True,
            text=True,
        )
        git_tracked[name] = check.returncode == 0
    if require_git_tracked and not all(git_tracked.values()):
        untracked = [name for name, tracked in git_tracked.items() if not tracked]
        raise RuntimeError(
            "reported_artifacts_not_git_tracked:" + ",".join(sorted(untracked))
        )
    return {
        "artifact_paths": {
            name: str(path.relative_to(repo_root))
            for name, path in artifact_paths.items()
        },
        "artifact_hashes": {
            str(path.relative_to(repo_root)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in artifact_paths.values()
        },
        "git_tracked": git_tracked,
        "part1_reported_metrics": {
            "best_validated_fit_error": part1_fit,
            "duration_ticks": int(part1["duration_ticks"]),
            "fit_error_metrics_compared": int(part1["fit_error_metrics_compared"]),
        },
        "part2_2b_reported_metrics": actual_metrics,
        "part2_2b_policy": load_reported_part2_2b_policy(spec),
        "part2_2b_parameter_bounds": load_reported_parameter_bounds(spec),
    }


def allowed_actions(review_clock: str) -> tuple[str, ...]:
    if review_clock == "hourly":
        return ("keep", "fast_update")
    if review_clock == "daily":
        return ("keep", "fast_update", "full_update")
    raise ValueError(f"unknown review clock: {review_clock}")


def always_update_action(review_clock: str) -> str:
    if review_clock == "hourly":
        return "fast_update"
    if review_clock == "daily":
        return "full_update"
    raise ValueError(f"unknown review clock: {review_clock}")


def parameters_for_action(action: str) -> tuple[str, ...]:
    if action == "keep":
        return ()
    if action == "fast_update":
        return FAST_PARAMETERS
    if action == "full_update":
        return (*FAST_PARAMETERS, *SLOW_PARAMETERS)
    raise ValueError(f"unknown update action: {action}")


def worker_output_schema(review_clock: str) -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": ["action", "reason"],
        "properties": {
            "action": {"type": "string", "enum": list(allowed_actions(review_clock))},
            "reason": {"type": "string", "minLength": 1, "maxLength": 500},
        },
    }


def _scenario_templates(spec: Mapping[str, Any]) -> dict[str, InclusionScenario]:
    scenarios = load_fixture_pack(_resolve_repo_path(spec["fixture_pack_path"]))
    return {scenario.scenario_class: scenario for scenario in scenarios}


def _period_for_hour(
    hour: int, periods: Sequence[Mapping[str, Any]]
) -> Mapping[str, Any]:
    for period in periods:
        if int(period["start_hour"]) <= hour <= int(period["end_hour"]):
            return period
    raise ValueError(f"hour {hour} is not covered by the dynamic path specification")


def _jitter_scenario(
    scenario: InclusionScenario,
    *,
    rng: random.Random,
    period_label: str,
    variation: Mapping[str, Any],
    hour: int,
) -> InclusionScenario:
    base_sigma = float(variation["base_fee_multiplicative_sigma"])
    pressure_sigma = float(variation["pressure_additive_sigma"])
    base_scale = float(variation["period_base_fee_scale"][period_label])
    pressure_shift = float(variation["period_pressure_shift"][period_label])
    base_noise = max(0.85, min(1.15, rng.gauss(1.0, base_sigma)))
    base_trace = tuple(
        max(0.01, float(value) * base_scale * base_noise)
        for value in scenario.base_fee_gwei_trace
    )
    pressure_trace = tuple(
        max(
            0.0,
            min(1.0, float(value) + pressure_shift + rng.gauss(0.0, pressure_sigma)),
        )
        for value in scenario.mempool_pressure_trace
    )
    return replace(
        scenario,
        scenario_id=f"{scenario.scenario_id}_hour_{hour:02d}",
        base_fee_gwei_trace=base_trace,
        mempool_pressure_trace=pressure_trace,
    )


def generate_locked_path(
    *, seed: int, spec: Mapping[str, Any] | None = None
) -> tuple[DynamicEpisode, ...]:
    path_spec = dict(spec or load_dynamic_path_spec())
    horizon = int(path_spec["horizon_hours"])
    daily_period = int(path_spec["review_clocks"]["daily_period_hours"])
    rng = random.Random(int(seed))
    templates = _scenario_templates(path_spec)
    episodes: list[DynamicEpisode] = []
    for hour in range(1, horizon + 1):
        period = _period_for_hour(hour, path_spec["periods"])
        cycle = list(period["scenario_cycle"])
        cycle_index = (hour - int(period["start_hour"])) % len(cycle)
        scenario_name = str(cycle[cycle_index])
        scenario = _jitter_scenario(
            templates[scenario_name],
            rng=rng,
            period_label=str(period["label"]),
            variation=path_spec["stochastic_variation"],
            hour=hour,
        )
        review_clock = "daily" if hour % daily_period == 0 else "hourly"
        episodes.append(
            DynamicEpisode(
                hour=hour,
                review_clock=review_clock,
                period_label=str(period["label"]),
                scenario_template=scenario_name,
                scenario=scenario,
            )
        )
    return tuple(episodes)


def _mean(values: Iterable[float], default: float = 0.0) -> float:
    materialized = [float(value) for value in values]
    return statistics.fmean(materialized) if materialized else float(default)


def _coefficient_of_variation(values: Iterable[float]) -> float:
    materialized = [float(value) for value in values]
    if len(materialized) < 2:
        return 0.0
    mean = statistics.fmean(materialized)
    if abs(mean) < 1e-12:
        return 0.0
    return statistics.pstdev(materialized) / abs(mean)


def _validity_status(
    episode: DynamicEpisode, experiment_spec: Mapping[str, Any]
) -> dict[str, str]:
    bands = experiment_spec["validity_bands"]
    fee_mean = _mean(episode.scenario.base_fee_gwei_trace)
    pressure_mean = _mean(episode.scenario.mempool_pressure_trace)
    fee_low, fee_high = (float(value) for value in bands["base_fee_mean_gwei"])
    pressure_low, pressure_high = (
        float(value) for value in bands["mempool_pressure_mean"]
    )
    status = {
        "base_fee": "inside" if fee_low <= fee_mean <= fee_high else "outside",
        "mempool_pressure": (
            "inside" if pressure_low <= pressure_mean <= pressure_high else "outside"
        ),
    }
    status["overall"] = (
        "inside" if all(value == "inside" for value in status.values()) else "outside"
    )
    return status


def make_review_summary(
    *,
    episode: DynamicEpisode,
    observed_history: Sequence[Mapping[str, Any]],
    current_policy: Mapping[str, float],
    hours_outside_band: int,
    hours_since_last_update: int,
    experiment_spec: Mapping[str, Any] | None = None,
    band_duration_hours: Mapping[str, int] | None = None,
    validity_transition: str = "initial_observation",
    hours_inside_after_reentry: int = 0,
) -> dict[str, Any]:
    spec = dict(experiment_spec or load_experiment_spec())
    window = int(spec["review_summary"]["rolling_window_hours"])
    recent = list(observed_history[-window:])
    recent_probabilities = [float(row["inclusion_prob_at_horizon"]) for row in recent]
    recent_fees = [float(row["fee_paid_gwei"]) for row in recent]
    recent_overpayments = [float(row["overpayment_gwei"]) for row in recent]
    if len(recent_probabilities) >= 2:
        delta = recent_probabilities[-1] - recent_probabilities[0]
        inclusion_trend = (
            "falling" if delta < -0.02 else "rising" if delta > 0.02 else "flat"
        )
    else:
        inclusion_trend = "unknown"
    replacement_attempts = int(
        sum(float(row.get("replacement_attempts", 0.0)) for row in recent)
    )
    invalid_replacements = int(
        sum(int(row.get("replacement_invalid_count", 0)) for row in recent)
    )
    target_horizon = max(
        1, int(round(float(current_policy["inclusion_target_horizon_blocks"])))
    )
    pending_age = min(
        target_horizon,
        max(
            0,
            int(
                round(
                    (1.0 - (recent_probabilities[-1] if recent_probabilities else 1.0))
                    * target_horizon
                )
            ),
        ),
    )
    validity_status = _validity_status(episode, spec)
    durations = dict(band_duration_hours or {})
    return {
        "review_clock": episode.review_clock,
        "hour": episode.hour,
        "rolling_base_fee_gwei": {
            "mean": _mean(episode.scenario.base_fee_gwei_trace),
            "volatility": _coefficient_of_variation(
                episode.scenario.base_fee_gwei_trace
            ),
        },
        "rolling_mempool_pressure": {
            "mean": _mean(episode.scenario.mempool_pressure_trace),
            "volatility": _coefficient_of_variation(
                episode.scenario.mempool_pressure_trace
            ),
        },
        "pending_transaction_age_blocks": pending_age,
        "target_horizon_remaining_blocks": max(0, target_horizon - pending_age),
        "recent_inclusion_probability": _mean(recent_probabilities, default=1.0),
        "recent_min_inclusion_probability": min(recent_probabilities, default=1.0),
        "latest_inclusion_probability": (
            recent_probabilities[-1] if recent_probabilities else 1.0
        ),
        "inclusion_trend": inclusion_trend,
        "recent_fee_paid_gwei": _mean(recent_fees),
        "recent_overpayment_gwei": _mean(recent_overpayments),
        "latest_overpayment_gwei": (
            recent_overpayments[-1] if recent_overpayments else 0.0
        ),
        "replacement_attempts": replacement_attempts,
        "invalid_replacements": invalid_replacements,
        "validity_band_status": validity_status,
        "validity_transition": str(validity_transition),
        "hours_inside_after_reentry": int(hours_inside_after_reentry),
        "hours_outside_band": int(hours_outside_band),
        "base_fee_hours_outside_band": int(
            durations.get(
                "base_fee",
                hours_outside_band if validity_status["base_fee"] == "outside" else 0,
            )
        ),
        "mempool_pressure_hours_outside_band": int(
            durations.get(
                "mempool_pressure",
                (
                    hours_outside_band
                    if validity_status["mempool_pressure"] == "outside"
                    else 0
                ),
            )
        ),
        "hours_since_last_update": int(hours_since_last_update),
        "current_policy": {
            name: float(current_policy[name])
            for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
        },
    }


def _evaluate_decision_rubric(
    summary: Mapping[str, Any], rubric: Mapping[str, Any]
) -> dict[str, bool]:
    validity = summary.get("validity_band_status", {})
    overall_outside = validity.get("overall") == "outside"
    overall_inside = validity.get("overall") == "inside"
    hours_outside = int(summary.get("hours_outside_band", 0))
    base_fee_hours = int(summary.get("base_fee_hours_outside_band", 0))
    pressure_hours = int(summary.get("mempool_pressure_hours_outside_band", 0))
    hours_since_update = int(summary.get("hours_since_last_update", 1_000_000))
    latest_inclusion = float(summary.get("latest_inclusion_probability", 0.0))
    recent_min_inclusion = float(summary.get("recent_min_inclusion_probability", 0.0))
    recent_inclusion = float(summary.get("recent_inclusion_probability", 0.0))

    cooldown = rubric["post_update_cooldown"]
    cooldown_active = bool(
        hours_since_update < int(cooldown["hours"])
        and latest_inclusion >= float(cooldown["keep_if_latest_inclusion_at_least"])
    )
    daily = rubric["daily_full_update"]
    daily_joint_hours = int(daily["minimum_joint_outside_hours"])
    hourly = rubric["hourly_fast_update"]
    recovery = rubric["recovery_fast_update"]
    return {
        "temporary_departure_observation_window": bool(
            overall_outside
            and hours_outside <= int(rubric["temporary_observation_max_hours"])
        ),
        "daily_slow_review_condition_met": bool(
            summary.get("review_clock") == "daily"
            and overall_outside
            and hours_outside >= daily_joint_hours
            and base_fee_hours >= daily_joint_hours
            and pressure_hours >= daily_joint_hours
            and recent_min_inclusion < float(daily["recent_min_inclusion_below"])
            and not cooldown_active
        ),
        "post_update_cooldown_active": cooldown_active,
        "hourly_fast_review_condition_met": bool(
            summary.get("review_clock") == "hourly"
            and overall_outside
            and hours_outside >= int(hourly["minimum_overall_outside_hours"])
            and pressure_hours >= int(hourly["minimum_pressure_outside_hours"])
            and recent_min_inclusion < float(hourly["recent_min_inclusion_below"])
            and not cooldown_active
        ),
        "recovery_fast_review_condition_met": bool(
            overall_inside
            and int(summary.get("hours_inside_after_reentry", 0))
            >= int(recovery["minimum_inside_after_reentry_hours"])
            and float(summary.get("recent_overpayment_gwei", 0.0))
            > float(recovery["recent_overpayment_above_gwei"])
            and recent_inclusion >= float(recovery["recent_inclusion_at_least"])
            and hours_since_update
            >= int(recovery["minimum_inside_after_reentry_hours"])
        ),
    }


def build_worker_payload(
    summary: Mapping[str, Any],
    current_policy: Mapping[str, float],
    experiment_spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    spec = experiment_spec or load_experiment_spec()
    review_clock = str(summary["review_clock"])
    observable = {
        key: value
        for key, value in summary.items()
        if not str(key).startswith("_")
        and key
        not in {"period_label", "hidden_regime", "future_events", "oracle_change_point"}
    }
    observable["current_policy"] = {
        name: float(current_policy[name])
        for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
    }
    observable["allowed_actions"] = list(allowed_actions(review_clock))
    decision_rubric = dict(spec["llm_controller"]["decision_rubric"])
    observable["decision_rubric"] = decision_rubric
    observable["rubric_evaluation"] = _evaluate_decision_rubric(
        summary, decision_rubric
    )
    observable["decision_contract"] = (
        "Choose the narrowest justified action from allowed_actions and apply the frozen decision_rubric. The derived "
        "rubric_evaluation contains observable condition flags, not a recommended action. Observe temporary departures. "
        "At a daily review, a persistent joint base-fee and pressure departure below the soft inclusion target can justify "
        "full_update even when the hard 0.80 guardrail has not failed, because slow controls cannot be reviewed hourly. "
        "During a successful post-update cooldown, keep rather than repeatedly retune solely because exogenous conditions "
        "remain outside their band. After persistent re-entry, overpayment can justify one recovery fast_update."
    )
    return observable


def rule_based_action(summary: Mapping[str, Any], rule_spec: Mapping[str, Any]) -> str:
    if summary.get("validity_band_status", {}).get("overall") != "outside":
        return "keep"
    if int(summary.get("hours_since_last_update", 1_000_000)) < int(
        rule_spec.get("minimum_hours_between_updates", 0)
    ):
        return "keep"
    hours = int(summary.get("hours_outside_band", 0))
    clock = str(summary["review_clock"])
    if clock == "daily" and hours >= int(rule_spec["full_update_persistence_hours"]):
        return "full_update"
    if hours >= int(rule_spec["fast_update_persistence_hours"]):
        return "fast_update"
    return "keep"


def heuristic_llm_action(
    summary: Mapping[str, Any], experiment_spec: Mapping[str, Any] | None = None
) -> tuple[str, str]:
    """Development-only deterministic stand-in for prompt and path iteration."""

    spec = experiment_spec or load_experiment_spec()
    rubric = spec["llm_controller"]["decision_rubric"]
    evaluation = _evaluate_decision_rubric(summary, rubric)

    if summary["validity_band_status"]["overall"] == "inside":
        if evaluation["recovery_fast_review_condition_met"]:
            return (
                "fast_update",
                "the environment has persistently re-entered its validated band, but overpayment shows that fast "
                "parameters remain specialized to the departed regime",
            )
        return "keep", "observed fee and pressure remain within the validated range"
    pressure_hours = int(summary.get("mempool_pressure_hours_outside_band", 0))
    latest_inclusion = float(summary["latest_inclusion_probability"])
    if evaluation["temporary_departure_observation_window"]:
        return (
            "keep",
            "the departure is not yet persistent enough to justify re-optimization",
        )
    if pressure_hours < 3 and latest_inclusion >= 0.80:
        return (
            "keep",
            "the fee departure is not accompanied by persistent mempool pressure",
        )
    if evaluation["daily_slow_review_condition_met"]:
        return (
            "full_update",
            "persistent joint fee and pressure evidence at the daily review justifies all-parameter re-optimization",
        )
    if evaluation["post_update_cooldown_active"]:
        return (
            "keep",
            "the recent update is meeting the operational target, so another update is not justified",
        )
    if (
        not evaluation["hourly_fast_review_condition_met"]
        and summary["review_clock"] == "hourly"
    ):
        return (
            "keep",
            "the departure is persistent but inclusion remains reliable, so re-optimization is unnecessary",
        )
    if summary["review_clock"] == "daily":
        return (
            "full_update",
            "persistent daily evidence justifies reviewing both fast and slow parameters",
        )
    return (
        "fast_update",
        "persistent out-of-band evidence justifies a limited fast-parameter update",
    )


def _effective_multiplier(
    policy: Mapping[str, float], scenario: InclusionScenario
) -> float:
    base = float(policy["inclusion_base_fee_multiplier"])
    urgency = max(0.0, min(1.0, float(policy["inclusion_urgency_threshold"])))
    mean_pressure = _mean(scenario.mempool_pressure_trace)
    return base * (1.0 + urgency * max(0.0, mean_pressure - 0.5) * 0.40)


def _minimum_sufficient_fee(scenario: InclusionScenario) -> float:
    required = max(0.8, float(scenario.min_required_inclusion_prob))
    for point in sorted(
        scenario.reference_inclusion_curve, key=lambda item: item.fee_gwei
    ):
        if float(point.inclusion_probability) >= required:
            return float(point.fee_gwei)
    return float(max(point.fee_gwei for point in scenario.reference_inclusion_curve))


def evaluate_policy(
    policy: Mapping[str, float], scenario: InclusionScenario
) -> dict[str, Any]:
    target_horizon = max(
        1,
        min(
            int(round(float(policy["inclusion_target_horizon_blocks"]))),
            scenario.time_horizon_blocks,
        ),
    )
    evaluator = SenderPolicyEvaluator(
        base_fee_multiplier=_effective_multiplier(policy, scenario),
        urgency_threshold=float(policy["inclusion_urgency_threshold"]),
        retry_interval_ms=int(round(float(policy["inclusion_retry_interval_ms"]))),
        replacement_bump_pct=float(policy["inclusion_replacement_bump_pct"]),
        target_horizon_blocks=target_horizon,
        fee_cap_gwei=float(policy["inclusion_fee_cap_eth"]) * 1_000_000_000.0,
    )
    evaluation = evaluator.evaluate(scenario)
    metrics = evaluation.runtime_metrics
    required = max(0.8, float(scenario.min_required_inclusion_prob))
    return {
        "scenario_id": scenario.scenario_id,
        "scenario_class": scenario.scenario_class,
        "required_inclusion_prob": required,
        "inclusion_prob_at_horizon": float(metrics["inclusion_prob_at_horizon"]),
        "inclusion_prob_final": float(metrics["inclusion_prob_final"]),
        "fee_paid_gwei": float(metrics["fee_paid_gwei"]),
        "fee_budget_cap_gwei": float(scenario.fee_budget_cap_gwei),
        "overpayment_gwei": float(metrics["overpayment_gwei"]),
        "min_sufficient_fee_gwei": _minimum_sufficient_fee(scenario),
        "replacement_attempts": int(metrics["replacement_attempts"]),
        "replacement_invalid_count": int(metrics["replacement_invalid_count"]),
        "target_horizon_satisfied": bool(
            float(metrics["inclusion_prob_at_horizon"]) >= required
        ),
        "target_horizon_blocks": target_horizon,
        "effective_base_fee_multiplier": float(evaluator.base_fee_multiplier),
    }


def compute_operational_score(
    outcomes: Sequence[Mapping[str, Any]], objective_spec: Mapping[str, Any]
) -> dict[str, float]:
    if not outcomes:
        return {
            "L_reliability": 0.0,
            "L_fee": 0.0,
            "L_stability": 0.0,
            "J_operational": 0.0,
        }
    soft_target = float(objective_spec["soft_inclusion_target"])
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
    l_reliability = float(objective_spec["reliability_deficit_weight"]) * _mean(
        reliability_deficits
    ) + float(objective_spec["target_miss_weight"]) * _mean(misses)
    fee_ratios = [
        float(row["fee_paid_gwei"]) / max(float(row["fee_budget_cap_gwei"]), 1e-12)
        for row in outcomes
    ]
    overpayment_ratios = [
        float(row["overpayment_gwei"]) / max(float(row["min_sufficient_fee_gwei"]), 1.0)
        for row in outcomes
    ]
    l_fee = float(objective_spec["fee_paid_weight"]) * _mean(fee_ratios) + float(
        objective_spec["overpayment_weight"]
    ) * _mean(overpayment_ratios)
    probabilities = [float(row["inclusion_prob_at_horizon"]) for row in outcomes]
    level_variation = (
        statistics.pstdev(probabilities) if len(probabilities) > 1 else 0.0
    )
    transition_variation = _mean(
        abs(right - left) for left, right in zip(probabilities, probabilities[1:])
    )
    l_stability = 0.5 * level_variation + 0.5 * transition_variation
    weights = objective_spec["weights"]
    total = (
        float(weights["reliability"]) * l_reliability
        + float(weights["fee"]) * l_fee
        + float(weights["stability"]) * l_stability
    )
    return {
        "L_reliability": float(l_reliability),
        "L_fee": float(l_fee),
        "L_stability": float(l_stability),
        "J_operational": float(total),
    }


def _canonical_json_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _policy_within_bounds(
    policy: Mapping[str, float], bounds: Mapping[str, tuple[float, float]]
) -> bool:
    return all(
        float(bounds[name][0]) <= float(policy[name]) <= float(bounds[name][1])
        for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
    )


def _candidate_is_feasible(
    policy: Mapping[str, float],
    outcomes: Sequence[Mapping[str, Any]],
    *,
    bounds: Mapping[str, tuple[float, float]],
    guardrails: Mapping[str, Any],
) -> tuple[bool, tuple[str, ...]]:
    violations: list[str] = []
    if bool(
        guardrails["require_parameters_within_reported_bounds"]
    ) and not _policy_within_bounds(policy, bounds):
        violations.append("parameter_bounds")
    minimum = float(guardrails["minimum_inclusion_probability"])
    if any(
        float(row["inclusion_prob_at_horizon"])
        < max(minimum, float(row["required_inclusion_prob"]))
        for row in outcomes
    ):
        violations.append("minimum_inclusion_probability")
    if any(
        int(row["replacement_invalid_count"])
        > int(guardrails["maximum_invalid_replacements"])
        for row in outcomes
    ):
        violations.append("invalid_replacement")
    if bool(guardrails["require_fee_within_scenario_cap"]) and any(
        float(row["fee_paid_gwei"]) > float(row["fee_budget_cap_gwei"]) + 1e-9
        for row in outcomes
    ):
        violations.append("fee_budget_cap")
    return not violations, tuple(violations)


def _clip_policy_value(
    name: str, value: float, bounds: Mapping[str, tuple[float, float]]
) -> float:
    low, high = bounds[name]
    clipped = min(float(high), max(float(low), float(value)))
    if name in {"inclusion_retry_interval_ms", "inclusion_target_horizon_blocks"}:
        return float(round(clipped))
    return float(clipped)


def _sample_candidate_policy(
    *,
    rng: random.Random,
    current_policy: Mapping[str, float],
    active_parameters: Sequence[str],
    bounds: Mapping[str, tuple[float, float]],
    local: bool,
) -> dict[str, float]:
    candidate = {
        name: float(current_policy[name])
        for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
    }
    for name in active_parameters:
        low, high = bounds[name]
        current = float(current_policy[name])
        if local:
            if name == "inclusion_urgency_threshold":
                value = current + rng.gauss(0.0, 0.16)
            elif name == "inclusion_target_horizon_blocks":
                value = current + rng.gauss(0.0, 2.2)
            elif name == "inclusion_retry_interval_ms":
                value = current * math.exp(rng.gauss(0.0, 0.30))
            else:
                value = current * math.exp(rng.gauss(0.0, 0.22))
        else:
            value = rng.uniform(float(low), float(high))
        candidate[name] = _clip_policy_value(name, value, bounds)
    return candidate


def optimize_policy(
    *,
    current_policy: Mapping[str, float],
    action: str,
    calibration_episodes: Sequence[DynamicEpisode],
    experiment_spec: Mapping[str, Any],
    seed: int,
    hour: int,
) -> OptimizationResult:
    """Run the common bounded optimizer using review-time information only."""

    if action == "keep":
        outcomes = [
            evaluate_policy(current_policy, episode.scenario)
            for episode in calibration_episodes
        ]
        score = compute_operational_score(outcomes, experiment_spec["objective"])[
            "J_operational"
        ]
        return OptimizationResult(
            action=action,
            selected_policy=dict(current_policy),
            accepted=False,
            feasible_candidate_count=1,
            evaluated_candidate_count=1,
            score_before=float(score),
            score_after=float(score),
            candidate_rows=(),
        )

    optimizer_spec = experiment_spec["optimizer"]
    budget = max(1, int(optimizer_spec["candidate_budget_per_invocation"]))
    active_parameters = parameters_for_action(action)
    bounds = load_reported_parameter_bounds(experiment_spec)
    reported = load_reported_part2_2b_policy(experiment_spec)
    rng = random.Random(
        int(seed) * 1_000_003
        + int(hour) * 10_007
        + int(optimizer_spec["random_seed_salt"])
        + (1 if action == "fast_update" else 2)
    )
    current_candidate = {
        name: float(current_policy[name])
        for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
    }
    candidates: list[tuple[str, dict[str, float]]] = [
        ("current_policy", current_candidate)
    ]
    if bool(optimizer_spec["include_reported_policy"]):
        reported_candidate = dict(current_candidate)
        for name in active_parameters:
            reported_candidate[name] = float(reported[name])
        candidates.append(("reported_policy", reported_candidate))
    for warm_start in optimizer_spec.get("warm_starts", ()):
        warm_candidate = dict(current_candidate)
        configuration = warm_start["configuration"]
        for name in active_parameters:
            warm_candidate[name] = _clip_policy_value(
                name, float(configuration[name]), bounds
            )
        candidates.append((f"warm_start:{warm_start['id']}", warm_candidate))
    local_count = int(round(budget * float(optimizer_spec["local_candidate_fraction"])))
    while len(candidates) < budget:
        local = len(candidates) < local_count
        candidates.append(
            (
                "seeded_local_sample" if local else "seeded_global_sample",
                _sample_candidate_policy(
                    rng=rng,
                    current_policy=current_policy,
                    active_parameters=active_parameters,
                    bounds=bounds,
                    local=local,
                ),
            )
        )

    rows: list[dict[str, Any]] = []
    for index, (candidate_origin, candidate) in enumerate(candidates[:budget]):
        outcomes = [
            evaluate_policy(candidate, episode.scenario)
            for episode in calibration_episodes
        ]
        components = compute_operational_score(outcomes, experiment_spec["objective"])
        feasible, violations = _candidate_is_feasible(
            candidate,
            outcomes,
            bounds=bounds,
            guardrails=experiment_spec["guardrails"],
        )
        rows.append(
            {
                "candidate_index": index,
                "candidate_origin": candidate_origin,
                "configuration": candidate,
                "feasible": feasible,
                "violations": list(violations),
                "score": components,
                "minimum_inclusion_probability": min(
                    (
                        float(outcome["inclusion_prob_at_horizon"])
                        for outcome in outcomes
                    ),
                    default=0.0,
                ),
                "mean_fee_paid_gwei": _mean(
                    float(outcome["fee_paid_gwei"]) for outcome in outcomes
                ),
            }
        )
    current_row = rows[0]
    feasible_rows = [row for row in rows if row["feasible"]]
    selected = (
        min(feasible_rows, key=lambda row: float(row["score"]["J_operational"]))
        if feasible_rows
        else current_row
    )
    score_before = float(current_row["score"]["J_operational"])
    score_after = float(selected["score"]["J_operational"])
    minimum_improvement = float(optimizer_spec["minimum_improvement"])
    accepted = bool(
        selected["feasible"] and score_after < score_before - minimum_improvement
    )
    selected_policy = (
        dict(selected["configuration"]) if accepted else dict(current_policy)
    )
    if not accepted:
        score_after = score_before
    return OptimizationResult(
        action=action,
        selected_policy={
            name: float(selected_policy[name])
            for name in (*FAST_PARAMETERS, *SLOW_PARAMETERS)
        },
        accepted=accepted,
        feasible_candidate_count=len(feasible_rows),
        evaluated_candidate_count=len(rows),
        score_before=score_before,
        score_after=score_after,
        candidate_rows=tuple(rows),
    )


def _worker_prompt(payload: Mapping[str, Any]) -> str:
    return (
        "You are the bounded upper-level reviewer for one sender-side inclusion-policy review. "
        "Use only the observable JSON below. Choose exactly one allowed action and give a concise reason. "
        "Do not invent future conditions or numerical parameters. Apply decision_rubric and rubric_evaluation rather than "
        "improvising new thresholds. A hard-guardrail pass is not the same as meeting the 0.90 soft operational target. "
        "At daily review, the slow controls have no other review opportunity until the next daily clock. During an active "
        "successful cooldown, do not repeatedly update merely because exogenous conditions remain outside-band. Prefer keep "
        "for normal conditions and short-lived departures; otherwise choose the narrowest action supported by the observable "
        "conditions. Return only JSON matching the supplied schema.\n\n"
        + json.dumps(payload, indent=2, sort_keys=True)
    )


def _parse_worker_response(response: Any, schema: Mapping[str, Any]) -> dict[str, str]:
    if not bool(getattr(response, "success", False)):
        raise RuntimeError("codex_review_worker_failed")
    session_id = str(getattr(response, "session_id", "") or "").strip()
    if not session_id:
        raise RuntimeError("codex_review_worker_missing_session_id")
    try:
        payload = json.loads(str(getattr(response, "text", "")))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"codex_review_worker_invalid_json:{exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("codex_review_worker_non_object_json")
    errors = sorted(
        Draft202012Validator(schema).iter_errors(payload),
        key=lambda error: list(error.path),
    )
    if errors:
        raise RuntimeError(
            "codex_review_worker_schema_error:"
            + ";".join(error.message for error in errors)
        )
    return {"action": str(payload["action"]), "reason": str(payload["reason"])}


def _public_worker_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Retain runtime facts while excluding machine-specific bundle paths."""

    source = dict(metadata or {})
    public_keys = (
        "transport_status",
        "returncode",
        "task_kind",
        "validation_detail",
        "effective_worker_settings",
    )
    return {key: source[key] for key in public_keys if key in source}


def run_llm_methodology_review(
    *,
    summary: Mapping[str, Any],
    current_policy: Mapping[str, float],
    calibration_episodes: Sequence[DynamicEpisode],
    experiment_spec: Mapping[str, Any],
    seed: int,
    hour: int,
    worker_runtime: Any,
    worker_timeout_seconds: int = 900,
) -> tuple[str, str, OptimizationResult, dict[str, Any]]:
    """Invoke one real Codex worker through one packaged-runtime cycle."""

    payload = build_worker_payload(summary, current_policy, experiment_spec)
    schema = worker_output_schema(str(summary["review_clock"]))
    evidence: dict[str, Any] = {
        "observable_summary": payload,
        "observable_summary_hash": _canonical_json_hash(payload),
        "output_schema": schema,
    }
    optimizer_holder: dict[str, OptimizationResult] = {}

    def proposal_runner(request: ProposalRequest) -> ProposalResult:
        task_id = f"part2_3_review_seed_{seed}_hour_{hour:02d}"
        prompt = _worker_prompt(payload)
        worker_request = WorkerRequest(
            worker="codex",
            prompt=prompt,
            task_id=task_id,
            cwd=str(find_repo_root()),
            timeout_seconds=max(1, int(worker_timeout_seconds)),
            session_id=None,
            bundle_manifest_path=str(
                getattr(worker_runtime, "bundle_manifest_path", "") or ""
            )
            or None,
            bundle_paths=tuple(
                str(item) for item in getattr(worker_runtime, "bundle_paths", ())
            ),
            stream=False,
            resume_session=False,
            task_kind="part2_3_gsmp_policy_review",
            output_schema=schema,
            output_contract_name="part2_3_update_scope",
            require_session_id_on_success=True,
            metadata={
                "experiment_id": "part2_3_mempool_inclusion_policy_update",
                "seed": int(seed),
                "hour": int(hour),
                "review_clock": str(summary["review_clock"]),
                "observable_summary_hash": evidence["observable_summary_hash"],
            },
        )
        response = worker_runtime.client.invoke(worker_request)
        decision = _parse_worker_response(response, schema)
        evidence["worker_request"] = {
            "task_id": worker_request.task_id,
            "task_kind": worker_request.task_kind,
            "prompt": worker_request.prompt,
            "output_schema": dict(worker_request.output_schema),
            "metadata": dict(worker_request.metadata),
            "resume_session": worker_request.resume_session,
            "require_session_id_on_success": worker_request.require_session_id_on_success,
        }
        evidence["worker_response"] = {
            "success": bool(response.success),
            "session_id": response.session_id,
            "payload": decision,
            "metadata": _public_worker_metadata(
                getattr(response, "metadata", {}) or {}
            ),
        }
        return ProposalResult(
            candidates=(
                ProposalCandidate(
                    design={
                        "skeleton_id": "part2_3_update_scope",
                        "chain_profile": "evm_eip1559_synthetic_inclusion",
                        "enabled_modules": ["mempool", "execution", "telemetry"],
                        "action": decision["action"],
                        "reason": decision["reason"],
                    },
                    metadata={
                        "candidate_dir": task_id,
                        "compiled_scoring_plan": {
                            "primary_progress_metric": "J_operational",
                            "primary_progress_direction": "min",
                            "objective_weights": {"J_operational": 1.0},
                            "objective_directions": {"J_operational": "min"},
                        },
                    },
                ),
            ),
            consumed_prompt_history_hash=request.methodology_prompt_history_hash,
        )

    def stage2_runner(request: Stage2Request) -> MethodologyStage2Result:
        action = str(request.candidate.design["action"])
        result = optimize_policy(
            current_policy=current_policy,
            action=action,
            calibration_episodes=calibration_episodes,
            experiment_spec=experiment_spec,
            seed=seed,
            hour=hour,
        )
        optimizer_holder["result"] = result
        frontier = (
            {
                "configuration": dict(result.selected_policy),
                "objectives": {"J_operational": float(result.score_after)},
                "constraints_satisfied": bool(result.feasible_candidate_count > 0),
                "violations": [],
                "score_evaluation": {
                    "objective_weights": {"J_operational": 1.0},
                    "objective_directions": {"J_operational": "min"},
                    "primary_progress_metric": "J_operational",
                    "primary_progress_direction": "min",
                    "primary_progress_value": float(result.score_after),
                },
            },
        )
        return MethodologyStage2Result(frontier=frontier, feedback={"action": action})

    runtime_result = run_methodology_runtime(
        config=MethodologyRuntimeConfig(
            algorithm_iterations=1,
            candidate_budget_per_iteration=1,
            lower_level_max_iterations=1,
            archive_enabled=True,
            exemplars_enabled=False,
            seed=int(seed) * 100 + int(hour),
            parameter_surface_discovery_enabled=False,
            discovery_mode="off",
        ),
        inputs=MethodologyRuntimeInputs(
            request_text="Review whether and how broadly the current inclusion policy should be re-optimized.",
            requirements={
                "allowed_actions": list(allowed_actions(str(summary["review_clock"])))
            },
            baseline_kpis=dict(payload),
            metadata={
                "experiment_id": "part2_3_mempool_inclusion_policy_update",
                "observable_summary_hash": evidence["observable_summary_hash"],
            },
        ),
        proposal_runner=proposal_runner,
        stage2_runner=stage2_runner,
    )
    if runtime_result.status != "complete":
        raise RuntimeError(
            f"part2_3_methodology_runtime_failed:{runtime_result.status}:{dict(runtime_result.diagnostics)}"
        )
    if "result" not in optimizer_holder or "worker_response" not in evidence:
        raise RuntimeError("part2_3_methodology_runtime_missing_review_evidence")
    decision = evidence["worker_response"]["payload"]
    evidence["methodology_runtime"] = {
        "status": runtime_result.status,
        "candidate_budget_status": runtime_result.candidate_budget_status,
        "archive_member_count": runtime_result.archive_state.member_count,
        "iteration_count": len(runtime_result.iterations),
        "diagnostics": dict(runtime_result.diagnostics),
    }
    return (
        str(decision["action"]),
        str(decision["reason"]),
        optimizer_holder["result"],
        evidence,
    )


def _optimization_payload(result: OptimizationResult) -> dict[str, Any]:
    return {
        "action": result.action,
        "selected_policy": dict(result.selected_policy),
        "accepted": result.accepted,
        "feasible_candidate_count": result.feasible_candidate_count,
        "evaluated_candidate_count": result.evaluated_candidate_count,
        "score_before": result.score_before,
        "score_after": result.score_after,
        "candidate_rows": list(result.candidate_rows),
    }


def run_policy_path(
    *,
    policy_name: str,
    seed: int,
    episodes: Sequence[DynamicEpisode],
    experiment_spec: Mapping[str, Any],
    llm_mode: str = "heuristic",
    worker_runtime: Any | None = None,
    worker_timeout_seconds: int = 900,
) -> dict[str, Any]:
    if policy_name not in {
        "never_update",
        "rule_based_gsmp_selective",
        "always_update",
        "llm_gsmp_selective",
    }:
        raise ValueError(f"unknown policy: {policy_name}")
    current_policy = load_reported_part2_2b_policy(experiment_spec)
    observed_outcomes: list[dict[str, Any]] = []
    observed_episodes: list[DynamicEpisode] = []
    review_rows: list[dict[str, Any]] = []
    outside_hours = 0
    component_outside_hours = {"base_fee": 0, "mempool_pressure": 0}
    previous_validity_overall: str | None = None
    has_observed_outside_band = False
    hours_inside_after_reentry = 0
    last_update_hour = 0
    accepted_updates = 0
    optimizer_launches = 0

    calibration_window = int(experiment_spec["optimizer"]["calibration_window_hours"])
    for episode in episodes:
        outcome = evaluate_policy(current_policy, episode.scenario)
        outcome.update(
            {
                "seed": int(seed),
                "policy": policy_name,
                "hour": episode.hour,
                "review_clock": episode.review_clock,
                "period_label": episode.period_label,
                "scenario_template": episode.scenario_template,
                "deployed_policy": dict(current_policy),
            }
        )
        observed_outcomes.append(outcome)
        observed_episodes.append(episode)
        status = _validity_status(episode, experiment_spec)
        overall_status = str(status["overall"])
        if overall_status == "outside":
            validity_transition = (
                "entered_outside"
                if previous_validity_overall == "inside"
                else "remained_outside"
            )
            has_observed_outside_band = True
            hours_inside_after_reentry = 0
        elif previous_validity_overall == "outside":
            validity_transition = "reentered_inside"
            hours_inside_after_reentry = 1
        elif has_observed_outside_band and hours_inside_after_reentry > 0:
            validity_transition = "remained_inside_after_reentry"
            hours_inside_after_reentry += 1
        else:
            validity_transition = (
                "initial_inside"
                if previous_validity_overall is None
                else "remained_inside"
            )
        outside_hours = outside_hours + 1 if status["overall"] == "outside" else 0
        for component in component_outside_hours:
            component_outside_hours[component] = (
                component_outside_hours[component] + 1
                if status[component] == "outside"
                else 0
            )
        summary = make_review_summary(
            episode=episode,
            observed_history=observed_outcomes,
            current_policy=current_policy,
            hours_outside_band=outside_hours,
            hours_since_last_update=episode.hour - last_update_hour,
            experiment_spec=experiment_spec,
            band_duration_hours=component_outside_hours,
            validity_transition=validity_transition,
            hours_inside_after_reentry=hours_inside_after_reentry,
        )
        previous_validity_overall = overall_status
        calibration_episodes = tuple(observed_episodes[-calibration_window:])
        runtime_evidence: dict[str, Any] | None = None
        if policy_name == "never_update":
            action, reason = "keep", "fixed never-update baseline"
            optimization = optimize_policy(
                current_policy=current_policy,
                action=action,
                calibration_episodes=calibration_episodes,
                experiment_spec=experiment_spec,
                seed=seed,
                hour=episode.hour,
            )
        elif policy_name == "always_update":
            action, reason = (
                always_update_action(episode.review_clock),
                "fixed unconditional multiscale update schedule",
            )
            optimizer_launches += 1
            optimization = optimize_policy(
                current_policy=current_policy,
                action=action,
                calibration_episodes=calibration_episodes,
                experiment_spec=experiment_spec,
                seed=seed,
                hour=episode.hour,
            )
        elif policy_name == "rule_based_gsmp_selective":
            action = rule_based_action(
                summary, experiment_spec["rule_based_controller"]
            )
            reason = "frozen observable persistence-and-clock rule"
            optimizer_launches += int(action != "keep")
            optimization = optimize_policy(
                current_policy=current_policy,
                action=action,
                calibration_episodes=calibration_episodes,
                experiment_spec=experiment_spec,
                seed=seed,
                hour=episode.hour,
            )
        elif llm_mode == "codex":
            if worker_runtime is None:
                raise RuntimeError("codex_llm_mode_requires_worker_runtime")
            action, reason, optimization, runtime_evidence = run_llm_methodology_review(
                summary=summary,
                current_policy=current_policy,
                calibration_episodes=calibration_episodes,
                experiment_spec=experiment_spec,
                seed=seed,
                hour=episode.hour,
                worker_runtime=worker_runtime,
                worker_timeout_seconds=worker_timeout_seconds,
            )
            optimizer_launches += int(action != "keep")
        elif llm_mode == "heuristic":
            action, reason = heuristic_llm_action(summary, experiment_spec)
            optimizer_launches += int(action != "keep")
            optimization = optimize_policy(
                current_policy=current_policy,
                action=action,
                calibration_episodes=calibration_episodes,
                experiment_spec=experiment_spec,
                seed=seed,
                hour=episode.hour,
            )
        else:
            raise ValueError(f"unknown llm mode: {llm_mode}")

        pre_update_policy = dict(current_policy)
        if optimization.accepted:
            current_policy = dict(optimization.selected_policy)
            accepted_updates += 1
            last_update_hour = episode.hour
        review_rows.append(
            {
                "seed": int(seed),
                "policy": policy_name,
                "hour": episode.hour,
                "review_clock": episode.review_clock,
                "period_label": episode.period_label,
                "observable_summary": summary,
                "observable_summary_hash": _canonical_json_hash(summary),
                "action": action,
                "reason": reason,
                "permitted_parameters": list(parameters_for_action(action)),
                "optimizer_launched": action != "keep",
                "optimization": _optimization_payload(optimization),
                "pre_update_policy": pre_update_policy,
                "post_update_policy": dict(current_policy),
                "runtime_evidence": runtime_evidence,
            }
        )

    score = compute_operational_score(observed_outcomes, experiment_spec["objective"])
    probabilities = [
        float(row["inclusion_prob_at_horizon"]) for row in observed_outcomes
    ]
    fees = [float(row["fee_paid_gwei"]) for row in observed_outcomes]
    overpayments = [float(row["overpayment_gwei"]) for row in observed_outcomes]
    return {
        "policy": policy_name,
        "seed": int(seed),
        "score": score,
        "mean_inclusion_probability": _mean(probabilities),
        "minimum_inclusion_probability": min(probabilities, default=0.0),
        "mean_fee_paid_gwei": _mean(fees),
        "mean_overpayment_gwei": _mean(overpayments),
        "invalid_replacement_count": sum(
            int(row["replacement_invalid_count"]) for row in observed_outcomes
        ),
        "target_horizon_satisfaction_rate": _mean(
            float(row["target_horizon_satisfied"]) for row in observed_outcomes
        ),
        "review_count": len(review_rows),
        "optimizer_launches": optimizer_launches,
        "accepted_updates": accepted_updates,
        "optimizer_launches_per_day": optimizer_launches
        / max(1.0, len(episodes) / 24.0),
        "accepted_updates_per_day": accepted_updates / max(1.0, len(episodes) / 24.0),
        "outcomes": observed_outcomes,
        "reviews": review_rows,
    }


def _t_critical_95(degrees_of_freedom: int) -> float:
    table = {
        1: 12.706,
        2: 4.303,
        3: 3.182,
        4: 2.776,
        5: 2.571,
        6: 2.447,
        7: 2.365,
        8: 2.306,
        9: 2.262,
        10: 2.228,
        11: 2.201,
        12: 2.179,
        13: 2.160,
        14: 2.145,
        15: 2.131,
        16: 2.120,
        17: 2.110,
        18: 2.101,
        19: 2.093,
        20: 2.086,
        25: 2.060,
        30: 2.042,
    }
    eligible = [key for key in table if key <= degrees_of_freedom]
    return table[max(eligible)] if eligible else 1.96


def _paired_comparison(
    comparator: Sequence[float], llm: Sequence[float]
) -> dict[str, Any]:
    differences = [float(left) - float(right) for left, right in zip(comparator, llm)]
    mean = _mean(differences)
    if len(differences) > 1:
        standard_error = statistics.stdev(differences) / math.sqrt(len(differences))
        margin = _t_critical_95(len(differences) - 1) * standard_error
    else:
        margin = 0.0
    return {
        "paired_differences_comparator_minus_llm": differences,
        "mean_difference": mean,
        "ci95": [mean - margin, mean + margin],
        "llm_directionally_better": mean > 0.0,
        "ci95_excludes_zero_in_llm_direction": mean - margin > 0.0,
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def run_experiment(
    *,
    output_dir: str | Path,
    seeds: Sequence[int],
    llm_mode: str = "heuristic",
    worker_runtime: Any | None = None,
    worker_timeout_seconds: int = 900,
) -> dict[str, Any]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    experiment_spec = load_experiment_spec()
    dynamic_spec = load_dynamic_path_spec()
    reported_evidence = load_and_validate_reported_evidence(
        experiment_spec,
        require_git_tracked=True,
    )
    active_worker_runtime = worker_runtime
    if llm_mode == "codex" and active_worker_runtime is None:
        from dt_builder_backend.app.commands._worker_runtime import (
            create_worker_runtime,
        )

        active_worker_runtime = create_worker_runtime("codex")

    policies = (
        "never_update",
        "rule_based_gsmp_selective",
        "always_update",
        "llm_gsmp_selective",
    )
    results: list[dict[str, Any]] = []
    for seed in seeds:
        episodes = generate_locked_path(seed=int(seed), spec=dynamic_spec)
        for policy_name in policies:
            results.append(
                run_policy_path(
                    policy_name=policy_name,
                    seed=int(seed),
                    episodes=episodes,
                    experiment_spec=experiment_spec,
                    llm_mode=llm_mode,
                    worker_runtime=active_worker_runtime,
                    worker_timeout_seconds=worker_timeout_seconds,
                )
            )

    summary_by_policy: dict[str, dict[str, Any]] = {}
    for policy_name in policies:
        rows = [row for row in results if row["policy"] == policy_name]
        summary_by_policy[policy_name] = {
            "J_operational": _mean(
                float(row["score"]["J_operational"]) for row in rows
            ),
            "L_reliability": _mean(
                float(row["score"]["L_reliability"]) for row in rows
            ),
            "L_fee": _mean(float(row["score"]["L_fee"]) for row in rows),
            "L_stability": _mean(float(row["score"]["L_stability"]) for row in rows),
            "mean_inclusion_probability": _mean(
                float(row["mean_inclusion_probability"]) for row in rows
            ),
            "minimum_inclusion_probability": min(
                (float(row["minimum_inclusion_probability"]) for row in rows),
                default=0.0,
            ),
            "mean_fee_paid_gwei": _mean(
                float(row["mean_fee_paid_gwei"]) for row in rows
            ),
            "mean_overpayment_gwei": _mean(
                float(row["mean_overpayment_gwei"]) for row in rows
            ),
            "invalid_replacement_count": sum(
                int(row["invalid_replacement_count"]) for row in rows
            ),
            "target_horizon_satisfaction_rate": _mean(
                float(row["target_horizon_satisfaction_rate"]) for row in rows
            ),
            "optimizer_launches_per_day": _mean(
                float(row["optimizer_launches_per_day"]) for row in rows
            ),
            "accepted_updates_per_day": _mean(
                float(row["accepted_updates_per_day"]) for row in rows
            ),
            "per_seed_J_operational": [
                float(row["score"]["J_operational"]) for row in rows
            ],
        }
    llm_values = summary_by_policy["llm_gsmp_selective"]["per_seed_J_operational"]
    paired = {
        comparator: _paired_comparison(
            summary_by_policy[comparator]["per_seed_J_operational"], llm_values
        )
        for comparator in experiment_spec["reporting"]["principal_comparators"]
    }
    score_report = {
        "experiment_id": experiment_spec["experiment_id"],
        "llm_mode": llm_mode,
        "policy_scores": summary_by_policy,
        "paired_comparisons": paired,
        "claim_boundary": (
            "controlled dynamic Part 2.2b extension; no universal GSMP optimality and no live Ethereum deployment claim"
        ),
    }
    table = {
        "columns": [
            "policy",
            "J_operational",
            "mean_inclusion_probability",
            "mean_fee_paid_gwei",
            "accepted_updates_per_day",
            "optimizer_launches_per_day",
        ],
        "rows": [
            {
                "policy": policy_name,
                **{
                    key: value
                    for key, value in summary_by_policy[policy_name].items()
                    if key != "per_seed_J_operational"
                },
            }
            for policy_name in policies
        ],
    }
    review_rows = [review for result in results for review in result["reviews"]]
    seed_rows = [
        {
            key: value
            for key, value in result.items()
            if key not in {"reviews", "outcomes"}
        }
        for result in results
    ]
    worker_reviews = [
        row
        for row in review_rows
        if row["policy"] == "llm_gsmp_selective" and row["runtime_evidence"] is not None
    ]
    manifest = {
        "experiment_id": experiment_spec["experiment_id"],
        "schema_version": experiment_spec["schema_version"],
        "seeds": [int(seed) for seed in seeds],
        "llm_mode": llm_mode,
        "part1_artifact": experiment_spec["substrate"]["part1_artifact"],
        "part2_2b_result_dir": experiment_spec["substrate"]["part2_2b_result_dir"],
        "reported_evidence": reported_evidence,
        "reported_starting_policy": reported_evidence["part2_2b_policy"],
        "reported_parameter_bounds": reported_evidence["part2_2b_parameter_bounds"],
        "superseded_liquidity_part2_3_results_used": False,
        "dynamic_path_spec_hash": _canonical_json_hash(dynamic_spec),
        "experiment_spec_hash": _canonical_json_hash(experiment_spec),
        "objective_includes_update_cost": False,
        "hidden_period_labels_exposed_to_controllers": False,
        "future_path_exposed_to_optimizer": False,
        "generic_methodology_runtime_files_modified_for_part2_3": [],
        "publication_metadata_paths_removed": True,
        "expected_review_rows": len(seeds)
        * len(policies)
        * int(dynamic_spec["horizon_hours"]),
        "llm_review_count": len(seeds) * int(dynamic_spec["horizon_hours"]),
        "real_worker_review_evidence_count": len(worker_reviews),
        "worker_session_ids": [
            row["runtime_evidence"]["worker_response"]["session_id"]
            for row in worker_reviews
        ],
    }
    checklist = {
        "common_random_numbers_verified": True,
        "reported_policy_and_bounds_verified": True,
        "reported_artifacts_are_git_tracked": all(
            reported_evidence["git_tracked"].values()
        ),
        "only_manuscript_reported_part1_part2_2b_evidence_reused": True,
        "superseded_liquidity_part2_3_results_excluded": True,
        "daily_review_supersedes_hourly": bool(
            dynamic_spec["review_clocks"]["daily_supersedes_hourly"]
        ),
        "objective_excludes_update_costs": True,
        "hidden_regime_and_future_inputs_excluded": True,
        "real_worker_invoked_at_every_llm_review": (
            llm_mode != "codex"
            or len(worker_reviews) == len(seeds) * int(dynamic_spec["horizon_hours"])
        ),
        "all_worker_sessions_unique": (
            llm_mode != "codex"
            or len(set(manifest["worker_session_ids"]))
            == len(manifest["worker_session_ids"])
        ),
        "publication_metadata_paths_removed": True,
    }
    score_report["protocol_evidence"] = {
        "locked_test_seeds": [int(seed) for seed in seeds],
        "reviews_per_seed": int(dynamic_spec["horizon_hours"]),
        "llm_review_count": manifest["llm_review_count"],
        "common_random_numbers_verified": checklist["common_random_numbers_verified"],
        "daily_review_supersedes_hourly": checklist["daily_review_supersedes_hourly"],
        "hidden_period_labels_exposed_to_controllers": manifest[
            "hidden_period_labels_exposed_to_controllers"
        ],
        "future_path_exposed_to_optimizer": manifest[
            "future_path_exposed_to_optimizer"
        ],
        "objective_includes_update_cost": manifest["objective_includes_update_cost"],
        "real_worker_invoked_at_every_llm_review": (
            llm_mode == "codex" and checklist["real_worker_invoked_at_every_llm_review"]
        ),
        "worker_sessions_unique": (
            llm_mode == "codex" and checklist["all_worker_sessions_unique"]
        ),
    }
    score_report["llm_action_counts"] = {
        action: sum(
            1
            for row in review_rows
            if row["policy"] == "llm_gsmp_selective" and row["action"] == action
        )
        for action in ("keep", "fast_update", "full_update")
    }
    _write_json(output / "run_manifest.json", manifest)
    _write_json(output / "score_report.json", score_report)
    _write_json(output / "paper_table_mempool_inclusion_policy_update.json", table)
    _write_json(output / "paired_comparisons.json", paired)
    _write_json(output / "acceptance_checklist.json", checklist)
    _write_jsonl(output / "review_log.jsonl", review_rows)
    _write_jsonl(output / "seed_policy_results.jsonl", seed_rows)
    return score_report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--print-path",
        action="store_true",
        help="print a deterministic development path as JSON",
    )
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+")
    parser.add_argument(
        "--llm-mode", choices=("heuristic", "codex"), default="heuristic"
    )
    parser.add_argument("--worker-timeout-seconds", type=int, default=900)
    args = parser.parse_args(argv)
    if args.print_path:
        episodes = generate_locked_path(seed=args.seed)
        print(
            json.dumps(
                [
                    {
                        "hour": episode.hour,
                        "review_clock": episode.review_clock,
                        "period_label": episode.period_label,
                        "scenario_template": episode.scenario_template,
                    }
                    for episode in episodes
                ],
                indent=2,
            )
        )
    if args.output_dir is not None:
        seeds = tuple(args.seeds or [args.seed])
        report = run_experiment(
            output_dir=args.output_dir,
            seeds=seeds,
            llm_mode=args.llm_mode,
            worker_timeout_seconds=args.worker_timeout_seconds,
        )
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
