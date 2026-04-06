"""Safety-review role node implementation."""

from __future__ import annotations

import json
from typing import Any, Dict

from dt_builder_backend.builder.shared import (
    default_skill_sources,
    default_worker_name,
    extract_json,
    resolve_workspace_root,
    SafetyDecision,
)
from dt_builder_backend.builder.stage1.agents._workflow_utils import (
    append_journal,
    prompt_hash,
)
from dt_builder_backend.builder.stage1.agents.safety_review.policy import (
    deterministic_safety_decision,
    merge_safety_decisions,
    to_dict as safety_to_dict,
)
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.contracts.stage1_graph_state import Stage1GraphState
from dt_builder_backend.interfaces import WorkerRequest


def _safety_requirements_subset(requirements: Dict[str, Any]) -> Dict[str, Any]:
    subset: Dict[str, Any] = {}
    for key in ("chain_profile", "enabled_modules"):
        value = requirements.get(key)
        if key == "enabled_modules" and isinstance(value, list):
            subset[key] = [str(item) for item in value if str(item)]
        elif value is not None:
            subset[key] = value
    subset["safety_scope"] = "structural_only"
    return subset


def _worker_safety(
    state: Stage1GraphState,
    safety_context: Dict[str, Any],
) -> tuple[SafetyDecision, Dict[str, Any]] | None:
    if not state.use_llm or state.worker_client is None:
        return None

    ctx = state.context
    worker_name = str(ctx.get("stage1_worker") or default_worker_name())
    payload = {
        "task": "Review Stage-1 design safety.",
        "response_rules": [
            "Return JSON only.",
            "Return decision in APPROVE, MODIFY, or REJECT.",
            "required_fixes must be non-empty for MODIFY or REJECT.",
        ],
        "context": safety_context,
    }
    response = state.worker_client.invoke(
        WorkerRequest(
            worker=worker_name,
            prompt=json.dumps(payload, indent=2, sort_keys=True),
            task_id="stage1-safety",
            cwd=str(resolve_workspace_root(ctx)),
            bundle_paths=tuple(
                default_skill_sources(resolve_workspace_root(ctx)) or []
            ),
            task_kind="safety_review",
            metadata={"role": "stage1_safety"},
        )
    )
    parsed = extract_json(response.text)
    if not parsed:
        raise ValueError("worker response did not contain valid safety JSON")
    decision = SafetyDecision.from_payload(parsed)
    decision.validate()
    trace = {
        "prompt": json.dumps(payload, sort_keys=True),
        "response_model": str(response.metadata.get("model", "")),
        "response_metadata": {
            "provider": worker_name,
            "transport": "worker_invoke",
        },
    }
    return decision, trace


def safety_node(state: Stage1GraphState) -> Stage1GraphState:
    """Evaluate design with deterministic checks and optional worker critic."""
    state.safety_attempts = max(state.safety_attempts, 0) + 1
    requirements = state.context.get("requirements", {})
    requirements_dict = dict(requirements if isinstance(requirements, dict) else {})

    rule_decision = deterministic_safety_decision(
        design_spec=state.design_spec,
        requirements=requirements_dict,
    )

    safety_context: Dict[str, Any] = {
        "candidate_design": (
            state.design_spec.to_dict()
            if isinstance(state.design_spec, DesignSpec)
            else {}
        ),
        "requirements": _safety_requirements_subset(requirements_dict),
        "stage1_perception": dict(state.perceptions),
    }

    final_decision = rule_decision
    backend = "deterministic"
    fallback_reason = ""
    safety_trace: Dict[str, Any] = {
        "prompt": json.dumps(safety_context, sort_keys=True)
    }
    try:
        worker_result = _worker_safety(state, safety_context)
        if worker_result is not None:
            llm_decision, safety_trace = worker_result
            final_decision = merge_safety_decisions(
                rule_decision=rule_decision,
                llm_decision=llm_decision,
            )
            backend = "worker"
    except Exception as exc:
        fallback_reason = str(exc)
        state.warnings.append(f"Stage-1 safety fallback: {exc}")
        if state.strict_mode and state.use_llm and state.worker_client is not None:
            raise RuntimeError(f"Stage-1 worker safety failed: {exc}") from exc

    state.safety_decision = safety_to_dict(final_decision)
    if final_decision.decision != "APPROVE":
        state.warnings.append(
            f"Stage-1 safety decision={final_decision.decision}: {final_decision.reasoning}"
        )
    trace_metadata = (
        safety_trace.get("response_metadata", {})
        if isinstance(safety_trace, dict)
        else {}
    )
    entry: Dict[str, Any] = {
        "node": "safety",
        "prompt_hash": (
            prompt_hash(str(safety_trace.get("prompt", "")))
            if isinstance(safety_trace, dict) and safety_trace.get("prompt")
            else ""
        ),
        "prompt_key_fields": sorted(
            list((requirements if isinstance(requirements, dict) else {}).keys())
        ),
        "provider": trace_metadata.get("provider", backend),
        "transport": trace_metadata.get("transport", ""),
        "model": (
            safety_trace.get("response_model") if isinstance(safety_trace, dict) else ""
        ),
        "decision": final_decision.decision,
        "fallback_reason": fallback_reason,
        "parsed_output_summary": {
            "decision_source": (
                "deterministic"
                if backend == "deterministic"
                else "deterministic+worker"
            ),
            "required_fixes_count": len(final_decision.required_fixes),
            "risk_flags_count": len(final_decision.risk_flags),
        },
        "backend": backend,
    }
    append_journal(state, entry)
    return state


__all__ = ["safety_node"]
