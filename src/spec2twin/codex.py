"""Read-only Codex CLI process adapter with explicit accounting."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CodexConfig:
    model: str
    reasoning_effort: str
    profile: str | None
    timeout_seconds: float

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model:
            raise ValueError("model must be a non-empty string")
        if not isinstance(self.reasoning_effort, str) or not self.reasoning_effort:
            raise ValueError("reasoning_effort must be a non-empty string")
        if self.profile is not None and (
            not isinstance(self.profile, str) or not self.profile
        ):
            raise ValueError("profile must be a non-empty string or null")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not math.isfinite(float(self.timeout_seconds))
            or float(self.timeout_seconds) <= 0.0
        ):
            raise ValueError("timeout_seconds must be finite and positive")


@dataclass(frozen=True, slots=True)
class CodexUsage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class CodexResult:
    output: dict[str, object] | None
    usage: CodexUsage | None
    error: str | None
    seconds: float


def _usage(stdout: str) -> CodexUsage | None:
    usage: CodexUsage | None = None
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
        input_tokens = raw.get("input_tokens")
        output_tokens = raw.get("output_tokens")
        if (
            isinstance(input_tokens, int)
            and not isinstance(input_tokens, bool)
            and input_tokens >= 0
            and isinstance(output_tokens, int)
            and not isinstance(output_tokens, bool)
            and output_tokens >= 0
        ):
            usage = CodexUsage(input_tokens, output_tokens)
        else:
            usage = None
    return usage


def run_codex(
    prompt: str,
    output_schema: Mapping[str, object],
    config: CodexConfig,
    *,
    executable: str,
) -> CodexResult:
    """Make one Codex CLI call without retries, repair, or environment access."""

    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        schema_path = root / "schema.json"
        output_path = root / "output.json"
        schema_path.write_text(json.dumps(output_schema), encoding="utf-8")
        command = [
            executable,
            "exec",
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
        ]
        if config.profile is not None:
            command.extend(("-p", config.profile))
        try:
            completed = subprocess.run(
                command,
                input=prompt,
                text=True,
                capture_output=True,
                cwd=root,
                timeout=float(config.timeout_seconds),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CodexResult(
                output=None,
                usage=None,
                error="codex call timed out",
                seconds=time.perf_counter() - started,
            )
        except OSError as error:
            return CodexResult(
                output=None,
                usage=None,
                error=(
                    "codex could not start: "
                    f"{error.strerror or error.__class__.__name__}"
                ),
                seconds=time.perf_counter() - started,
            )
        seconds = time.perf_counter() - started
        if completed.returncode != 0:
            return CodexResult(
                output=None,
                usage=None,
                error=f"codex exited with exit {completed.returncode}",
                seconds=seconds,
            )
        try:
            usage = _usage(completed.stdout)
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Codex output must be an object")
        except OSError:
            return CodexResult(
                output=None,
                usage=None,
                error="invalid codex output: output file unavailable",
                seconds=seconds,
            )
        except (ValueError, json.JSONDecodeError) as error:
            return CodexResult(
                output=None,
                usage=None,
                error=f"invalid codex output: {error}",
                seconds=seconds,
            )
        return CodexResult(
            output=payload,
            usage=usage,
            error=None,
            seconds=seconds,
        )


__all__ = [
    "CodexConfig",
    "CodexResult",
    "CodexUsage",
    "run_codex",
]
