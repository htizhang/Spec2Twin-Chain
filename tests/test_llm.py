from __future__ import annotations

import stat
from pathlib import Path

from spec2twin.llm import LlmConfig, run_claude, run_codex


def _fake(tmp_path: Path, name: str, body: str) -> str:
    executable = tmp_path / name
    executable.write_text(
        f"#!/usr/bin/env python3\nimport json, pathlib, sys, time\n{body}\n",
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    return str(executable)


def _config(timeout: float = 1.0) -> LlmConfig:
    return LlmConfig(
        model="test-model", reasoning_effort="high", timeout_seconds=timeout
    )


def test_codex_adapter_uses_required_flags_and_reads_usage(tmp_path: Path) -> None:
    executable = _fake(
        tmp_path,
        "codex",
        """
args = sys.argv[1:]
required = ["exec", "--ignore-user-config", "--ephemeral", "--sandbox",
            "read-only", "--skip-git-repo-check", "--output-schema", "--json",
            "-o", "-m", "test-model", "-c", 'model_reasoning_effort="high"',
            'web_search="disabled"', "features.shell_tool=false"]
if args[0] != "exec" or any(item not in args for item in required):
    sys.exit(9)
output = pathlib.Path(args[args.index("-o") + 1])
output.write_text('{"candidates": [{"family": "ok"}]}')
print(json.dumps({"type": "turn.completed",
                  "usage": {"input_tokens": 11, "output_tokens": 7}}))
""",
    )

    result = run_codex("prompt", {"type": "object"}, _config(), executable=executable)

    assert result.output == {"candidates": [{"family": "ok"}]}
    assert result.usage is not None
    assert (result.usage.input_tokens, result.usage.output_tokens) == (11, 7)
    assert result.error is None


def test_codex_adapter_records_malformed_output(tmp_path: Path) -> None:
    executable = _fake(
        tmp_path,
        "codex",
        """
args = sys.argv[1:]
pathlib.Path(args[args.index("-o") + 1]).write_text("not json")
print(json.dumps({"type": "turn.completed"}))
""",
    )

    result = run_codex("prompt", {"type": "object"}, _config(), executable=executable)

    assert result.output is None
    assert result.usage is None
    assert str(result.error).startswith("invalid codex output:")


def test_codex_adapter_records_nonzero_exit(tmp_path: Path) -> None:
    executable = _fake(tmp_path, "codex", 'sys.stderr.write("failed"); sys.exit(4)')

    result = run_codex("prompt", {"type": "object"}, _config(), executable=executable)

    assert result.output is None
    assert "exit 4" in str(result.error)


def test_codex_adapter_records_timeout(tmp_path: Path) -> None:
    executable = _fake(tmp_path, "codex", "time.sleep(1)")

    result = run_codex(
        "prompt", {"type": "object"}, _config(timeout=0.02), executable=executable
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


def test_claude_adapter_uses_required_flags_and_sums_input_tokens(
    tmp_path: Path,
) -> None:
    executable = _fake(
        tmp_path,
        "claude",
        """
args = sys.argv[1:]
required = ["-p", "--bare", "--strict-mcp-config", "--no-session-persistence",
            "--output-format", "json", "--model", "test-model",
            "--effort", "high"]
tools = args[args.index("--tools") + 1]
schema = json.loads(args[args.index("--json-schema") + 1])
if any(item not in args for item in required) or tools != "" or schema != {
        "type": "object"} or sys.stdin.read() != "prompt":
    sys.exit(9)
print(json.dumps({
    "type": "result", "subtype": "success", "is_error": False,
    "structured_output": {"candidates": [{"family": "ok"}]},
    "usage": {"input_tokens": 5, "cache_creation_input_tokens": 3,
              "cache_read_input_tokens": 2, "output_tokens": 7}}))
""",
    )

    result = run_claude("prompt", {"type": "object"}, _config(), executable=executable)

    assert result.output == {"candidates": [{"family": "ok"}]}
    assert result.usage is not None
    assert (result.usage.input_tokens, result.usage.output_tokens) == (10, 7)
    assert result.error is None


def test_claude_adapter_records_an_error_result(tmp_path: Path) -> None:
    executable = _fake(
        tmp_path,
        "claude",
        """
print(json.dumps({"type": "result", "subtype": "error_max_structured_output_retries",
                  "is_error": True, "usage": {}}))
""",
    )

    result = run_claude("prompt", {"type": "object"}, _config(), executable=executable)

    assert result.output is None
    assert result.usage is None
    assert result.error == (
        "invalid claude output: call ended with 'error_max_structured_output_retries'"
    )


def test_claude_adapter_records_malformed_output(tmp_path: Path) -> None:
    executable = _fake(tmp_path, "claude", 'print("not json")')

    result = run_claude("prompt", {"type": "object"}, _config(), executable=executable)

    assert result.output is None
    assert str(result.error).startswith("invalid claude output:")
