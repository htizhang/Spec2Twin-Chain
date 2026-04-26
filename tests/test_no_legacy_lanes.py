from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _read(relative_path: str) -> str:
    return (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")


def test_migrated_backend_callers_do_not_reference_legacy_skeleton_authoring_helper() -> (
    None
):
    migrated_callers = {
        "src/dt_builder_backend/app/commands/optimize.py": (
            "authored_package_from_skeleton_contract",
        ),
        "src/dt_builder_backend/packages/quality_benchmarks.py": (
            "authored_package_from_skeleton_contract",
        ),
    }

    for relative_path, expected_symbols in migrated_callers.items():
        source = _read(relative_path)
        assert "authored_package_from_skeleton_payload" not in source
        for symbol in expected_symbols:
            assert symbol in source
