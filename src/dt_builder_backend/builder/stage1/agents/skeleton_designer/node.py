"""Skeleton-designer role node implementation."""

from __future__ import annotations

import json
from typing import Any, Dict

from dt_builder_backend.builder.shared import (
    build_design_prompt_context,
    default_design_schema_hint,
    default_skill_sources,
    default_worker_name,
    extract_json,
    resolve_workspace_root,
)
from dt_builder_backend.builder.stage1.agents._workflow_utils import (
    append_journal,
    prompt_hash,
)
from dt_builder_backend.builder.stage1.agents.skeleton_designer.contracts import (
    DesignOutput,
)
from dt_builder_backend.contracts.stage1_graph_state import Stage1GraphState
from dt_builder_backend.interfaces import WorkerRequest
from dt_builder_backend.packages.authoring_contracts import (
    compile_skeleton_authoring_contract,
    design_spec_from_skeleton_authoring_contract,
)
from dt_builder_backend.packages.runtime_capabilities import (
    build_runtime_capability_prompt_context,
)


def _latest_safety_warning(warnings: list[str]) -> str:
    for item in reversed(warnings):
        text = str(item).strip()
        if text.startswith("Stage-1 safety decision="):
            return text
    return ""


def _build_retry_feedback(state: Stage1GraphState) -> Dict[str, Any]:
    if state.design_attempts <= 1:
        return {}

    safety_payload = (
        state.safety_decision if isinstance(state.safety_decision, dict) else {}
    )
    decision = str(safety_payload.get("decision", "")).strip().upper()
    if decision not in {"MODIFY", "REJECT"}:
        return {}

    retry_feedback: Dict[str, Any] = {
        "retry_attempt": int(max(state.design_attempts, 1)),
        "max_retries": int(max(state.max_retries, 0)),
        "previous_safety_decision": {
            "decision": decision,
            "reasoning": str(safety_payload.get("reasoning", "")).strip(),
            "required_fixes": [
                str(item)
                for item in safety_payload.get("required_fixes", [])
                if str(item)
            ],
            "risk_flags": [
                str(item) for item in safety_payload.get("risk_flags", []) if str(item)
            ],
        },
    }
    warning = _latest_safety_warning(state.warnings)
    if warning:
        retry_feedback["previous_safety_warning"] = warning
    return retry_feedback


def _deterministic_design_payload(
    *,
    authoring_contract: Any,
) -> Dict[str, Any]:
    return design_spec_from_skeleton_authoring_contract(
        contract=authoring_contract,
        gap_fill_payload={},
        compatibility_lane=True,
    )


def _worker_design(
    state: Stage1GraphState, prompt_payload: Dict[str, Any]
) -> tuple[Dict[str, Any], Dict[str, str]] | None:
    if not state.use_llm or state.worker_client is None:
        return None

    ctx = state.context
    worker_name = str(ctx.get("stage1_worker") or default_worker_name())
    response = state.worker_client.invoke(
        WorkerRequest(
            worker=worker_name,
            prompt=json.dumps(prompt_payload, indent=2, sort_keys=True),
            task_id="stage1-design",
            cwd=str(resolve_workspace_root(ctx)),
            bundle_paths=tuple(
                default_skill_sources(resolve_workspace_root(ctx)) or []
            ),
            task_kind="skeleton_gap_fill",
            metadata={"role": "stage1_design"},
        )
    )
    raw_text = str(response.text or "").strip()
    payload = extract_json(raw_text)
    if payload == {} and "{" not in raw_text:
        raise ValueError("worker response did not contain valid gap-fill JSON object")
    if not isinstance(payload, dict):
        raise ValueError("worker response did not contain valid gap-fill JSON object")
    metadata = {
        "provider": worker_name,
        "transport": "worker_invoke",
        "model": str(response.metadata.get("model", "")),
    }
    return payload, metadata


def design_node(state: Stage1GraphState) -> Stage1GraphState:
    """Synthesize DesignSpec with deterministic fallback and optional worker enrichment."""
    state.design_attempts = max(state.design_attempts, 0) + 1
    ctx = state.context
    requirements = dict(ctx.get("requirements", {}) or {})
    state.design_extras = {}
    resolution_mode = (
        "compiler_gap_fill"
        if state.use_llm and state.worker_client is not None
        else "reference_skill_compiler_only"
    )
    authoring_contract = compile_skeleton_authoring_contract(
        chain_profile=str(
            ctx.get("chain_profile")
            or requirements.get("chain_profile")
            or state.perceptions.get("chain_profile")
            or "evm-pos"
        ),
        enabled_modules=(
            requirements.get("enabled_modules")
            or state.perceptions.get("requested_modules")
            or default_design_schema_hint()["enabled_modules"]
        ),
        parameter_bounds=requirements.get("parameter_bounds"),
        discrete_choices=requirements.get("discrete_choices"),
        objectives=requirements.get("objectives"),
        constraints=requirements.get("constraints"),
        interaction_template=requirements.get("interaction_template"),
        compatibility_lane=True,
        resolution_mode=resolution_mode,
    )
    state.design_extras["skeleton_authoring_contract"] = authoring_contract.to_dict()
    state.design_extras["skeleton_resolution_report"] = (
        authoring_contract.resolution_report()
    )
    retry_feedback = _build_retry_feedback(state)
    prompt_payload = build_design_prompt_context(
        blocksim_spec=ctx.get("blocksim_spec"),
        requirements=requirements,
        perception=state.perceptions,
        task=(
            "Fill only unresolved skeleton gaps for the compiler-owned Stage-1 skeleton. "
            "Do not propose a new enabled_modules set; structure, family, replacement seams, "
            "and effective parameter surface are already authoritative."
        ),
        response_rules=[
            "Return JSON only.",
            "Do not include markdown fences or prose.",
            "Only return bounded gap-fill fields: parameter_bounds, discrete_choices, objectives, constraints, component_overrides, interaction_template, architecture_candidates.",
            "Do not change enabled_modules, chain family, resolved skills, execution schema, replacement seams, or parameter keys outside the provided authoring contract.",
        ],
        schema_hint=_deterministic_design_payload(
            authoring_contract=authoring_contract
        ),
        retry_feedback=retry_feedback,
        skeleton_authoring_contract=authoring_contract.to_dict(),
        runtime_capability_context={
            **build_runtime_capability_prompt_context(),
            "reference_family": authoring_contract.reference_family,
            "enabled_modules": list(authoring_contract.enabled_modules),
            "effective_block_schema": authoring_contract.default_execution_schema,
        },
    )
    prompt = json.dumps(prompt_payload, indent=2, sort_keys=True)
    hashed_prompt = prompt_hash(prompt)
    prompt_key_fields = sorted(prompt_payload.keys())

    backend = "deterministic"
    fallback_reason = ""
    payload: Dict[str, Any] = {}
    metadata = {
        "provider": "deterministic",
        "transport": "in_process",
        "model": "",
    }

    try:
        worker_payload = _worker_design(state, prompt_payload)
        if worker_payload is not None:
            payload, metadata = worker_payload
            backend = "worker"
    except Exception as exc:
        fallback_reason = str(exc)
        state.warnings.append(f"Stage-1 design fallback: {exc}")
        if state.strict_mode and state.use_llm and state.worker_client is not None:
            raise RuntimeError(f"Stage-1 worker design failed: {exc}") from exc

    resolved_payload = design_spec_from_skeleton_authoring_contract(
        contract=authoring_contract,
        gap_fill_payload=payload,
        compatibility_lane=True,
    )
    output = DesignOutput.from_payload(resolved_payload)
    output_errors = output.validation_errors()
    if output_errors:
        raise ValueError(
            "Stage-1 design payload failed validation: " + "; ".join(output_errors)
        )

    clean_candidates = [
        dict(item) for item in output.architecture_candidates if isinstance(item, dict)
    ]
    if clean_candidates:
        state.design_extras["llm_architecture_candidates"] = clean_candidates

    candidate = output.to_design_spec()
    component_errors = candidate.validate_components()
    if component_errors:
        raise ValueError(
            "Stage-1 design components failed validation: "
            + "; ".join(component_errors)
        )
    candidate.normalize()
    state.design_spec = candidate

    append_journal(
        state,
        {
            "node": "design",
            "prompt_hash": hashed_prompt,
            "prompt_key_fields": prompt_key_fields,
            "provider": metadata.get("provider", backend),
            "transport": metadata.get("transport", ""),
            "model": metadata.get("model", ""),
            "decision": "ACCEPTED",
            "fallback_reason": fallback_reason,
            "backend": backend,
            "parsed_output_summary": {
                "json_found": True,
                "enabled_modules_count": len(
                    state.design_spec.enabled_modules if state.design_spec else []
                ),
                "objective_count": len(
                    state.design_spec.objectives if state.design_spec else {}
                ),
                "reference_family": authoring_contract.reference_family,
                "skeleton_resolution_mode": authoring_contract.skeleton_resolution_mode,
                "compiler_resolved_node_count": state.design_extras[
                    "skeleton_resolution_report"
                ].get("compiler_resolved_node_count", 0),
                "architecture_candidates_count": len(
                    state.design_extras.get("llm_architecture_candidates", [])
                ),
                "retry_feedback_used": bool(retry_feedback),
            },
        },
    )
    return state


__all__ = ["design_node"]
