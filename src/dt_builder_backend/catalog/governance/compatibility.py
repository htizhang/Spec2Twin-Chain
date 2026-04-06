"""Compatibility helpers for profiles and versions."""

from __future__ import annotations


def profile_lookup_keys(profile_name: str) -> tuple[str, ...]:
    """Generate profile key candidates for profile-map lookup."""
    raw = str(profile_name).strip()
    if not raw:
        return ("",)
    underscore = raw.replace("-", "_")
    hyphen = raw.replace("_", "-")
    return tuple(dict.fromkeys([raw, underscore, hyphen]))


def is_version_compatible(version: str, reference_version: str) -> bool:
    """Check major-version compatibility."""
    try:
        major = int(str(version).split(".")[0])
        ref_major = int(str(reference_version).split(".")[0])
        return major <= ref_major
    except Exception:
        return True
