"""Canonical prompt-context envelope for methodology experiment harnesses."""

from __future__ import annotations

import json

from .runtime import ProposalRequest

_CONTEXT_MARKER = "METHODOLOGY_RUNTIME_CONTEXT_JSON"


def build_methodology_request_text(
    *, base_request_text: str, request: ProposalRequest
) -> str:
    """Append the canonical Algorithm-2 runtime context to a base request."""
    payload = {
        "iteration_index": int(request.iteration_index),
        "candidate_budget": int(request.candidate_budget),
        "methodology_prompt_history_hash": request.methodology_prompt_history_hash,
        "methodology_prompt_history": dict(request.methodology_prompt_history or {}),
        "methodology_exemplars": dict(request.methodology_exemplars or {}),
    }
    return (
        f"{base_request_text}\n\n"
        "Unified methodology runtime context follows. Consume it when non-empty, "
        "and preserve the methodology_prompt_history_hash in generated metadata/comments "
        "so the runner can acknowledge H_{t-1} consumption.\n"
        f"{_CONTEXT_MARKER}:\n{json.dumps(payload, indent=2, sort_keys=True)}"
    )


__all__ = ["build_methodology_request_text"]
