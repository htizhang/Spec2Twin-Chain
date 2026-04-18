from __future__ import annotations

import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ROOT = PROJECT_ROOT / "app_bundle"
MANIFEST_PATH = BUNDLE_ROOT / "manifests" / "bundle_manifest.json"


def _bundle_files() -> set[str]:
    ignored_names = {".DS_Store"}
    ignored_suffixes = {".pyc"}
    ignored_parts = {"__pycache__"}
    files: set[str] = set()
    for candidate in BUNDLE_ROOT.rglob("*"):
        if not candidate.is_file():
            continue
        relative = candidate.relative_to(PROJECT_ROOT)
        if candidate.name in ignored_names:
            continue
        if candidate.suffix in ignored_suffixes:
            continue
        if any(part in ignored_parts for part in relative.parts):
            continue
        if relative.as_posix() == "app_bundle/manifests/bundle_manifest.json":
            continue
        files.add(relative.as_posix())
    return files


def test_bundle_manifest_declares_expected_layout_entries() -> None:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert payload["bundle_paths"] == {
        "root": "app_bundle",
        "skills": "app_bundle/skills",
        "settings": "app_bundle/settings",
        "policies": "app_bundle/policies",
        "manifests": "app_bundle/manifests",
        "seeds": "app_bundle/seeds",
        "codex": "app_bundle/codex",
    }


def test_bundle_manifest_checksums_cover_canonical_bundle_files() -> None:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest_files = set(payload.get("bundle_checksums", {}).keys())

    assert manifest_files == _bundle_files()


def test_bundle_skill_and_compatibility_references_do_not_point_to_stale_surfaces() -> None:
    checked_paths = [
        BUNDLE_ROOT / "skills" / "blockchain-component-catalog" / "SKILL.md",
        BUNDLE_ROOT / "skills" / "blockchain-mempool-modeling" / "SKILL.md",
        BUNDLE_ROOT / "skills" / "blockchain-mev-pbs" / "SKILL.md",
        PROJECT_ROOT / "src" / "dt_builder_backend" / "blockchain_components" / "__init__.py",
        PROJECT_ROOT / "src" / "dt_builder_backend" / "blockchain_components" / "runtime" / "__init__.py",
    ]
    combined = "\n".join(path.read_text(encoding="utf-8") for path in checked_paths)

    assert "dt_engine" not in combined
    assert "src/dt_builder_backend/" not in combined
    assert "blockchain_components/runtime/handlers" not in combined
    assert "blockchain_components/definitions/catalog" not in combined
    assert "blockchain_components/definitions/spec" not in combined


def test_doc_skill_does_not_reference_missing_render_helper() -> None:
    doc_skill = (BUNDLE_ROOT / "skills" / "doc" / "SKILL.md").read_text(
        encoding="utf-8"
    )

    assert "render_docx.py" not in doc_skill


def test_stage1_input_parser_does_not_keep_duplicate_attachment_skill_files() -> None:
    duplicate_paths = [
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "builder"
        / "stage1"
        / "input_parser"
        / "skills"
        / "doc"
        / "SKILL.md",
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "builder"
        / "stage1"
        / "input_parser"
        / "skills"
        / "pdf"
        / "SKILL.md",
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "builder"
        / "stage1"
        / "input_parser"
        / "skills"
        / "spreadsheet"
        / "SKILL.md",
    ]

    for path in duplicate_paths:
        assert not path.exists(), path
