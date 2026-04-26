from __future__ import annotations

import ast
import json
from pathlib import Path

from dt_builder_backend.catalog.reference_skills import reference_skill_manifest
from dt_builder_backend.catalog.spec.kpis import get_kpi_registry


def _fixture_root() -> Path:
    return Path(__file__).resolve().parent / "fixtures" / "catalog"


def _load_fixture(name: str) -> object:
    return json.loads((_fixture_root() / name).read_text(encoding="utf-8"))


def _function_line_count(
    relative_path: str,
    function_name: str,
    *,
    class_name: str | None = None,
) -> int:
    path = Path(relative_path)
    module = ast.parse(path.read_text(encoding="utf-8"))
    for node in module.body:
        if (
            class_name is not None
            and isinstance(node, ast.ClassDef)
            and node.name == class_name
        ):
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and child.name == function_name:
                    start_lineno = child.body[0].lineno if child.body else child.lineno
                    return (
                        int(getattr(child, "end_lineno", child.lineno))
                        - start_lineno
                        + 1
                    )
        if (
            class_name is None
            and isinstance(node, ast.FunctionDef)
            and node.name == function_name
        ):
            start_lineno = node.body[0].lineno if node.body else node.lineno
            return int(getattr(node, "end_lineno", node.lineno)) - start_lineno + 1
    raise AssertionError(
        f"function not found: {relative_path}::{class_name or ''}.{function_name}"
    )


def _top_level_function_names(relative_path: str) -> list[str]:
    module = ast.parse(Path(relative_path).read_text(encoding="utf-8"))
    return [node.name for node in module.body if isinstance(node, ast.FunctionDef)]


def _class_method_names(
    relative_path: str, class_name: str, *, prefix: str
) -> list[str]:
    module = ast.parse(Path(relative_path).read_text(encoding="utf-8"))
    for node in module.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return [
                child.name
                for child in node.body
                if isinstance(child, ast.FunctionDef) and child.name.startswith(prefix)
            ]
    raise AssertionError(f"class not found: {relative_path}::{class_name}")


def _normalize_skill_path(path: str) -> str:
    parts = Path(path).parts
    if "skills" in parts:
        index = parts.index("skills")
        return Path(*parts[index:]).as_posix()
    return Path(path).as_posix()


def _normalized_reference_skill_manifest() -> list[dict[str, object]]:
    payload = []
    for item in reference_skill_manifest():
        normalized = dict(item)
        metadata = dict(normalized.get("metadata", {}) or {})
        skill_path = str(metadata.get("skill_path", "")).strip()
        if skill_path:
            metadata["skill_path"] = _normalize_skill_path(skill_path)
        normalized["metadata"] = metadata
        payload.append(normalized)
    return payload


def _current_kpi_registry_payload() -> list[dict[str, object]]:
    registry = get_kpi_registry()
    payload: list[dict[str, object]] = []
    for definition in registry.get_all_kpis():
        payload.append(
            {
                "name": definition.name,
                "category": definition.category.value,
                "description": definition.description,
                "units": definition.units,
                "target_range": (
                    list(definition.target_range)
                    if definition.target_range is not None
                    else None
                ),
                "higher_is_better": definition.higher_is_better,
                "formula": definition.formula,
                "dependencies": list(definition.dependencies),
            }
        )
    return payload


def test_reference_skill_manifest_matches_snapshot_fixture() -> None:
    assert _normalized_reference_skill_manifest() == _load_fixture(
        "reference_skill_manifest.json"
    )


def test_kpi_registry_matches_snapshot_fixture() -> None:
    assert _current_kpi_registry_payload() == _load_fixture("kpi_registry.json")


def test_wave5_ast_size_guards_hold() -> None:
    assert (
        _function_line_count(
            "src/dt_builder_backend/catalog/spec/kpi_calculators.py",
            "_register_all_kpis",
            class_name="KPIRegistry",
        )
        <= 50
    )
    for method_name in _class_method_names(
        "src/dt_builder_backend/catalog/spec/kpi_calculators.py",
        "KPIRegistry",
        prefix="_register_",
    ):
        if method_name == "_register_all_kpis":
            continue
        assert (
            _function_line_count(
                "src/dt_builder_backend/catalog/spec/kpi_calculators.py",
                method_name,
                class_name="KPIRegistry",
            )
            <= 150
        )

    assert (
        _function_line_count(
            "src/dt_builder_backend/catalog/reference_skills.py",
            "_build_registry",
        )
        <= 20
    )
    for function_name in _top_level_function_names(
        "src/dt_builder_backend/catalog/reference_skills.py"
    ):
        if function_name.startswith("_build_") and function_name.endswith(
            "_reference_skill"
        ):
            assert (
                _function_line_count(
                    "src/dt_builder_backend/catalog/reference_skills.py",
                    function_name,
                )
                <= 100
            )

    assert (
        _function_line_count("src/dt_builder_backend/app/commands/optimize.py", "run")
        <= 50
    )
    for function_name in _top_level_function_names(
        "src/dt_builder_backend/app/commands/optimize.py"
    ):
        if function_name in {"_output_dir", "build_parser", "_load_json", "run"}:
            continue
        assert (
            _function_line_count(
                "src/dt_builder_backend/app/commands/optimize.py",
                function_name,
            )
            <= 150
        )
