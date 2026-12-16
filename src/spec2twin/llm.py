"""Codex CLI and Claude Code process adapters with explicit accounting.

Each call runs once in a new empty directory, ignores user configuration, and
has no web search and no shell. There are no retries and no output repair.
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class LlmConfig:
    model: str
    reasoning_effort: str
    timeout_seconds: float

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model:
            raise ValueError("model must be a non-empty string")
        if not isinstance(self.reasoning_effort, str) or not self.reasoning_effort:
            raise ValueError("reasoning_effort must be a non-empty string")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not math.isfinite(float(self.timeout_seconds))
            or float(self.timeout_seconds) <= 0.0
        ):
            raise ValueError("timeout_seconds must be finite and positive")


@dataclass(frozen=True, slots=True)
class Usage:
    """Token totals of one call; input counts cached and uncached prompt tokens."""

    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class LlmResult:
    output: dict[str, object] | None
    usage: Usage | None
    error: str | None
    seconds: float


def _count(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _call(
    name: str,
    command: list[str],
    prompt: str,
    directory: Path,
    timeout_seconds: float,
    read: Callable[[str], tuple[dict[str, object], Usage | None]],
) -> LlmResult:
    """Run one command; `read` turns its standard output into output and usage."""

    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            input=prompt,
            text=True,
            capture_output=True,
            cwd=directory,
            timeout=float(timeout_seconds),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return LlmResult(
            None, None, f"{name} call timed out", time.perf_counter() - started
        )
    except OSError as error:
        reason = error.strerror or error.__class__.__name__
        return LlmResult(
            None,
            None,
            f"{name} could not start: {reason}",
            time.perf_counter() - started,
        )
    seconds = time.perf_counter() - started
    if completed.returncode != 0:
        return LlmResult(
            None, None, f"{name} exited with exit {completed.returncode}", seconds
        )
    try:
        output, usage = read(completed.stdout)
    except OSError:
        return LlmResult(
            None, None, f"invalid {name} output: output file unavailable", seconds
        )
    except ValueError as error:
        return LlmResult(None, None, f"invalid {name} output: {error}", seconds)
    return LlmResult(output, usage, None, seconds)


def _codex_usage(stdout: str) -> Usage | None:
    usage: Usage | None = None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") != "turn.completed":
            continue
        raw = event.get("usage")
        if not isinstance(raw, Mapping):
            usage = None
            continue
        input_tokens = _count(raw.get("input_tokens"))
        output_tokens = _count(raw.get("output_tokens"))
        if input_tokens is None or output_tokens is None:
            usage = None
        else:
            usage = Usage(input_tokens, output_tokens)
    return usage


def run_codex(
    prompt: str,
    output_schema: Mapping[str, object],
    config: LlmConfig,
    *,
    executable: str,
) -> LlmResult:
    """Make one `codex exec` call with a read-only sandbox and no shell tool."""

    with tempfile.TemporaryDirectory() as name:
        directory = Path(name)
        schema_path = directory / "schema.json"
        output_path = directory / "output.json"
        schema_path.write_text(json.dumps(output_schema), encoding="utf-8")
        command = [
            executable,
            "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--output-schema",
            str(schema_path),
            "--json",
            "-o",
            str(output_path),
            "-m",
            config.model,
            "-c",
            f'model_reasoning_effort="{config.reasoning_effort}"',
            "-c",
            'web_search="disabled"',
            "-c",
            "features.shell_tool=false",
        ]

        def read(stdout: str) -> tuple[dict[str, object], Usage | None]:
            usage = _codex_usage(stdout)
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("output must be an object")
            return payload, usage

        return _call("codex", command, prompt, directory, config.timeout_seconds, read)


def _claude_usage(raw: object) -> Usage | None:
    if not isinstance(raw, Mapping):
        return None
    parts = [
        _count(raw.get(key))
        for key in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        )
    ]
    output_tokens = _count(raw.get("output_tokens"))
    if output_tokens is None or any(part is None for part in parts):
        return None
    return Usage(sum(part for part in parts if part is not None), output_tokens)


def run_claude(
    prompt: str,
    output_schema: Mapping[str, object],
    config: LlmConfig,
    *,
    executable: str,
) -> LlmResult:
    """Make one `claude -p` call in bare mode with no tools."""

    command = [
        executable,
        "-p",
        "--bare",
        "--tools",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(output_schema),
        "--model",
        config.model,
        "--effort",
        config.reasoning_effort,
    ]

    def read(stdout: str) -> tuple[dict[str, object], Usage | None]:
        result = json.loads(stdout)
        if not isinstance(result, dict):
            raise ValueError("result must be an object")
        if result.get("is_error") is not False or result.get("subtype") != "success":
            raise ValueError(f"call ended with {result.get('subtype')!r}")
        payload = result.get("structured_output")
        if not isinstance(payload, dict):
            raise ValueError("structured output must be an object")
        return payload, _claude_usage(result.get("usage"))

    with tempfile.TemporaryDirectory() as name:
        return _call(
            "claude", command, prompt, Path(name), config.timeout_seconds, read
        )


__all__ = [
    "LlmConfig",
    "LlmResult",
    "Usage",
    "run_claude",
    "run_codex",
]
