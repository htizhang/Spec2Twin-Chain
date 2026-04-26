from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from setuptools import setup
from setuptools.command.build import build as _build

try:
    from wheel.bdist_wheel import bdist_wheel as _bdist_wheel
except ImportError:  # pragma: no cover - wheel is present in build-system deps
    _bdist_wheel = None


class _IsolatedBuild(_build):
    """Use a unique temp build base per invocation.

    Repeated packaging tests invoke wheel builds from the same checkout. On
    Windows, reusing the default local ``build/`` tree is fragile. A per-build
    temporary base makes the build path collision-free.
    """

    def finalize_options(self) -> None:
        super().finalize_options()
        self.build_base = tempfile.mkdtemp(prefix="dt_builder_build_")


class _CleanBdistWheel(_bdist_wheel):  # type: ignore[misc,valid-type]
    """Wheel build that starts from a clean local build tree.

    Repeated ``pip wheel .`` runs on Windows can fail when setuptools reuses a
    stale ``build/bdist.*`` tree and then attempts to recreate an existing
    ``*.dist-info`` directory. Cleaning the local build tree before the wheel
    command runs makes builds repeatable without changing packaged contents.
    """

    def run(self) -> None:
        shutil.rmtree(Path("build"), ignore_errors=True)
        super().run()

    def finalize_options(self) -> None:
        super().finalize_options()
        self.bdist_dir = tempfile.mkdtemp(prefix="dt_builder_bdist_")


cmdclass = {"build": _IsolatedBuild}
if _bdist_wheel is not None:
    cmdclass["bdist_wheel"] = _CleanBdistWheel

setup(cmdclass=cmdclass)
