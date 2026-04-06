"""Design-loop orchestration module exports."""

from __future__ import annotations

from dt_builder_backend.builder.stage2.redesign_graph import (
    run_structural_redesign_graph,
)
from .feedback import summarize_iteration_feedback
from .guardrails import apply_design_guardrails
from .iteration import LoopIterationRecord, LoopResult
from .redesign import (
    redesign_skeleton_contract,
    select_redesign_worker,
    should_trigger_structural_redesign,
)

__all__ = [
    "run_design_loop",
    "summarize_design_loop",
    "LoopIterationRecord",
    "LoopResult",
    "apply_design_guardrails",
    "summarize_iteration_feedback",
    "select_redesign_worker",
    "should_trigger_structural_redesign",
    "redesign_skeleton_contract",
    "run_structural_redesign_graph",
]


def run_design_loop(*args, **kwargs):
    """Delegate to canonical Stage-2 orchestrator without circular imports."""
    from dt_builder_backend.builder.stage2.orchestrator import (
        run_design_loop as _run_design_loop,
    )

    return _run_design_loop(*args, **kwargs)


def summarize_design_loop(*args, **kwargs):
    """Delegate to canonical Stage-2 orchestrator without circular imports."""
    from dt_builder_backend.builder.stage2.orchestrator import (
        summarize_design_loop as _summarize_design_loop,
    )

    return _summarize_design_loop(*args, **kwargs)
