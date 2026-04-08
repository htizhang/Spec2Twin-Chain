"""Shared repository path helpers for engine and worker layers.

In repo mode, the top-level ``app_bundle/`` directory is the canonical source of
truth. The packaged copy under ``src/dt_builder_backend/_bundled_app_bundle/`` is
the fallback used when the repo-level bundle is unavailable.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

_BUNDLE_IGNORE_NAMES = frozenset({".DS_Store"})
_BUNDLE_IGNORE_SUFFIXES = frozenset({".pyc"})
_BUNDLE_IGNORE_PARTS = frozenset({"__pycache__"})


def find_repo_root(start: str | Path | None = None) -> Path:
    """Return the nearest ancestor containing the project manifest."""
    current = Path(start or __file__).resolve()
    if current.is_file():
        current = current.parent

    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate

    bundled_root = Path(__file__).resolve().parents[2]
    if (bundled_root / "pyproject.toml").exists():
        return bundled_root
    return current


def bundled_app_bundle_root() -> Path | None:
    """Return the packaged fallback app-bundle copy when available."""
    candidate = Path(__file__).resolve().parent / "_bundled_app_bundle"
    if candidate.exists():
        return candidate
    return None


def app_bundle_roots(start: str | Path | None = None) -> dict[str, Path | None]:
    """Return canonical, repo, and bundled bundle roots for the current context."""
    repo_candidate = find_repo_root(start) / "app_bundle"
    repo_root = repo_candidate if repo_candidate.exists() else None
    bundled_root = bundled_app_bundle_root()
    canonical_root = repo_root if repo_root is not None else bundled_root
    return {
        "canonical": canonical_root,
        "repo": repo_root,
        "bundled": bundled_root,
    }


def app_bundle_root(start: str | Path | None = None) -> Path:
    """Return the canonical app-bundle root for the current execution context."""
    roots = app_bundle_roots(start)
    canonical_root = roots["canonical"]
    if canonical_root is not None:
        return canonical_root
    return find_repo_root(start) / "app_bundle"


def app_bundle_layout(start: str | Path | None = None) -> dict[str, Path]:
    """Return the canonical app-bundle layout."""
    root = app_bundle_root(start)
    return {
        "root": root,
        "skills": root / "skills",
        "settings": root / "settings",
        "policies": root / "policies",
        "manifests": root / "manifests",
        "seeds": root / "seeds",
        "codex": root / "codex",
    }


def _should_ignore_bundle_path(path: Path) -> bool:
    return (
        path.name in _BUNDLE_IGNORE_NAMES
        or path.suffix in _BUNDLE_IGNORE_SUFFIXES
        or any(part in _BUNDLE_IGNORE_PARTS for part in path.parts)
    )


def _bundle_file_map(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not root.exists():
        return files
    for candidate in root.rglob("*"):
        if not candidate.is_file():
            continue
        relative = candidate.relative_to(root)
        if _should_ignore_bundle_path(relative):
            continue
        files[relative.as_posix()] = candidate
    return files


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compare_bundle_roots(repo_root: Path, bundled_root: Path) -> dict[str, Any]:
    """Compare canonical repo bundle contents against the bundled fallback copy."""
    repo_files = _bundle_file_map(repo_root)
    bundled_files = _bundle_file_map(bundled_root)
    shared = set(repo_files) & set(bundled_files)
    missing_in_bundled = sorted(set(repo_files) - set(bundled_files))
    extra_in_bundled = sorted(set(bundled_files) - set(repo_files))
    different_files = sorted(
        relative
        for relative in shared
        if _file_sha256(repo_files[relative]) != _file_sha256(bundled_files[relative])
    )
    return {
        "in_sync": not (
            missing_in_bundled or extra_in_bundled or different_files
        ),
        "missing_in_bundled": missing_in_bundled,
        "extra_in_bundled": extra_in_bundled,
        "different_files": different_files,
        "repo_file_count": len(repo_files),
        "bundled_file_count": len(bundled_files),
    }


def default_skill_bundle_sources(start: str | Path | None = None) -> list[str] | None:
    """Return app-bundle skill roots when available."""
    skills_root = app_bundle_layout(start)["skills"]
    if skills_root.exists():
        return [str(skills_root.resolve())]
    return None


def default_memory_bundle_sources(start: str | Path | None = None) -> list[str] | None:
    """Return optional bundle-managed markdown memory sources when available."""
    layout = app_bundle_layout(start)
    candidates: list[Path] = []
    for root in (layout["manifests"], app_bundle_root(start) / "memory"):
        if not root.exists():
            continue
        candidates.extend(
            path.resolve() for path in root.glob("*.md") if path.is_file()
        )
    if not candidates:
        return None
    return [str(path) for path in sorted(candidates)]
