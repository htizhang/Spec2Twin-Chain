from __future__ import annotations

from dt_builder_research.app_server import AppServerConfig, CodexAppServerClient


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
    assert client._process is None

    client._process = _Process()  # type: ignore[assignment]
    client._initialize()

    assert calls == ["initialize"]
