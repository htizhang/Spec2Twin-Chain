"""Generic Stage 1/Stage 2 harness for methodology experiments."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

from .artifacts import (
    frontier_or_best,
    jsonable,
    write_authored_package,
    write_compiled_package,
    write_json,
    write_stage2_outputs,
)
from .bounds import numeric_parameter_bounds_from_requirements
from .request_context import build_methodology_request_text
from .runtime import (
    MethodologyRuntimeInputs,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    Stage2Request,
)


@dataclass(frozen=True)
class MethodologyHarnessInputs:
    output_dir: Path
    runtime_inputs: MethodologyRuntimeInputs
    requirements: Mapping[str, Any]
    baseline_kpis: Mapping[str, Any]
    worker_runtime: Any
    stage1_runner: Callable[..., Any]
    stage2_runner: Callable[..., Any]
    verifier_runtime: Any | None = None
    agentic_authoring_mode: str | None = "off"
    enable_custom_runtime: bool = False
    stage2_seed: int = 0
    benchmark_metadata: Mapping[str, Any] = field(default_factory=dict)
    request_metadata: Mapping[str, Any] = field(default_factory=dict)


class MethodologyExperimentHooks(Protocol):
    def build_iteration_requirements(
        self, *, base_requirements: Mapping[str, Any], request: ProposalRequest
    ) -> Mapping[str, Any]:
        raise NotImplementedError

    def build_base_request_text(self, *, request: ProposalRequest) -> str:
        raise NotImplementedError

    def build_stage2_feedback(
        self, *, stage2_result: Any, baseline_kpis: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        raise NotImplementedError


def _compiled_skeleton_payload(
    compiled_package: Any, stage1_result: Any
) -> dict[str, Any]:
    skeleton = getattr(compiled_package, "skeleton_contract", None)
    if isinstance(skeleton, Mapping):
        payload = copy.deepcopy(dict(skeleton))
    elif callable(skeleton_to_dict := getattr(skeleton, "to_dict", None)):
        skeleton_payload = skeleton_to_dict()
        payload = (
            copy.deepcopy(dict(skeleton_payload))
            if isinstance(skeleton_payload, Mapping)
            else {}
        )
    else:
        fallback_skeleton = getattr(stage1_result, "skeleton_contract", None)
        fallback_to_dict = getattr(fallback_skeleton, "to_dict", None)
        if callable(fallback_to_dict):
            fallback_payload = fallback_to_dict()
            payload = (
                copy.deepcopy(dict(fallback_payload))
                if isinstance(fallback_payload, Mapping)
                else {}
            )
        else:
            payload = {}
    payload.setdefault(
        "compiled_package_hash", str(getattr(compiled_package, "content_hash", ""))
    )
    return payload


def _request_manifest_payload(
    *,
    request_text: str,
    attachments: Sequence[str],
    requirements: Mapping[str, Any],
    request: ProposalRequest,
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "pipeline_surface": "methodology_runtime",
        "request_text": request_text,
        "attachments": list(attachments),
        "requirements_digest": jsonable(requirements),
        "iteration_index": int(request.iteration_index),
        "candidate_budget": int(request.candidate_budget),
        "methodology_prompt_history_hash": request.methodology_prompt_history_hash,
        "methodology_prompt_history": dict(request.methodology_prompt_history or {}),
        "methodology_exemplars": dict(request.methodology_exemplars or {}),
        "metadata": dict(metadata or {}),
    }


class MethodologyExperimentHarness:
    def __init__(
        self, *, inputs: MethodologyHarnessInputs, hooks: MethodologyExperimentHooks
    ) -> None:
        self.inputs = inputs
        self.hooks = hooks
        self.iterations: list[dict[str, Any]] = []

    def proposal_runner(self, request: ProposalRequest) -> ProposalResult:
        iter_dir = (
            Path(self.inputs.output_dir) / f"iter_{int(request.iteration_index):03d}"
        )
        iter_dir.mkdir(parents=True, exist_ok=True)
        requirements = dict(
            self.hooks.build_iteration_requirements(
                base_requirements=dict(self.inputs.requirements), request=request
            )
        )
        base_text = self.hooks.build_base_request_text(request=request)
        request_text = build_methodology_request_text(
            base_request_text=base_text, request=request
        )
        manifest_path = iter_dir / "proposal_request.json"
        write_json(
            manifest_path,
            _request_manifest_payload(
                request_text=request_text,
                attachments=tuple(self.inputs.runtime_inputs.attachments or ()),
                requirements=requirements,
                request=request,
                metadata=self.inputs.request_metadata,
            ),
        )
        stage1_kwargs: dict[str, Any] = {
            "request_text": request_text,
            "attachments": tuple(
                str(item) for item in self.inputs.runtime_inputs.attachments
            ),
            "manifest_path": str(manifest_path),
            "worker_runtime": self.inputs.worker_runtime,
            "requirements": requirements,
            "baseline_kpis": dict(self.inputs.baseline_kpis),
            "agentic_authoring_mode": self.inputs.agentic_authoring_mode,
            "enable_custom_runtime": bool(self.inputs.enable_custom_runtime),
            "benchmark_metadata": {
                **dict(self.inputs.benchmark_metadata or {}),
                "algorithm_iteration": int(request.iteration_index),
                "methodology_prompt_history_hash": request.methodology_prompt_history_hash,
            },
        }
        if self.inputs.verifier_runtime is not None:
            stage1_kwargs["verifier_runtime"] = self.inputs.verifier_runtime
        stage1_result = self.inputs.stage1_runner(**stage1_kwargs)
        stage1_dir = iter_dir / "stage1"
        write_authored_package(stage1_result.authored_package, stage1_dir)
        write_compiled_package(stage1_result.compiled_artifacts, stage1_dir)
        compiled_package = stage1_result.compiled_artifacts.compiled_package
        candidate_surface = numeric_parameter_bounds_from_requirements(requirements)
        candidate = ProposalCandidate(
            design=_compiled_skeleton_payload(compiled_package, stage1_result),
            authored_package=stage1_result.authored_package,
            compiled_package=compiled_package,
            metadata={
                "candidate_dir": str(iter_dir),
                "candidate_parameter_surface": candidate_surface,
                "compiled_scoring_plan": dict(
                    getattr(compiled_package, "scoring_plan", {}) or {}
                ),
                "source_paths": {
                    "proposal_request": str(manifest_path),
                    "stage1_dir": str(stage1_dir),
                },
            },
        )
        self.iterations.append(
            {
                "iteration_index": int(request.iteration_index),
                "iter_dir": str(iter_dir),
                "proposal_request_path": str(manifest_path),
                "stage1_dir": str(stage1_dir),
                "stage1_result": stage1_result,
                "request_text": request_text,
                "iteration_requirements": requirements,
                "prompt_history_input_hash": request.methodology_prompt_history_hash,
            }
        )
        consumed_hash = (
            request.methodology_prompt_history_hash
            if request.methodology_prompt_history_hash
            and "METHODOLOGY_RUNTIME_CONTEXT_JSON" in request_text
            else None
        )
        return ProposalResult(
            candidates=(candidate,), consumed_prompt_history_hash=consumed_hash
        )

    def stage2_runner(self, request: Stage2Request) -> MethodologyStage2Result:
        iter_dir = (
            Path(self.inputs.output_dir) / f"iter_{int(request.iteration_index):03d}"
        )
        stage2_dir = iter_dir / "stage2"
        iteration_record = next(
            (
                item
                for item in self.iterations
                if int(item["iteration_index"]) == int(request.iteration_index)
            ),
            {},
        )
        requirements = copy.deepcopy(
            dict(
                iteration_record.get("iteration_requirements")
                or self.inputs.requirements
            )
        )
        requirements["enable_structural_feedback_loop"] = False
        requirements["structural_feedback_use_llm"] = False
        requirements["methodology_feedback_context"] = dict(
            request.methodology_feedback_context or {}
        )
        seed_base = int(self.inputs.stage2_seed or request.seed)
        stage2_result = self.inputs.stage2_runner(
            authored_package=request.candidate.authored_package,
            compiled_package=request.candidate.compiled_package,
            baseline_kpis=dict(self.inputs.baseline_kpis),
            extra_requirements=requirements,
            max_iterations=max(1, int(request.lower_level_max_iterations)),
            seed=seed_base + int(request.iteration_index) - 1,
            redesign_worker=None,
            redesign_context=dict(request.methodology_feedback_context or {}),
        )
        write_stage2_outputs(stage2_dir, stage2_result)
        feedback = dict(
            self.hooks.build_stage2_feedback(
                stage2_result=stage2_result,
                baseline_kpis=dict(self.inputs.baseline_kpis),
            )
        )
        primary_metric = (
            str(
                requirements.get("primary_progress_metric")
                or feedback.get("primary_progress_metric")
                or ""
            ).strip()
            or None
        )
        primary_direction = str(
            requirements.get("primary_progress_direction")
            or feedback.get("primary_progress_direction")
            or "min"
        )
        frontier, source_iteration = frontier_or_best(
            stage2_result,
            primary_metric_key=primary_metric,
            primary_direction=primary_direction,
        )
        best_simulation = dict(getattr(stage2_result, "best_simulation", {}) or {})
        write_json(stage2_dir / "stage2_feedback.json", feedback)
        summary = dict(getattr(stage2_result, "summary", {}) or {})
        for item in self.iterations:
            if int(item["iteration_index"]) == int(request.iteration_index):
                item.update(
                    {
                        "stage2_dir": str(stage2_dir),
                        "stage2_result": stage2_result,
                        "stage2_frontier": frontier,
                        "stage2_source_iteration": source_iteration,
                        "best_simulation": best_simulation,
                        "stage2_feedback": feedback,
                        "fit_error": feedback.get("fit_error"),
                        "methodology_feedback_context_input_hash": (
                            request.methodology_feedback_context_hash
                        ),
                        "stage2_consumed_methodology_feedback_context_hash": (
                            request.methodology_feedback_context_hash
                        ),
                    }
                )
                break
        return MethodologyStage2Result(
            frontier=tuple(frontier),
            stage2=stage2_result,
            feedback=feedback,
            redesign_event_count=int(summary.get("redesign_events", 0) or 0),
            package_reauthor_event_count=int(
                summary.get("package_reauthor_events", 0) or 0
            ),
            consumed_methodology_feedback_context_hash=(
                request.methodology_feedback_context_hash
            ),
        )


__all__ = [
    "MethodologyExperimentHarness",
    "MethodologyExperimentHooks",
    "MethodologyHarnessInputs",
    "numeric_parameter_bounds_from_requirements",
]
