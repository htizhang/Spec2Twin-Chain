from __future__ import annotations

import io
import logging
from pathlib import Path
import tomllib

import pytest

from dt_builder_research import app_server as app_server_module
from dt_builder_research.app_server import AppServerConfig, CodexAppServerClient


def _read_toml(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _write_shipped_config(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_extract_final_text_prefers_final_answer_item() -> None:
    thread_snapshot = {
        "turns": [
            {
                "id": "turn_1",
                "items": [
                    {
                        "id": "m1",
                        "type": "agentMessage",
                        "phase": "commentary",
                        "text": "working",
                    },
                    {
                        "id": "m2",
                        "type": "agentMessage",
                        "phase": "final_answer",
                        "text": '{"ok": true}',
                    },
                ],
            }
        ]
    }
    result = CodexAppServerClient._extract_final_text(
        thread_snapshot=thread_snapshot,
        turn_id="turn_1",
        deltas={},
    )
    assert result == '{"ok": true}'


def test_extract_json_accepts_fenced_json() -> None:
    payload = CodexAppServerClient._extract_json('```json\n{"answer": "ok"}\n```')
    assert payload == {"answer": "ok"}


def test_chatgpt_auth_mode_does_not_forward_api_key_env(monkeypatch) -> None:
    monkeypatch.setenv("CODEX_API_KEY", "secret")
    client = CodexAppServerClient(AppServerConfig(auth_mode="chatgpt"))
    env = client._env()
    assert "CODEX_API_KEY" not in env


def test_api_key_auth_mode_forwards_api_key_env(monkeypatch) -> None:
    monkeypatch.setenv("CODEX_API_KEY", "secret")
    client = CodexAppServerClient(AppServerConfig(auth_mode="api_key"))
    env = client._env()
    assert env["CODEX_API_KEY"] == "secret"


def test_env_uses_isolated_codex_home_and_seeds_auth(tmp_path, monkeypatch) -> None:
    source_home = tmp_path / "source_codex_home"
    source_home.mkdir(parents=True, exist_ok=True)
    (source_home / "auth.json").write_text('{"auth":"ok"}', encoding="utf-8")
    shipped_config = _write_shipped_config(
        tmp_path / "shipped_config.toml",
        "\n".join(
            (
                'model = "shipped-model"',
                'model_reasoning_effort = "high"',
                'required_min_version = "0.47.0"',
                'marker = "from_shipped"',
                "",
                "[agents]",
                "max_threads = 6",
                "",
                "[features]",
                "apps = true",
                "multi_agent = true",
                "codex_hooks = true",
            )
        )
        + "\n",
    )

    client = CodexAppServerClient(
        AppServerConfig(auth_mode="chatgpt", runtime_root=str(tmp_path / "runtime"))
    )
    monkeypatch.setattr(client, "_source_codex_home", lambda: source_home)
    monkeypatch.setattr(client, "_shipped_codex_config_path", lambda: shipped_config)

    env = client._env()
    codex_home = Path(env["CODEX_HOME"])

    assert codex_home.is_dir()
    assert (codex_home / "auth.json").read_text(encoding="utf-8") == '{"auth":"ok"}'
    config = _read_toml(codex_home / "config.toml")
    assert config["model"] == "shipped-model"
    assert config["model_reasoning_effort"] == "high"
    assert config["required_min_version"] == "0.47.0"
    assert config["marker"] == "from_shipped"
    assert config["project_doc_max_bytes"] == 0
    assert config["web_search"] == "disabled"
    assert str(config["model_instructions_file"]).endswith("builder_instructions.md")
    assert "\\" not in str(config["model_instructions_file"])
    assert config["agents"] == {"max_threads": 6}
    assert config["features"] == {
        "apps": False,
        "multi_agent": False,
        "codex_hooks": False,
    }
    assert (codex_home / "builder_instructions.md").is_file()


def test_generated_config_uses_env_override_before_shipped_defaults(
    tmp_path, monkeypatch
) -> None:
    shipped_config = _write_shipped_config(
        tmp_path / "shipped_config.toml",
        "\n".join(
            (
                'model = "shipped-model"',
                'model_reasoning_effort = "low"',
                'required_min_version = "0.47.0"',
            )
        )
        + "\n",
    )
    monkeypatch.setenv("DT_ENGINE_CODEX_EFFORT", "high")

    client = CodexAppServerClient(
        AppServerConfig(auth_mode="chatgpt", runtime_root=str(tmp_path / "runtime"))
    )
    monkeypatch.setattr(client, "_shipped_codex_config_path", lambda: shipped_config)

    env = client._env()
    config = _read_toml(Path(env["CODEX_HOME"]) / "config.toml")

    assert config["model"] == "shipped-model"
    assert config["model_reasoning_effort"] == "high"


def test_generated_config_runtime_overrides_win_over_env_and_shipped_values(
    tmp_path, monkeypatch
) -> None:
    shipped_config = _write_shipped_config(
        tmp_path / "shipped_config.toml",
        "\n".join(
            (
                'model = "shipped-model"',
                'model_reasoning_effort = "low"',
                'required_min_version = "0.47.0"',
            )
        )
        + "\n",
    )
    monkeypatch.setenv("DT_ENGINE_CODEX_EFFORT", "medium")

    client = CodexAppServerClient(
        AppServerConfig(
            auth_mode="chatgpt",
            model="runtime-model",
            reasoning_effort="high",
            runtime_root=str(tmp_path / "runtime"),
        )
    )
    monkeypatch.setattr(client, "_shipped_codex_config_path", lambda: shipped_config)

    env = client._env()
    config = _read_toml(Path(env["CODEX_HOME"]) / "config.toml")

    assert config["model"] == "runtime-model"
    assert config["model_reasoning_effort"] == "high"


def test_required_min_version_reads_from_shipped_config(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        'model = "gpt-5.4"\nrequired_min_version = "0.47.0"\n',
        encoding="utf-8",
    )
    client = CodexAppServerClient()
    monkeypatch.setattr(client, "_shipped_codex_config_path", lambda: config_path)
    assert client._required_min_version() == "0.47.0"


def test_verify_codex_version_accepts_supported_version(monkeypatch) -> None:
    client = CodexAppServerClient()
    monkeypatch.setattr(client, "_required_min_version", lambda: "0.47.0")
    monkeypatch.setattr(client, "_resolved_executable", lambda: "codex")
    monkeypatch.setattr(
        app_server_module.subprocess,
        "run",
        lambda *args, **kwargs: type(
            "Result",
            (),
            {"returncode": 0, "stdout": "codex 0.47.3\n", "stderr": ""},
        )(),
    )
    client._verify_codex_version()


def test_verify_codex_version_rejects_older_version(monkeypatch) -> None:
    client = CodexAppServerClient()
    monkeypatch.setattr(client, "_required_min_version", lambda: "0.47.0")
    monkeypatch.setattr(client, "_resolved_executable", lambda: "codex")
    monkeypatch.setattr(
        app_server_module.subprocess,
        "run",
        lambda *args, **kwargs: type(
            "Result",
            (),
            {"returncode": 0, "stdout": "codex 0.46.9\n", "stderr": ""},
        )(),
    )
    with pytest.raises(
        app_server_module.AppServerError, match="codex_version_below_minimum"
    ):
        client._verify_codex_version()


def test_verify_codex_version_skips_with_env_override(monkeypatch) -> None:
    client = CodexAppServerClient()
    monkeypatch.setenv("DT_SKIP_CODEX_VERSION_CHECK", "1")
    monkeypatch.setattr(
        app_server_module.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not run")),
    )
    client._verify_codex_version()


def test_stdout_loop_routes_server_requests_to_notifications() -> None:
    client = CodexAppServerClient()

    class _Process:
        stdout = io.StringIO(
            '{"id":0,"method":"mcpServer/elicitation/request","params":{"serverName":"omx_state","threadId":"thr_1","requestedSchema":{"type":"object","properties":{}},"mode":"form","message":"Allow?"}}\n'
        )

    client._process = _Process()  # type: ignore[assignment]
    client._stdout_loop()

    message = client._notifications.get_nowait()
    assert message["method"] == "mcpServer/elicitation/request"
    assert message["id"] == 0


def test_stdout_loop_records_bounded_invalid_json_diagnostics(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = CodexAppServerClient()
    client._initialized = True
    sample_limit = app_server_module._INVALID_JSON_SAMPLE_LIMIT
    invalid_lines = [f'{{"broken": {index}' for index in range(sample_limit + 3)]

    class _Process:
        stdout = io.StringIO(
            "\n".join(
                [
                    *invalid_lines,
                    '{"id":0,"method":"mcpServer/elicitation/request","params":{"serverName":"omx_state","threadId":"thr_1","requestedSchema":{"type":"object","properties":{}},"mode":"form","message":"Allow?"}}',
                ]
            )
            + "\n"
        )

    client._process = _Process()  # type: ignore[assignment]
    with caplog.at_level(logging.WARNING):
        client._stdout_loop()

    diagnostics = client.invalid_json_diagnostics
    assert diagnostics == {
        "count": len(invalid_lines),
        "recent_lines": invalid_lines[-sample_limit:],
        "sample_limit": sample_limit,
        "truncated": True,
        "startup_failure_threshold": app_server_module._INVALID_JSON_STARTUP_FAILURE_THRESHOLD,
        "startup_failure_triggered": False,
    }
    assert "codex app-server emitted invalid JSON line #1" in caplog.text

    message = client._notifications.get_nowait()
    assert message["method"] == "mcpServer/elicitation/request"
    assert client._notifications.empty()


def test_request_uses_pending_future_and_cleans_up_entry() -> None:
    client = CodexAppServerClient()

    class _Process:
        pass

    client._process = _Process()  # type: ignore[assignment]

    def _send(message: dict[str, object]) -> None:
        request_id = int(message["id"])
        with client._pending_lock:
            pending_future = client._pending[request_id]
        pending_future.set_result({"result": {"ok": True}})

    client._send = _send  # type: ignore[method-assign]

    assert client._request("ping") == {"ok": True}
    with client._pending_lock:
        assert client._pending == {}


def test_request_fails_fast_when_startup_invalid_json_threshold_is_exceeded() -> None:
    client = CodexAppServerClient()

    def _send(_: dict[str, object]) -> None:
        for index in range(app_server_module._INVALID_JSON_STARTUP_FAILURE_THRESHOLD):
            client._record_invalid_json(f'{{"broken": {index}')

    client._send = _send  # type: ignore[method-assign]

    with pytest.raises(
        app_server_module.AppServerError,
        match="codex_app_server_startup_invalid_json_threshold_exceeded",
    ):
        client._request("initialize", timeout_seconds=0.1)

    assert client.invalid_json_diagnostics == {
        "count": app_server_module._INVALID_JSON_STARTUP_FAILURE_THRESHOLD,
        "recent_lines": [
            f'{{"broken": {index}'
            for index in range(
                app_server_module._INVALID_JSON_STARTUP_FAILURE_THRESHOLD
            )
        ],
        "sample_limit": app_server_module._INVALID_JSON_SAMPLE_LIMIT,
        "truncated": False,
        "startup_failure_threshold": app_server_module._INVALID_JSON_STARTUP_FAILURE_THRESHOLD,
        "startup_failure_triggered": True,
    }


def test_handle_server_request_declines_mcp_elicitation() -> None:
    client = CodexAppServerClient()
    sent: list[dict[str, object]] = []
    client._send = lambda message: sent.append(dict(message))  # type: ignore[method-assign]

    client._handle_server_request(
        {
            "id": 0,
            "method": "mcpServer/elicitation/request",
            "params": {
                "serverName": "omx_state",
                "threadId": "thr_1",
                "mode": "form",
                "message": "Allow?",
                "requestedSchema": {"type": "object", "properties": {}},
            },
        }
    )

    assert sent == [{"id": 0, "result": {"action": "decline"}}]


@pytest.mark.parametrize(
    ("method", "expected"),
    (
        ("item/commandExecution/requestApproval", {"decision": "decline"}),
        ("item/fileChange/requestApproval", {"decision": "decline"}),
        ("item/permissions/requestApproval", {"permissions": {}, "scope": "turn"}),
        ("execCommandApproval", {"decision": "denied"}),
        ("applyPatchApproval", {"decision": "denied"}),
    ),
)
def test_server_request_response_declines_known_approval_requests(
    method: str, expected: dict[str, object]
) -> None:
    assert (
        CodexAppServerClient._server_request_response({"method": method, "params": {}})
        == expected
    )


def test_server_request_response_handles_request_user_input() -> None:
    response = CodexAppServerClient._server_request_response(
        {
            "method": "item/tool/requestUserInput",
            "params": {
                "questions": [
                    {"id": "q1", "question": "Pick one"},
                    {"id": "q2", "question": "Pick another"},
                ]
            },
        }
    )
    assert response == {
        "answers": {
            "q1": {"answers": []},
            "q2": {"answers": []},
        }
    }


def test_handle_server_request_raises_for_unknown_request() -> None:
    client = CodexAppServerClient()

    with pytest.raises(Exception, match="unsupported_server_request:item/tool/call"):
        client._handle_server_request(
            {"id": 7, "method": "item/tool/call", "params": {"tool": "dynamic"}}
        )


def test_close_resets_state_and_allows_reinitialize() -> None:
    client = CodexAppServerClient()
    client._initialized = True
    client._pending[1] = object()  # type: ignore[assignment]
    client._notifications.put({"method": "stale"})
    client._stderr_lines.append("stale stderr")

    class _Process:
        def poll(self) -> int:
            return 0

    client._process = _Process()  # type: ignore[assignment]

    calls: list[str] = []
    client._request = (  # type: ignore[method-assign]
        lambda method, params=None, timeout_seconds=60: calls.append(method) or {}
    )
    client._send = lambda message: None  # type: ignore[method-assign]

    client.close()

    assert client._initialized is False
    assert client._pending == {}
    assert client._notifications.empty()
    assert client._stderr_lines == []
    assert client.invalid_json_diagnostics == {
        "count": 0,
        "recent_lines": [],
        "sample_limit": app_server_module._INVALID_JSON_SAMPLE_LIMIT,
        "truncated": False,
        "startup_failure_threshold": app_server_module._INVALID_JSON_STARTUP_FAILURE_THRESHOLD,
        "startup_failure_triggered": False,
    }
    assert client._process is None

    client._process = _Process()  # type: ignore[assignment]
    client._initialize()

    assert calls == ["initialize"]
