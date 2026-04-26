from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.packaging_support import (
    build_wheel,
    create_venv,
    install_wheel,
    temp_script,
    venv_python,
)


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_wheel(tmp_path_factory.mktemp("wave2-wheel-build"))


@pytest.fixture(scope="module")
def installed_venv(tmp_path_factory: pytest.TempPathFactory, built_wheel: Path) -> Path:
    venv_dir = create_venv(tmp_path_factory.mktemp("wave2-wheel-venv"))
    install_wheel(venv_dir, built_wheel)
    return venv_dir


def test_installed_wheel_catalog_resolution_uses_packaged_assets(
    installed_venv: Path, tmp_path: Path
) -> None:
    script = temp_script(
        tmp_path,
        "catalog_install_aware_smoke.py",
        """
from __future__ import annotations

from pathlib import Path
import dt_builder_backend.catalog as backend_catalog_module
from dt_builder_backend._paths import app_bundle_layout, app_bundle_roots
from dt_builder_research.catalog import ReferenceCatalog

roots = app_bundle_roots()
assert roots["repo"] is None
assert roots["bundled"] is not None and roots["bundled"].is_dir()
assert roots["canonical"] == roots["bundled"]

layout = app_bundle_layout()
assert layout["root"] == roots["bundled"]
assert layout["skills"].is_dir()
assert layout["seeds"].is_dir()

catalog = ReferenceCatalog()
assert catalog.catalog_root == Path(backend_catalog_module.__file__).resolve().parent
assert catalog.catalog_root.is_dir()
assert catalog.seed_root == layout["seeds"]
assert len(catalog.profiles) > 0
assert len(catalog.components) > 0
assert len(catalog.seed_templates) > 0
print("ok")
""",
    )
    result = subprocess.run(
        [str(venv_python(installed_venv)), str(script)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
