from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from dt_builder_backend.app.commands import _worker_runtime as worker_runtime_module
from dt_builder_backend.interfaces import WorkerRequest


def _missing_dt_workers(name: str, *args: object, **kwargs: object) -> object:
    if name == "dt_workers":
        raise ModuleNotFoundError("No module named 'dt_workers'")
    return __import__(name)


def test_create_worker_runtime_falls_back_to_local_codex_when_dt_workers_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        worker_runtime_module.importlib, "import_module", _missing_dt_workers
    )

    runtime = worker_runtime_module.create_worker_runtime(
        "codex", runtime_root=str(tmp_path)
    )

    assert runtime.worker_name == "codex"
    assert Path(runtime.bundle_manifest_path).is_file()
    audit_root = tmp_path / ".dt_worker" / "audits"
    assert audit_root.is_dir()
    assert any(path.name.endswith("-bundle.json") for path in audit_root.iterdir())
    assert any(path.name.endswith("-context.json") for path in audit_root.iterdir())


def test_local_codex_worker_invokes_exec_and_resume_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        worker_runtime_module.importlib, "import_module", _missing_dt_workers
    )
    calls: list[list[str]] = []

    def _fake_run(
        command: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
        env: dict[str, str],
    ) -> SimpleNamespace:
        assert capture_output is True
        assert text is True
        assert timeout == 17
        assert env["CODEX_HOME"] == str(tmp_path.resolve())
        calls.append(list(command))
        output_path = Path(command[command.index("-o") + 1])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if "resume" in command:
            output_path.write_text(
                '{"verdict":"PASS","confidence":0.9,"required_fixes":[],"strengths":["ok"],"metadata":{"build_session_id":"thread_123"}}',
                encoding="utf-8",
            )
            stdout = '{"type":"turn.completed","usage":{"input_tokens":1,"output_tokens":1}}'
        else:
            output_path.write_text('{"ok": true}', encoding="utf-8")
            stdout = "\n".join(
                [
                    '{"type":"thread.started","thread_id":"thread_123"}',
                    '{"type":"turn.completed","usage":{"input_tokens":1,"output_tokens":1}}',
                ]
            )
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(worker_runtime_module.subprocess, "run", _fake_run)
    runtime = worker_runtime_module.create_worker_runtime(
        "codex", runtime_root=str(tmp_path)
    )

    first = runtime.client.invoke(
        WorkerRequest(
            worker="codex",
            prompt="return json",
            task_id="task_1",
            cwd=".",
            timeout_seconds=17,
            bundle_paths=runtime.bundle_paths,
            bundle_manifest_path=runtime.bundle_manifest_path,
            task_kind="component_generation",
            output_schema={
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
            require_session_id_on_success=True,
        )
    )

    second = runtime.client.invoke(
        WorkerRequest(
            worker="codex",
            prompt="return json again",
            task_id="task_2",
            cwd=".",
            timeout_seconds=17,
            session_id="thread_123",
            resume_session=True,
            bundle_paths=runtime.bundle_paths,
            bundle_manifest_path=runtime.bundle_manifest_path,
            task_kind="component_generation",
            output_schema={
                "type": "object",
                "properties": {
                    "verdict": {"type": "string"},
                    "confidence": {"type": ["number", "string"]},
                    "required_fixes": {
                        "type": "array",
                        "items": {"type": ["string", "object"]},
                    },
                    "strengths": {"type": "array", "items": {"type": "string"}},
                    "metadata": {"type": "object"},
                },
                "required": ["verdict", "required_fixes"],
                "additionalProperties": False,
            },
            require_session_id_on_success=True,
        )
    )

    assert first.success is True
    assert first.session_id == "thread_123"
    assert second.success is True
    assert second.session_id == "thread_123"
    assert '"build_session_id":"thread_123"' in second.text
    assert calls[0][:2] == ["codex", "exec"]
    assert "resume" not in calls[0]
    assert calls[1][:3] == ["codex", "exec", "resume"]
    assert "thread_123" in calls[1]


def test_local_codex_worker_uses_fresh_exec_for_benchmark_turns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        worker_runtime_module.importlib, "import_module", _missing_dt_workers
    )
    calls: list[list[str]] = []

    def _fake_run(
        command: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
        env: dict[str, str],
    ) -> SimpleNamespace:
        calls.append(list(command))
        output_path = Path(command[command.index("-o") + 1])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text('{"ok": true}', encoding="utf-8")
        stdout = "\n".join(
            [
                '{"type":"thread.started","thread_id":"fresh_thread"}',
                '{"type":"turn.completed","usage":{"input_tokens":1,"output_tokens":1}}',
            ]
        )
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(worker_runtime_module.subprocess, "run", _fake_run)
    runtime = worker_runtime_module.create_worker_runtime(
        "codex", runtime_root=str(tmp_path)
    )

    response = runtime.client.invoke(
        WorkerRequest(
            worker="codex",
            prompt="return json",
            task_id="task_benchmark",
            cwd=".",
            timeout_seconds=17,
            session_id="persisted_thread",
            resume_session=True,
            bundle_paths=runtime.bundle_paths,
            bundle_manifest_path=runtime.bundle_manifest_path,
            task_kind="component_generation",
            output_schema={
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
            require_session_id_on_success=True,
            metadata={"benchmark_mode": "live_codex_primary"},
        )
    )

    assert response.success is True
    assert response.session_id == "persisted_thread"
    assert calls[0][:2] == ["codex", "exec"]
    assert "resume" not in calls[0]


def test_bundle_paths_from_manifest_are_cwd_insensitive(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)

    manifest = {
        "bundle_paths": {
            "root": "app_bundle",
            "skills": "app_bundle/skills",
            "settings": "app_bundle/settings",
            "policies": "app_bundle/policies",
            "manifests": "app_bundle/manifests",
            "seeds": "app_bundle/seeds",
            "codex": "app_bundle/codex",
        }
    }

    resolved = worker_runtime_module._bundle_paths_from_manifest(manifest)
    layout = worker_runtime_module.app_bundle_layout(worker_runtime_module.__file__)

    assert resolved == tuple(
        str(path.resolve()) for _, path in sorted(layout.items()) if path.exists()
    )
