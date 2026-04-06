"""Versioning helpers for spec governance."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

_SEMVER_RE = re.compile(r"^\s*(\d+)\.(\d+)\.(\d+)\s*$")


def load_spec_version(spec_dir: Path, default: str = "1.0.0") -> str:
    """Load the specification version from VERSION file."""
    version_file = Path(spec_dir) / "VERSION"
    if version_file.exists():
        return version_file.read_text(encoding="utf-8").strip()
    return default


def normalize_semver(version: Any, default: str = "1.0.0") -> Tuple[str, List[str]]:
    """Normalize semver string and return diagnostics for invalid inputs."""
    diagnostics: List[str] = []
    candidate = str(version).strip()
    match = _SEMVER_RE.match(candidate)
    if match:
        major, minor, patch = match.groups()
        return f"{int(major)}.{int(minor)}.{int(patch)}", diagnostics

    diagnostics.append(f"invalid_semver:{candidate or '<empty>'};fallback={default}")
    fallback = _SEMVER_RE.match(str(default).strip())
    if fallback:
        major, minor, patch = fallback.groups()
        return f"{int(major)}.{int(minor)}.{int(patch)}", diagnostics
    return "1.0.0", diagnostics


def parse_semver(version: str, default: str = "1.0.0") -> Tuple[int, int, int]:
    """Parse semver into tuple[int, int, int]."""
    normalized, _ = normalize_semver(version, default=default)
    major, minor, patch = normalized.split(".")
    return int(major), int(minor), int(patch)


def compare_semver(left: str, right: str) -> int:
    """Compare two semver strings. Returns -1/0/1."""
    lhs = parse_semver(left)
    rhs = parse_semver(right)
    if lhs < rhs:
        return -1
    if lhs > rhs:
        return 1
    return 0


def default_compatibility_window(version: str) -> Dict[str, str]:
    """Return default compatibility window pinned to artifact major version."""
    major, _, _ = parse_semver(version)
    return {
        "min_spec_version": f"{major}.0.0",
        "max_spec_version": f"{major}.999.999",
    }


def parse_compatibility_window(
    payload: Dict[str, Any],
    *,
    default_version: str = "1.0.0",
) -> Tuple[Dict[str, str], List[str]]:
    """Parse compatibility window from payload/metadata with safe defaults."""
    diagnostics: List[str] = []
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}

    raw_window = metadata.get("compatibility_window")
    if not isinstance(raw_window, dict):
        raw_window = payload.get("compatibility_window")
    if not isinstance(raw_window, dict):
        compatibility_version = metadata.get("compatibility_version")
        if compatibility_version is None:
            compatibility_version = payload.get("compatibility_version")
        if compatibility_version is not None:
            normalized, semver_diag = normalize_semver(
                compatibility_version, default=default_version
            )
            diagnostics.extend(semver_diag)
            window = default_compatibility_window(normalized)
            diagnostics.append(
                "compatibility_window_missing:derived_from_compatibility_version"
            )
            return window, diagnostics
        diagnostics.append("compatibility_window_missing:using_default_window")
        return default_compatibility_window(default_version), diagnostics

    min_raw = raw_window.get("min_spec_version", raw_window.get("min", default_version))
    max_raw = raw_window.get(
        "max_spec_version",
        raw_window.get(
            "max", default_compatibility_window(default_version)["max_spec_version"]
        ),
    )
    min_version, min_diag = normalize_semver(min_raw, default=default_version)
    max_version, max_diag = normalize_semver(
        max_raw,
        default=default_compatibility_window(default_version)["max_spec_version"],
    )
    diagnostics.extend(min_diag)
    diagnostics.extend(max_diag)

    if compare_semver(min_version, max_version) > 0:
        diagnostics.append(
            f"compatibility_window_invalid:min_gt_max({min_version}>{max_version});using_default_window"
        )
        return default_compatibility_window(default_version), diagnostics

    return {
        "min_spec_version": min_version,
        "max_spec_version": max_version,
    }, diagnostics


def is_version_within_window(version: str, window: Dict[str, str]) -> bool:
    """Check whether version lies within inclusive compatibility window."""
    min_version = window.get("min_spec_version", "0.0.0")
    max_version = window.get("max_spec_version", "999.999.999")
    return (
        compare_semver(min_version, version) <= 0
        and compare_semver(version, max_version) <= 0
    )


def compatibility_diagnostics(
    *,
    artifact_label: str,
    artifact_version: str,
    spec_version: str,
    window: Dict[str, str],
) -> List[str]:
    """Return actionable diagnostics for artifact/spec compatibility checks."""
    diagnostics: List[str] = []
    if not is_version_within_window(spec_version, window):
        diagnostics.append(
            f"{artifact_label}:spec_version_outside_window:{spec_version} not in "
            f"[{window.get('min_spec_version')}, {window.get('max_spec_version')}]"
        )

    artifact_major, _, _ = parse_semver(artifact_version)
    spec_major, _, _ = parse_semver(spec_version)
    if artifact_major > spec_major:
        diagnostics.append(
            f"{artifact_label}:artifact_major_newer_than_spec:{artifact_major}>{spec_major}"
        )
    return diagnostics
