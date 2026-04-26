from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from dt_builder_research.prompts import PromptManager


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _fixture_root() -> Path:
    return _repo_root() / "tests" / "fixtures" / "prompt_schemas"


def _read_fixture(name: str) -> object:
    return json.loads((_fixture_root() / name).read_text(encoding="utf-8"))


def test_prompt_schema_snapshot_fixtures_cover_live_prompt_pack_registry() -> None:
    registry = PromptManager.live_prompt_schema_registry()

    assert {path.name for path in _fixture_root().glob("*.json")} == {
        f"{stage}.json" for stage in registry
    }
    for stage, entry in registry.items():
        assert _read_fixture(f"{stage}.json") == entry["schema"]


def test_update_prompt_schemas_script_writes_live_prompt_schema_snapshots(
    tmp_path: Path,
) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(_repo_root() / "scripts" / "update_prompt_schemas.py"),
            "--output-dir",
            str(tmp_path),
        ],
        capture_output=True,
        cwd=str(_repo_root()),
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr

    registry = PromptManager.live_prompt_schema_registry()
    assert {path.name for path in tmp_path.glob("*.json")} == {
        f"{stage}.json" for stage in registry
    }
    for stage, entry in registry.items():
        assert json.loads((tmp_path / f"{stage}.json").read_text(encoding="utf-8")) == (
            entry["schema"]
        )
