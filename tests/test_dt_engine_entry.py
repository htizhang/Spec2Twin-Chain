from __future__ import annotations

from pathlib import Path
import subprocess
import tomllib

import pytest

from tests.packaging_support import (
    PROJECT_ROOT,
    build_wheel,
    create_venv,
    install_wheel,
    venv_bin,
)


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_wheel(tmp_path_factory.mktemp("dt-engine-wheel-build"))


@pytest.fixture(scope="module")
def installed_venv(tmp_path_factory: pytest.TempPathFactory, built_wheel: Path) -> Path:
    venv_dir = create_venv(tmp_path_factory.mktemp("dt-engine-wheel-venv"))
    install_wheel(venv_dir, built_wheel)
    return venv_dir


def test_pyproject_registers_dt_engine_console_script() -> None:
    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    scripts = pyproject["project"]["scripts"]

    assert scripts["dt-builder-research"] == "dt_builder_research.cli:main"
    assert scripts["dt-engine"] == "dt_builder_backend.app.cli:main"


def test_installed_wheel_exposes_dt_engine_help(
    installed_venv: Path, tmp_path: Path
) -> None:
    exe = venv_bin(installed_venv, "dt-engine")
    assert exe.is_file()

    result = subprocess.run(
        [str(exe), "--help"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "Digital twin engine CLI" in result.stdout
    assert "build" in result.stdout
    assert "optimize" in result.stdout
    assert "validate" in result.stdout


def test_pre_commit_config_aligns_with_repo_toolchain() -> None:
    config_path = PROJECT_ROOT / ".pre-commit-config.yaml"
    assert config_path.is_file()

    config = config_path.read_text(encoding="utf-8")
    assert "https://github.com/astral-sh/ruff-pre-commit" in config
    assert "id: ruff" in config
    assert "https://github.com/psf/black" in config
    assert "id: black" in config
    assert "https://github.com/pre-commit/pre-commit-hooks" in config
    assert "id: check-yaml" in config
    assert "id: check-json" in config


def test_repo_hygiene_workflow_collects_packaging_artifacts_without_widening_lint_gate() -> (
    None
):
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "repo-hygiene.yml").read_text(
        encoding="utf-8"
    )

    assert ".github/phase1-lint-files.txt" in workflow
    assert 'ruff check "${PHASE1_FILES[@]}"' in workflow
    assert 'black --check "${PHASE1_FILES[@]}"' in workflow
    assert "coverage run" in workflow
    assert "coverage html" in workflow
    assert "upload-artifact@v4" in workflow
    assert "dist/*.whl" in workflow
    assert "build/pytest" in workflow
    assert "ruff check src tests" not in workflow
    assert "black --check src tests" not in workflow
