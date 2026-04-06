"""Helpers for locating the local project root."""

from __future__ import annotations

from pathlib import Path


def project_root(start: str | Path | None = None) -> Path:
    current = Path(start or __file__).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file() and (
            candidate / "src" / "dt_builder_research"
        ).exists():
            return candidate
    raise RuntimeError("project_root_not_found")
