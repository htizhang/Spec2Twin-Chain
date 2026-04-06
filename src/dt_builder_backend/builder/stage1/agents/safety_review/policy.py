"""Deterministic and merged safety policy helpers."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Set

from dt_builder_backend.builder.shared import SafetyDecision
from dt_builder_backend.catalog.spec.design_spec import DesignSpec

_DECISION_SEVERITY = {"APPROVE": 0, "MODIFY": 1, "REJECT": 2}
_DEFAULT_REQUIRED_MODULES: Set[str] = {"network", "consensus", "execution"}


def _required_modules(requirements: Mapping[str, Any]) -> Set[str]:
    requested = requirements.get("enabled_modules")
    if isinstance(requested, list):
        normalized = {
            str(item).strip().lower() for item in requested if str(item).strip()
        }
        if normalized:
            return normalized
    return set(_DEFAULT_REQUIRED_MODULES)


def _missing_modules(enabled_modules: Iterable[str], required: Set[str]) -> Set[str]:
    enabled = {
        str(item).strip().lower() for item in enabled_modules if str(item).strip()
    }
    return {module for module in required if module not in enabled}


def deterministic_safety_decision(
    *,
    design_spec: DesignSpec | None,
    requirements: Mapping[str, Any],
) -> SafetyDecision:
    """Compute deterministic structural safety decision."""
    if design_spec is None:
        return SafetyDecision(
            decision="REJECT",
            reasoning="Stage-1 design is missing and cannot be compiled safely.",
            required_fixes=["Generate a valid Stage-1 design before compilation."],
            risk_flags=["missing_design_spec"],
        )

    required_fixes: list[str] = []
    risk_flags: list[str] = []
    component_errors = list(design_spec.validate_components() or [])
    if component_errors:
        required_fixes.extend(component_errors)
        risk_flags.append("unknown_components")

    if not design_spec.enabled_modules:
        required_fixes.append("Enable at least one simulation component.")
        risk_flags.append("empty_enabled_modules")

    if not design_spec.objectives:
        required_fixes.append("Provide at least one optimization objective.")
        risk_flags.append("empty_objectives")

    missing = sorted(
        _missing_modules(
            design_spec.enabled_modules,
            _required_modules(requirements),
        )
    )
    if missing:
        required_fixes.append(f"Add required modules for this run context: {missing}.")
        risk_flags.append("missing_required_modules")

    if not required_fixes:
        return SafetyDecision(
            decision="APPROVE",
            reasoning="Deterministic structural safety checks passed.",
            required_fixes=[],
            risk_flags=[],
        )

    decision = (
        "REJECT"
        if ("empty_enabled_modules" in risk_flags or "empty_objectives" in risk_flags)
        else "MODIFY"
    )
    reasoning = (
        "Deterministic structural safety checks failed and require changes."
        if decision == "MODIFY"
        else "Deterministic structural safety checks rejected the design."
    )
    return SafetyDecision(
        decision=decision,
        reasoning=reasoning,
        required_fixes=list(dict.fromkeys(required_fixes)),
        risk_flags=list(dict.fromkeys(risk_flags)),
    )


def merge_safety_decisions(
    *,
    rule_decision: SafetyDecision,
    llm_decision: SafetyDecision,
) -> SafetyDecision:
    """Conservatively merge rule-based and LLM safety decisions."""
    rule_decision.validate()
    llm_decision.validate()

    decision = (
        rule_decision.decision
        if _DECISION_SEVERITY[rule_decision.decision]
        >= _DECISION_SEVERITY[llm_decision.decision]
        else llm_decision.decision
    )
    reasoning_parts = [rule_decision.reasoning, llm_decision.reasoning]
    reasoning = " | ".join(part for part in reasoning_parts if part.strip())
    if not reasoning:
        reasoning = "Merged deterministic and LLM safety assessment."
    return SafetyDecision(
        decision=decision,
        reasoning=reasoning,
        required_fixes=list(
            dict.fromkeys(rule_decision.required_fixes + llm_decision.required_fixes)
        ),
        risk_flags=list(
            dict.fromkeys(rule_decision.risk_flags + llm_decision.risk_flags)
        ),
    )


def to_dict(decision: SafetyDecision) -> Dict[str, Any]:
    """Serialize SafetyDecision as plain dictionary."""
    return {
        "decision": decision.decision,
        "reasoning": decision.reasoning,
        "required_fixes": list(decision.required_fixes),
        "risk_flags": list(decision.risk_flags),
    }


__all__ = [
    "deterministic_safety_decision",
    "merge_safety_decisions",
    "to_dict",
]
