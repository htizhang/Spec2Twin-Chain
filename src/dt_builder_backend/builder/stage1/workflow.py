"""Stage-1 workflow orchestration."""

from __future__ import annotations

from dt_builder_backend.builder.stage1.agents.perception import perception_node
from dt_builder_backend.builder.stage1.agents.safety_review import safety_node
from dt_builder_backend.builder.stage1.agents.skeleton_designer import design_node
from dt_builder_backend.contracts.stage1_graph_state import Stage1GraphState


def run_stage1_nodes(state: Stage1GraphState) -> Stage1GraphState:
    """Run the bounded Stage-1 node sequence."""
    state = perception_node(state)
    while True:
        state = design_node(state)
        state = safety_node(state)
        decision = str(state.safety_decision.get("decision", "APPROVE")).strip().upper()
        if decision == "APPROVE":
            break
        if state.design_attempts > max(state.max_retries, 0):
            raise RuntimeError(
                "Stage-1 safety gate rejected design after bounded retries."
            )
    return state


def run_stage1_workflow(
    state: Stage1GraphState,
) -> Stage1GraphState:
    """Execute the bounded Stage-1 workflow."""
    updated = run_stage1_nodes(state)
    decision = str(updated.safety_decision.get("decision", "APPROVE")).strip().upper()
    if decision != "APPROVE" and updated.design_attempts > max(updated.max_retries, 0):
        raise RuntimeError("Stage-1 safety gate rejected design after bounded retries.")
    return updated


__all__ = ["Stage1GraphState", "run_stage1_nodes", "run_stage1_workflow"]
