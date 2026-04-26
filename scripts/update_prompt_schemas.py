#!/usr/bin/env python3
"""Regenerate prompt-schema snapshot fixtures for the live prompt-pack registry."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_src_on_path(repo_root: Path) -> None:
    src_root = repo_root / "src"
    text = str(src_root)
    if text not in sys.path:
        sys.path.insert(0, text)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Write prompt-schema snapshot fixtures for the live prompt packs.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Destination directory for prompt-schema fixtures.",
    )
    return parser.parse_args()


def write_prompt_schema_snapshots(output_dir: Path) -> tuple[list[Path], list[Path]]:
    from dt_builder_research.prompts import PromptManager

    registry = PromptManager.live_prompt_schema_registry()
    output_dir.mkdir(parents=True, exist_ok=True)
    expected_names = {f"{stage}.json" for stage in registry}
    written: list[Path] = []
    removed: list[Path] = []

    for stage, entry in registry.items():
        destination = output_dir / f"{stage}.json"
        destination.write_text(
            json.dumps(entry["schema"], indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        written.append(destination)

    for candidate in sorted(output_dir.glob("*.json")):
        if candidate.name in expected_names:
            continue
        candidate.unlink()
        removed.append(candidate)

    return written, removed


def main() -> int:
    args = _parse_args()
    repo_root = _repo_root()
    _ensure_src_on_path(repo_root)
    output_dir = (
        args.output_dir
        if args.output_dir is not None
        else repo_root / "tests" / "fixtures" / "prompt_schemas"
    ).resolve()
    written, removed = write_prompt_schema_snapshots(output_dir)

    for path in written:
        print(f"wrote {path}")
    for path in removed:
        print(f"removed {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
