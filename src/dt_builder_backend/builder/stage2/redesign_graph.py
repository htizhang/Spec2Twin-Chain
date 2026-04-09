"""Worker-driven structural redesign workflow for Stage-2.

The redesign graph supports separate worker identities for redesign generation
and safety review. When the same worker is used for both roles, the caller is
responsible for making that fallback explicit in warnings/metadata.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Mapping

from dt_builder_backend.builder.shared import SafetyDecision, extract_json
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.interfaces import WorkerClient, WorkerRequest


def _coerce_int(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def _append_journal(state: Dict[str, Any], entry: Dict[str, Any]) -> None:
    journal = state.setdefault("journal", [])
    if not isinstance(journal, list):
        state["journal"] = []
        journal = state["journal"]
    journal.append({"ts": time.time(), **entry})


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return str(value)


def _safety_requirements_subset(requirements: Mapping[str, Any]) -> Dict[str, Any]:
    subset: Dict[str, Any] = {}
    for key in ("chain_profile", "enabled_modules"):
        value = requirements.get(key)
        if key == "enabled_modules" and isinstance(value, list):
            subset[key] = [str(item) for item in value if str(item)]
        elif value is not None:
            subset[key] = value
    subset["safety_scope"] = "structural_only"
    return subset


def _projected_safety_skeleton(
    current_skeleton: Mapping[str, Any], candidate_design: Mapping[str, Any]
) -> Dict[str, Any]:
    projected: Dict[str, Any] = {}
    for key in (
        "chain_profile",
        "enabled_modules",
        "component_overrides",
        "constraints",
        "discrete_choices",
        "parameter_bounds",
        "interaction_template",
        "objectives",
    ):
        candidate_value = candidate_design.get(key)
        if candidate_value not in (None, "", [], {}):
            projected[key] = _json_safe(candidate_value)
            continue
        current_value = current_skeleton.get(key)
        if current_value not in (None, "", [], {}):
            projected[key] = _json_safe(current_value)
    return projected


def _validate_design_payload(
    payload: Dict[str, Any],
) -> tuple[Dict[str, Any], list[str]]:
    if not payload:
        return {}, ["empty_design_payload"]
    try:
        candidate = DesignSpec.from_dict(payload).normalize()
    except Exception as exc:
        return {}, [f"design_parse_error:{exc}"]

    errors = list(candidate.validate_components() or [])
    if not candidate.enabled_modules:
        errors.append("missing_enabled_modules")
    if not candidate.objectives:
        errors.append("missing_objectives")
    if errors:
        return {}, errors
    normalized = candidate.to_dict()
    architecture_candidates = payload.get("architecture_candidates")
    if not isinstance(architecture_candidates, list):
        architecture_candidates = payload.get("llm_architecture_candidates")
    if isinstance(architecture_candidates, list):
        clean = [
            dict(item) for item in architecture_candidates if isinstance(item, Mapping)
        ]
        if clean:
            normalized["architecture_candidates"] = clean
    return normalized, []


def _derive_failure_reason(state: Mapping[str, Any]) -> str:
    validation_errors = state.get("validation_errors")
    if isinstance(validation_errors, list) and validation_errors:
        if _coerce_int(state.get("design_attempts"), 0) >= _coerce_int(
            state.get("max_design_attempts"), 1
        ):
            return "design_validation_failed_after_retries"
        return "design_validation_failed"

    safety = state.get("safety_result")
    if isinstance(safety, dict):
        decision = str(safety.get("decision", "UNKNOWN")).strip().upper() or "UNKNOWN"
        return f"safety_gate_{decision.lower()}"
    return "unknown_redesign_failure"


def run_structural_redesign_graph(
    *,
    design_worker_client: WorkerClient,
    design_worker_name: str,
    safety_worker_client: WorkerClient | None = None,
    safety_worker_name: str | None = None,
    design_context: Mapping[str, Any],
    strict_llm: bool,
    max_design_attempts: int = 2,
    max_safety_attempts: int = 2,
    thread_id: str = "stage2-redesign",
) -> Dict[str, Any]:
    """Run Stage-2 redesign through a bounded worker loop."""
    state: Dict[str, Any] = {
        "context": dict(design_context or {}),
        "candidate_payload": {},
        "validation_errors": [],
        "safety_result": {},
        "accepted": False,
        "failure_reason": "",
        "design_attempts": 0,
        "safety_attempts": 0,
        "max_design_attempts": max(1, int(max_design_attempts)),
        "max_safety_attempts": max(1, int(max_safety_attempts)),
        "journal": [],
    }

    while _coerce_int(state["design_attempts"], 0) < _coerce_int(
        state["max_design_attempts"], 1
    ):
        state["design_attempts"] = _coerce_int(state["design_attempts"], 0) + 1
        attempt = _coerce_int(state["design_attempts"], 1)
        design_request = {
            "role": "experiment_designer",
            "context": _json_safe(dict(state["context"])),
            "strict_json": True,
        }
        try:
            response = design_worker_client.invoke(
                WorkerRequest(
                    worker=design_worker_name,
                    prompt=json.dumps(design_request, indent=2, sort_keys=True),
                    task_id=f"{thread_id}-design-{attempt}",
                    task_kind="redesign_generation",
                    metadata={"role": "experiment_designer", "thread_id": thread_id},
                )
            )
            payload = extract_json(response.text)
            state["candidate_payload"] = dict(payload or {})
            state["last_design_error"] = ""
            _append_journal(
                state,
                {
                    "node": "design",
                    "status": "ok",
                    "attempt": attempt,
                    "trace": {
                        "worker": design_worker_name,
                        "response_metadata": dict(response.metadata),
                    },
                },
            )
        except Exception as exc:
            state["candidate_payload"] = {}
            state["last_design_error"] = str(exc)
            _append_journal(
                state,
                {
                    "node": "design",
                    "status": "error",
                    "attempt": attempt,
                    "error": str(exc),
                    "remediation": "Return strict JSON DesignSpec with enabled_modules/objectives.",
                },
            )

        normalized, errors = _validate_design_payload(
            dict(state.get("candidate_payload") or {})
        )
        if state.get("last_design_error"):
            errors = list(errors) + [str(state["last_design_error"])]
        state["candidate_payload"] = normalized
        state["validation_errors"] = list(
            dict.fromkeys(str(err) for err in errors if str(err))
        )
        _append_journal(
            state,
            {
                "node": "validate",
                "status": "ok" if not state["validation_errors"] else "error",
                "attempt": attempt,
                "errors": list(state["validation_errors"]),
            },
        )
        if state["validation_errors"]:
            continue

        if _coerce_int(state["safety_attempts"], 0) >= _coerce_int(
            state["max_safety_attempts"], 1
        ):
            break
        state["safety_attempts"] = _coerce_int(state["safety_attempts"], 0) + 1
        safety_attempt = _coerce_int(state["safety_attempts"], 1)
        context = dict(state.get("context") or {})
        perception_context = context.get("perception_context")
        if not isinstance(perception_context, dict):
            perception_context = {}
        current_skeleton = dict(perception_context.get("current_skeleton") or {})
        candidate_design = dict(state.get("candidate_payload") or {})
        safety_context = {
            "candidate_design": candidate_design,
            "current_skeleton": _projected_safety_skeleton(
                current_skeleton, candidate_design
            ),
            "requirements": _safety_requirements_subset(
                dict(context.get("requirements") or {})
            ),
            "safety_feedback": dict(perception_context.get("safety_feedback") or {}),
        }
        try:
            active_safety_worker = safety_worker_client or design_worker_client
            active_safety_worker_name = (
                str(safety_worker_name or "").strip() or design_worker_name
            )
            response = active_safety_worker.invoke(
                WorkerRequest(
                    worker=active_safety_worker_name,
                    prompt=json.dumps(
                        {
                            "role": "safety_critic",
                            "context": _json_safe(safety_context),
                            "strict_json": True,
                        },
                        indent=2,
                        sort_keys=True,
                    ),
                    task_id=f"{thread_id}-safety-{safety_attempt}",
                    task_kind="redesign_safety_review",
                    metadata={"role": "safety_critic", "thread_id": thread_id},
                )
            )
            decision_payload = extract_json(response.text)
            decision = SafetyDecision.from_payload(decision_payload)
            decision.validate()
            state["safety_result"] = {
                "decision": decision.decision,
                "reasoning": decision.reasoning,
                "required_fixes": list(decision.required_fixes),
                "risk_flags": list(decision.risk_flags),
            }
            _append_journal(
                state,
                {
                    "node": "safety",
                    "status": "ok",
                    "attempt": safety_attempt,
                    "trace": {
                        "worker": active_safety_worker_name,
                        "response_metadata": dict(response.metadata),
                    },
                },
            )
        except Exception as exc:
            state["safety_result"] = {
                "decision": "ERROR",
                "reasoning": str(exc),
                "required_fixes": [
                    "Return valid JSON safety decision or provide explicit correction prompt."
                ],
                "risk_flags": ["safety_call_error"],
            }
            _append_journal(
                state,
                {
                    "node": "safety",
                    "status": "error",
                    "attempt": safety_attempt,
                    "error": str(exc),
                    "remediation": "Safety critic must return decision in {APPROVE, MODIFY, REJECT}.",
                },
            )

        decision = str(state["safety_result"].get("decision", "ERROR")).strip().upper()
        if decision == "APPROVE":
            state["accepted"] = True
            _append_journal(
                state,
                {
                    "node": "accepted",
                    "status": "ok",
                    "design_attempts": int(state["design_attempts"]),
                    "safety_attempts": int(state["safety_attempts"]),
                },
            )
            return {
                "accepted": True,
                "design_payload": dict(state["candidate_payload"]),
                "design_attempts": int(state["design_attempts"]),
                "safety_attempts": int(state["safety_attempts"]),
                "failure_reason": "",
                "checkpointing_enabled": False,
                "runtime": "worker_sequential",
                "journal": list(state["journal"]),
            }

        context = dict(state.get("context") or {})
        perception_context = dict(context.get("perception_context") or {})
        perception_context["safety_feedback"] = dict(state["safety_result"])
        context["perception_context"] = perception_context
        state["context"] = context

    state["accepted"] = False
    state["failure_reason"] = _derive_failure_reason(state)
    _append_journal(
        state,
        {
            "node": "failed",
            "status": "error",
            "reason": state["failure_reason"],
            "design_attempts": int(state["design_attempts"]),
            "safety_attempts": int(state["safety_attempts"]),
        },
    )
    if strict_llm and not state["accepted"]:
        return {
            "accepted": False,
            "design_payload": dict(state.get("candidate_payload") or {}),
            "design_attempts": int(state["design_attempts"]),
            "safety_attempts": int(state["safety_attempts"]),
            "failure_reason": str(state["failure_reason"]),
            "checkpointing_enabled": False,
            "runtime": "worker_sequential",
            "journal": list(state["journal"]),
        }
    return {
        "accepted": False,
        "design_payload": dict(state.get("candidate_payload") or {}),
        "design_attempts": int(state["design_attempts"]),
        "safety_attempts": int(state["safety_attempts"]),
        "failure_reason": str(state["failure_reason"]),
        "checkpointing_enabled": False,
        "runtime": "worker_sequential",
        "journal": list(state["journal"]),
    }
