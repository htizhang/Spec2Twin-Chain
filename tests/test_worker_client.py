from __future__ import annotations

from typing import Any

from dt_builder_backend.interfaces.contracts import WorkerRequest
from dt_builder_research.contracts import StructuredTurnResult
from dt_builder_research.worker_client import AppServerWorkerClient


class _FakeAgent:
    def __init__(self) -> None:
        self.started: list[dict[str, Any]] = []
        self.raw_turns: list[dict[str, Any]] = []

    def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
        self.started.append(
            {"cwd": cwd, "developer_instructions": developer_instructions}
        )
        return "thread_123"

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: dict[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ) -> StructuredTurnResult:
        self.raw_turns.append(
            {
                "thread_id": thread_id,
                "prompt_text": prompt_text,
                "output_schema": output_schema,
                "cwd": cwd,
                "timeout_seconds": timeout_seconds,
                "stage": stage,
            }
        )
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id="turn_1",
            stage=stage,
            status="completed",
            final_text='{"ok": true}',
            payload={"ok": True},
            notification_methods=("turn/completed",),
            stderr_lines=("stderr line",),
        )


def test_app_server_worker_client_starts_thread_and_maps_response() -> None:
    agent = _FakeAgent()
    client = AppServerWorkerClient(
        agent=agent,
        developer_instructions="bounded component worker",
        default_cwd=".",
    )

    response = client.invoke(
        WorkerRequest(
            worker="codex_app_server",
            prompt="author component",
            task_id="task_1",
            cwd=".",
            task_kind="component_generation",
            output_schema={"type": "object"},
        )
    )

    assert response.success is True
    assert response.session_id == "thread_123"
    assert response.metadata["thread_id"] == "thread_123"
    assert response.metadata["turn_id"] == "turn_1"
    assert response.metadata["task_kind"] == "component_generation"
    assert agent.started[0]["developer_instructions"] == "bounded component worker"
    assert agent.raw_turns[0]["stage"] == "component_generation"


def test_app_server_worker_client_makes_optional_fields_nullable_under_app_server_constraints() -> (
    None
):
    request = WorkerRequest(
        worker="codex_app_server",
        prompt="author component",
        task_id="task_schema",
        output_schema={
            "type": "object",
            "properties": {
                "source_code": {"type": "string"},
                "description": {"type": "string"},
            },
            "required": ["source_code"],
        },
    )

    schema = AppServerWorkerClient._schema(request)

    assert schema["required"] == ["source_code", "description"]
    assert set(schema["properties"].keys()) == {"source_code", "description"}
    assert schema["properties"]["description"]["type"] == ["string", "null"]


def test_app_server_worker_client_does_not_reuse_foreign_session_and_reports_failures() -> (
    None
):
    class _FailingAgent(_FakeAgent):
        def run_raw_structured_turn(self, **kwargs: Any) -> StructuredTurnResult:  # type: ignore[override]
            raise RuntimeError("turn_failed")

    agent = _FailingAgent()
    client = AppServerWorkerClient(
        agent=agent,
        developer_instructions="bounded component worker",
        default_cwd=".",
    )

    response = client.invoke(
        WorkerRequest(
            worker="codex_app_server",
            prompt="verify component",
            task_id="task_2",
            cwd=".",
            session_id="existing_thread",
            task_kind="component_verifier",
            output_schema={"type": "object"},
        )
    )

    assert response.success is False
    assert response.session_id == "thread_123"
    assert response.metadata["transport_status"] == "unexpected_error"
    assert "RuntimeError: turn_failed" in response.metadata["traceback"]
    assert response.raw_stderr == "turn_failed"
    assert len(agent.started) == 1
