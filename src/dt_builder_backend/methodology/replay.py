"""Deterministic replay worker helpers for methodology harness tests."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Mapping

from dt_builder_backend.interfaces import WorkerRequest, WorkerResponse


class ReplayWorker:
    """WorkerClient-compatible deterministic replay adapter."""

    def __init__(
        self,
        *,
        worker_payload_builder: Callable[[WorkerRequest], Mapping[str, Any]],
        verifier_payload_builder: (
            Callable[[WorkerRequest], Mapping[str, Any]] | None
        ) = None,
        worker_name: str = "methodology_replay",
    ) -> None:
        self._worker_payload_builder = worker_payload_builder
        self._verifier_payload_builder = verifier_payload_builder
        self._worker_name = str(worker_name)

    def invoke(self, request: WorkerRequest) -> WorkerResponse:
        role = str(dict(request.metadata or {}).get("role", "")).strip()
        builder = (
            self._verifier_payload_builder
            if role == "stage0_evaluation_verifier" and self._verifier_payload_builder
            else self._worker_payload_builder
        )
        return WorkerResponse(
            worker=self._worker_name,
            text=json.dumps(dict(builder(request)), sort_keys=True),
            success=True,
            session_id=f"{self._worker_name}-session",
            metadata={"task_kind": request.task_kind, "role": role, "replay": True},
        )


def create_replay_worker_runtime(
    *,
    worker_payload_builder: Callable[[WorkerRequest], Mapping[str, Any]],
    verifier_payload_builder: (
        Callable[[WorkerRequest], Mapping[str, Any]] | None
    ) = None,
    runtime_root: str | Path | None = None,
    worker_name: str = "methodology_replay",
) -> SimpleNamespace:
    root = Path(runtime_root) if runtime_root is not None else Path.cwd()
    return SimpleNamespace(
        worker_name=str(worker_name),
        client=ReplayWorker(
            worker_payload_builder=worker_payload_builder,
            verifier_payload_builder=verifier_payload_builder,
            worker_name=str(worker_name),
        ),
        bundle_paths=(),
        bundle_manifest_path=None,
        runtime_root=str(root),
    )


__all__ = ["ReplayWorker", "create_replay_worker_runtime"]
