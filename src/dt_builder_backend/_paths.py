"""Shared repository path helpers for engine and worker layers."""

from __future__ import annotations

from pathlib import Path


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
    """Return the packaged app-bundle copy when available."""
    candidate = Path(__file__).resolve().parent / "_bundled_app_bundle"
    if candidate.exists():
        return candidate
    return None


def app_bundle_root(start: str | Path | None = None) -> Path:
    """Return the top-level app bundle directory."""
    repo_bundle = find_repo_root(start) / "app_bundle"
    if repo_bundle.exists():
        return repo_bundle
    bundled = bundled_app_bundle_root()
    if bundled is not None:
        return bundled
    return repo_bundle


def app_bundle_layout(start: str | Path | None = None) -> dict[str, Path]:
    """Return the canonical app-bundle layout."""
    root = app_bundle_root(start)
    return {
        "root": root,
        "skills": root / "skills",
        "settings": root / "settings",
        "policies": root / "policies",
        "manifests": root / "manifests",
        "codex": root / "codex",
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
