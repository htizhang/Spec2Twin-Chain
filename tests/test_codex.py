from __future__ import annotations

import stat
from pathlib import Path

from spec2twin.codex import CodexConfig, run_codex


def _fake_codex(tmp_path: Path, body: str) -> str:
    executable = tmp_path / "codex"
    executable.write_text(
        f"#!/usr/bin/env python3\nimport json, pathlib, sys, time\n{body}\n",
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    return str(executable)


def _config(timeout: float = 1.0) -> CodexConfig:
    return CodexConfig(
        model="test-model",
        reasoning_effort="high",
        profile="test-profile",
        timeout_seconds=timeout,
    )


def test_codex_adapter_uses_required_flags_and_reads_usage(tmp_path: Path) -> None:
    executable = _fake_codex(
        tmp_path,
        """
args = sys.argv[1:]
required = ["exec", "--sandbox", "read-only", "--skip-git-repo-check",
            "--output-schema", "--json", "-o",
            "-m", "test-model", "-p", "test-profile", "-c",
            'model_reasoning_effort="high"']
if any(item not in args for item in required):
    sys.exit(9)
output = pathlib.Path(args[args.index("-o") + 1])
output.write_text('{"candidates": [{"family": "ok"}]}')
print(json.dumps({"type": "turn.completed",
                  "usage": {"input_tokens": 11, "output_tokens": 7}}))
""",
    )

    result = run_codex(
        "prompt",
        {"type": "object"},
        _config(),
        executable=executable,
    )

    assert result.output == {"candidates": [{"family": "ok"}]}
    assert result.usage is not None
    assert (result.usage.input_tokens, result.usage.output_tokens) == (11, 7)
    assert result.error is None


def test_codex_adapter_records_malformed_output(tmp_path: Path) -> None:
    executable = _fake_codex(
        tmp_path,
        """
args = sys.argv[1:]
pathlib.Path(args[args.index("-o") + 1]).write_text("not json")
print(json.dumps({"type": "turn.completed"}))
""",
    )

    result = run_codex(
        "prompt",
        {"type": "object"},
        _config(),
        executable=executable,
    )

    assert result.output is None
    assert result.usage is None
    assert result.error is not None


def test_codex_adapter_records_nonzero_exit(tmp_path: Path) -> None:
    executable = _fake_codex(tmp_path, 'sys.stderr.write("failed"); sys.exit(4)')

    result = run_codex(
        "prompt",
        {"type": "object"},
        _config(),
        executable=executable,
    )

    assert result.output is None
    assert "exit 4" in str(result.error)


def test_codex_adapter_records_timeout(tmp_path: Path) -> None:
    executable = _fake_codex(tmp_path, "time.sleep(1)")

    result = run_codex(
        "prompt",
        {"type": "object"},
        _config(timeout=0.02),
        executable=executable,
    )

    assert result.output is None
    assert result.error == "codex call timed out"


def test_codex_adapter_records_a_process_start_failure(tmp_path: Path) -> None:
    result = run_codex(
        "prompt",
        {"type": "object"},
        _config(),
        executable=str(tmp_path / "missing"),
    )

    assert result.output is None
    assert str(result.error).startswith("codex could not start:")
