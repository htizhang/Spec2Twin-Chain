"""Helpers for locating the active workspace root."""

from __future__ import annotations

from pathlib import Path


def project_root(start: str | Path | None = None) -> Path:
    """Return repo root when available, else fall back to the active cwd.

    Research-builder runtime paths should not fail outright outside a source
    checkout. In installed-package mode, the current working directory becomes
    the workspace root, while install-aware asset loading is handled elsewhere.
    """
    current = Path(start or __file__).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file() and (
            candidate / "src" / "dt_builder_research"
        ).exists():
            return candidate
    return Path.cwd().resolve()
