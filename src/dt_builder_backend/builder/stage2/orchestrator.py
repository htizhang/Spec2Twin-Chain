"""Design-optimization pipeline engine (Stage 2).

Iteration artifacts are namespaced so pre-redesign optimization outputs are
kept separate from redesign/package-revision outputs. Summary counters treat
redesign attempts and effective redesign events separately.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.evaluation.registry import EvaluationRegistry
from dt_builder_backend.builder.stage2.loop.feedback import summarize_iteration_feedback
from dt_builder_backend.builder.stage2.loop.guardrails import apply_design_guardrails
from dt_builder_backend.builder.stage2.loop.iteration import LoopIterationRecord
from dt_builder_backend.builder.stage2.loop.redesign import (
    redesign_skeleton_contract,
    select_redesign_worker,
    should_trigger_structural_redesign,
)
from dt_builder_backend.interfaces import WorkerClient
from dt_builder_backend.optimization.mixed_nsga2 import run_mixed_nsga2
from dt_builder_backend.packages.compiler import (
    compile_skeleton_package,
    revise_skeleton_package,
)
from dt_builder_backend.packages.contracts import CompiledPackage, SkeletonPackage
from dt_builder_backend.packages.redesign import (
    compile_package_revision_contract,
    compile_redesign_intent,
    reauthor_request_native_package,
)


def _progress_value(record: LoopIterationRecord, metric_name: str) -> float | None:
    value = record.best_objectives.get(metric_name)
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _coerce_skeleton(
    skeleton_contract: Dict[str, Any] | SkeletonContract,
) -> SkeletonContract:
    if isinstance(skeleton_contract, SkeletonContract):
        return skeleton_contract.normalize()
    return SkeletonContract.from_dict(dict(skeleton_contract))


def _best_fit(record: LoopIterationRecord) -> float | None:
    value = record.best_objectives.get("blocksim_fit_error")
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _is_better(
    *,
    candidate: float | None,
    previous: float | None,
    direction: str,
) -> bool:
    if candidate is None:
        return False
    if previous is None:
        return True
    if direction == "max":
        return candidate > previous
    return candidate < previous


def _to_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return default


def _resolve_primary_progress(requirements: Mapping[str, Any]) -> tuple[str, str]:
    compiled_scoring_plan = requirements.get("compiled_scoring_plan")
    if isinstance(compiled_scoring_plan, Mapping):
        primary_metric = str(
            compiled_scoring_plan.get("primary_progress_metric", "blocksim_fit_error")
        )
        primary_direction = str(
            dict(compiled_scoring_plan.get("objective_directions", {}) or {}).get(
                primary_metric,
                compiled_scoring_plan.get("primary_progress_direction", "min"),
            )
        )
        return primary_metric, primary_direction
    return str(requirements.get("primary_progress_metric", "blocksim_fit_error")), "min"


@dataclass(frozen=True)
class DesignLoopInputs:
    """Typed input bundle for Stage-2 design-loop execution."""

    skeleton_contract: Dict[str, Any] | SkeletonContract
    baseline_kpis: Mapping[str, Any] | None = None
    requirements: Mapping[str, Any] | None = None
    authored_package: Mapping[str, Any] | SkeletonPackage | None = None
    compiled_package: Mapping[str, Any] | CompiledPackage | None = None


@dataclass(frozen=True)
class DesignLoopConfig:
    """Typed execution config for Stage-2 design-loop execution."""

    max_iterations: int = 1
    seed: int = 0
    redesign_worker: WorkerClient | None = None
    redesign_context: Mapping[str, Any] | None = None


def _coerce_design_loop_inputs(
    skeleton_contract: Dict[str, Any] | SkeletonContract | DesignLoopInputs,
    *,
    baseline_kpis: Mapping[str, Any] | None = None,
    requirements: Mapping[str, Any] | None = None,
    authored_package: Mapping[str, Any] | SkeletonPackage | None = None,
    compiled_package: Mapping[str, Any] | CompiledPackage | None = None,
) -> DesignLoopInputs:
    if isinstance(skeleton_contract, DesignLoopInputs):
        return skeleton_contract
    return DesignLoopInputs(
        skeleton_contract=skeleton_contract,
        baseline_kpis=baseline_kpis,
        requirements=requirements,
        authored_package=authored_package,
        compiled_package=compiled_package,
    )


def run_design_loop(
    skeleton_contract: Dict[str, Any] | SkeletonContract | DesignLoopInputs,
    *,
    baseline_kpis: Mapping[str, Any] | None = None,
    requirements: Mapping[str, Any] | None = None,
    max_iterations: int = 1,
    seed: int = 0,
    redesign_worker: WorkerClient | None = None,
    redesign_context: Mapping[str, Any] | None = None,
    authored_package: Mapping[str, Any] | SkeletonPackage | None = None,
    compiled_package: Mapping[str, Any] | CompiledPackage | None = None,
    config: DesignLoopConfig | None = None,
) -> List[LoopIterationRecord]:
    """Run Stage-2 design loop over a Stage-1 skeleton contract."""
    inputs = _coerce_design_loop_inputs(
        skeleton_contract,
        baseline_kpis=baseline_kpis,
        requirements=requirements,
        authored_package=authored_package,
        compiled_package=compiled_package,
    )
    resolved_config = config or DesignLoopConfig(
        max_iterations=max_iterations,
        seed=seed,
        redesign_worker=redesign_worker,
        redesign_context=redesign_context,
    )
    baseline = dict(inputs.baseline_kpis or {})
    runtime_requirements: Dict[str, Any] = dict(inputs.requirements or {})
    active_skeleton = _coerce_skeleton(inputs.skeleton_contract)
    active_authored_package = (
        inputs.authored_package
        if isinstance(inputs.authored_package, SkeletonPackage)
        else (
            SkeletonPackage.from_dict(dict(inputs.authored_package))
            if isinstance(inputs.authored_package, Mapping)
            else None
        )
    )
    active_compiled_package = (
        inputs.compiled_package
        if isinstance(inputs.compiled_package, CompiledPackage)
        else (
            CompiledPackage.from_dict(dict(inputs.compiled_package))
            if isinstance(inputs.compiled_package, Mapping)
            else None
        )
    )
    if active_compiled_package is not None:
        runtime_requirements["compiled_scoring_plan"] = dict(
            active_compiled_package.scoring_plan
        )
        runtime_requirements["compiled_custom_components"] = [
            dict(item) for item in active_compiled_package.custom_components
        ]
        runtime_requirements.setdefault(
            "package_scoped_runtime",
            bool(
                active_compiled_package.runtime_requirements.get(
                    "package_scoped_runtime", False
                )
            ),
        )

    registry = EvaluationRegistry()
    records: List[LoopIterationRecord] = []
    feedback_history: List[Mapping[str, Any]] = []
    resolved_redesign_context = dict(resolved_config.redesign_context or {})
    previous_primary_value: float | None = None
    previous_primary_metric: str | None = None
    no_improvement_streak = 0
    redesign_count = 0
    iterations = max(1, int(resolved_config.max_iterations))
    early_stop_threshold = runtime_requirements.get("fit_error_threshold")
    threshold_value = (
        float(early_stop_threshold)
        if isinstance(early_stop_threshold, (int, float))
        else None
    )
    use_redesign_llm = _to_bool(
        runtime_requirements.get("structural_feedback_use_llm", False)
    )
    require_real_llm = _to_bool(
        runtime_requirements.get("structural_feedback_require_real_llm", False)
    )
    strict_llm_redesign = _to_bool(
        runtime_requirements.get("structural_feedback_strict_llm_redesign", False)
    )
    llm_provider, provider_warnings = select_redesign_worker(
        use_llm=use_redesign_llm,
        explicit_worker=resolved_config.redesign_worker,
        require_real_llm=require_real_llm,
    )

    for idx in range(iterations):
        iteration_index = idx + 1
        primary_metric, primary_direction = _resolve_primary_progress(
            runtime_requirements
        )
        if (
            previous_primary_metric is not None
            and previous_primary_metric != primary_metric
        ):
            previous_primary_value = None
            no_improvement_streak = 0
        previous_primary_metric = primary_metric
        optimization = run_mixed_nsga2(
            active_skeleton,
            baseline_kpis=baseline,
            requirements=runtime_requirements,
            seed=int(resolved_config.seed) + idx,
        )
        best_candidate = optimization.get("best_candidate") or {}
        if not isinstance(best_candidate, dict):
            best_candidate = {}
        best_objectives = dict(best_candidate.get("objectives") or {})
        best_configuration = dict(best_candidate.get("configuration") or {})
        score_evaluation = dict(best_candidate.get("score_evaluation") or {})
        best_configuration = apply_design_guardrails(
            best_configuration,
            parameter_bounds=active_skeleton.parameter_bounds,
        )
        primary_progress_value = (
            float(best_objectives[primary_metric])
            if isinstance(best_objectives.get(primary_metric), (int, float))
            else None
        )
        if primary_progress_value is None and isinstance(
            score_evaluation.get("primary_progress_value"),
            (int, float),
        ):
            primary_progress_value = float(score_evaluation["primary_progress_value"])
        improved = (
            _is_better(
                candidate=primary_progress_value,
                previous=previous_primary_value,
                direction=primary_direction,
            )
            and previous_primary_value is not None
        )
        if _is_better(
            candidate=primary_progress_value,
            previous=previous_primary_value,
            direction=primary_direction,
        ):
            previous_primary_value = primary_progress_value
            no_improvement_streak = 0
        elif idx > 0:
            no_improvement_streak += 1

        feedback = summarize_iteration_feedback(
            {
                "best_objectives": best_objectives,
                "total_evaluations": optimization.get("total_evaluations", 0),
                "frontier_size": len(optimization.get("pareto_frontier") or []),
                "improved": improved,
                "no_improvement_streak": no_improvement_streak,
                "skeleton_id": active_skeleton.skeleton_id,
                "primary_progress_metric": primary_metric,
                "primary_progress_value": primary_progress_value,
                "acceptance_passed": bool(
                    score_evaluation.get("acceptance_passed", False)
                ),
                "constraint_ratio": score_evaluation.get("constraint_ratio", 1.0),
                "metric_values": dict(score_evaluation.get("metric_values", {}) or {}),
            }
        )
        if provider_warnings:
            feedback["provider_warnings"] = list(provider_warnings)
        feedback_history.append(dict(feedback))

        redesign_decision = should_trigger_structural_redesign(
            feedback=feedback,
            constraints_satisfied=bool(
                best_candidate.get("constraints_satisfied", True)
            ),
            iteration_index=iteration_index,
            max_iterations=iterations,
            redesign_count=redesign_count,
            requirements=runtime_requirements,
        )
        redesign_artifact: Dict[str, Any] = {
            "triggered": False,
            "reason": redesign_decision.get("reason", "policy_not_met"),
            "input_skeleton_id": active_skeleton.skeleton_id,
            "output_skeleton_id": active_skeleton.skeleton_id,
            "mode": "none",
            "llm_used": False,
            "warnings": list(provider_warnings),
        }
        if active_authored_package is not None:
            redesign_artifact["input_package_revision"] = int(
                active_authored_package.revision
            )
        if active_compiled_package is not None:
            redesign_artifact[
                "input_compiled_package_hash"
            ] = active_compiled_package.to_dict().get(
                "content_hash",
                "",
            )

        next_skeleton = active_skeleton
        if bool(redesign_decision.get("triggered", False)):
            feedback["redesign_reason"] = redesign_decision.get(
                "reason", "policy_triggered"
            )
            next_skeleton, redesign_artifact = redesign_skeleton_contract(
                current_skeleton=active_skeleton,
                feedback=feedback,
                feedback_history=feedback_history,
                baseline_kpis=baseline,
                requirements=runtime_requirements,
                iteration_index=iteration_index,
                use_llm=use_redesign_llm,
                llm_provider=llm_provider,
                redesign_context=resolved_redesign_context,
                strict_llm=strict_llm_redesign,
                require_real_llm=require_real_llm,
            )
            effective_change = bool(redesign_artifact.get("effective_change", True))
            if effective_change:
                redesign_count += 1
            if active_authored_package is not None and effective_change:
                redesign_intent = compile_redesign_intent(
                    active_authored_package,
                    skeleton_contract=next_skeleton,
                    feedback=feedback,
                    redesign_artifact=redesign_artifact,
                    iteration_index=iteration_index,
                )
                package_revision_contract = compile_package_revision_contract(
                    active_authored_package,
                    skeleton_contract=next_skeleton,
                    redesign_intent=redesign_intent,
                )
                request_native_package = bool(
                    active_authored_package.metadata.get("request_native", False)
                )
                if request_native_package and llm_provider is not None:
                    revised_package = reauthor_request_native_package(
                        active_authored_package,
                        skeleton_contract=next_skeleton,
                        worker_client=llm_provider,
                        worker_name=str(
                            (
                                resolved_redesign_context.get("worker_name")
                                or (
                                    active_authored_package.design_brief.metadata.get(
                                        "worker"
                                    )
                                    if active_authored_package.design_brief is not None
                                    else ""
                                )
                                or "codex"
                            )
                        ),
                        bundle_paths=tuple(
                            str(item)
                            for item in (
                                resolved_redesign_context.get("bundle_paths", []) or []
                            )
                        ),
                        bundle_manifest_path=resolved_redesign_context.get(
                            "bundle_manifest_path"
                        ),
                        verifier_client=resolved_redesign_context.get(
                            "verifier_client"
                        ),
                        verifier_name=str(
                            resolved_redesign_context.get("verifier_name")
                            or active_authored_package.metadata.get(
                                "verifier_worker", ""
                            )
                            or (
                                active_authored_package.design_brief.metadata.get(
                                    "verifier_worker"
                                )
                                if active_authored_package.design_brief is not None
                                else ""
                            )
                            or resolved_redesign_context.get("worker_name")
                            or "codex"
                        ),
                        verifier_bundle_paths=tuple(
                            str(item)
                            for item in (
                                resolved_redesign_context.get(
                                    "verifier_bundle_paths", []
                                )
                                or resolved_redesign_context.get("bundle_paths", [])
                                or []
                            )
                        ),
                        verifier_bundle_manifest_path=resolved_redesign_context.get(
                            "verifier_bundle_manifest_path"
                        ),
                        worker_cwd=resolved_redesign_context.get("worker_cwd"),
                        verifier_cwd=resolved_redesign_context.get("verifier_cwd"),
                        iteration_index=iteration_index,
                        redesign_artifact=redesign_artifact,
                        feedback=feedback,
                        redesign_intent=redesign_intent,
                        package_revision_contract=package_revision_contract,
                        benchmark_metadata=resolved_redesign_context.get(
                            "benchmark_metadata"
                        ),
                        methodology_context={
                            key: resolved_redesign_context[key]
                            for key in (
                                "methodology_archive",
                                "methodology_exemplars",
                                "methodology_prompt_history",
                            )
                            if key in resolved_redesign_context
                        },
                    )
                else:
                    if request_native_package and (
                        require_real_llm or strict_llm_redesign
                    ):
                        raise RuntimeError(
                            "request_native_package_redesign_requires_worker_backed_reauthoring"
                        )
                    revised_package = revise_skeleton_package(
                        active_authored_package,
                        skeleton_contract=next_skeleton,
                        iteration_index=iteration_index,
                        redesign_artifact=redesign_artifact,
                        feedback=feedback,
                        redesign_intent=redesign_intent,
                        package_revision_contract=package_revision_contract,
                    )
                revised_compile = compile_skeleton_package(revised_package)
                active_authored_package = revised_package
                active_compiled_package = revised_compile.compiled_package
                runtime_requirements["compiled_scoring_plan"] = dict(
                    active_compiled_package.scoring_plan
                )
                runtime_requirements["compiled_custom_components"] = [
                    dict(item) for item in active_compiled_package.custom_components
                ]
                runtime_requirements["package_scoped_runtime"] = bool(
                    active_compiled_package.runtime_requirements.get(
                        "package_scoped_runtime",
                        runtime_requirements.get("package_scoped_runtime", False),
                    )
                )
                next_skeleton = _coerce_skeleton(
                    active_compiled_package.skeleton_contract
                )
                redesign_artifact["output_package_revision"] = int(
                    active_authored_package.revision
                )
                redesign_artifact[
                    "output_compiled_package_hash"
                ] = active_compiled_package.to_dict().get(
                    "content_hash",
                    "",
                )
                redesign_artifact["package_revision_triggered"] = True
                redesign_artifact["package_reauthored"] = bool(
                    request_native_package and llm_provider is not None
                )
                redesign_artifact["reauthored_component_count"] = len(
                    active_authored_package.custom_components
                )
                redesign_artifact[
                    "redesign_intent_hash"
                ] = redesign_intent.to_dict().get(
                    "content_hash",
                    "",
                )
                redesign_artifact["package_revision_contract_hash"] = (
                    package_revision_contract.to_dict().get("content_hash", "")
                )
                if active_authored_package.scoring_spec is not None:
                    redesign_artifact["reauthored_primary_progress_metric"] = str(
                        active_authored_package.scoring_spec.primary_progress_metric
                    )
        else:
            if active_authored_package is not None:
                redesign_artifact["output_package_revision"] = int(
                    active_authored_package.revision
                )
            if active_compiled_package is not None:
                redesign_artifact[
                    "output_compiled_package_hash"
                ] = active_compiled_package.to_dict().get(
                    "content_hash",
                    "",
                )

        record = LoopIterationRecord(
            index=iteration_index,
            best_objectives=best_objectives,
            best_configuration=best_configuration,
            constraints_satisfied=bool(
                best_candidate.get("constraints_satisfied", True)
            ),
            artifacts={
                "optimization_input": {
                    "input_skeleton_id": active_skeleton.skeleton_id,
                    "input_package_revision": (
                        int(active_authored_package.revision) - 1
                        if bool(
                            redesign_artifact.get("package_revision_triggered", False)
                        )
                        and active_authored_package is not None
                        else (
                            int(active_authored_package.revision)
                            if active_authored_package is not None
                            else None
                        )
                    ),
                },
                "optimization_output": {
                    "optimization_result": optimization,
                    "best_simulation_results": dict(
                        best_candidate.get("simulation_results") or {}
                    ),
                    "score_evaluation": score_evaluation,
                    "primary_progress_metric": primary_metric,
                    "primary_progress_direction": primary_direction,
                },
                "feedback": feedback,
                "redesign_output": redesign_artifact,
                "package_revision_output": {
                    "output_package_revision": (
                        int(active_authored_package.revision)
                        if active_authored_package is not None
                        else None
                    ),
                    "output_package": (
                        active_authored_package.to_dict()
                        if active_authored_package is not None
                        else {}
                    ),
                    "output_compiled_package": (
                        active_compiled_package.to_dict()
                        if active_compiled_package is not None
                        else {}
                    ),
                    "output_compiled_package_hash": (
                        active_compiled_package.to_dict().get("content_hash", "")
                        if active_compiled_package is not None
                        else ""
                    ),
                },
            },
        )
        records.append(record)
        registry.append(
            {
                "index": record.index,
                "best_objectives": record.best_objectives,
                "constraints_satisfied": record.constraints_satisfied,
                "input_skeleton_id": active_skeleton.skeleton_id,
                "output_skeleton_id": next_skeleton.skeleton_id,
            }
        )

        if (
            bool(score_evaluation.get("acceptance_active", False))
            and bool(score_evaluation.get("acceptance_passed", False))
        ) or (
            threshold_value is not None
            and primary_progress_value is not None
            and (
                primary_progress_value <= threshold_value
                if primary_direction == "min"
                else primary_progress_value >= threshold_value
            )
        ):
            break
        active_skeleton = next_skeleton

    return records


def summarize_design_loop(records: List[LoopIterationRecord]) -> Dict[str, Any]:
    """Build summary for Stage-2 design loop records."""
    if not records:
        return {
            "iterations": 0,
            "best_iteration_index": None,
            "best_objectives": {},
            "best_configuration": {},
        }

    final_artifacts = records[-1].optimization_output
    primary_metric = str(
        final_artifacts.get("primary_progress_metric", "blocksim_fit_error")
    )
    primary_direction = str(final_artifacts.get("primary_progress_direction", "min"))

    def _sort_key(item: LoopIterationRecord) -> float:
        progress_value = _progress_value(item, primary_metric)
        if progress_value is not None:
            return -progress_value if primary_direction == "max" else progress_value
        fit = _best_fit(item)
        return fit if fit is not None else float("inf")

    comparable_records = [
        item
        for item in records
        if str(item.optimization_output.get("primary_progress_metric", ""))
        == primary_metric
    ] or records
    best = min(comparable_records, key=_sort_key)
    redesign_events = 0
    redesign_attempts = 0
    final_skeleton_id = None
    final_package_revision = None
    for record in records:
        artifact = record.redesign_output
        if isinstance(artifact, dict) and bool(artifact.get("triggered", False)):
            redesign_attempts += 1
            if bool(artifact.get("effective_change", True)):
                redesign_events += 1
        output_id = artifact.get("output_skeleton_id")
        if isinstance(output_id, str) and output_id:
            final_skeleton_id = output_id
        package_revision = record.package_revision_output.get("output_package_revision")
        if isinstance(package_revision, int):
            final_package_revision = package_revision
    optimizer_result = best.optimization_output.get("optimization_result")
    optimizer_summary = (
        dict(optimizer_result.get("summary") or {})
        if isinstance(optimizer_result, Mapping)
        else {}
    )
    return {
        "iterations": len(records),
        "best_iteration_index": best.index,
        "best_objectives": dict(best.best_objectives),
        "best_configuration": dict(best.best_configuration),
        "primary_progress_metric": primary_metric,
        "primary_progress_direction": primary_direction,
        "accepted": bool(
            dict(best.optimization_output.get("score_evaluation", {}) or {}).get(
                "acceptance_passed", False
            )
        ),
        "redesign_attempts": redesign_attempts,
        "redesign_events": redesign_events,
        "final_skeleton_id": final_skeleton_id,
        "final_package_revision": final_package_revision,
        "optimizer_summary": optimizer_summary,
    }


__all__ = [
    "DesignLoopConfig",
    "DesignLoopInputs",
    "run_design_loop",
    "summarize_design_loop",
]
