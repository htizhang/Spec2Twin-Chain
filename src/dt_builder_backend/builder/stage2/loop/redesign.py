"""Structural redesign utilities for Stage-2 feedback loops.

This module owns deterministic trigger policy, worker selection, no-op
redesign detection, and bounded skeleton updates. It intentionally separates
redesign attempts from effective structural changes.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Mapping, Optional

from dt_builder_backend.builder.shared import (
    build_design_prompt_context,
    default_worker_name,
)
from dt_builder_backend.builder.stage2.redesign_graph import (
    run_structural_redesign_graph,
)
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.interfaces import WorkerClient


def _to_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return default


def _to_int(value: Any, default: int) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _to_float(value: Any, default: Optional[float]) -> Optional[float]:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _resolve_stage2_worker_name(
    requirements: Mapping[str, Any],
    redesign_context: Mapping[str, Any] | None,
) -> str:
    explicit = requirements.get("stage2_redesign_worker") or requirements.get(
        "stage2_worker"
    )
    if explicit:
        return str(explicit)
    if isinstance(redesign_context, Mapping):
        context_value = redesign_context.get(
            "stage2_redesign_worker"
        ) or redesign_context.get("stage2_worker")
        if context_value:
            return str(context_value)
    env_value = os.getenv("DT_ENGINE_STAGE2_WORKER", "").strip()
    return env_value or default_worker_name()


def _resolve_stage2_safety_worker_name(
    requirements: Mapping[str, Any],
    redesign_context: Mapping[str, Any] | None,
    *,
    default_worker: str,
) -> str:
    explicit = requirements.get("stage2_redesign_safety_worker")
    if explicit:
        return str(explicit)
    if isinstance(redesign_context, Mapping):
        context_value = redesign_context.get(
            "stage2_redesign_safety_worker"
        ) or redesign_context.get("verifier_name")
        if context_value:
            return str(context_value)
    env_value = os.getenv("DT_ENGINE_STAGE2_SAFETY_WORKER", "").strip()
    return env_value or str(default_worker)


def select_redesign_worker(
    *,
    use_llm: bool,
    explicit_worker: WorkerClient | None = None,
    require_real_llm: bool = False,
) -> tuple[WorkerClient | None, list[str]]:
    """Resolve worker client for structural redesign."""
    warnings: list[str] = []
    if explicit_worker is not None:
        return explicit_worker, warnings
    if not use_llm:
        if require_real_llm:
            raise RuntimeError(
                "Stage-2 redesign requires a worker-backed LLM call, but structural_feedback_use_llm is disabled."
            )
        return None, warnings
    if require_real_llm:
        raise RuntimeError(
            "Stage-2 redesign requires a worker-backed LLM call, but no worker client was provided."
        )
    warnings.append(
        "Stage-2 redesign requested worker-backed LLM feedback but no worker client was provided; fallback to rule-based redesign."
    )
    return None, warnings


def select_redesign_safety_worker(
    *,
    use_llm: bool,
    explicit_worker: WorkerClient | None = None,
    fallback_worker: WorkerClient | None = None,
    require_real_llm: bool = False,
) -> tuple[WorkerClient | None, list[str]]:
    """Resolve the safety-review worker for structural redesign."""
    warnings: list[str] = []
    if explicit_worker is not None:
        return explicit_worker, warnings
    if not use_llm:
        if require_real_llm:
            raise RuntimeError(
                "Stage-2 redesign safety review requires a worker-backed LLM call, but structural_feedback_use_llm is disabled."
            )
        return None, warnings
    if fallback_worker is not None:
        warnings.append(
            "Stage-2 redesign safety review is falling back to the redesign worker identity because no explicit safety worker was provided."
        )
        return fallback_worker, warnings
    if require_real_llm:
        raise RuntimeError(
            "Stage-2 redesign safety review requires a worker-backed LLM call, but no safety worker client was provided."
        )
    warnings.append(
        "Stage-2 redesign safety review requested worker-backed LLM feedback but no safety worker client was provided; safety review is unavailable."
    )
    return None, warnings


def should_trigger_structural_redesign(
    *,
    feedback: Mapping[str, Any],
    constraints_satisfied: bool,
    iteration_index: int,
    max_iterations: int,
    redesign_count: int,
    requirements: Mapping[str, Any],
) -> Dict[str, Any]:
    """Evaluate whether the loop should request a structural redesign."""
    compiled_scoring_plan = requirements.get("compiled_scoring_plan")
    redesign_policy = (
        dict(compiled_scoring_plan.get("redesign_policy", {}) or {})
        if isinstance(compiled_scoring_plan, Mapping)
        else {}
    )
    enabled = _to_bool(
        redesign_policy.get(
            "enabled",
            requirements.get("enable_structural_feedback_loop"),
        ),
        False,
    )
    if not enabled:
        return {"triggered": False, "reason": "feedback_loop_disabled"}
    if iteration_index >= max_iterations:
        return {"triggered": False, "reason": "last_iteration"}

    max_redesigns = _to_int(
        redesign_policy.get(
            "max_redesigns",
            requirements.get("max_structural_redesigns"),
        ),
        max(0, max_iterations - 1),
    )
    if redesign_count >= max_redesigns:
        return {"triggered": False, "reason": "redesign_budget_exhausted"}

    if _to_bool(
        redesign_policy.get("force", requirements.get("force_structural_redesign")),
        False,
    ):
        return {"triggered": True, "reason": "forced"}

    if (not constraints_satisfied) and _to_bool(
        redesign_policy.get(
            "on_constraint_failure",
            requirements.get("redesign_on_constraint_failure"),
        ),
        True,
    ):
        return {"triggered": True, "reason": "constraint_failure"}

    if _to_bool(redesign_policy.get("require_acceptance_failure"), False) and _to_bool(
        feedback.get("acceptance_passed"),
        False,
    ):
        return {"triggered": False, "reason": "acceptance_already_passed"}

    if iteration_index < max(
        1,
        _to_int(
            redesign_policy.get("minimum_iterations_before_redesign"),
            1,
        ),
    ):
        return {"triggered": False, "reason": "minimum_iteration_not_met"}

    metric_name = str(
        redesign_policy.get(
            "metric",
            feedback.get("primary_progress_metric", "blocksim_fit_error"),
        )
    )
    metric_value = _to_float(
        (
            dict(feedback.get("metric_values", {}) or {}).get(metric_name)
            if isinstance(feedback.get("metric_values"), Mapping)
            else None
        ),
        _to_float(
            feedback.get("primary_progress_value"),
            _to_float(feedback.get("fit_error"), None),
        ),
    )
    if metric_value is None:
        return {"triggered": False, "reason": "no_numeric_progress_metric"}

    threshold = _to_float(
        redesign_policy.get(
            "threshold",
            requirements.get("redesign_fit_error_threshold"),
        ),
        _to_float(requirements.get("fit_error_threshold"), None),
    )
    no_improvement_streak = _to_int(feedback.get("no_improvement_streak"), 0)
    patience = max(
        0,
        _to_int(
            redesign_policy.get("patience", requirements.get("redesign_patience")),
            1,
        ),
    )
    operator = str(redesign_policy.get("operator", ">")).strip()

    if (
        threshold is not None
        and (
            (operator == ">" and metric_value > threshold)
            or (operator == ">=" and metric_value >= threshold)
            or (operator == "<" and metric_value < threshold)
            or (operator == "<=" and metric_value <= threshold)
        )
        and no_improvement_streak >= patience
    ):
        return {
            "triggered": True,
            "reason": "primary_metric_plateau",
            "metric": metric_name,
        }

    return {"triggered": False, "reason": "policy_not_met"}


def _sanitize_discrete_choices(items: list[Dict[str, Any]]) -> list[Dict[str, Any]]:
    clean: list[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        parameter = str(item.get("parameter", "")).strip().lower()
        if parameter in {"backend", "execution_backend"}:
            continue
        clean.append(dict(item))
    return clean


def _sanitize_architecture_candidates(items: Any) -> list[Dict[str, Any]]:
    if not isinstance(items, list):
        return []
    clean: list[Dict[str, Any]] = []
    for idx, item in enumerate(items):
        if not isinstance(item, Mapping):
            continue
        record: Dict[str, Any] = {}
        candidate_id = str(
            item.get("candidate_id")
            or item.get("id")
            or item.get("name")
            or f"candidate_{idx + 1}"
        ).strip()
        if candidate_id:
            record["candidate_id"] = candidate_id

        enabled_modules = item.get("enabled_modules")
        if isinstance(enabled_modules, list):
            modules = [str(module) for module in enabled_modules if str(module)]
            if modules:
                record["enabled_modules"] = modules

        for key in (
            "configuration",
            "fixed_parameters",
            "discrete_overrides",
            "parameter_overrides",
        ):
            value = item.get(key)
            if isinstance(value, Mapping):
                record[key] = dict(value)

        if record:
            clean.append(record)
    return clean


def _coerce_stage1_perception(
    *,
    current_skeleton: SkeletonContract,
    baseline_kpis: Mapping[str, Any],
    requirements: Mapping[str, Any],
    blocksim_spec: Mapping[str, Any],
    redesign_context: Mapping[str, Any] | None,
) -> Dict[str, Any]:
    if isinstance(redesign_context, Mapping):
        explicit_perception = redesign_context.get("stage1_perception")
        if isinstance(explicit_perception, Mapping):
            return dict(explicit_perception)

        stage1_execution = redesign_context.get("stage1_execution_context")
        if isinstance(stage1_execution, Mapping):
            embedded = stage1_execution.get("perceptions")
            if isinstance(embedded, Mapping):
                return dict(embedded)

    chain_profile = str(
        (
            (redesign_context or {})
            .get("stage1_execution_context", {})
            .get("chain_profile")
            if isinstance(
                (redesign_context or {}).get("stage1_execution_context"), Mapping
            )
            else None
        )
        or requirements.get("chain_profile")
        or current_skeleton.chain_profile
    )
    trace_stats = {}
    if isinstance(redesign_context, Mapping):
        stage1_execution = redesign_context.get("stage1_execution_context")
        if isinstance(stage1_execution, Mapping):
            maybe_trace = stage1_execution.get("trace_stats")
            if isinstance(maybe_trace, Mapping):
                trace_stats = dict(maybe_trace)

    requested_modules = requirements.get("enabled_modules")
    if not isinstance(requested_modules, list) or not requested_modules:
        requested_modules = list(current_skeleton.enabled_modules)

    model = str(blocksim_spec.get("model", "unknown")) if blocksim_spec else "unknown"
    return {
        "model": model,
        "chain_profile": chain_profile,
        "trace_block_count": _to_int(trace_stats.get("block_count"), 0),
        "avg_block_time": _to_float(trace_stats.get("avg_block_time"), None),
        "baseline_tps": _to_float(baseline_kpis.get("tps"), None),
        "requested_modules": [str(item) for item in requested_modules if str(item)],
    }


def _rule_based_design(
    skeleton: SkeletonContract,
    *,
    feedback: Mapping[str, Any],
) -> DesignSpec:
    modules = set(skeleton.enabled_modules)
    redesign_reason = str(feedback.get("redesign_reason", "")).strip().lower()
    metric_values = (
        dict(feedback.get("metric_values", {}) or {})
        if isinstance(feedback.get("metric_values"), Mapping)
        else {}
    )
    fit_error = _to_float(
        metric_values.get("blocksim_fit_error"),
        _to_float(
            feedback.get("fit_error"),
            _to_float(feedback.get("primary_progress_value"), None),
        ),
    )
    if redesign_reason in {"forced", "constraint_failure"} or (
        fit_error is not None and fit_error > 0.2
    ):
        modules.update({"state", "telemetry"})

    objectives = dict(skeleton.objectives or {})
    if not objectives:
        objectives = {"blocksim_fit_error": 1.0}

    return DesignSpec(
        enabled_modules=sorted(modules),
        parameter_bounds=dict(skeleton.parameter_bounds),
        objectives=objectives,
        constraints=list(skeleton.constraints),
        discrete_choices=_sanitize_discrete_choices(list(skeleton.discrete_choices)),
        component_overrides={},
        interaction_template=skeleton.interaction_template
        or DEFAULT_INTERACTION_TEMPLATE,
    ).normalize()


def _enforce_requirements(
    design: DesignSpec,
    *,
    requirements: Mapping[str, Any],
    current_skeleton: SkeletonContract,
) -> DesignSpec:
    required_modules = requirements.get("enabled_modules")
    if isinstance(required_modules, list) and required_modules:
        design.enabled_modules = [str(item) for item in required_modules if str(item)]
    elif not design.enabled_modules:
        design.enabled_modules = list(current_skeleton.enabled_modules)

    required_objectives = requirements.get("objectives")
    if isinstance(required_objectives, dict) and required_objectives:
        design.objectives = {str(k): float(v) for k, v in required_objectives.items()}
    elif not design.objectives:
        design.objectives = dict(
            current_skeleton.objectives or {"blocksim_fit_error": 1.0}
        )

    return design.normalize()


def _merge_design_into_skeleton(
    current: SkeletonContract,
    *,
    design: DesignSpec,
    iteration_index: int,
    redesign_mode: str,
    redesign_reason: str,
    architecture_candidates: list[Dict[str, Any]] | None,
    warnings: list[str],
) -> SkeletonContract:
    payload = current.to_dict()
    payload["enabled_modules"] = list(design.enabled_modules or current.enabled_modules)
    payload["parameter_bounds"] = {
        key: [float(bounds[0]), float(bounds[1])]
        for key, bounds in dict(design.parameter_bounds).items()
    }
    payload["objectives"] = dict(design.objectives or current.objectives or {})
    payload["constraints"] = list(design.constraints)
    payload["discrete_choices"] = _sanitize_discrete_choices(
        list(design.discrete_choices)
    )
    payload["interaction_template"] = (
        design.interaction_template or current.interaction_template
    )

    metadata = dict(payload.get("metadata", {}))
    revision = _to_int(metadata.get("structural_revision"), 0) + 1
    metadata["structural_revision"] = revision
    metadata["last_redesign_iteration"] = int(iteration_index)
    metadata["last_redesign_mode"] = redesign_mode
    metadata["last_redesign_reason"] = redesign_reason
    if architecture_candidates is not None:
        metadata["llm_architecture_candidates"] = list(architecture_candidates)
    payload["metadata"] = metadata

    assumptions = list(payload.get("assumptions", []))
    assumptions.append(f"structural_redesign:{redesign_mode}:{redesign_reason}")
    payload["assumptions"] = list(dict.fromkeys(str(item) for item in assumptions))

    prior_warnings = list(payload.get("warnings", []))
    if warnings:
        prior_warnings.extend(warnings)
    payload["warnings"] = list(dict.fromkeys(str(item) for item in prior_warnings))
    payload["skeleton_id"] = f"{current.skeleton_id}_r{revision}"

    updated = SkeletonContract.from_dict(payload)
    updated.validate()
    return updated


def _normalized_redesign_signature(
    *,
    enabled_modules: list[str],
    parameter_bounds: Mapping[str, Any],
    objectives: Mapping[str, Any],
    constraints: list[Any],
    discrete_choices: list[Dict[str, Any]],
    interaction_template: str | None,
    architecture_candidates: list[Dict[str, Any]] | None,
) -> Dict[str, Any]:
    return {
        "enabled_modules": list(enabled_modules),
        "parameter_bounds": {
            str(key): [float(bounds[0]), float(bounds[1])]
            for key, bounds in dict(parameter_bounds).items()
        },
        "objectives": dict(objectives or {}),
        "constraints": [dict(item) for item in constraints],
        "discrete_choices": _sanitize_discrete_choices(list(discrete_choices)),
        "interaction_template": str(interaction_template or DEFAULT_INTERACTION_TEMPLATE),
        "architecture_candidates": _sanitize_architecture_candidates(
            architecture_candidates or []
        ),
    }


def _current_redesign_signature(
    current_skeleton: SkeletonContract,
) -> Dict[str, Any]:
    return _normalized_redesign_signature(
        enabled_modules=list(current_skeleton.enabled_modules),
        parameter_bounds=current_skeleton.parameter_bounds,
        objectives=current_skeleton.objectives,
        constraints=list(current_skeleton.constraints),
        discrete_choices=list(current_skeleton.discrete_choices),
        interaction_template=current_skeleton.interaction_template,
        architecture_candidates=(
            list(
                dict(item)
                for item in current_skeleton.metadata.get("llm_architecture_candidates", [])
                or []
                if isinstance(item, Mapping)
            )
            if isinstance(current_skeleton.metadata, Mapping)
            else []
        ),
    )


def _candidate_redesign_signature(
    current_skeleton: SkeletonContract,
    *,
    design: DesignSpec,
    architecture_candidates: list[Dict[str, Any]] | None,
) -> Dict[str, Any]:
    return _normalized_redesign_signature(
        enabled_modules=list(design.enabled_modules or current_skeleton.enabled_modules),
        parameter_bounds=dict(design.parameter_bounds),
        objectives=dict(design.objectives or current_skeleton.objectives or {}),
        constraints=list(design.constraints),
        discrete_choices=list(design.discrete_choices),
        interaction_template=design.interaction_template
        or current_skeleton.interaction_template,
        architecture_candidates=architecture_candidates,
    )


def redesign_skeleton_contract(
    *,
    current_skeleton: SkeletonContract,
    feedback: Mapping[str, Any],
    feedback_history: list[Mapping[str, Any]],
    baseline_kpis: Mapping[str, Any],
    requirements: Mapping[str, Any],
    iteration_index: int,
    use_llm: bool,
    llm_provider: WorkerClient | None,
    redesign_context: Mapping[str, Any] | None = None,
    strict_llm: bool = False,
    require_real_llm: bool = False,
) -> tuple[SkeletonContract, Dict[str, Any]]:
    """Build next-iteration skeleton using worker redesign or rule-based fallback."""
    warnings: list[str] = []
    redesign_mode = "rule_based"
    redesign_reason = str(feedback.get("redesign_reason", "unspecified"))
    candidate_design: DesignSpec | None = None
    redesign_journal: list[Dict[str, Any]] = []
    redesign_runtime = "none"
    checkpointing_enabled = False
    design_attempts = 0
    safety_attempts = 0
    graph_failure_reason = ""
    architecture_candidates: list[Dict[str, Any]] | None = None
    effective_change = True

    if use_llm and llm_provider is None and strict_llm:
        raise RuntimeError(
            "Stage-2 redesign strict mode requested worker-backed redesign but no worker client was available."
        )

    if use_llm and llm_provider is not None:
        redesign_mode = "llm"
        blocksim_spec = {}
        if isinstance(redesign_context, Mapping):
            maybe_spec = redesign_context.get("blocksim_spec")
            if isinstance(maybe_spec, dict):
                blocksim_spec = dict(maybe_spec)

        perception = _coerce_stage1_perception(
            current_skeleton=current_skeleton,
            baseline_kpis=baseline_kpis,
            requirements=requirements,
            blocksim_spec=blocksim_spec,
            redesign_context=redesign_context,
        )
        context = build_design_prompt_context(
            blocksim_spec=blocksim_spec,
            requirements=requirements,
            perception=perception,
            task="Generate Stage-2 redesign DesignSpec JSON payload.",
        )
        context["perception_context"] = {
            "task": "Revise Stage-1 orchestration skeleton based on Stage-2 optimization feedback.",
            "current_skeleton": current_skeleton.to_dict(),
            "latest_feedback": dict(feedback),
            "feedback_history": [dict(item) for item in feedback_history[-5:]],
            "redesign_context": dict(redesign_context or {}),
        }
        context["baseline_kpis"] = dict(baseline_kpis)
        worker_name = _resolve_stage2_worker_name(requirements, redesign_context)
        safety_worker_name = _resolve_stage2_safety_worker_name(
            requirements,
            redesign_context,
            default_worker=worker_name,
        )
        safety_worker, safety_worker_warnings = select_redesign_safety_worker(
            use_llm=use_llm,
            explicit_worker=(
                dict(redesign_context or {}).get("stage2_redesign_safety_worker_client")
                or dict(redesign_context or {}).get("verifier_client")
            ),
            fallback_worker=llm_provider,
            require_real_llm=require_real_llm,
        )
        warnings.extend(safety_worker_warnings)
        try:
            graph_result = run_structural_redesign_graph(
                design_worker_client=llm_provider,
                design_worker_name=worker_name,
                safety_worker_client=safety_worker,
                safety_worker_name=safety_worker_name,
                design_context=context,
                    strict_llm=strict_llm,
                    max_design_attempts=max(
                    1,
                    _to_int(requirements.get("structural_feedback_design_retries"), 2),
                ),
                max_safety_attempts=max(
                    1,
                    _to_int(requirements.get("structural_feedback_safety_retries"), 2),
                ),
                thread_id=f"stage2-redesign-{current_skeleton.skeleton_id}-it{iteration_index}",
            )
            redesign_journal = list(graph_result.get("journal") or [])
            redesign_runtime = str(graph_result.get("runtime", "unknown"))
            checkpointing_enabled = bool(
                graph_result.get("checkpointing_enabled", False)
            )
            design_attempts = _to_int(graph_result.get("design_attempts"), 0)
            safety_attempts = _to_int(graph_result.get("safety_attempts"), 0)
            graph_failure_reason = str(graph_result.get("failure_reason", "")).strip()

            for entry in redesign_journal:
                if not isinstance(entry, dict):
                    continue
                status = str(entry.get("status", "")).strip().lower()
                node = str(entry.get("node", "unknown")).strip()
                if status == "error":
                    error_msg = (
                        str(entry.get("error", "")).strip()
                        or str(entry.get("reason", "")).strip()
                    )
                    if error_msg:
                        warnings.append(f"{node}: {error_msg}")
                trace = entry.get("trace")
                if isinstance(trace, dict):
                    remediation = str(entry.get("remediation", "")).strip()
                    if remediation:
                        warnings.append(f"{node}: remediation={remediation}")

            if not bool(graph_result.get("accepted", False)):
                reason = graph_failure_reason or "graph_rejected_design"
                if strict_llm:
                    raise RuntimeError(
                        "Stage-2 redesign graph rejected candidate. "
                        f"Reason: {reason}. "
                        "Remediation: return valid DesignSpec JSON and an APPROVE safety decision."
                    )
                warnings.append(
                    f"Stage-2 redesign graph rejected candidate: {reason}; fallback to rule-based redesign."
                )
                candidate_design = None
                redesign_mode = "rule_based_fallback"
            else:
                payload = graph_result.get("design_payload")
                if not isinstance(payload, dict):
                    payload = {}
                architecture_candidates = _sanitize_architecture_candidates(
                    payload.get("architecture_candidates")
                    or payload.get("llm_architecture_candidates")
                )
                candidate_design = DesignSpec.from_dict(payload).normalize()
            if candidate_design is not None:
                errors = candidate_design.validate_components()
                if (
                    errors
                    or not candidate_design.enabled_modules
                    or not candidate_design.objectives
                ):
                    if strict_llm:
                        raise ValueError(
                            "Stage-2 LLM redesign returned invalid DesignSpec: "
                            + "; ".join(
                                errors or ["missing enabled_modules/objectives"]
                            )
                        )
                    warnings.extend(errors)
                    warnings.append(
                        "Stage-2 LLM redesign invalid; fallback to rule-based redesign."
                    )
                    candidate_design = None
                    redesign_mode = "rule_based_fallback"
        except Exception as exc:
            if strict_llm:
                raise RuntimeError(
                    f"Stage-2 LLM redesign failed in strict mode: {exc}"
                ) from exc
            warnings.append(f"Stage-2 LLM redesign failed: {exc}")
            candidate_design = None
            redesign_mode = "rule_based_fallback"

    if candidate_design is None:
        candidate_design = _rule_based_design(current_skeleton, feedback=feedback)

    candidate_design = _enforce_requirements(
        candidate_design,
        requirements=requirements,
        current_skeleton=current_skeleton,
    )

    updated = _merge_design_into_skeleton(
        current_skeleton,
        design=candidate_design,
        iteration_index=iteration_index,
        redesign_mode=redesign_mode,
        redesign_reason=redesign_reason,
        architecture_candidates=architecture_candidates,
        warnings=warnings,
    ) if _candidate_redesign_signature(
        current_skeleton,
        design=candidate_design,
        architecture_candidates=architecture_candidates,
    ) != _current_redesign_signature(current_skeleton) else current_skeleton
    effective_change = updated.skeleton_id != current_skeleton.skeleton_id
    if not effective_change:
        warnings.append("Stage-2 redesign produced no material structural change.")
    artifact = {
        "triggered": True,
        "effective_change": bool(effective_change),
        "mode": redesign_mode,
        "reason": redesign_reason,
        "input_skeleton_id": current_skeleton.skeleton_id,
        "output_skeleton_id": updated.skeleton_id,
        "llm_invoked": bool(use_llm and llm_provider is not None),
        "llm_used": bool(
            use_llm and llm_provider is not None and redesign_mode == "llm"
        ),
        "warnings": list(warnings),
        "redesign_runtime": redesign_runtime,
        "checkpointing_enabled": checkpointing_enabled,
        "design_attempts": int(design_attempts),
        "safety_attempts": int(safety_attempts),
        "failure_reason": graph_failure_reason,
        "redesign_journal": list(redesign_journal),
        "architecture_candidate_count": (
            len(architecture_candidates) if architecture_candidates is not None else 0
        ),
        "architecture_candidate_ids": [
            str(item.get("candidate_id", ""))
            for item in (architecture_candidates or [])
            if str(item.get("candidate_id", ""))
        ],
    }
    return updated, artifact


__all__ = [
    "select_redesign_worker",
    "select_redesign_safety_worker",
    "should_trigger_structural_redesign",
    "redesign_skeleton_contract",
]
