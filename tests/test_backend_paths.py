from __future__ import annotations

from pathlib import Path

from dt_builder_research.backend import project_root
from dt_builder_research import pipeline as pipeline_module


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_project_root_returns_repo_root_inside_checkout() -> None:
    backend_path = PROJECT_ROOT / "src" / "dt_builder_research" / "backend.py"
    assert project_root(backend_path) == PROJECT_ROOT.resolve()


def test_project_root_falls_back_to_active_cwd_outside_repo(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    installed_backend = (
        tmp_path
        / "venv"
        / "Lib"
        / "site-packages"
        / "dt_builder_research"
        / "backend.py"
    )
    assert project_root(installed_backend) == tmp_path.resolve()


def test_run_dir_defaults_under_repo_runs_root() -> None:
    run_dir = pipeline_module._run_dir(None)
    assert run_dir.parent == (PROJECT_ROOT / "runs").resolve()
    assert run_dir.name.startswith("run_")


def test_run_dir_uses_project_root_when_output_dir_is_omitted(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(pipeline_module, "project_root", lambda: tmp_path.resolve())
    run_dir = pipeline_module._run_dir(None)
    assert run_dir.parent == (tmp_path / "runs").resolve()
    assert run_dir.name.startswith("run_")
