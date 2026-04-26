"""Minimal JSON-RPC client for `codex app-server`."""

from __future__ import annotations

from collections import OrderedDict, deque
from concurrent.futures import Future, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import threading
import tomllib
from typing import Any, Literal, Mapping, Sequence

from jsonschema import Draft202012Validator

from dt_builder_backend._paths import app_bundle_layout

from .contracts import PromptPack, StructuredTurnResult
from .skills import SkillDefinition, SkillRegistry

_BASE_ENV_ALLOWLIST = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "ProgramFiles",
    "ProgramFiles(x86)",
    "ProgramW6432",
)
_AUTH_ENV_ALLOWLIST = (
    "CODEX_API_KEY",
    "DT_ENGINE_CODEX_API_KEY",
)
_WORKER_CONFIG_ENV_ALLOWLIST = (
    "OPENAI_BASE_URL",
    "OPENAI_ORG_ID",
    "OPENAI_ORGANIZATION",
)
_CODEX_AUTH_ARTIFACTS = (
    "auth.json",
    "cap_sid",
)
_ISOLATED_MODEL_INSTRUCTIONS = """Use the provided developer instructions and the current user prompt as the primary guidance.
Do not inspect repository files, project memory, MCP tools, or apps unless explicitly required by the prompt.
Keep responses concise and schema-faithful.
"""
_INVALID_JSON_SAMPLE_LIMIT = 20
_INVALID_JSON_STARTUP_FAILURE_THRESHOLD = 5
_DEFAULT_REQUIRED_MIN_CODEX_VERSION = "0.47.0"
_DEFAULT_APP_SERVER_MODEL = "gpt-5.4"
_DEFAULT_APP_SERVER_REASONING_EFFORT = "medium"
_SKIP_VERSION_CHECK_ENV = "DT_SKIP_CODEX_VERSION_CHECK"
_RUNTIME_CONFIG_ENV_OVERRIDES = {
    "model_reasoning_effort": (
        "DT_ENGINE_CODEX_EFFORT",
        "DT_ENGINE_CODEX_REASONING_EFFORT",
    ),
}
_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppServerConfig:
    executable: str = "codex"
    model: str = _DEFAULT_APP_SERVER_MODEL
    reasoning_effort: str = _DEFAULT_APP_SERVER_REASONING_EFFORT
    approval_policy: str = "never"
    sandbox_mode: str = "workspace-write"
    personality: str = "pragmatic"
    runtime_root: str | None = None
    extra_env: Mapping[str, str] = field(default_factory=dict)
    cwd: str | None = None
    auth_mode: Literal["chatgpt", "api_key", "auto"] = "chatgpt"


class AppServerError(RuntimeError):
    pass


class CodexAppServerClient:
    def __init__(self, config: AppServerConfig | None = None) -> None:
        self.config = config or AppServerConfig()
        self._request_lock = threading.Lock()
        self._reset_session_state()

    def _reset_session_state(self) -> None:
        self._request_counter = 0
        self._pending_lock = threading.RLock()
        self._pending: dict[int, Future[dict[str, Any]]] = {}
        self._notifications: "queue.Queue[dict[str, Any]]" = queue.Queue()
        self._stderr_lines: list[str] = []
        self._invalid_json_count = 0
        self._invalid_json_samples: deque[str] = deque(
            maxlen=_INVALID_JSON_SAMPLE_LIMIT
        )
        self._startup_invalid_json_failure: AppServerError | None = None
        self._process: subprocess.Popen[str] | None = None
        self._stdout_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self._initialized = False

    def __enter__(self) -> "CodexAppServerClient":
        self.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _source_codex_home(self) -> Path:
        return Path.home() / ".codex"

    def _isolated_codex_home(self) -> Path:
        target = self._runtime_dir() / "codex-home"
        target.mkdir(parents=True, exist_ok=True)
        if self.config.auth_mode in {"chatgpt", "auto"}:
            source_home = self._source_codex_home()
            for artifact_name in _CODEX_AUTH_ARTIFACTS:
                source = source_home / artifact_name
                if source.is_file():
                    shutil.copy2(source, target / artifact_name)
        instructions_path = target / "builder_instructions.md"
        instructions_path.write_text(
            _ISOLATED_MODEL_INSTRUCTIONS,
            encoding="utf-8",
        )
        config_path = target / "config.toml"
        config_path.write_text(
            self._render_toml(self._runtime_config_payload(instructions_path)),
            encoding="utf-8",
        )
        return target

    def _runtime_config_payload(self, instructions_path: Path) -> dict[str, Any]:
        payload = self._shipped_codex_config_payload()
        payload["model"] = self._resolved_model()
        payload["model_reasoning_effort"] = self._resolved_reasoning_effort()
        payload["project_doc_max_bytes"] = 0
        payload["web_search"] = "disabled"
        payload["model_instructions_file"] = instructions_path.as_posix()
        features = payload.get("features")
        if not isinstance(features, Mapping):
            features = {}
        forced_features = dict(features)
        forced_features["apps"] = False
        forced_features["multi_agent"] = False
        forced_features["codex_hooks"] = False
        payload["features"] = forced_features
        return payload

    def _shipped_codex_config_payload(self) -> dict[str, Any]:
        config_path = self._shipped_codex_config_path()
        payload = tomllib.loads(config_path.read_text(encoding="utf-8"))
        return dict(payload)

    def _runtime_config_env_override(self, *env_names: str) -> str | None:
        configured_env = {
            str(key): str(value) for key, value in dict(self.config.extra_env).items()
        }
        for env_name in env_names:
            value = str(configured_env.get(env_name, os.getenv(env_name, ""))).strip()
            if value:
                return value
        return None

    @staticmethod
    def _normalized_config_text(value: object) -> str | None:
        text = str(value).strip() if value is not None else ""
        return text or None

    def _resolve_runtime_config_value(
        self,
        *,
        field_name: str,
        runtime_value: object,
        fallback: str,
    ) -> str:
        runtime_text = self._normalized_config_text(runtime_value)
        if runtime_text and runtime_text != str(fallback):
            return runtime_text
        env_text = self._runtime_config_env_override(
            *_RUNTIME_CONFIG_ENV_OVERRIDES.get(field_name, ())
        )
        if env_text:
            return env_text
        shipped_text = self._normalized_config_text(
            self._shipped_codex_config_payload().get(field_name)
        )
        if shipped_text:
            return shipped_text
        if runtime_text:
            return runtime_text
        return str(fallback)

    def _resolved_model(self) -> str:
        return self._resolve_runtime_config_value(
            field_name="model",
            runtime_value=self.config.model,
            fallback=_DEFAULT_APP_SERVER_MODEL,
        )

    def _resolved_reasoning_effort(self) -> str:
        return self._resolve_runtime_config_value(
            field_name="model_reasoning_effort",
            runtime_value=self.config.reasoning_effort,
            fallback=_DEFAULT_APP_SERVER_REASONING_EFFORT,
        )

    @classmethod
    def _render_toml(cls, payload: Mapping[str, Any]) -> str:
        lines: list[str] = []
        cls._append_toml_section(lines, payload, ())
        while lines and not lines[-1]:
            lines.pop()
        return "\n".join(lines) + "\n"

    @classmethod
    def _append_toml_section(
        cls,
        lines: list[str],
        payload: Mapping[str, Any],
        section: tuple[str, ...],
    ) -> None:
        if section:
            lines.append(f"[{'.'.join(section)}]")
        tables: list[tuple[str, Mapping[str, Any]]] = []
        for key, value in payload.items():
            if isinstance(value, Mapping):
                tables.append((str(key), dict(value)))
                continue
            lines.append(f"{key} = {cls._toml_value(value)}")
        if section and tables:
            lines.append("")
        for index, (key, table_payload) in enumerate(tables):
            cls._append_toml_section(lines, table_payload, (*section, key))
            if index != len(tables) - 1:
                lines.append("")

    @classmethod
    def _toml_value(cls, value: object) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str):
            return json.dumps(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)
        if isinstance(value, Sequence) and not isinstance(
            value, (str, bytes, bytearray)
        ):
            return "[" + ", ".join(cls._toml_value(item) for item in value) + "]"
        raise TypeError(f"unsupported_toml_value:{type(value).__name__}")

    def _env(self) -> dict[str, str]:
        env: dict[str, str] = {}
        allowed_keys = list(_BASE_ENV_ALLOWLIST)
        if self.config.auth_mode in {"api_key", "auto"}:
            allowed_keys.extend(_AUTH_ENV_ALLOWLIST)
        allowed_keys.extend(_WORKER_CONFIG_ENV_ALLOWLIST)
        for key in allowed_keys:
            value = os.getenv(key)
            if value:
                env[key] = value
        env.update(
            {str(key): str(value) for key, value in dict(self.config.extra_env).items()}
        )
        if "CODEX_HOME" not in env:
            env["CODEX_HOME"] = str(self._isolated_codex_home())
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def _resolved_executable(self) -> str:
        raw = str(self.config.executable).strip()
        if not raw:
            raise AppServerError("codex_executable_missing")
        if Path(raw).is_file():
            return str(Path(raw).resolve())
        if os.name == "nt":
            for candidate in ("codex.cmd", "codex.exe", "codex"):
                resolved = shutil.which(candidate)
                if resolved:
                    return str(Path(resolved).resolve())
        resolved = shutil.which(raw)
        if resolved:
            return str(Path(resolved).resolve())
        raise AppServerError("codex_executable_not_found")

    def _runtime_dir(self) -> Path:
        root = Path(
            self.config.runtime_root
            or (Path.cwd() / "projects" / "dt_builder_research" / ".runtime")
        ).resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _shipped_codex_config_path(self) -> Path:
        return app_bundle_layout(__file__)["codex"] / "config.toml"

    def _required_min_version(self) -> str:
        payload = self._shipped_codex_config_payload()
        value = str(
            dict(payload).get(
                "required_min_version", _DEFAULT_REQUIRED_MIN_CODEX_VERSION
            )
        ).strip()
        return value or _DEFAULT_REQUIRED_MIN_CODEX_VERSION

    @staticmethod
    def _parse_codex_version(raw_output: str) -> str:
        match = _VERSION_RE.search(str(raw_output))
        if match is None:
            raise AppServerError("codex_version_parse_failed")
        return ".".join(match.groups())

    @staticmethod
    def _version_meets_min(version: str, minimum: str) -> bool:
        actual_tuple = tuple(int(part) for part in version.split("."))
        minimum_tuple = tuple(int(part) for part in minimum.split("."))
        return actual_tuple >= minimum_tuple

    def _should_skip_version_check(self) -> bool:
        raw = str(
            dict(self.config.extra_env).get(
                _SKIP_VERSION_CHECK_ENV, os.getenv(_SKIP_VERSION_CHECK_ENV, "")
            )
        ).strip()
        return raw.lower() in {"1", "true", "yes", "on"}

    def _verify_codex_version(self) -> None:
        if self._should_skip_version_check():
            return
        minimum = self._required_min_version()
        result = subprocess.run(
            [self._resolved_executable(), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode != 0:
            detail = str(result.stderr or result.stdout or result.returncode).strip()
            raise AppServerError(f"codex_version_check_failed:{detail}")
        actual = self._parse_codex_version(result.stdout)
        if not self._version_meets_min(actual, minimum):
            raise AppServerError(f"codex_version_below_minimum:{actual}<{minimum}")

    def start(self) -> None:
        if self._process is not None:
            return
        self._reset_session_state()
        self._runtime_dir().mkdir(parents=True, exist_ok=True)
        self._verify_codex_version()
        self._process = subprocess.Popen(
            [self._resolved_executable(), "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(Path(self.config.cwd or Path.cwd()).resolve()),
            env=self._env(),
            bufsize=1,
        )
        if (
            self._process.stdin is None
            or self._process.stdout is None
            or self._process.stderr is None
        ):
            raise AppServerError("codex_app_server_stdio_unavailable")
        self._stdout_thread = threading.Thread(target=self._stdout_loop, daemon=True)
        self._stderr_thread = threading.Thread(target=self._stderr_loop, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()
        self._initialize()

    def close(self) -> None:
        process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        self._reset_session_state()

    def _stdout_loop(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        for raw_line in self._process.stdout:
            line = raw_line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                self._record_invalid_json(line)
                continue
            if "id" in message and ("result" in message or "error" in message):
                with self._pending_lock:
                    pending_future = self._pending.get(int(message["id"]))
                if pending_future is not None:
                    if not pending_future.done():
                        pending_future.set_result(message)
                    else:
                        self._notifications.put(message)
                else:
                    self._notifications.put(message)
                continue
            self._notifications.put(message)

    def _record_invalid_json(self, line: str) -> None:
        self._invalid_json_count += 1
        self._invalid_json_samples.append(line)
        _LOGGER.warning(
            "codex app-server emitted invalid JSON line #%s; retaining %s recent samples",
            self._invalid_json_count,
            min(self._invalid_json_count, _INVALID_JSON_SAMPLE_LIMIT),
        )
        if (
            not self._initialized
            and self._startup_invalid_json_failure is None
            and self._invalid_json_count >= _INVALID_JSON_STARTUP_FAILURE_THRESHOLD
        ):
            self._startup_invalid_json_failure = AppServerError(
                "codex_app_server_startup_invalid_json_threshold_exceeded"
            )
            _LOGGER.error(
                "codex app-server exceeded malformed JSON startup threshold (%s)",
                _INVALID_JSON_STARTUP_FAILURE_THRESHOLD,
            )
            with self._pending_lock:
                for pending_future in self._pending.values():
                    if not pending_future.done():
                        pending_future.set_exception(self._startup_invalid_json_failure)

    @property
    def invalid_json_diagnostics(self) -> dict[str, Any]:
        recent_lines = list(self._invalid_json_samples)
        return {
            "count": self._invalid_json_count,
            "recent_lines": recent_lines,
            "sample_limit": _INVALID_JSON_SAMPLE_LIMIT,
            "truncated": self._invalid_json_count > len(recent_lines),
            "startup_failure_threshold": _INVALID_JSON_STARTUP_FAILURE_THRESHOLD,
            "startup_failure_triggered": self._startup_invalid_json_failure is not None,
        }

    def _stderr_loop(self) -> None:
        assert self._process is not None and self._process.stderr is not None
        for raw_line in self._process.stderr:
            line = raw_line.rstrip()
            if line:
                self._stderr_lines.append(line)

    def _next_id(self) -> int:
        with self._request_lock:
            self._request_counter += 1
            return self._request_counter

    def _send(self, message: Mapping[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            raise AppServerError("codex_app_server_not_started")
        self._process.stdin.write(
            json.dumps(dict(message), separators=(",", ":")) + "\n"
        )
        self._process.stdin.flush()

    def _request(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        timeout_seconds: int = 60,
    ) -> dict[str, Any]:
        if not self._initialized and self._startup_invalid_json_failure is not None:
            raise self._startup_invalid_json_failure
        request_id = self._next_id()
        response_future: Future[dict[str, Any]] = Future()
        with self._pending_lock:
            self._pending[request_id] = response_future
        self._send(
            {"method": str(method), "id": request_id, "params": dict(params or {})}
        )
        try:
            message = response_future.result(timeout=timeout_seconds)
        except FutureTimeoutError as exc:
            raise AppServerError(f"codex_app_server_timeout:{method}") from exc
        finally:
            with self._pending_lock:
                self._pending.pop(request_id, None)
        if "error" in message:
            error = dict(message.get("error", {}) or {})
            raise AppServerError(f"{method}: {error.get('message', 'unknown_error')}")
        return dict(message.get("result", {}) or {})

    def _initialize(self) -> None:
        if self._initialized:
            return
        self._request(
            "initialize",
            {
                "clientInfo": {
                    "name": "dt_builder_research",
                    "title": "DT Builder Research",
                    "version": "0.2.0",
                },
                "capabilities": {
                    "experimentalApi": True,
                },
            },
        )
        self._send({"method": "initialized", "params": {}})
        self._initialized = True

    @staticmethod
    def _server_request_response(
        message: Mapping[str, Any],
    ) -> Mapping[str, Any] | None:
        method = str(message.get("method", "") or "")
        params = dict(message.get("params", {}) or {})
        if method == "mcpServer/elicitation/request":
            return {"action": "decline"}
        if method in {
            "item/commandExecution/requestApproval",
            "item/fileChange/requestApproval",
        }:
            return {"decision": "decline"}
        if method == "item/permissions/requestApproval":
            return {"permissions": {}, "scope": "turn"}
        if method in {"execCommandApproval", "applyPatchApproval"}:
            return {"decision": "denied"}
        if method == "item/tool/requestUserInput":
            answers = {
                str(question.get("id", "")).strip(): {"answers": []}
                for question in list(params.get("questions", []) or [])
                if str(dict(question).get("id", "")).strip()
            }
            return {"answers": answers}
        return None

    def _handle_server_request(self, message: Mapping[str, Any]) -> None:
        method = str(message.get("method", "") or "")
        request_id = message.get("id")
        if request_id is None:
            return
        response = self._server_request_response(message)
        if response is None:
            raise AppServerError(f"unsupported_server_request:{method}")
        self._send({"id": request_id, "result": dict(response)})

    def list_skills(
        self,
        *,
        cwd: str,
        extra_user_roots: Sequence[str] = (),
        force_reload: bool = True,
    ) -> list[dict[str, Any]]:
        self.start()
        params: dict[str, Any] = {
            "cwds": [str(Path(cwd).resolve())],
            "forceReload": bool(force_reload),
        }
        if extra_user_roots:
            params["perCwdExtraUserRoots"] = [
                {
                    "cwd": str(Path(cwd).resolve()),
                    "extraUserRoots": [
                        str(Path(path).resolve()) for path in extra_user_roots
                    ],
                }
            ]
        result = self._request("skills/list", params)
        return list(result.get("data", []) or [])

    def read_account(self, *, refresh_token: bool = False) -> dict[str, Any]:
        self.start()
        return self._request(
            "account/read",
            {"refreshToken": bool(refresh_token)},
        )

    def read_rate_limits(self) -> dict[str, Any]:
        self.start()
        return self._request("account/rateLimits/read")

    def start_thread(
        self,
        *,
        cwd: str,
        developer_instructions: str,
    ) -> str:
        self.start()
        result = self._request(
            "thread/start",
            {
                "approvalPolicy": self.config.approval_policy,
                "cwd": str(Path(cwd).resolve()),
                "developerInstructions": str(developer_instructions),
                "ephemeral": False,
                "model": self._resolved_model(),
                "personality": self.config.personality,
                "sandbox": self.config.sandbox_mode,
            },
        )
        thread = dict(result.get("thread", {}) or {})
        thread_id = str(thread.get("id", "")).strip()
        if not thread_id:
            raise AppServerError("thread/start_missing_thread_id")
        return thread_id

    def read_thread(self, *, thread_id: str) -> dict[str, Any]:
        result = self._request(
            "thread/read",
            {"threadId": str(thread_id), "includeTurns": True},
        )
        return dict(result.get("thread", {}) or {})

    def _run_structured_turn(
        self,
        *,
        thread_id: str,
        stage: str,
        input_items: Sequence[Mapping[str, Any]],
        output_schema: Mapping[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
    ) -> StructuredTurnResult:
        self.start()
        turn_response = self._request(
            "turn/start",
            {
                "threadId": str(thread_id),
                "input": [dict(item) for item in input_items],
                "cwd": str(Path(cwd).resolve()),
                "effort": self._resolved_reasoning_effort(),
                "model": self._resolved_model(),
                "outputSchema": dict(output_schema),
                "personality": self.config.personality,
                "sandboxPolicy": {
                    "type": "workspaceWrite",
                    "writableRoots": [str(Path(cwd).resolve())],
                    "networkAccess": False,
                },
                "summary": "concise",
            },
            timeout_seconds=60,
        )
        turn = dict(turn_response.get("turn", {}) or {})
        turn_id = str(turn.get("id", "")).strip()
        if not turn_id:
            raise AppServerError("turn/start_missing_turn_id")

        notifications: list[dict[str, Any]] = []
        agent_deltas: "OrderedDict[str, str]" = OrderedDict()
        completed_turn: dict[str, Any] | None = None
        try:
            while completed_turn is None:
                message = self._notifications.get(timeout=timeout_seconds)
                notifications.append(message)
                if "id" in message and "method" in message:
                    self._handle_server_request(message)
                    continue
                method = str(message.get("method", ""))
                params = dict(message.get("params", {}) or {})
                if method == "item/agentMessage/delta":
                    if str(params.get("threadId", "")) == str(thread_id) and str(
                        params.get("turnId", "")
                    ) == str(turn_id):
                        item_id = str(params.get("itemId", "agent_message"))
                        agent_deltas[item_id] = agent_deltas.get(item_id, "") + str(
                            params.get("delta", "")
                        )
                elif method == "turn/completed":
                    candidate_turn = dict(params.get("turn", {}) or {})
                    if str(params.get("threadId", "")) == str(thread_id) and str(
                        candidate_turn.get("id", "")
                    ) == str(turn_id):
                        completed_turn = candidate_turn
        except queue.Empty as exc:
            raise AppServerError(f"turn/completed_timeout:{stage}") from exc

        status = str((completed_turn or {}).get("status", "failed") or "failed")
        if status != "completed":
            error = dict((completed_turn or {}).get("error", {}) or {})
            raise AppServerError(f"turn_failed:{stage}:{error.get('message', status)}")

        thread_snapshot = self.read_thread(thread_id=thread_id)
        final_text = self._extract_final_text(
            thread_snapshot=thread_snapshot,
            turn_id=turn_id,
            deltas=agent_deltas,
        )
        payload = self._extract_json(final_text)
        errors = sorted(
            Draft202012Validator(dict(output_schema)).iter_errors(payload),
            key=lambda item: list(item.path),
        )
        if errors:
            joined = " | ".join(
                f"{'.'.join(str(part) for part in error.absolute_path) or '$'}:{error.message}"
                for error in errors
            )
            raise AppServerError(f"structured_output_schema_validation_failed:{joined}")
        return StructuredTurnResult(
            thread_id=str(thread_id),
            turn_id=turn_id,
            stage=stage,
            status=status,
            final_text=final_text,
            payload=payload,
            notification_methods=tuple(
                str(item.get("method", "")) for item in notifications
            ),
            raw_notifications=tuple(dict(item) for item in notifications),
            thread_snapshot=dict(thread_snapshot),
            stderr_lines=tuple(self._stderr_lines),
        )

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        raw = str(text).strip()
        if not raw:
            raise AppServerError("empty_final_text")
        candidates = [raw]
        if raw.startswith("```"):
            stripped = raw.strip("`")
            if "\n" in stripped:
                candidates.append(stripped.split("\n", 1)[1])
        left = raw.find("{")
        right = raw.rfind("}")
        if left != -1 and right != -1 and right > left:
            candidates.append(raw[left : right + 1])
        errors: list[str] = []
        for candidate in candidates:
            candidate = candidate.strip()
            if not candidate:
                continue
            try:
                payload = json.loads(candidate)
            except json.JSONDecodeError as exc:
                errors.append(exc.msg)
                continue
            if isinstance(payload, Mapping):
                return dict(payload)
        raise AppServerError("structured_output_not_valid_json:" + " | ".join(errors))

    @staticmethod
    def _extract_final_text(
        *,
        thread_snapshot: Mapping[str, Any],
        turn_id: str,
        deltas: Mapping[str, str],
    ) -> str:
        for turn in thread_snapshot.get("turns", []) or []:
            if str(dict(turn).get("id", "")) != str(turn_id):
                continue
            items = list(dict(turn).get("items", []) or [])
            final_messages = [
                dict(item)
                for item in items
                if dict(item).get("type") == "agentMessage"
                and dict(item).get("phase") == "final_answer"
            ]
            if final_messages:
                return str(final_messages[-1].get("text", "")).strip()
            agent_messages = [
                dict(item) for item in items if dict(item).get("type") == "agentMessage"
            ]
            if agent_messages:
                return str(agent_messages[-1].get("text", "")).strip()
        if deltas:
            return "".join(deltas.values()).strip()
        return ""

    def run_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_pack: PromptPack,
        skills: Sequence[SkillDefinition],
        cwd: str,
        timeout_seconds: int = 900,
    ) -> StructuredTurnResult:
        input_items: list[dict[str, Any]] = [
            {"type": "text", "text": prompt_pack.prompt_text},
            *SkillRegistry.as_input_items(skills),
        ]
        return self._run_structured_turn(
            thread_id=thread_id,
            stage=prompt_pack.stage,
            input_items=input_items,
            output_schema=prompt_pack.schema,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
        )

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: Mapping[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ) -> StructuredTurnResult:
        return self._run_structured_turn(
            thread_id=thread_id,
            stage=stage,
            input_items=[{"type": "text", "text": str(prompt_text)}],
            output_schema=output_schema,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
        )


class CodexAppServerAgent:
    def __init__(self, config: AppServerConfig | None = None) -> None:
        self.client = CodexAppServerClient(config)

    def __enter__(self) -> "CodexAppServerAgent":
        self.client.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.client.close()

    def close(self) -> None:
        self.client.close()

    def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
        return self.client.start_thread(
            cwd=cwd, developer_instructions=developer_instructions
        )

    def list_available_skills(
        self,
        *,
        cwd: str,
        extra_skill_root: str | None = None,
    ) -> list[dict[str, Any]]:
        extra_roots = [extra_skill_root] if extra_skill_root else []
        return self.client.list_skills(cwd=cwd, extra_user_roots=extra_roots)

    def run_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_pack: PromptPack,
        skills: Sequence[SkillDefinition],
        cwd: str,
        timeout_seconds: int = 900,
    ) -> StructuredTurnResult:
        return self.client.run_structured_turn(
            thread_id=thread_id,
            prompt_pack=prompt_pack,
            skills=skills,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
        )

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: Mapping[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ) -> StructuredTurnResult:
        return self.client.run_raw_structured_turn(
            thread_id=thread_id,
            prompt_text=prompt_text,
            output_schema=output_schema,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
            stage=stage,
        )
