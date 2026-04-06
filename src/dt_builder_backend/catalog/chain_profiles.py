"""Chain profile catalog utilities."""

from __future__ import annotations

from pathlib import Path
from typing import List

from .aliases import canonicalize_chain_profile


def _catalog_profiles_dir() -> Path:
    return Path(__file__).resolve().parent / "profiles"


def default_profiles_dir() -> Path:
    """Return the canonical profile directory used by the catalog."""
    return _catalog_profiles_dir()


def profile_search_dirs() -> List[Path]:
    """Return profile search roots in lookup order."""
    return [default_profiles_dir()]


def _profile_names_from_dir(profiles_dir: Path) -> List[str]:
    names = []
    if not profiles_dir.exists():
        return names
    for path in sorted(profiles_dir.glob("*.json")):
        names.append(canonicalize_chain_profile(path.stem))
    seen = set()
    ordered: List[str] = []
    for name in names:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def available_chain_profiles(*, include_aliases: bool = False) -> List[str]:
    """Return available profile names from the catalog."""
    canonical: List[str] = []
    seen = set()
    for profiles_dir in profile_search_dirs():
        for name in _profile_names_from_dir(profiles_dir):
            if name not in seen:
                seen.add(name)
                canonical.append(name)
    if not include_aliases:
        return canonical

    aliases = set(canonical)
    for profile in canonical:
        aliases.add(profile.replace("-", "_"))
    return sorted(aliases)


def resolve_profile_path(profile_name: str, profiles_dir: Path | None = None) -> Path:
    """Resolve a profile name to a JSON file path."""
    canonical = canonicalize_chain_profile(profile_name)
    filename = canonical.replace("-", "_") + ".json"
    if profiles_dir is not None:
        return profiles_dir / filename

    for root in profile_search_dirs():
        candidate = root / filename
        if candidate.exists():
            return candidate
    return default_profiles_dir() / filename
