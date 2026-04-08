"""Internal component-session helper utilities."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from dt_builder_backend.interfaces.contracts import WorkerClient
from dt_builder_backend.orchestration import (
    build_orchestration_rules as _shared_orchestration_rules,
    normalize_orchestration_metadata as _shared_orchestration_metadata,
)


def _orchestration_metadata(
    benchmark_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return _shared_orchestration_metadata(benchmark_metadata)


def _orchestration_rules(benchmark_metadata: Mapping[str, Any] | None) -> list[str]:
    return _shared_orchestration_rules(
        benchmark_metadata,
        task_label="component-authoring task",
        final_artifact="JSON object",
    )


def _orchestration_task_kind(benchmark_metadata: Mapping[str, Any] | None) -> str:
    orchestration = _orchestration_metadata(benchmark_metadata)
    return (
        str(
            orchestration.get(
                "orchestration_session_label", "request_build_orchestration"
            )
        ).strip()
        or "request_build_orchestration"
    )


def _orchestration_session_id(benchmark_metadata: Mapping[str, Any] | None) -> str:
    orchestration = _orchestration_metadata(benchmark_metadata)
    redesign_session_id = str(orchestration.get("redesign_session_id", "")).strip()
    if redesign_session_id:
        return redesign_session_id
    return str(orchestration.get("build_session_id", "")).strip()


def _should_reuse_component_session_for_verifier(
    *,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None,
    resolved_worker_cwd: str,
    verifier_client: WorkerClient,
    verifier_name: str,
    verifier_bundle_paths: Sequence[str],
    verifier_bundle_manifest_path: str | None,
    resolved_verifier_cwd: str,
) -> bool:
    if verifier_client is not worker_client:
        return False
    if str(verifier_name or "").strip() != str(worker_name or "").strip():
        return False
    if resolved_worker_cwd != resolved_verifier_cwd:
        return False
    if tuple(str(item) for item in bundle_paths) != tuple(
        str(item) for item in verifier_bundle_paths
    ):
        return False
    return (
        str(bundle_manifest_path or "").strip()
        == str(verifier_bundle_manifest_path or "").strip()
    )
