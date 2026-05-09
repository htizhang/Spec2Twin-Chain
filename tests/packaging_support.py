from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path
import zipfile

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def build_python_executable() -> str:
    if sys.version_info >= (3, 11):
        return sys.executable
    for candidate in ("python3.12", "python3.11"):
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    pytest.skip("python>=3.11 required for wheel/install packaging checks")


def build_wheel(tmp_path: Path) -> Path:
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(PROJECT_ROOT / "build", ignore_errors=True)
    shutil.rmtree(PROJECT_ROOT / "src" / "dt_builder_research.egg-info", ignore_errors=True)
    subprocess.run(
        [build_python_executable(), "-m", "pip", "wheel", ".", "--no-deps", "-w", str(wheel_dir)],
        cwd=str(PROJECT_ROOT),
        check=True,
        capture_output=True,
        text=True,
    )
    return next(wheel_dir.glob("dt_builder_research-*.whl"))


def extract_wheel(wheel_path: Path, tmp_path: Path) -> Path:
    extract_root = tmp_path / "extract"
    extract_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wheel_path) as archive:
        archive.extractall(extract_root)
    return extract_root


def file_map(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    if not root.exists():
        return files
    for candidate in sorted(root.rglob("*")):
        if not candidate.is_file():
            continue
        if any(part == "__pycache__" for part in candidate.parts):
            continue
        if candidate.suffix == ".pyc":
            continue
        relative = candidate.relative_to(root).as_posix()
        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        files[relative] = digest
    return files


def create_venv(tmp_path: Path) -> Path:
    venv_dir = tmp_path / "venv"
    subprocess.run(
        [build_python_executable(), "-m", "venv", "--system-site-packages", str(venv_dir)],
        check=True,
        capture_output=True,
        text=True,
    )
    return venv_dir


def venv_python(venv_dir: Path) -> Path:
    if sys.platform == "win32":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def venv_bin(venv_dir: Path, name: str) -> Path:
    if sys.platform == "win32":
        return venv_dir / "Scripts" / f"{name}.exe"
    return venv_dir / "bin" / name


def install_wheel(venv_dir: Path, wheel_path: Path) -> None:
    python = venv_python(venv_dir)
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--force-reinstall",
            str(wheel_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def temp_script(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path
