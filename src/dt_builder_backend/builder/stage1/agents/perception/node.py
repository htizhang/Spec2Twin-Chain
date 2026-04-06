"""Perception role node implementation."""

from __future__ import annotations

import json
from typing import Any, Dict

from dt_builder_backend.builder.shared import (
    default_skill_sources,
    default_worker_name,
    extract_json,
    resolve_workspace_root,
)
from dt_builder_backend.builder.stage1.agents._workflow_utils import append_journal
from dt_builder_backend.builder.stage1.agents.perception.contracts import (
    PerceptionOutput,
)
from dt_builder_backend.contracts.stage1_graph_state import Stage1GraphState
from dt_builder_backend.interfaces import WorkerRequest


def _to_optional_float(value: Any, fallback: Any) -> float | None:
    target = fallback if value is None else value
    if target is None:
        return None
    try:
        return float(target)
    except (TypeError, ValueError):
        return None


def _to_nonnegative_int(value: Any, fallback: int) -> int:
    target = fallback if value is None else value
    try:
        parsed = int(target)
    except (TypeError, ValueError):
        return fallback
    return max(parsed, 0)


def _to_modules(value: Any, fallback: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(fallback)
    cleaned = [str(item) for item in value if str(item)]
    return cleaned or list(fallback)


def _deterministic_perception(ctx: Dict[str, Any]) -> PerceptionOutput:
    spec = ctx.get("blocksim_spec")
    requirements = ctx.get("requirements", {})
    trace_stats = ctx.get("trace_stats", {})
    baseline_kpis = ctx.get("baseline_kpis", {})
    perception = PerceptionOutput(
        model=str(getattr(spec, "model", "unknown")),
        chain_profile=ctx.get("chain_profile", requirements.get("chain_profile")),
        trace_block_count=int(trace_stats.get("block_count", 0) or 0),
        avg_block_time=trace_stats.get("avg_block_time"),
        baseline_tps=baseline_kpis.get("tps"),
        requested_modules=[
            str(item) for item in requirements.get("enabled_modules", []) if str(item)
        ],
    )
    perception.validate()
    return perception


def _worker_perception(
    state: Stage1GraphState, base_perception: PerceptionOutput
) -> PerceptionOutput | None:
    if not state.use_llm or state.worker_client is None:
        return None

    ctx = state.context
    worker_name = str(ctx.get("stage1_worker") or default_worker_name())
    payload = {
        "task": "Enrich Stage-1 perception context.",
        "response_rules": [
            "Return JSON only.",
            "Do not include markdown fences or prose.",
            "Use the same keys as the provided perception object.",
        ],
        "context": {
            "blocksim_spec": getattr(ctx.get("blocksim_spec"), "to_dict", lambda: {})(),
            "requirements": dict(ctx.get("requirements", {}) or {}),
            "trace_stats": dict(ctx.get("trace_stats", {}) or {}),
            "baseline_kpis": dict(ctx.get("baseline_kpis", {}) or {}),
            "perception": base_perception.to_dict(),
        },
    }
    response = state.worker_client.invoke(
        WorkerRequest(
            worker=worker_name,
            prompt=json.dumps(payload, indent=2, sort_keys=True),
            task_id="stage1-perception",
            cwd=str(resolve_workspace_root(ctx)),
            bundle_paths=tuple(
                default_skill_sources(resolve_workspace_root(ctx)) or []
            ),
            task_kind="perception_enrichment",
            metadata={"role": "stage1_perception"},
        )
    )
    parsed = extract_json(response.text)
    if not parsed:
        raise ValueError("worker response did not contain valid perception JSON")
    enriched = PerceptionOutput(
        model=str(parsed.get("model") or base_perception.model),
        chain_profile=(
            str(parsed.get("chain_profile"))
            if parsed.get("chain_profile") is not None
            else base_perception.chain_profile
        ),
        trace_block_count=_to_nonnegative_int(
            parsed.get("trace_block_count"),
            base_perception.trace_block_count,
        ),
        avg_block_time=_to_optional_float(
            parsed.get("avg_block_time"),
            base_perception.avg_block_time,
        ),
        baseline_tps=_to_optional_float(
            parsed.get("baseline_tps"),
            base_perception.baseline_tps,
        ),
        requested_modules=_to_modules(
            parsed.get("requested_modules"),
            list(base_perception.requested_modules),
        ),
    )
    enriched.validate()
    return enriched


def perception_node(state: Stage1GraphState) -> Stage1GraphState:
    """Compute perception context with optional worker enrichment."""
    base = _deterministic_perception(state.context)
    state.perceptions = base.to_dict()
    backend = "deterministic"
    decision = "ACCEPTED"
    fallback_reason = ""

    try:
        enriched = _worker_perception(state, base)
        if enriched is not None:
            state.perceptions = enriched.to_dict()
            backend = "worker"
    except Exception as exc:
        backend = "deterministic"
        fallback_reason = str(exc)
        state.warnings.append(f"Stage-1 perception fallback: {exc}")
        if state.strict_mode and state.use_llm and state.worker_client is not None:
            raise RuntimeError(f"Stage-1 worker perception failed: {exc}") from exc

    journal_entry: Dict[str, Any] = {
        "node": "perception",
        "backend": backend,
        "decision": decision,
        "fallback_reason": fallback_reason,
        "parsed_output_summary": {
            "model": state.perceptions.get("model"),
            "trace_block_count": state.perceptions.get("trace_block_count"),
            "requested_modules_count": len(
                state.perceptions.get("requested_modules", [])
            ),
        },
    }
    append_journal(state, journal_entry)
    return state


__all__ = ["perception_node"]
