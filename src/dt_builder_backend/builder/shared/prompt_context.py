"""Prompt-context builders shared across builder workflows."""

from __future__ import annotations

import copy
from typing import Any, Dict, Mapping

from dt_builder_backend.catalog.defaults import (
    default_enabled_modules,
    default_stage1_objectives,
    default_stage1_parameter_bounds,
)
from dt_builder_backend.catalog.reference_skills import reference_skill_prompt_fragment
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE

DEFAULT_DESIGN_RESPONSE_RULES = [
    "Return JSON only.",
    "Do not include markdown fences or prose.",
    "Use top-level DesignSpec keys only.",
]

DEFAULT_DESIGN_SCHEMA_HINT: Dict[str, Any] = {
    "enabled_modules": default_enabled_modules(),
    "parameter_bounds": default_stage1_parameter_bounds(),
    "objectives": default_stage1_objectives(),
    "constraints": [],
    "discrete_choices": [],
    "architecture_candidates": [],
    "component_overrides": {},
    "interaction_template": DEFAULT_INTERACTION_TEMPLATE,
}


def _coerce_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        payload = to_dict()
        if isinstance(payload, Mapping):
            return dict(payload)
    return {}


def _coerce_retry_feedback(retry_feedback: Mapping[str, Any] | None) -> Dict[str, Any]:
    if not isinstance(retry_feedback, Mapping):
        return {}

    payload: Dict[str, Any] = {}
    retry_attempt = retry_feedback.get("retry_attempt")
    if retry_attempt is not None:
        try:
            payload["retry_attempt"] = max(int(retry_attempt), 1)
        except (TypeError, ValueError):
            pass

    max_retries = retry_feedback.get("max_retries")
    if max_retries is not None:
        try:
            payload["max_retries"] = max(int(max_retries), 0)
        except (TypeError, ValueError):
            pass

    previous_decision = retry_feedback.get("previous_safety_decision")
    if isinstance(previous_decision, Mapping):
        decision_payload: Dict[str, Any] = {}
        decision = str(previous_decision.get("decision", "")).strip().upper()
        if decision:
            decision_payload["decision"] = decision
        reasoning = str(previous_decision.get("reasoning", "")).strip()
        if reasoning:
            decision_payload["reasoning"] = reasoning
        required_fixes = previous_decision.get("required_fixes")
        if isinstance(required_fixes, list):
            decision_payload["required_fixes"] = [
                str(item) for item in required_fixes if str(item)
            ]
        risk_flags = previous_decision.get("risk_flags")
        if isinstance(risk_flags, list):
            decision_payload["risk_flags"] = [
                str(item) for item in risk_flags if str(item)
            ]
        if decision_payload:
            payload["previous_safety_decision"] = decision_payload

    warning = str(retry_feedback.get("previous_safety_warning", "")).strip()
    if warning:
        payload["previous_safety_warning"] = warning

    return payload


def default_design_schema_hint() -> Dict[str, Any]:
    """Return deep-copied default schema hint for DesignSpec generation."""
    return copy.deepcopy(DEFAULT_DESIGN_SCHEMA_HINT)


def default_design_response_rules() -> list[str]:
    """Return default response rules for builder design synthesis."""
    return list(DEFAULT_DESIGN_RESPONSE_RULES)


def build_design_prompt_context(
    *,
    blocksim_spec: Any,
    requirements: Mapping[str, Any] | None,
    perception: Mapping[str, Any] | None,
    task: str = "Generate DesignSpec JSON payload.",
    response_rules: list[str] | None = None,
    schema_hint: Mapping[str, Any] | None = None,
    retry_feedback: Mapping[str, Any] | None = None,
    skeleton_authoring_contract: Mapping[str, Any] | None = None,
    runtime_capability_context: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Build baseline design prompt context shared by Stage 1 and redesign."""
    payload: Dict[str, Any] = {
        "task": str(task),
        "response_rules": list(response_rules or default_design_response_rules()),
        "blocksim_spec": _coerce_dict(blocksim_spec),
        "requirements": dict(requirements or {}),
        "perception": dict(perception or {}),
        "schema_hint": (
            copy.deepcopy(dict(schema_hint))
            if isinstance(schema_hint, Mapping)
            else default_design_schema_hint()
        ),
    }
    if isinstance(skeleton_authoring_contract, Mapping) and skeleton_authoring_contract:
        payload["skeleton_authoring_contract"] = copy.deepcopy(
            dict(skeleton_authoring_contract)
        )
        reference_family = str(
            skeleton_authoring_contract.get("reference_family", "")
        ).strip()
        if reference_family:
            payload["reference_skill"] = reference_skill_prompt_fragment(
                reference_family
            )
    retry_section = _coerce_retry_feedback(retry_feedback)
    if retry_section:
        payload["retry_feedback"] = retry_section
    if isinstance(runtime_capability_context, Mapping) and runtime_capability_context:
        payload["runtime_capability_context"] = copy.deepcopy(
            dict(runtime_capability_context)
        )
    return payload


__all__ = [
    "DEFAULT_DESIGN_RESPONSE_RULES",
    "DEFAULT_DESIGN_SCHEMA_HINT",
    "build_design_prompt_context",
    "default_design_response_rules",
    "default_design_schema_hint",
]
