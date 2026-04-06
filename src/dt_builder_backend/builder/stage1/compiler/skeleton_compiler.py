"""Compile SkeletonContract from Stage-1 context and graph output."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Optional

from dt_builder_backend.catalog.defaults import DEFAULT_CHAIN_PROFILE
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.contracts.stage1_graph_state import Stage1GraphState
from dt_builder_backend.packages.authoring_contracts import (
    compile_skeleton_authoring_contract,
)


def _stable_skeleton_id(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"skeleton_{digest}"


def _design_from_context(context: Dict[str, Any]) -> DesignSpec:
    requirements = context.get("requirements", {})
    authoring_contract = compile_skeleton_authoring_contract(
        chain_profile=str(
            context.get("chain_profile")
            or requirements.get("chain_profile")
            or DEFAULT_CHAIN_PROFILE
        ),
        enabled_modules=requirements.get("enabled_modules"),
        parameter_bounds=requirements.get("parameter_bounds"),
        discrete_choices=requirements.get("discrete_choices"),
        objectives=requirements.get("objectives"),
        constraints=requirements.get("constraints"),
        interaction_template=requirements.get("interaction_template"),
        compatibility_lane=True,
        resolution_mode="reference_skill_compiler_only",
    )
    return DesignSpec(
        enabled_modules=list(authoring_contract.enabled_modules),
        parameter_bounds=dict(
            authoring_contract.effective_parameter_surface.parameter_bounds
        ),
        objectives=dict(
            authoring_contract.default_scoring_scaffold.get("objectives", {})
        ),
        constraints=list(
            authoring_contract.default_scoring_scaffold.get("constraints", [])
        ),
        discrete_choices=[
            dict(item)
            for item in authoring_contract.effective_parameter_surface.discrete_choices
        ],
        component_overrides={},
        interaction_template=authoring_contract.interaction_template,
    ).normalize()


def compile_skeleton_contract(
    context: Dict[str, Any],
    graph_state: Optional[Stage1GraphState] = None,
) -> SkeletonContract:
    """Compile validated SkeletonContract."""
    design = (
        graph_state.design_spec
        if graph_state and graph_state.design_spec
        else _design_from_context(context)
    )
    if not isinstance(design, DesignSpec):
        design = _design_from_context(context)

    requirements = context.get("requirements", {})
    chain_profile = (
        context.get("chain_profile")
        or requirements.get("chain_profile")
        or DEFAULT_CHAIN_PROFILE
    )
    authoring_contract_payload = (
        dict(graph_state.design_extras.get("skeleton_authoring_contract", {}) or {})
        if graph_state
        else {}
    )
    resolution_report = (
        dict(graph_state.design_extras.get("skeleton_resolution_report", {}) or {})
        if graph_state
        else {}
    )

    stable_id_payload = {
        "chain_profile": chain_profile,
        "enabled_modules": design.enabled_modules,
        "interaction_template": design.interaction_template,
        "duration_ticks": context.get("duration_ticks"),
        "requirements": requirements,
    }
    skeleton_id = _stable_skeleton_id(stable_id_payload)

    contract = SkeletonContract(
        skeleton_id=skeleton_id,
        chain_profile=str(chain_profile),
        enabled_modules=list(design.enabled_modules),
        interaction_template=design.interaction_template
        or DEFAULT_INTERACTION_TEMPLATE,
        timeline=[],
        parameter_bounds=dict(design.parameter_bounds),
        discrete_choices=list(design.discrete_choices),
        objectives=dict(design.objectives),
        constraints=list(design.constraints),
        assumptions=[],
        warnings=list(graph_state.warnings if graph_state else []),
        metadata={
            "duration_ticks": int(context.get("duration_ticks", 100)),
            "trace_stats": dict(context.get("trace_stats", {})),
            "calibration_summary": dict(context.get("calibration_summary", {})),
            "llm_journal": list(graph_state.llm_journal if graph_state else []),
            "llm_architecture_candidates": list(
                (
                    graph_state.design_extras.get("llm_architecture_candidates", [])
                    if graph_state
                    else []
                )
            ),
            "reference_family": str(
                authoring_contract_payload.get("reference_family", "")
            ).strip(),
            "resolved_skill_set": list(
                authoring_contract_payload.get("resolved_skill_set", []) or []
            ),
            "skeleton_resolution_mode": str(
                authoring_contract_payload.get("skeleton_resolution_mode", "")
            ).strip(),
            "effective_execution_schema": str(
                authoring_contract_payload.get(
                    "default_execution_schema", "core_block_v1"
                )
            ).strip()
            or "core_block_v1",
            "novel_components_required": list(
                authoring_contract_payload.get("novel_components_required", []) or []
            ),
            "effective_parameter_surface": list(
                dict(
                    authoring_contract_payload.get("effective_parameter_surface", {})
                    or {}
                ).get("effective_parameter_keys", [])
                or []
            ),
            "skeleton_authoring_contract": authoring_contract_payload,
            "skeleton_resolution_report": resolution_report,
        },
    ).normalize()
    contract.validate()
    return contract
