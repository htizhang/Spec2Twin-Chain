"""Canonical orchestration metadata contract for Codex-first request-native flows."""

from __future__ import annotations

from typing import Any, Mapping

_DEFAULT_SUBAGENT_FOCUS = (
    "dt_component_selection",
    "evaluation_scoring_review",
    "redesign_review",
)
_SCOPE_AGENT_NAMES = {
    "build": ("request_planner", "component_author", "evaluation_reviewer"),
    "redesign": ("redesign_reviewer", "component_author", "evaluation_reviewer"),
}


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _session_scope_for_stage(stage: str) -> str:
    lowered = _normalize_text(stage).lower()
    if "redesign" in lowered:
        return "redesign"
    return "build"


def _session_label_for_scope(scope: str) -> str:
    return (
        "package_redesign_orchestration"
        if scope == "redesign"
        else "request_build_orchestration"
    )


def _recommended_agents_for_scope(scope: str) -> tuple[str, ...]:
    return _SCOPE_AGENT_NAMES.get(
        str(scope or "").strip().lower(), _SCOPE_AGENT_NAMES["build"]
    )


def build_orchestration_metadata(
    *,
    stage: str,
    worker: str,
    verifier_worker: str | None,
    pipeline_surface: str,
    build_session_id: str | None = None,
    redesign_session_id: str | None = None,
) -> dict[str, Any]:
    active_stage = _normalize_text(stage).replace("-", "_")
    session_scope = _session_scope_for_stage(active_stage)
    payload = {
        "pipeline_surface": _normalize_text(pipeline_surface),
        "orchestration_mode": "codex_orchestrator",
        "orchestration_stage": active_stage,
        "orchestration_contract_version": "2.0",
        "orchestration_session_scope": session_scope,
        "orchestration_session_label": _session_label_for_scope(session_scope),
        "allow_subagent_decomposition": True,
        "subagent_focus_areas": list(_DEFAULT_SUBAGENT_FOCUS),
        "recommended_subagents": list(_recommended_agents_for_scope(session_scope)),
        "worker": _normalize_text(worker),
        "verifier_worker": _normalize_text(verifier_worker or worker),
    }
    normalized_build_session = _normalize_text(build_session_id)
    normalized_redesign_session = _normalize_text(redesign_session_id)
    if normalized_build_session:
        payload["build_session_id"] = normalized_build_session
    if normalized_redesign_session:
        payload["redesign_session_id"] = normalized_redesign_session
    return payload


def normalize_orchestration_metadata(
    metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    payload = dict(metadata or {})
    normalized = {
        "pipeline_surface": _normalize_text(payload.get("pipeline_surface")),
        "orchestration_mode": _normalize_text(payload.get("orchestration_mode")),
        "orchestration_stage": _normalize_text(
            payload.get("orchestration_stage")
        ).replace("-", "_"),
        "orchestration_contract_version": _normalize_text(
            payload.get("orchestration_contract_version")
        ),
        "orchestration_session_scope": _normalize_text(
            payload.get("orchestration_session_scope")
        ),
        "orchestration_session_label": _normalize_text(
            payload.get("orchestration_session_label")
        ),
        "allow_subagent_decomposition": bool(
            payload.get("allow_subagent_decomposition", False)
        ),
        "subagent_focus_areas": [
            _normalize_text(item)
            for item in payload.get("subagent_focus_areas", []) or []
            if _normalize_text(item)
        ],
        "recommended_subagents": [
            _normalize_text(item)
            for item in payload.get("recommended_subagents", []) or []
            if _normalize_text(item)
        ],
        "worker": _normalize_text(payload.get("worker")),
        "verifier_worker": _normalize_text(payload.get("verifier_worker")),
        "build_session_id": _normalize_text(payload.get("build_session_id")),
        "redesign_session_id": _normalize_text(payload.get("redesign_session_id")),
    }
    if (
        not normalized["orchestration_session_scope"]
        and normalized["orchestration_stage"]
    ):
        normalized["orchestration_session_scope"] = _session_scope_for_stage(
            normalized["orchestration_stage"]
        )
    if (
        not normalized["orchestration_session_label"]
        and normalized["orchestration_session_scope"]
    ):
        normalized["orchestration_session_label"] = _session_label_for_scope(
            normalized["orchestration_session_scope"]
        )
    return {
        key: value for key, value in normalized.items() if value not in ("", [], False)
    }


def build_orchestration_rules(
    metadata: Mapping[str, Any] | None,
    *,
    task_label: str,
    final_artifact: str = "JSON object",
) -> list[str]:
    orchestration = normalize_orchestration_metadata(metadata)
    if not bool(orchestration.get("allow_subagent_decomposition", False)):
        return []
    session_scope = _normalize_text(orchestration.get("orchestration_session_scope"))
    session_label = _normalize_text(orchestration.get("orchestration_session_label"))
    focus_areas = ", ".join(orchestration.get("subagent_focus_areas", []) or [])
    recommended_subagents = ", ".join(
        orchestration.get("recommended_subagents", []) or []
    )
    scope_phrase = (
        f"{session_scope} orchestration session"
        if session_scope
        else "orchestration session"
    )
    rules = [
        "Treat this as one bounded "
        + scope_phrase
        + (f" ({session_label})" if session_label else "")
        + " and keep drafting plus bounded self-correction inside that same session before returning the final "
        + final_artifact
        + ".",
        "You may internally decompose the "
        + task_label
        + " across bounded subagents before returning the final "
        + final_artifact
        + ".",
        "Return one final "
        + final_artifact
        + " only; do not emit intermediate subagent transcripts.",
    ]
    if focus_areas:
        rules.append(
            "If you decompose internally, keep the subtask split bounded to: "
            + focus_areas
            + "."
        )
    if recommended_subagents:
        rules.append(
            "When internal decomposition helps, prefer these project-scoped Codex agents: "
            + recommended_subagents
            + "."
        )
    return rules


__all__ = [
    "build_orchestration_metadata",
    "build_orchestration_rules",
    "normalize_orchestration_metadata",
]
