from __future__ import annotations

from pathlib import Path
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "sync_app_bundle.py"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _run_sync(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def test_check_passes_when_trees_match(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    _write(source / "skills" / "alpha.txt", "same")
    _write(destination / "skills" / "alpha.txt", "same")

    result = _run_sync(
        "--check",
        "--source",
        str(source),
        "--destination",
        str(destination),
    )

    assert result.returncode == 0
    assert "missing: 0" in result.stdout
    assert "different: 0" in result.stdout


def test_check_fails_when_destination_missing_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    _write(source / "skills" / "alpha.txt", "same")

    result = _run_sync(
        "--check",
        "--source",
        str(source),
        "--destination",
        str(destination),
    )

    assert result.returncode == 1
    assert "skills/alpha.txt" in result.stdout


def test_check_fails_when_shared_file_differs(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    _write(source / "skills" / "alpha.txt", "left")
    _write(destination / "skills" / "alpha.txt", "right")

    result = _run_sync(
        "--check",
        "--source",
        str(source),
        "--destination",
        str(destination),
    )

    assert result.returncode == 1
    assert "skills/alpha.txt" in result.stdout
    assert "different: 1" in result.stdout


def test_sync_copies_missing_and_changed_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    _write(source / "skills" / "alpha.txt", "updated")
    _write(source / "manifests" / "bundle.json", "{}")
    _write(destination / "skills" / "alpha.txt", "stale")

    result = _run_sync(
        "--source",
        str(source),
        "--destination",
        str(destination),
    )

    assert result.returncode == 0
    assert (
        destination / "skills" / "alpha.txt"
    ).read_text(encoding="utf-8") == "updated"
    assert (
        destination / "manifests" / "bundle.json"
    ).read_text(encoding="utf-8") == "{}"


def test_sync_removes_extra_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    _write(source / "skills" / "alpha.txt", "same")
    _write(destination / "skills" / "alpha.txt", "same")
    _write(destination / "extra" / "stale.txt", "remove me")

    result = _run_sync(
        "--source",
        str(source),
        "--destination",
        str(destination),
    )

    assert result.returncode == 0
    assert not (destination / "extra" / "stale.txt").exists()


def test_ignore_rules_skip_cache_and_ds_store(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    _write(source / "skills" / "alpha.txt", "same")
    _write(destination / "skills" / "alpha.txt", "same")
    _write(source / ".DS_Store", "ignored")
    _write(destination / "__pycache__" / "ignored.pyc", "ignored")

    result = _run_sync(
        "--check",
        "--source",
        str(source),
        "--destination",
        str(destination),
    )

    assert result.returncode == 0
