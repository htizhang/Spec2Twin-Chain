"""App-server adapter for backend WorkerClient requests."""

from __future__ import annotations

from pathlib import Path
import traceback
from typing import Any, Mapping

from dt_builder_backend.interfaces.contracts import (
    WorkerClient,
    WorkerRequest,
    WorkerResponse,
)

from .app_server import AppServerError


class AppServerWorkerClient(WorkerClient):
    def __init__(
        self,
        *,
        agent: Any,
        developer_instructions: str,
        default_cwd: str | None = None,
    ) -> None:
        self.agent = agent
        self.developer_instructions = str(developer_instructions).strip()
        self.default_cwd = str(Path(default_cwd).resolve()) if default_cwd else None
        self._owned_sessions: set[str] = set()

    def _cwd(self, request: WorkerRequest) -> str:
        raw = str(request.cwd or self.default_cwd or Path.cwd())
        return str(Path(raw).resolve())

    @classmethod
    def _schema(cls, request: WorkerRequest) -> dict[str, Any]:
        if dict(request.output_schema or {}):
            return cls._sanitize_schema(dict(request.output_schema))
        return {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        }

    @classmethod
    def _sanitize_schema(cls, schema: Mapping[str, Any]) -> dict[str, Any]:
        payload = dict(schema)
        schema_type = payload.get("type")
        if schema_type == "object":
            original_required = {
                str(item) for item in list(payload.get("required", []) or [])
            }
            properties = dict(payload.get("properties", {}) or {})
            payload["properties"] = {
                str(key): cls._sanitize_optional_field(
                    (
                        cls._sanitize_schema(dict(value))
                        if isinstance(value, Mapping)
                        else dict(value) if isinstance(value, dict) else value
                    ),
                    required=str(key) in original_required,
                )
                for key, value in properties.items()
            }
            payload["required"] = list(payload["properties"].keys())
            payload["additionalProperties"] = False
        elif schema_type == "array":
            if isinstance(payload.get("items"), Mapping):
                payload["items"] = cls._sanitize_schema(dict(payload["items"]))
            else:
                payload["items"] = {"type": "string"}
        elif isinstance(schema_type, list):
            # Preserve union types but still sanitize nested structures.
            if "object" in schema_type:
                original_required = {
                    str(item) for item in list(payload.get("required", []) or [])
                }
                properties = dict(payload.get("properties", {}) or {})
                payload["properties"] = {
                    str(key): cls._sanitize_optional_field(
                        (
                            cls._sanitize_schema(dict(value))
                            if isinstance(value, Mapping)
                            else dict(value) if isinstance(value, dict) else value
                        ),
                        required=str(key) in original_required,
                    )
                    for key, value in properties.items()
                }
                payload["required"] = list(payload["properties"].keys())
                payload["additionalProperties"] = False
            elif "array" in schema_type:
                if isinstance(payload.get("items"), Mapping):
                    payload["items"] = cls._sanitize_schema(dict(payload["items"]))
                else:
                    payload["items"] = {"type": "string"}
        return payload

    @classmethod
    def _sanitize_optional_field(cls, schema: Any, *, required: bool) -> Any:
        if required or not isinstance(schema, Mapping):
            return schema
        payload = dict(schema)
        schema_type = payload.get("type")
        if isinstance(schema_type, str):
            payload["type"] = [schema_type, "null"]
        elif isinstance(schema_type, list) and "null" not in schema_type:
            payload["type"] = [*schema_type, "null"]
        return payload

    def invoke(self, request: WorkerRequest) -> WorkerResponse:
        cwd = self._cwd(request)
        thread_id = str(request.session_id or "").strip()
        try:
            if not thread_id or thread_id not in self._owned_sessions:
                thread_id = self.agent.start_thread(
                    cwd=cwd,
                    developer_instructions=self.developer_instructions,
                )
                self._owned_sessions.add(thread_id)
            turn = self.agent.run_raw_structured_turn(
                thread_id=thread_id,
                prompt_text=str(request.prompt),
                output_schema=self._schema(request),
                cwd=cwd,
                timeout_seconds=int(request.timeout_seconds),
                stage=str(
                    request.task_kind
                    or request.output_contract_name
                    or request.metadata.get("role", "worker_request")
                ),
            )
            return WorkerResponse(
                worker=str(request.worker),
                text=str(turn.final_text),
                success=True,
                session_id=thread_id,
                raw_stdout=str(turn.final_text),
                raw_stderr="\n".join(turn.stderr_lines),
                metadata={
                    "turn_id": turn.turn_id,
                    "thread_id": thread_id,
                    "notification_methods": list(turn.notification_methods),
                    "task_kind": request.task_kind,
                    "bundle_paths": list(request.bundle_paths),
                    "bundle_manifest_path": request.bundle_manifest_path,
                    "transport_status": "completed",
                },
            )
        except Exception as exc:
            traceback_text = traceback.format_exc()
            return WorkerResponse(
                worker=str(request.worker),
                text="",
                success=False,
                session_id=thread_id or None,
                raw_stderr=str(exc),
                metadata={
                    "task_kind": request.task_kind,
                    "bundle_paths": list(request.bundle_paths),
                    "bundle_manifest_path": request.bundle_manifest_path,
                    "transport_status": (
                        "app_server_error"
                        if isinstance(exc, AppServerError)
                        else "unexpected_error"
                    ),
                    "error": str(exc),
                    "traceback": traceback_text,
                },
            )
