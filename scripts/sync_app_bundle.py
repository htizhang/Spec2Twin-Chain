#!/usr/bin/env python3
"""Sync or verify the bundled app-bundle fallback against the canonical source."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import shutil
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
        description=(
            "Sync the canonical app_bundle/ tree into the bundled fallback copy, "
            "or check for drift."
        )
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only check for drift; do not modify destination files.",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=None,
        help="Optional source tree override (defaults to repo-root app_bundle/).",
    )
    parser.add_argument(
        "--destination",
        type=Path,
        default=None,
        help=(
            "Optional destination tree override (defaults to "
            "src/dt_builder_backend/_bundled_app_bundle/)."
        ),
    )
    return parser.parse_args()


def _prune_empty_directories(root: Path) -> None:
    if not root.exists():
        return
    for candidate in sorted(
        (path for path in root.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    ):
        if candidate == root:
            continue
        try:
            candidate.rmdir()
        except OSError:
            continue


def _print_report(source: Path, destination: Path, report: dict[str, object]) -> None:
    missing = list(report.get("missing_in_bundled", []) or [])
    extra = list(report.get("extra_in_bundled", []) or [])
    different = list(report.get("different_files", []) or [])
    print("Bundle sync check")
    print(f"source: {source}")
    print(f"destination: {destination}")
    print()
    print(f"missing: {len(missing)}")
    print(f"extra: {len(extra)}")
    print(f"different: {len(different)}")
    if missing:
        print("\nMissing in destination:")
        for item in missing:
            print(f"- {item}")
    if extra:
        print("\nExtra in destination:")
        for item in extra:
            print(f"- {item}")
    if different:
        print("\nDifferent shared files:")
        for item in different:
            print(f"- {item}")


def _sync_tree(
    source: Path,
    destination: Path,
    *,
    compare_bundle_roots: Callable[[Path, Path], dict[str, object]],
) -> dict[str, object]:
    comparison = compare_bundle_roots(source, destination)
    missing = list(comparison.get("missing_in_bundled", []) or [])
    extra = list(comparison.get("extra_in_bundled", []) or [])
    different = list(comparison.get("different_files", []) or [])

    destination.mkdir(parents=True, exist_ok=True)

    for relative in [*missing, *different]:
        src_path = source / str(relative)
        dst_path = destination / str(relative)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dst_path)

    for relative in extra:
        dst_path = destination / str(relative)
        if dst_path.exists():
            dst_path.unlink()

    _prune_empty_directories(destination)
    return compare_bundle_roots(source, destination)


def main() -> int:
    args = _parse_args()
    repo_root = _repo_root()
    _ensure_src_on_path(repo_root)

    from dt_builder_backend._paths import compare_bundle_roots

    source = (args.source or (repo_root / "app_bundle")).resolve()
    destination = (
        args.destination
        or (repo_root / "src" / "dt_builder_backend" / "_bundled_app_bundle")
    ).resolve()

    if not source.exists():
        print(f"source bundle does not exist: {source}", file=sys.stderr)
        return 1

    if args.check:
        report = compare_bundle_roots(source, destination)
        _print_report(source, destination, report)
        return 0 if bool(report.get("in_sync", False)) else 1

    report = _sync_tree(
        source,
        destination,
        compare_bundle_roots=compare_bundle_roots,
    )
    _print_report(source, destination, report)
    return 0 if bool(report.get("in_sync", False)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
