from __future__ import annotations

# ruff: noqa: E402

import argparse
import copy
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.experiment_runner import (
    MethodologyRuntimeConfig,
    MethodologyRuntimeInputs,
    run_methodology_runtime,
)
from dt_builder_backend.methodology import (
    MethodologyExperimentHarness,
    MethodologyExperimentHooks,
    MethodologyHarnessInputs,
    ProposalRequest,
    best_iteration,
    build_methodology_request_text,
    build_metric_residual_feedback,
    create_replay_worker_runtime,
    methodology_runtime_semantics_markdown,
    numeric_parameter_bounds_from_requirements,
    runtime_result_payload,
    write_iteration_progress_csv,
    write_json as _write_json,
)
from dt_builder_backend.packages import run_preflight
from dt_builder_backend.packages.pipeline import (
    run_stage1_package_pipeline,
    run_stage2_package_pipeline,
)

try:  # pragma: no cover - package import shape depends on execution mode
    from paper_experiments.scripts.blocksim_adapter import (
        load_adapter_config,
        run_adapter,
    )
except ImportError:  # pragma: no cover - direct script fallback
    SCRIPTS_ROOT = REPO_ROOT / "paper_experiments" / "scripts"
    if str(SCRIPTS_ROOT) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_ROOT))
    from blocksim_adapter import load_adapter_config, run_adapter

GENERIC_SKILL_NAMES: tuple[str, ...] = (
    "reference-family-evm-pow",
    "blockchain-mempool-modeling",
    "blockchain-component-catalog",
    "capability-program-runtime",
    "evaluation-normalization",
)


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON object required: {path}")
    return payload


def _deep_merge(base: dict[str, Any], incoming: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in incoming.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, Mapping):
            _deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def _duration_value(
    config: Mapping[str, Any], adapter_result: Mapping[str, Any]
) -> int | str:
    duration = dict(config.get("stage1", {}) or {}).get("duration", "trace_block_count")
    if duration == "trace_block_count":
        return int(adapter_result.get("trace_block_count", 1) or 1)
    return duration


def _duration_requirements(
    requirements: Mapping[str, Any], duration: int | str
) -> dict[str, Any]:
    hydrated = copy.deepcopy(dict(requirements))
    try:
        duration_ticks = int(duration)
    except (TypeError, ValueError):
        return hydrated
    if duration_ticks <= 0:
        return hydrated
    hydrated["max_ticks"] = duration_ticks
    hydrated["duration_ticks"] = duration_ticks
    hydrated.setdefault("trace_block_count", duration_ticks)
    return hydrated


def _compact(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _compact(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return value


def _blocksim_reference(
    *,
    adapter_result: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    duration: int | str,
) -> dict[str, Any]:
    spec = _read_json(Path(str(adapter_result["blocksim_spec_path"])))
    consensus = dict(spec.get("consensus", {}) or {})
    tx_model = dict(spec.get("tx_model", {}) or {})
    raw = dict(spec.get("raw", {}) or {})
    nodes = raw.get("nodes", []) if isinstance(raw.get("nodes"), list) else []
    return _compact(
        {
            "source": "blocksim_model_2",
            "simulation": {
                "sim_time_sec": spec.get("sim_time_sec"),
                "trace_block_count": int(
                    adapter_result.get("trace_block_count", duration) or duration
                ),
                "duration_ticks": duration,
            },
            "consensus": {
                "type": consensus.get("type", "proof_of_work"),
                "block_interval_sec": consensus.get("interval_sec"),
                "max_uncles": consensus.get("max_uncles"),
            },
            "transactions": {
                "tx_rate_tps": tx_model.get("rate"),
                "block_gas_limit": tx_model.get("block_gas_limit"),
                "tx_size_mb": tx_model.get("size_mb"),
                "tx_technique": tx_model.get("technique"),
            },
            "network": {
                "block_propagation_delay_sec": consensus.get(
                    "block_propagation_delay_sec"
                )
                or raw.get("Bdelay"),
                "tx_propagation_delay_sec": tx_model.get("tx_delay_sec")
                or raw.get("Tdelay"),
            },
            "mining": {
                "hash_power_distribution": [
                    node.get("hash_power")
                    for node in nodes
                    if isinstance(node, Mapping)
                ],
            },
            "target_kpis": dict(baseline_kpis),
            "artifact_paths": {
                "blocksim_spec": str(Path(str(adapter_result["blocksim_spec_path"]))),
                "inputs_config": str(Path(str(adapter_result["inputs_config_path"]))),
                "trace": str(Path(str(adapter_result["trace_path"]))),
                "baseline_kpis": str(Path(str(adapter_result["baseline_kpis_path"]))),
            },
        }
    )


def _component_overrides(
    reference: Mapping[str, Any], baseline_kpis: Mapping[str, Any]
) -> dict[str, Any]:
    transactions = dict(reference.get("transactions", {}) or {})
    network = dict(reference.get("network", {}) or {})
    mining = dict(reference.get("mining", {}) or {})
    return {
        "mempool": {
            "component": "mempool",
            "intent": "model offered transaction demand and gas-limited inclusion using BlockSim evidence",
            "fixed_context": {
                "reference_tx_rate_tps": transactions.get("tx_rate_tps"),
                "reference_block_gas_limit": transactions.get("block_gas_limit"),
            },
        },
        "network": {
            "component": "network",
            "intent": "preserve propagation-delay pressure for stale/uncle behavior",
            "fixed_context": {
                "block_propagation_delay_sec": network.get(
                    "block_propagation_delay_sec"
                ),
                "tx_propagation_delay_sec": network.get("tx_propagation_delay_sec"),
            },
        },
        "mining": {
            "component": "mining",
            "intent": "represent aggregate PoW hash-power competition",
            "fixed_context": {
                "reference_hash_power_distribution": mining.get(
                    "hash_power_distribution"
                )
            },
        },
        "telemetry": {
            "component": "telemetry",
            "intent": "emit KPI outputs comparable to every BlockSim target dimension",
            "fixed_context": {
                "baseline_kpis": dict(baseline_kpis),
                "target_kpis": sorted(str(k) for k in baseline_kpis),
            },
        },
    }


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _bounded_pair(
    low: float,
    high: float,
    *,
    floor: float,
    ceiling: float,
) -> list[float]:
    bounded_low = max(float(floor), min(float(ceiling), float(low)))
    bounded_high = max(float(floor), min(float(ceiling), float(high)))
    if bounded_high < bounded_low:
        bounded_low, bounded_high = bounded_high, bounded_low
    if bounded_high == bounded_low:
        bounded_high = min(float(ceiling), bounded_low + 1.0)
    return [float(bounded_low), float(bounded_high)]


def _evidence_guided_parameter_bounds(
    *,
    reference: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    existing_bounds: Mapping[str, Any],
) -> dict[str, Any]:
    """Build a search box from BlockSim evidence instead of static stale priors.

    The older Part 1 requirements used broad or shifted bounds such as
    ``network_latency_ms=[3000, 9000]`` and ``gas_per_tx`` up to 500k. Those are
    schema-valid, but they waste the lower-level budget and can exclude the
    core-runtime regime that matches the observed BlockSim KPIs. These derived
    ranges are still evidence-conditioned priors, not target answers: Stage 2
    must search inside them.
    """
    bounds = {
        str(key): list(value)
        for key, value in dict(existing_bounds or {}).items()
        if isinstance(value, (list, tuple)) and len(value) == 2
    }
    tx_avg = _numeric(baseline_kpis.get("tx_avg_per_block"))
    tx_total = _numeric(baseline_kpis.get("tx_total"))
    total_gas = _numeric(baseline_kpis.get("total_gas_used"))
    block_time_avg = _numeric(baseline_kpis.get("block_time_avg"))
    blocks = _numeric(baseline_kpis.get("blocks"))
    reference_tps = _numeric(
        dict(reference.get("transactions", {}) or {}).get("tx_rate_tps")
    )
    reference_gas_limit = _numeric(
        dict(reference.get("transactions", {}) or {}).get("block_gas_limit")
    )
    if block_time_avg is None:
        block_time_avg = _numeric(
            dict(reference.get("consensus", {}) or {}).get("block_interval_sec")
        )

    if tx_avg is not None:
        bounds["base_tx_per_tick"] = _bounded_pair(
            tx_avg * 0.72,
            tx_avg * 1.65,
            floor=1.0,
            ceiling=100_000.0,
        )
    elif reference_tps is not None and block_time_avg is not None:
        offered_per_block = max(1.0, reference_tps * block_time_avg)
        bounds["base_tx_per_tick"] = _bounded_pair(
            offered_per_block * 0.5,
            offered_per_block * 1.5,
            floor=1.0,
            ceiling=100_000.0,
        )

    if block_time_avg is not None:
        bounds["block_interval_sec"] = _bounded_pair(
            block_time_avg * 0.65,
            block_time_avg * 1.25,
            floor=1.0,
            ceiling=60.0,
        )

    if tx_total is not None and tx_total > 0 and total_gas is not None:
        implied_gas_per_tx = total_gas / tx_total
        bounds["gas_per_tx"] = _bounded_pair(
            implied_gas_per_tx * 0.7,
            implied_gas_per_tx * 1.45,
            floor=21_000.0,
            ceiling=100_000.0,
        )
    if reference_gas_limit is not None:
        bounds["block_gas_limit"] = _bounded_pair(
            reference_gas_limit * 0.65,
            reference_gas_limit * 1.55,
            floor=1_000_000.0,
            ceiling=30_000_000.0,
        )

    # Runtime-aware latency prior: the core network handler saturates instability
    # above ~2000ms, so the useful calibration region for BlockSim-like uncle
    # pressure straddles that knee instead of the stale [3000, 9000] box.
    bounds["network_latency_ms"] = [1000.0, 3000.0]
    # Runtime-aware execution priors: the core execution handler exposes a
    # neutral multiplier and per-block tx jitter. Include the multiplier so
    # Stage 2 can decouple offered mempool demand from realized block inclusion,
    # and pin tx-count jitter to deterministic calibration mode so RNG draws are
    # spent on PoW timing/uncle behavior rather than avoidable tx noise.
    bounds["execution_tx_multiplier"] = [0.75, 1.35]
    bounds["execution_jitter"] = [0.0, 0.0]

    if blocks is not None and blocks > 0:
        bounds.setdefault("mempool_max_size", [1024.0, max(4096.0, blocks * 256.0)])
    bounds["pow_hash_rate"] = [1e15, 1e19]
    bounds["pow_difficulty"] = [1e15, 1e19]
    return bounds


def _build_evidence_requirements(
    *,
    config: Mapping[str, Any],
    adapter_result: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    duration: int | str,
    evidence_guided_bounds: bool = True,
    optimizer_population_size: int | None = None,
    optimizer_generations: int | None = None,
) -> dict[str, Any]:
    paths = dict(config.get("paths", {}) or {})
    requirements_path = Path(str(paths["requirements"]))
    requirements = _read_json(requirements_path)
    requirements = _duration_requirements(requirements, duration)
    reference = _blocksim_reference(
        adapter_result=adapter_result, baseline_kpis=baseline_kpis, duration=duration
    )
    if evidence_guided_bounds:
        requirements["parameter_bounds"] = _evidence_guided_parameter_bounds(
            reference=reference,
            baseline_kpis=baseline_kpis,
            existing_bounds=dict(requirements.get("parameter_bounds", {}) or {}),
        )
    requirements["blocksim_reference"] = reference
    requirements["target_kpis"] = dict(baseline_kpis)
    requirements["evaluation_targets"] = {
        "source": "blocksim_baseline_kpis",
        "primary_progress_metric": str(
            requirements.get("primary_progress_metric", "blocksim_fit_error")
        ),
        "kpi_names": sorted(str(k) for k in baseline_kpis.keys()),
        "kpi_values": dict(baseline_kpis),
    }
    overrides = _component_overrides(reference, baseline_kpis)
    _deep_merge(overrides, dict(requirements.get("component_overrides", {}) or {}))
    requirements["component_overrides"] = overrides
    requirements["selected_skill_names"] = list(GENERIC_SKILL_NAMES)
    if optimizer_population_size is not None:
        requirements["population_size"] = max(2, int(optimizer_population_size))
    if optimizer_generations is not None:
        requirements["max_generations"] = max(1, int(optimizer_generations))
    requirements.setdefault("pareto_size", 20)
    requirements.setdefault("fit_error_threshold", 0.1)
    requirements.setdefault("optimizer_convergence_patience", 12)
    requirements["evidence_guided_bounds"] = bool(evidence_guided_bounds)
    return requirements


def _previous_runner_feedback(request: ProposalRequest) -> dict[str, Any]:
    history = dict(request.methodology_prompt_history or {})
    previous_feedback = dict(history.get("previous_feedback", {}) or {})
    runner_feedback = previous_feedback.get("runner_feedback", {})
    return dict(runner_feedback) if isinstance(runner_feedback, Mapping) else {}


def _has_actionable_surface_feedback(feedback: Mapping[str, Any]) -> bool:
    residuals = dict(feedback.get("kpi_residuals", {}) or {})
    if not residuals:
        return False
    for residual in residuals.values():
        if not isinstance(residual, Mapping):
            continue
        direction = str(residual.get("direction", "")).strip()
        if direction and direction != "matched":
            return True
    return bool(feedback.get("architecture_revision_hints"))


def _normalize_feedback_curriculum(value: str | None) -> str:
    curriculum = str(value or "full").strip().lower().replace("-", "_")
    aliases = {
        "none": "full",
        "default": "full",
        "progressive_feedback": "progressive",
        "staged": "progressive",
        "staged_feedback": "progressive",
    }
    curriculum = aliases.get(curriculum, curriculum)
    if curriculum not in {"full", "progressive"}:
        raise ValueError("feedback_curriculum must be 'full' or 'progressive'")
    return curriculum


def _progressive_feedback_level(source_iteration_index: int) -> str:
    if int(source_iteration_index) <= 1:
        return "score_only"
    if int(source_iteration_index) == 2:
        return "top_1_residual"
    if int(source_iteration_index) == 3:
        return "top_3_residuals_with_hints"
    return "full"


def _ordered_residual_names(feedback: Mapping[str, Any]) -> list[str]:
    residuals = dict(feedback.get("kpi_residuals", {}) or {})
    ordered: list[str] = []
    for item in list(feedback.get("dominant_kpi_residuals", []) or []):
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("kpi", "")).strip()
        if name and name in residuals and name not in ordered:
            ordered.append(name)
    if len(ordered) < len(residuals):
        ranked = sorted(
            (dict(value, kpi=key) for key, value in residuals.items()),
            key=_residual_rank,
        )
        for item in ranked:
            name = str(item.get("kpi", "")).strip()
            if name and name not in ordered:
                ordered.append(name)
    return ordered


def _apply_part1_feedback_curriculum(
    feedback: Mapping[str, Any],
    *,
    curriculum: str,
    source_iteration_index: int,
) -> dict[str, Any]:
    """Throttle Part 1 feedback so ablations can test gradual feedback recovery."""
    curriculum = _normalize_feedback_curriculum(curriculum)
    full_feedback = copy.deepcopy(dict(feedback))
    if curriculum == "full":
        full_feedback["feedback_curriculum"] = "full"
        full_feedback["feedback_curriculum_level"] = "full"
        full_feedback["released_signal_count"] = len(
            dict(full_feedback.get("kpi_residuals", {}) or {})
        )
        return full_feedback

    level = _progressive_feedback_level(int(source_iteration_index))
    residuals = dict(full_feedback.get("kpi_residuals", {}) or {})
    ordered_names = _ordered_residual_names(full_feedback)
    if level == "score_only":
        released_names: list[str] = []
        released_hints: list[str] = []
    elif level == "top_1_residual":
        released_names = ordered_names[:1]
        released_hints = []
    elif level == "top_3_residuals_with_hints":
        released_names = ordered_names[:3]
        released_hints = list(
            full_feedback.get("architecture_revision_hints", []) or []
        )[:3]
    else:
        full_feedback["feedback_curriculum"] = "progressive"
        full_feedback["feedback_curriculum_level"] = "full"
        full_feedback["released_signal_count"] = len(residuals)
        return full_feedback

    released_residuals = {
        name: copy.deepcopy(residuals[name])
        for name in released_names
        if name in residuals
    }
    dominant = [
        copy.deepcopy(dict(item))
        for item in list(full_feedback.get("dominant_kpi_residuals", []) or [])
        if isinstance(item, Mapping) and str(item.get("kpi", "")) in released_residuals
    ]
    return {
        "fit_error": full_feedback.get("fit_error"),
        "fit_error_metrics_compared": full_feedback.get("fit_error_metrics_compared"),
        "kpi_residuals": released_residuals,
        "dominant_kpi_residuals": dominant,
        "architecture_revision_hints": released_hints,
        "feedback_curriculum": "progressive",
        "feedback_curriculum_level": level,
        "released_signal_count": len(released_residuals) + len(released_hints),
        "withheld_signal_count": max(
            0,
            len(residuals)
            + len(list(full_feedback.get("architecture_revision_hints", []) or []))
            - (len(released_residuals) + len(released_hints)),
        ),
    }


def _parameter_keys_for_feedback_names(names: Sequence[str]) -> set[str]:
    keys: set[str] = set()
    for raw_name in names:
        name = str(raw_name)
        if name in {"uncle_rate", "uncle_count_total"}:
            keys.add("network_latency_ms")
        if name in {"tx_total", "tx_avg_per_block", "tps"}:
            keys.add("base_tx_per_tick")
        if name in {"block_time_avg", "block_time_p95", "block_time_p99"}:
            keys.add("block_interval_sec")
        if name == "total_gas_used":
            keys.update({"gas_per_tx", "block_gas_limit"})
    return keys


def _requirements_for_methodology_iteration(
    *,
    base_requirements: Mapping[str, Any],
    request: ProposalRequest,
    baseline_kpis: Mapping[str, Any],
) -> dict[str, Any]:
    requirements = copy.deepcopy(dict(base_requirements))
    runner_feedback = _previous_runner_feedback(request)
    if not _has_actionable_surface_feedback(runner_feedback):
        return requirements

    guided_bounds = _evidence_guided_parameter_bounds(
        reference=dict(requirements.get("blocksim_reference", {}) or {}),
        baseline_kpis=baseline_kpis,
        existing_bounds=dict(requirements.get("parameter_bounds", {}) or {}),
    )
    feedback_curriculum = _normalize_feedback_curriculum(
        str(runner_feedback.get("feedback_curriculum", "full"))
    )
    feedback_level = str(runner_feedback.get("feedback_curriculum_level", "full"))
    admitted_parameter_keys: list[str] | None = None
    if feedback_curriculum == "progressive" and feedback_level != "full":
        admitted_keys = _parameter_keys_for_feedback_names(
            list(dict(runner_feedback.get("kpi_residuals", {}) or {}).keys())
        )
        if not admitted_keys:
            return requirements
        existing_bounds = dict(requirements.get("parameter_bounds", {}) or {})
        requirements["parameter_bounds"] = {
            **copy.deepcopy(existing_bounds),
            **{
                key: copy.deepcopy(guided_bounds[key])
                for key in sorted(admitted_keys)
                if key in guided_bounds
            },
        }
        admitted_parameter_keys = sorted(
            key for key in admitted_keys if key in guided_bounds
        )
    else:
        requirements["parameter_bounds"] = guided_bounds
    history = dict(request.methodology_prompt_history or {})
    requirements["methodology_surface_adaptation"] = {
        "source": "previous_stage2_feedback",
        "iteration_index": int(request.iteration_index),
        "feedback_fit_error": runner_feedback.get("fit_error"),
        "feedback_metrics_compared": runner_feedback.get("fit_error_metrics_compared"),
        "feedback_curriculum": feedback_curriculum,
        "feedback_curriculum_level": feedback_level,
        "admitted_parameter_keys": admitted_parameter_keys,
        "previous_candidate_parameter_surface_hash": history.get(
            "candidate_parameter_surface_hash"
        ),
    }
    return requirements


def _candidate_parameter_surface_from_requirements(
    requirements: Mapping[str, Any],
) -> dict[str, Any]:
    return numeric_parameter_bounds_from_requirements(requirements)


def _evidence_payload(
    *,
    config_path: Path,
    adapter_result: Mapping[str, Any],
    requirements: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    duration: int | str,
) -> dict[str, Any]:
    return {
        "pipeline_surface": "methodology_runtime",
        "formal_methodology": "Spec2Twin-Chain Algorithm 2",
        "config_path": str(config_path),
        "duration": duration,
        "trace_block_count": requirements.get("trace_block_count"),
        "max_ticks": requirements.get("max_ticks"),
        "duration_ticks": requirements.get("duration_ticks"),
        "objectives": dict(
            requirements.get("objectives", {"blocksim_fit_error": 1.0}) or {}
        ),
        "constraints": list(requirements.get("constraints", []) or []),
        "parameter_bounds": dict(requirements.get("parameter_bounds", {}) or {}),
        "enabled_modules": list(requirements.get("enabled_modules", []) or []),
        "blocksim_reference": dict(requirements.get("blocksim_reference", {}) or {}),
        "target_kpis": dict(baseline_kpis),
        "adapter_artifacts": {
            "blocksim_spec": str(adapter_result["blocksim_spec_path"]),
            "inputs_config": str(adapter_result["inputs_config_path"]),
            "trace": str(adapter_result["trace_path"]),
            "baseline_kpis": str(adapter_result["baseline_kpis_path"]),
        },
    }


def _attachments(
    adapter_result: Mapping[str, Any], evidence_path: Path
) -> tuple[str, ...]:
    return (
        str(Path(str(adapter_result["blocksim_spec_path"]))),
        str(Path(str(adapter_result["inputs_config_path"]))),
        str(Path(str(adapter_result["trace_path"]))),
        str(Path(str(adapter_result["baseline_kpis_path"]))),
        str(evidence_path),
    )


def _normalize_request_detail_profile(value: str | None) -> str:
    profile = str(value or "full").strip().lower().replace("-", "_")
    aliases = {
        "degraded": "diagnostic_downgraded",
        "downgraded": "diagnostic_downgraded",
        "diagnostic_degraded": "diagnostic_downgraded",
        "minimal": "diagnostic_downgraded",
    }
    profile = aliases.get(profile, profile)
    if profile not in {"full", "diagnostic_downgraded"}:
        raise ValueError(
            "request_detail_profile must be 'full' or 'diagnostic_downgraded'"
        )
    return profile


def _base_request_text(
    *,
    evidence: Mapping[str, Any],
    requirements: Mapping[str, Any],
    request_detail_profile: str = "full",
) -> str:
    target_kpis = sorted(
        str(k) for k in dict(evidence.get("target_kpis", {}) or {}).keys()
    )
    profile = _normalize_request_detail_profile(request_detail_profile)
    if profile == "diagnostic_downgraded":
        return (
            "Execute Spec2Twin-Chain METHODOLOGY Algorithm 2 for one BlockSim/EVM-PoW "
            "digital-twin construction candidate. Use the attached evidence files as the "
            "source of truth, but infer the architecture and optimizer-visible parameter "
            "surface from the evidence instead of following a pre-specified mechanism checklist. "
            "Author a schema-valid SkeletonPackage. Preserve the evaluation contract fields: "
            "blocksim_reference, target_kpis, evaluation_targets, duration_ticks, max_ticks, "
            "trace_block_count, objectives, constraints, and primary_progress_metric. Optimize "
            "the fixed-architecture Stage 2 surface against blocksim_fit_error. If runtime "
            "context includes previous feedback or exemplars, use it to revise the skeleton "
            "architecture and parameterization rather than merely copying prior package text. "
            "Every scoring_intent.derived_metrics item must include an expression or metric. "
            "Do not duplicate blocksim_fit_error as a name-only derived metric; define it under "
            "scoring_intent.objectives with expression raw.blocksim_fit_error. "
            "Do not author constraint_satisfaction_ratio as a derived metric; it is optimizer "
            "metadata, not a block-schema KPI. "
            "Do not introduce unsupported chain semantics. Target KPI names: "
            f"{target_kpis}."
        )
    return (
        "Execute Spec2Twin-Chain METHODOLOGY Algorithm 2 for one Part 1 BlockSim/EVM-PoW "
        "digital-twin construction candidate. Treat this as a request-native upper-level "
        "architecture proposal conditioned on raw evidence E, not as a replay of any old Part 1 script. "
        "Author a schema-valid SkeletonPackage for an Ethereum proof-of-work mempool + consensus + "
        "execution twin. Stage 2 will run NSGA-II lower-level optimization over the authored bounds. "
        "Preserve BlockSim evidence as structured package metadata/scoring intent: blocksim_reference, "
        "target_kpis, evaluation_targets, duration_ticks, max_ticks, trace_block_count, component_overrides, "
        "objectives, constraints, and primary_progress_metric. The primary request-conditioned objective is "
        "blocksim_fit_error as J_fit; stability/cost may be represented as guardrails/reporting unless the "
        "evidence requires additional explicit objectives. Every scoring_intent.derived_metrics item must "
        "include an expression or metric. Do not duplicate blocksim_fit_error as a name-only derived metric; "
        "define it under scoring_intent.objectives with expression raw.blocksim_fit_error. "
        "Do not author constraint_satisfaction_ratio as a derived metric; it is optimizer metadata, "
        "not a block-schema KPI. Treat evidence-guided parameter bounds as the Stage-2 search box, "
        "not as optional prose. Use realistic EVM-PoW mechanisms: stochastic PoW "
        "timing, propagation-delay uncle pressure, gas-limited block capacity, mempool offered demand, and "
        "hash-power distribution. Do not introduce PBS, post-Merge proof of stake, MEV-Boost, or unsupported "
        "custom semantics. Target KPI names: "
        f"{target_kpis}. Parameter bounds supplied by evidence: {sorted(dict(requirements.get('parameter_bounds', {}) or {}).keys())}."
    )


def _iteration_request_text(
    *,
    base_request_text: str,
    request: ProposalRequest,
) -> str:
    return build_methodology_request_text(
        base_request_text=base_request_text, request=request
    )


def _replay_problem_payload(
    *, evidence: Mapping[str, Any], baseline_kpis: Mapping[str, Any]
) -> dict[str, Any]:
    parameter_bounds = dict(evidence.get("parameter_bounds", {}) or {}) or {
        "block_interval_sec": [10.0, 16.0],
        "base_tx_per_tick": [100.0, 320.0],
        "network_latency_ms": [3000.0, 9000.0],
    }
    objectives = dict(evidence.get("objectives", {}) or {}) or {
        "blocksim_fit_error": 1.0
    }
    primary_metric = str(
        evidence.get("primary_progress_metric")
        or next(iter(objectives), "blocksim_fit_error")
    )
    return {
        "summary": "Methodology-runtime replay problem for BlockSim/EVM-PoW calibration evidence.",
        "chain_profile": "evm_pow",
        "requested_capabilities": [
            "preserve BlockSim evidence as structured scoring context",
            "author optimizer-visible EVM-PoW parameter bounds",
            "emit KPI outputs comparable to BlockSim baseline KPIs",
        ],
        "enabled_modules": list(
            evidence.get("enabled_modules", [])
            or [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "mining",
                "telemetry",
                "fee_market",
            ]
        ),
        "component_overrides": dict(evidence.get("component_overrides", {}) or {}),
        "parameter_bounds": parameter_bounds,
        "objectives": objectives,
        "constraints": list(
            evidence.get("constraints", [])
            or [{"metric": "block_time_avg", "op": "<=", "value": 20.0}]
        ),
        "interaction_template": "default_timeline",
        "assumptions": [
            "The attached BlockSim artifacts define the evidence E for this construction instance.",
            "Stage 1 chooses architecture and bounds; Stage 2 owns NSGA-II parameter refinement.",
            "The deterministic runtime is an aggregate twin, not a byte-for-byte BlockSim clone.",
        ],
        "unresolved_gaps": [],
        "evidence_confidence": 0.95,
        "component_intents": [],
        "scoring_intent": {
            "objectives": {
                primary_metric: {
                    "name": primary_metric,
                    "metric": primary_metric,
                    "expression": (
                        "raw.blocksim_fit_error"
                        if primary_metric == "blocksim_fit_error"
                        else f"dt_kpis.{primary_metric}"
                    ),
                    "weight": float(objectives.get(primary_metric, 1.0) or 1.0),
                    "direction": "min",
                    "target": primary_metric,
                }
            },
            "primary_progress_metric": primary_metric,
            "constraints": list(evidence.get("constraints", []) or []),
            "targets": dict(baseline_kpis),
        },
        "metadata": {
            "pipeline_surface": "methodology_runtime",
            "blocksim_reference": dict(evidence.get("blocksim_reference", {}) or {}),
            "evaluation_targets": dict(evidence.get("evaluation_targets", {}) or {}),
            "duration_ticks": evidence.get("duration_ticks"),
            "max_ticks": evidence.get("max_ticks"),
            "trace_block_count": evidence.get("trace_block_count"),
        },
    }


def _run_author_preflight(
    *,
    worker: str,
    input_paths: Sequence[str],
    output_dir: Path,
    requirements: Mapping[str, Any],
) -> dict[str, Any]:
    report = run_preflight(
        worker=worker,
        input_paths=[str(item) for item in input_paths],
        output_dir=str(output_dir),
        require_worker=True,
        explicit_requirements=requirements,
        compiled_runtime_requirements={},
    )
    if not bool(report.get("ok", False)):
        raise RuntimeError(
            "part1_methodology_author_preflight_failed:"
            + ";".join(str(item) for item in report.get("failures", []))
        )
    return dict(report)


def _residual_rank(item: Mapping[str, Any]) -> tuple[float, float, str]:
    relative = item.get("relative_delta")
    absolute = item.get("absolute_delta")
    relative_score = abs(float(relative)) if isinstance(relative, (int, float)) else 0.0
    absolute_score = abs(float(absolute)) if isinstance(absolute, (int, float)) else 0.0
    return (-relative_score, -absolute_score, str(item.get("kpi", "")))


def _part1_revision_hints(
    residuals: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    hints: list[str] = []

    def _direction(name: str) -> str | None:
        residual = residuals.get(name)
        return str(residual.get("direction")) if isinstance(residual, Mapping) else None

    if _direction("block_time_avg") in {"too_low", "too_high"}:
        hints.append(
            "block_time_avg is "
            f"{_direction('block_time_avg')}; revise block_interval_sec / PoW timing "
            "exposure before copying the prior skeleton."
        )
    if _direction("tx_total") in {"too_low", "too_high"} or _direction(
        "tx_avg_per_block"
    ) in {"too_low", "too_high"}:
        hints.append(
            "transaction throughput residuals remain; revise base_tx_per_tick, "
            "execution_tx_multiplier, gas_per_tx, and block_gas_limit exposure."
        )
    if _direction("total_gas_used") in {"too_low", "too_high"}:
        hints.append(
            "total_gas_used is "
            f"{_direction('total_gas_used')}; check gas_per_tx and block_gas_limit "
            "parameterization against the BlockSim target."
        )
    if _direction("uncle_rate") in {"too_low", "too_high"} or _direction(
        "uncle_count_total"
    ) in {"too_low", "too_high"}:
        active = "uncle_rate" if _direction("uncle_rate") else "uncle_count_total"
        hints.append(
            f"{active} is {_direction(active)}; revise network_latency_ms, propagation "
            "delay, and stale/uncle pressure semantics."
        )
    if not hints and residuals:
        dominant = sorted(
            (dict(value, kpi=key) for key, value in residuals.items()),
            key=_residual_rank,
        )[:3]
        names = ", ".join(str(item["kpi"]) for item in dominant)
        hints.append(f"Dominant KPI residuals remain for {names}; revise the skeleton.")
    return hints


def _build_part1_stage2_feedback(
    *,
    best_simulation: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
) -> dict[str, Any]:
    dt_kpis = dict(best_simulation.get("dt_kpis", {}) or {})
    generic = build_metric_residual_feedback(
        observed_metrics=dt_kpis,
        target_metrics=baseline_kpis,
        fit_error=best_simulation.get("blocksim_fit_error"),
        metrics_compared=best_simulation.get("fit_error_metrics_compared"),
    )
    residuals = {
        str(key): {
            "target": residual.target,
            "observed": residual.observed,
            "absolute_delta": residual.absolute_delta,
            "relative_delta": residual.relative_delta,
            "absolute_relative_delta": (
                abs(residual.relative_delta)
                if residual.relative_delta is not None
                else None
            ),
            "direction": residual.direction,
        }
        for key, residual in generic.residuals.items()
    }
    dominant = [
        dict(residuals[residual.metric], kpi=residual.metric)
        for residual in generic.dominant_residuals
    ]
    return {
        "fit_error": generic.fit_error,
        "fit_error_metrics_compared": generic.metrics_compared,
        "kpi_residuals": residuals,
        "dominant_kpi_residuals": dominant,
        "architecture_revision_hints": _part1_revision_hints(residuals),
    }


class _Part1MethodologyHooks(MethodologyExperimentHooks):
    def __init__(
        self,
        *,
        base_request_text: str,
        baseline_kpis: Mapping[str, Any],
        feedback_curriculum: str = "full",
    ) -> None:
        self.base_request_text = base_request_text
        self.baseline_kpis = dict(baseline_kpis)
        self.feedback_curriculum = _normalize_feedback_curriculum(feedback_curriculum)
        self._stage2_feedback_count = 0

    def build_iteration_requirements(
        self, *, base_requirements: Mapping[str, Any], request: ProposalRequest
    ) -> Mapping[str, Any]:
        return _requirements_for_methodology_iteration(
            base_requirements=base_requirements,
            request=request,
            baseline_kpis=self.baseline_kpis,
        )

    def build_base_request_text(self, *, request: ProposalRequest) -> str:
        return self.base_request_text

    def build_stage2_feedback(
        self, *, stage2_result: Any, baseline_kpis: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        self._stage2_feedback_count += 1
        feedback = _build_part1_stage2_feedback(
            best_simulation=dict(getattr(stage2_result, "best_simulation", {}) or {}),
            baseline_kpis=baseline_kpis,
        )
        return _apply_part1_feedback_curriculum(
            feedback,
            curriculum=self.feedback_curriculum,
            source_iteration_index=self._stage2_feedback_count,
        )


def _write_audit_files(
    *,
    output_dir: Path,
    baseline_kpis: Mapping[str, Any],
    iterations: Sequence[Mapping[str, Any]],
    runtime_payload: Mapping[str, Any],
) -> None:
    audit_dir = output_dir / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    best = best_iteration(iterations, metric_key="fit_error", direction="min")
    write_iteration_progress_csv(
        audit_dir / "iteration_progress.csv", iterations=iterations
    )
    with (audit_dir / "kpi_comparison.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        fieldnames = [
            "kpi",
            "blocksim",
            *[f"iter_{int(item.get('iteration_index', 0)):03d}" for item in iterations],
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        keys = sorted(str(k) for k in baseline_kpis.keys())
        for key in keys:
            row = {"kpi": key, "blocksim": baseline_kpis.get(key)}
            for item in iterations:
                dt_kpis = dict(
                    dict(item.get("best_simulation", {}) or {}).get("dt_kpis", {}) or {}
                )
                row[f"iter_{int(item.get('iteration_index', 0)):03d}"] = dt_kpis.get(
                    key
                )
            writer.writerow(row)
    diagnosis = methodology_runtime_semantics_markdown(
        title="Part 1 unified methodology-runtime run diagnosis",
        runtime_payload=runtime_payload,
        best_iteration=best,
        footer=(
            "## KPI comparison\n\n"
            "See `kpi_comparison.csv` for the per-KPI BlockSim-vs-DT table and "
            "`iteration_progress.csv` for per-iteration fit progression.\n\n"
            "## Bottleneck diagnosis placeholder\n\n"
            "This generated audit records the evidence needed for manual diagnosis. "
            "If fit remains poor, inspect Stage 1 parameter bounds, Stage 2 frontier "
            "spread, simulator KPI gaps, and hash acknowledgements before changing "
            "prompts or launching more runs."
        ),
    )
    (audit_dir / "run_diagnosis.md").write_text(diagnosis, encoding="utf-8")
    (audit_dir / "stage1_vs_blocksim.md").write_text(
        "# Stage 1 vs BlockSim evidence\n\nReview each `iter_XXX/stage1/` package against `adapter/baseline_kpis.json` and `inputs/methodology_runtime_evidence.json`.\n",
        encoding="utf-8",
    )


def _require_complete_runtime_status(runtime_payload: Mapping[str, Any]) -> None:
    status = str(runtime_payload.get("status", "")).strip()
    if status == "complete":
        return
    diagnostics = dict(runtime_payload.get("diagnostics", {}) or {})
    reason = (
        diagnostics.get("incomplete_reason")
        or diagnostics.get("error")
        or "unknown_runtime_failure"
    )
    raise RuntimeError(f"methodology_runtime_{status}: {reason}")


def run_part1_methodology_runtime_one_run(
    config_path: str | Path,
    output_dir: str | Path,
    *,
    mode: str = "replay",
    algorithm_iterations: int = 8,
    lower_level_max_iterations: int | None = None,
    top_k_exemplars: int = 3,
    seed: int | None = None,
    evidence_guided_bounds: bool = True,
    optimizer_population_size: int | None = None,
    optimizer_generations: int | None = None,
    request_detail_profile: str = "full",
    feedback_curriculum: str = "full",
) -> dict[str, Any]:
    config_path = Path(config_path).resolve()
    config = load_adapter_config(config_path)
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    request_detail_profile = _normalize_request_detail_profile(request_detail_profile)
    feedback_curriculum = _normalize_feedback_curriculum(feedback_curriculum)
    adapter_dir = output_dir / "adapter"
    adapter_result = run_adapter(config_path, adapter_dir)
    duration = _duration_value(config, adapter_result)
    baseline_kpis = _read_json(Path(str(adapter_result["baseline_kpis_path"])))
    requirements = _build_evidence_requirements(
        config=config,
        adapter_result=adapter_result,
        baseline_kpis=baseline_kpis,
        duration=duration,
        evidence_guided_bounds=bool(evidence_guided_bounds),
        optimizer_population_size=optimizer_population_size,
        optimizer_generations=optimizer_generations,
    )
    inputs_dir = output_dir / "inputs"
    evidence = _evidence_payload(
        config_path=config_path,
        adapter_result=adapter_result,
        requirements=requirements,
        baseline_kpis=baseline_kpis,
        duration=duration,
    )
    evidence_path = inputs_dir / "methodology_runtime_evidence.json"
    _write_json(evidence_path, evidence)
    attachments = _attachments(adapter_result, evidence_path)
    stage1_cfg = dict(config.get("stage1", {}) or {})
    stage2_cfg = dict(config.get("stage2", {}) or {})
    resolved_lower_level_max_iterations = int(
        lower_level_max_iterations
        if lower_level_max_iterations is not None
        else stage2_cfg.get("max_iterations", 15)
    )
    resolved_seed = int(seed if seed is not None else stage2_cfg.get("seed", 0))
    mode = str(mode).strip().lower()
    if mode not in {"replay", "author"}:
        raise ValueError("mode must be 'replay' or 'author'")
    author_preflight = None
    if mode == "author":
        if str(os.environ.get("DT_ENGINE_RUN_REAL_LLM_TESTS", "")).strip() != "1":
            raise RuntimeError(
                "part1_methodology_live_author_requires_DT_ENGINE_RUN_REAL_LLM_TESTS=1"
            )
        worker_name = str(stage1_cfg.get("worker", "codex"))
        author_preflight = _run_author_preflight(
            worker=worker_name,
            input_paths=[*attachments],
            output_dir=output_dir,
            requirements=requirements,
        )
        worker_runtime = create_worker_runtime(
            worker_name,
            model=str(stage1_cfg.get("model", "gpt-5.4")),
            reasoning_effort=str(stage1_cfg.get("reasoning_effort", "high")),
        )
    else:
        replay_payload = _replay_problem_payload(
            evidence=evidence, baseline_kpis=baseline_kpis
        )
        verifier_payload = {
            "verdict": "PASS",
            "confidence": 0.95,
            "required_fixes": [],
            "strengths": [
                "Replay payload preserves methodology-runtime evidence structure."
            ],
            "metadata": {"replay": True, "pipeline_surface": "methodology_runtime"},
        }
        worker_runtime = create_replay_worker_runtime(
            worker_payload_builder=lambda _request: replay_payload,
            verifier_payload_builder=lambda _request: verifier_payload,
            runtime_root=output_dir,
        )
    runtime_inputs = MethodologyRuntimeInputs(
        request_text=_base_request_text(
            evidence=evidence,
            requirements=requirements,
            request_detail_profile=request_detail_profile,
        ),
        attachments=attachments,
        requirements=requirements,
        baseline_kpis=baseline_kpis,
        metadata={
            "paper_experiment": "part1",
            "pipeline_surface": "methodology_runtime",
            "mode": mode,
            "trace_block_count": int(requirements.get("trace_block_count") or 0),
            "duration_ticks": requirements.get("duration_ticks"),
            "max_ticks": requirements.get("max_ticks"),
            "selected_skill_names": list(GENERIC_SKILL_NAMES),
            "request_detail_profile": request_detail_profile,
            "feedback_curriculum": feedback_curriculum,
        },
    )
    hooks = _Part1MethodologyHooks(
        base_request_text=runtime_inputs.request_text,
        baseline_kpis=baseline_kpis,
        feedback_curriculum=feedback_curriculum,
    )
    harness = MethodologyExperimentHarness(
        inputs=MethodologyHarnessInputs(
            output_dir=output_dir,
            runtime_inputs=runtime_inputs,
            requirements=requirements,
            baseline_kpis=baseline_kpis,
            worker_runtime=worker_runtime,
            stage1_runner=run_stage1_package_pipeline,
            stage2_runner=run_stage2_package_pipeline,
            verifier_runtime=None,
            agentic_authoring_mode="off",
            enable_custom_runtime=False,
            stage2_seed=resolved_seed,
            benchmark_metadata={
                "paper_experiment": "part1",
                "pipeline_surface": "methodology_runtime",
            },
            request_metadata={
                "request_detail_profile": request_detail_profile,
                "feedback_curriculum": feedback_curriculum,
                "paper_experiment": "part1",
            },
        ),
        hooks=hooks,
    )
    runtime_config = MethodologyRuntimeConfig(
        algorithm_iterations=max(1, int(algorithm_iterations)),
        candidate_budget_per_iteration=1,
        lower_level_max_iterations=max(1, int(resolved_lower_level_max_iterations)),
        archive_enabled=True,
        archive_strategy="top_k",
        exemplars_enabled=True,
        exemplar_top_k=max(0, int(top_k_exemplars)),
        seed=resolved_seed,
    )
    runtime_result = run_methodology_runtime(
        config=runtime_config,
        inputs=runtime_inputs,
        proposal_runner=harness.proposal_runner,
        stage2_runner=harness.stage2_runner,
    )
    runtime_payload = runtime_result_payload(runtime_result)
    _write_json(output_dir / "runtime_result.json", runtime_payload)
    _write_json(
        output_dir / "archive_state.json", runtime_payload.get("archive_state", {})
    )
    best = best_iteration(harness.iterations, metric_key="fit_error", direction="min")
    manifest = {
        "pipeline_surface": "methodology_runtime",
        "mode": mode,
        "request_detail_profile": request_detail_profile,
        "feedback_curriculum": feedback_curriculum,
        "config_path": str(config_path),
        "algorithm_iterations": max(1, int(algorithm_iterations)),
        "candidate_budget_per_iteration": 1,
        "lower_level_max_iterations": max(1, int(resolved_lower_level_max_iterations)),
        "optimizer_population_size": requirements.get("population_size"),
        "optimizer_generations": requirements.get("max_generations"),
        "evidence_guided_bounds": requirements.get("evidence_guided_bounds"),
        "exemplar_top_k": max(0, int(top_k_exemplars)),
        "top_k_exemplars": max(0, int(top_k_exemplars)),
        "seed": resolved_seed,
        "runtime_status": runtime_payload.get("status"),
        "candidate_budget_status": runtime_payload.get("candidate_budget_status"),
        "runtime_diagnostics": dict(runtime_payload.get("diagnostics", {}) or {}),
        "attachments": list(attachments),
        "duration": duration,
        "trace_block_count": requirements.get("trace_block_count"),
        "max_ticks": requirements.get("max_ticks"),
        "duration_ticks": requirements.get("duration_ticks"),
        "worker": {
            "name": getattr(worker_runtime, "worker_name", None),
            "model": stage1_cfg.get("model"),
            "reasoning_effort": stage1_cfg.get("reasoning_effort"),
            "selected_skill_names": list(GENERIC_SKILL_NAMES),
        },
        "author_preflight": author_preflight,
        "iterations": [
            {
                "iteration_index": item.get("iteration_index"),
                "stage1_dir": item.get("stage1_dir"),
                "stage2_dir": item.get("stage2_dir"),
                "fit_error": item.get("fit_error"),
                "stage2_feedback_curriculum_level": dict(
                    item.get("stage2_feedback", {}) or {}
                ).get("feedback_curriculum_level"),
                "stage2_feedback_released_signal_count": dict(
                    item.get("stage2_feedback", {}) or {}
                ).get("released_signal_count"),
                "prompt_history_input_hash": item.get("prompt_history_input_hash"),
                "methodology_feedback_context_input_hash": item.get(
                    "methodology_feedback_context_input_hash"
                ),
                "stage2_consumed_methodology_feedback_context_hash": item.get(
                    "stage2_consumed_methodology_feedback_context_hash"
                ),
            }
            for item in harness.iterations
        ],
        "best_iteration_index": best.get("iteration_index") if best else None,
        "best_fit_error": best.get("fit_error") if best else None,
        "best_stage2_dir": best.get("stage2_dir") if best else None,
    }
    _write_json(output_dir / "run_manifest.json", manifest)
    _write_audit_files(
        output_dir=output_dir,
        baseline_kpis=baseline_kpis,
        iterations=harness.iterations,
        runtime_payload=runtime_payload,
    )
    _require_complete_runtime_status(runtime_payload)
    return manifest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one extensive Part 1 calibration through the unified methodology runtime."
    )
    parser.add_argument(
        "--config", required=True, help="Path to Part 1 adapter_config.json"
    )
    parser.add_argument("--output-dir", required=True, help="Destination run root")
    parser.add_argument("--mode", choices=("replay", "author"), default="replay")
    parser.add_argument(
        "--algorithm-iterations",
        type=int,
        default=8,
        help="Algorithm-2 outer iteration count",
    )
    parser.add_argument(
        "--stage2-max-iterations",
        type=int,
        default=None,
        help="Lower-level Stage-2 budget per outer iteration",
    )
    parser.add_argument(
        "--top-k-exemplars",
        type=int,
        default=3,
        help="Top-K exemplar count for runtime prompt history",
    )
    parser.add_argument("--seed", type=int, default=None, help="Base Stage-2 seed")
    parser.add_argument(
        "--no-evidence-guided-bounds",
        action="store_true",
        help="Use static requirements parameter bounds without BlockSim-evidence relaxation.",
    )
    parser.add_argument(
        "--optimizer-population-size",
        type=int,
        default=None,
        help="Stage-2 NSGA-II population_size override.",
    )
    parser.add_argument(
        "--optimizer-generations",
        type=int,
        default=None,
        help="Stage-2 NSGA-II max_generations override.",
    )
    parser.add_argument(
        "--request-detail-profile",
        choices=("full", "diagnostic_downgraded"),
        default="full",
        help=(
            "Initial request detail profile. diagnostic_downgraded removes direct "
            "mechanism and parameter-bound hints while preserving evidence/scoring fields."
        ),
    )
    parser.add_argument(
        "--feedback-curriculum",
        choices=("full", "progressive"),
        default="full",
        help=(
            "Feedback release schedule. progressive intentionally throttles Stage-2 "
            "diagnostics across outer iterations for ablation studies."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_part1_methodology_runtime_one_run(
        args.config,
        args.output_dir,
        mode=str(args.mode),
        algorithm_iterations=int(args.algorithm_iterations),
        lower_level_max_iterations=args.stage2_max_iterations,
        top_k_exemplars=int(args.top_k_exemplars),
        seed=args.seed,
        evidence_guided_bounds=not bool(args.no_evidence_guided_bounds),
        optimizer_population_size=args.optimizer_population_size,
        optimizer_generations=args.optimizer_generations,
        request_detail_profile=str(args.request_detail_profile),
        feedback_curriculum=str(args.feedback_curriculum),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
