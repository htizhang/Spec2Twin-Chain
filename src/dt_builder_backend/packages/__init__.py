"""Versioned authored and compiled package helpers for the DT engine.

This module keeps a stable re-export surface while avoiding eager imports that
would otherwise create package/builder/optimization cycles during test
collection.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORT_MAP = {
    "CompileArtifacts": "dt_builder_backend.packages.compiler",
    "authored_package_from_request_intake": "dt_builder_backend.packages.compiler",
    "authored_package_from_skeleton_contract": "dt_builder_backend.packages.compiler",
    "authored_package_from_skeleton_payload": "dt_builder_backend.packages.compiler",
    "build_attachment_record": "dt_builder_backend.packages.compiler",
    "build_score_report": "dt_builder_backend.packages.compiler",
    "compile_skeleton_package": "dt_builder_backend.packages.compiler",
    "compile_component_spec_from_source": "dt_builder_backend.packages.components",
    "deterministic_lineage_id": "dt_builder_backend.packages.compiler",
    "revise_skeleton_package": "dt_builder_backend.packages.compiler",
    "skeleton_contract_from_design_brief": "dt_builder_backend.packages.compiler",
    "synthesize_custom_components": "dt_builder_backend.packages.components",
    "ARTIFACT_SCHEMA_V1": "dt_builder_backend.packages.contracts",
    "PACKAGE_COMPILER_VERSION": "dt_builder_backend.packages.contracts",
    "AttachmentRecord": "dt_builder_backend.packages.contracts",
    "CompiledPackage": "dt_builder_backend.packages.contracts",
    "CustomComponentArtifact": "dt_builder_backend.packages.contracts",
    "DesignBrief": "dt_builder_backend.packages.contracts",
    "EvaluationContract": "dt_builder_backend.packages.contracts",
    "EvidencePack": "dt_builder_backend.packages.contracts",
    "PackageRevisionContract": "dt_builder_backend.packages.contracts",
    "ProblemFormulation": "dt_builder_backend.packages.contracts",
    "RequestEnvelope": "dt_builder_backend.packages.contracts",
    "RedesignIntent": "dt_builder_backend.packages.contracts",
    "RevisionGapContract": "dt_builder_backend.packages.contracts",
    "RuntimeCapabilityContract": "dt_builder_backend.packages.contracts",
    "ScoringSpec": "dt_builder_backend.packages.contracts",
    "SkeletonPackage": "dt_builder_backend.packages.contracts",
    "ensure_compiled_package": "dt_builder_backend.packages.io",
    "load_authored_package": "dt_builder_backend.packages.io",
    "load_compiled_package": "dt_builder_backend.packages.io",
    "read_json": "dt_builder_backend.packages.io",
    "write_authored_package": "dt_builder_backend.packages.io",
    "write_compiled_package": "dt_builder_backend.packages.io",
    "run_preflight": "dt_builder_backend.packages.preflight",
    "build_runtime_capability_contract": "dt_builder_backend.packages.runtime_capabilities",
    "build_runtime_capability_prompt_context": "dt_builder_backend.packages.runtime_capabilities",
    "build_runtime_capability_report": "dt_builder_backend.packages.runtime_capabilities",
    "build_runtime_capability_summary": "dt_builder_backend.packages.runtime_capabilities",
    "validate_runtime_capability_coherence": "dt_builder_backend.packages.runtime_capabilities",
    "write_runtime_capability_contract": "dt_builder_backend.packages.runtime_capabilities",
    "write_runtime_capability_report": "dt_builder_backend.packages.runtime_capabilities",
    "run_tier13_runtime_fidelity_pilot": "dt_builder_backend.packages.runtime_fidelity_pilot",
    "reauthor_request_native_package": "dt_builder_backend.packages.redesign",
    "run_tier7_live_quality_benchmarks": "dt_builder_backend.packages.live_quality_benchmarks",
    "run_request_native_stage1_pipeline": "dt_builder_backend.packages.pipeline",
    "run_stage1_package_pipeline": "dt_builder_backend.packages.pipeline",
    "run_stage2_package_pipeline": "dt_builder_backend.packages.pipeline",
    "resolve_component_authoring_contract": "dt_builder_backend.packages.authoring_contracts",
    "ScoringDslError": "dt_builder_backend.packages.scoring",
    "ScoringEvaluation": "dt_builder_backend.packages.scoring",
    "compile_scoring_spec": "dt_builder_backend.packages.scoring",
    "evaluate_scoring_plan": "dt_builder_backend.packages.scoring",
    "scoring_plan_requests_fit_metric": "dt_builder_backend.packages.scoring",
}

__all__ = list(_EXPORT_MAP.keys())


def __getattr__(name: str) -> Any:
    module_name = _EXPORT_MAP.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(module_name)
    value = getattr(module, name)
    globals()[name] = value
    return value
