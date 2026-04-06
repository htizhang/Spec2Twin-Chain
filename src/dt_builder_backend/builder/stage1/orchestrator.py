"""Stage-1 pipeline orchestration."""

from __future__ import annotations

from dt_builder_backend.builder.shared import load_stage1_runtime_config
from dt_builder_backend.builder.stage1.compiler.context_builder import (
    build_stage1_context,
)
from dt_builder_backend.builder.stage1.compiler.skeleton_compiler import (
    compile_skeleton_contract,
)
from dt_builder_backend.builder.stage1.compiler.skeleton_validator import (
    validate_skeleton_contract,
)
from dt_builder_backend.builder.stage1.workflow import run_stage1_workflow
from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.contracts.setup_artifacts import SetupArtifacts
from dt_builder_backend.contracts.stage1_graph_state import Stage1GraphState
from dt_builder_backend.interfaces import WorkerClient


def run_stage1_setup(
    inputs: InputBundle,
    *,
    worker_client: WorkerClient | None = None,
) -> SetupArtifacts:
    """Run Stage-1 setup, synthesis, and skeleton validation."""
    context = build_stage1_context(inputs)
    runtime_cfg = load_stage1_runtime_config()
    strict_mode = bool(inputs.use_llm and worker_client is not None)
    max_retries = max(int(runtime_cfg.stage1_max_retries), 0)

    graph_state = Stage1GraphState(
        context=context,
        worker_client=worker_client,
        use_llm=bool(inputs.use_llm),
        strict_mode=strict_mode,
        max_retries=max_retries,
    )
    graph_state = run_stage1_workflow(graph_state)

    safety_decision = (
        str(graph_state.safety_decision.get("decision", "APPROVE")).strip().upper()
    )
    if safety_decision != "APPROVE":
        raise RuntimeError(
            "Stage-1 requires an APPROVE safety decision before compilation; "
            f"got {safety_decision}."
        )

    skeleton = compile_skeleton_contract(context=context, graph_state=graph_state)
    validate_skeleton_contract(skeleton)

    spec_result = context["blocksim_spec_result"]
    llm_used = any(
        isinstance(entry, dict) and entry.get("backend") == "worker"
        for entry in graph_state.llm_journal
    )
    artifacts = SetupArtifacts(
        blocksim_spec=context["blocksim_spec"],
        blocksim_spec_path=spec_result.blocksim_spec_path,
        requirements=context["requirements"],
        baseline_kpis=context["baseline_kpis"],
        duration_ticks=int(context["duration_ticks"]),
        calibration_overrides=context["calibration_overrides"],
        calibration_summary=context["calibration_summary"],
        execution_context={
            "chain_profile": context["chain_profile"],
            "trace_stats": context["trace_stats"],
            "perceptions": dict(graph_state.perceptions),
            "llm_used": llm_used,
            "requested_use_llm": bool(inputs.use_llm),
            "llm_journal": graph_state.llm_journal,
            "safety_decision": dict(graph_state.safety_decision),
            "design_attempts": int(graph_state.design_attempts),
            "safety_attempts": int(graph_state.safety_attempts),
            "stage1_strict_mode": strict_mode,
            "stage1_max_retries": int(max(max_retries, 0)),
            "warnings": graph_state.warnings,
            "reference_family": str(
                dict(
                    graph_state.design_extras.get("skeleton_authoring_contract", {})
                    or {}
                ).get(
                    "reference_family",
                    "",
                )
            ).strip(),
            "resolved_skill_set": list(
                dict(
                    graph_state.design_extras.get("skeleton_authoring_contract", {})
                    or {}
                ).get(
                    "resolved_skill_set",
                    [],
                )
                or []
            ),
            "skeleton_resolution_mode": str(
                dict(
                    graph_state.design_extras.get("skeleton_authoring_contract", {})
                    or {}
                ).get(
                    "skeleton_resolution_mode",
                    "",
                )
            ).strip(),
        },
        skeleton_authoring_contract=dict(
            graph_state.design_extras.get("skeleton_authoring_contract", {}) or {}
        ),
        skeleton_resolution_report=dict(
            graph_state.design_extras.get("skeleton_resolution_report", {}) or {}
        ),
        skeleton_contract=skeleton,
    )
    artifacts.validate()
    return artifacts
