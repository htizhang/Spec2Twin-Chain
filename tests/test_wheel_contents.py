from __future__ import annotations

from pathlib import Path

from tests.packaging_support import PROJECT_ROOT, build_wheel, extract_wheel, file_map


def test_wheel_contains_complete_bundled_app_bundle(tmp_path: Path) -> None:
    wheel = build_wheel(tmp_path)
    extracted = extract_wheel(wheel, tmp_path)

    packaged_root = extracted / "dt_builder_backend" / "_bundled_app_bundle"
    source_root = PROJECT_ROOT / "src" / "dt_builder_backend" / "_bundled_app_bundle"

    assert file_map(packaged_root) == file_map(source_root)


def test_wheel_contains_catalog_runtime_assets(tmp_path: Path) -> None:
    wheel = build_wheel(tmp_path)
    extracted = extract_wheel(wheel, tmp_path)

    packaged_catalog = extracted / "dt_builder_backend" / "catalog"
    source_catalog = PROJECT_ROOT / "src" / "dt_builder_backend" / "catalog"

    expected_files: list[Path] = []
    expected_files.extend(sorted((source_catalog / "profiles").glob("*.json")))
    expected_files.extend(sorted((source_catalog / "manifests").glob("*.json")))
    expected_files.extend(
        [source_catalog / "spec" / "schema.json", source_catalog / "spec" / "VERSION"]
    )

    for source_path in expected_files:
        relative = source_path.relative_to(source_catalog)
        packaged_path = packaged_catalog / relative
        assert packaged_path.is_file(), f"missing packaged asset: {relative.as_posix()}"
        assert packaged_path.read_bytes() == source_path.read_bytes()


def test_wheel_registers_dt_engine_console_script(tmp_path: Path) -> None:
    wheel = build_wheel(tmp_path)
    extracted = extract_wheel(wheel, tmp_path)

    entry_points = next(extracted.glob("*.dist-info/entry_points.txt"))
    content = entry_points.read_text(encoding="utf-8")

    assert "dt-builder-research = dt_builder_research.cli:main" in content
    assert "dt-engine = dt_builder_backend.app.cli:main" in content


def test_wheel_excludes_repo_local_bench_tooling(tmp_path: Path) -> None:
    wheel = build_wheel(tmp_path)
    extracted = extract_wheel(wheel, tmp_path)

    assert not (extracted / "bench").exists()


def test_wheel_build_is_repeatable_in_same_checkout(tmp_path: Path) -> None:
    first = build_wheel(tmp_path / "first")
    second = build_wheel(tmp_path / "second")

    assert first.is_file()
    assert second.is_file()
