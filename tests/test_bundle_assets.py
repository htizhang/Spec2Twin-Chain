from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ROOT = PROJECT_ROOT / "app_bundle"
MANIFEST_PATH = BUNDLE_ROOT / "manifests" / "bundle_manifest.json"
PLANNING_WITH_FILES_ROOT = BUNDLE_ROOT / "skills" / "planning-with-files"
PLACEHOLDER_TOKEN_RE = re.compile(r"\[[A-Za-z][^\]\n]{0,80}\]")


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


def _frontmatter_block(skill_path: Path) -> str:
    content = skill_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert content.startswith("---\n"), skill_path
    end_index = content.find("\n---\n", 4)
    assert end_index != -1, skill_path
    return content[4:end_index]


def _powershell_executable() -> str:
    candidates = []
    if sys.platform == "win32":
        candidates.extend(
            [
                shutil.which("powershell"),
                shutil.which("pwsh"),
                r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
            ]
        )
    else:
        candidates.extend([shutil.which("pwsh"), shutil.which("powershell")])
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return ""


def _bash_executable() -> str:
    candidates: list[str | None] = []
    if sys.platform == "win32":
        candidates.extend(
            [
                r"C:\Program Files\Git\bin\bash.exe",
                r"C:\Program Files\Git\usr\bin\bash.exe",
            ]
        )
        resolved = shutil.which("bash")
        if resolved and "system32" not in resolved.lower():
            candidates.append(resolved)
    else:
        candidates.extend([shutil.which("bash"), "/bin/bash", "/usr/bin/bash"])
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return ""


def _bash_path_arg(path: Path) -> str:
    if sys.platform == "win32":
        return path.as_posix()
    return str(path)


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


def test_bundle_manifest_checksum_values_match_canonical_bundle_files() -> None:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    for relative, expected_digest in sorted(
        payload.get("bundle_checksums", {}).items()
    ):
        candidate = PROJECT_ROOT / relative
        actual_digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        assert actual_digest == expected_digest, relative


def test_bundle_skill_and_compatibility_references_do_not_point_to_stale_surfaces() -> (
    None
):
    checked_paths = [
        BUNDLE_ROOT / "skills" / "blockchain-component-catalog" / "SKILL.md",
        BUNDLE_ROOT / "skills" / "blockchain-mempool-modeling" / "SKILL.md",
        BUNDLE_ROOT / "skills" / "blockchain-mev-pbs" / "SKILL.md",
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "blockchain_components"
        / "__init__.py",
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "blockchain_components"
        / "runtime"
        / "__init__.py",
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


def test_bundle_skill_cards_include_frontmatter_name_and_description() -> None:
    for skill_path in sorted((BUNDLE_ROOT / "skills").glob("*/SKILL.md")):
        frontmatter = _frontmatter_block(skill_path)
        assert "name:" in frontmatter, skill_path
        assert "description:" in frontmatter, skill_path


def test_bundle_contains_evaluation_three_axis_seed() -> None:
    canonical = BUNDLE_ROOT / "seeds" / "evaluation-three-axis.json"
    packaged = (
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "_bundled_app_bundle"
        / "seeds"
        / "evaluation-three-axis.json"
    )

    assert canonical.is_file()
    assert packaged.is_file()


def test_planning_with_files_executable_scripts_smoke(tmp_path: Path) -> None:
    python_smoke_dir = tmp_path / "python-smoke"
    python_smoke_dir.mkdir()
    session_catchup = PLANNING_WITH_FILES_ROOT / "scripts" / "session-catchup.py"
    python_result = subprocess.run(
        [sys.executable, str(session_catchup), str(python_smoke_dir)],
        cwd=str(python_smoke_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert python_result.returncode == 0, python_result.stderr
    assert python_result.stdout.strip() == ""

    powershell = _powershell_executable()
    if powershell:
        powershell_smoke_dir = tmp_path / "powershell-smoke"
        powershell_smoke_dir.mkdir()
        init_ps1 = PLANNING_WITH_FILES_ROOT / "scripts" / "init-session.ps1"
        init_ps1_result = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(init_ps1),
                "demo",
            ],
            cwd=str(powershell_smoke_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        assert init_ps1_result.returncode == 0, init_ps1_result.stderr
        assert "Planning files initialized!" in init_ps1_result.stdout
        assert (powershell_smoke_dir / "task_plan.md").is_file()
        assert (powershell_smoke_dir / "findings.md").is_file()
        assert (powershell_smoke_dir / "progress.md").is_file()

        check_ps1 = PLANNING_WITH_FILES_ROOT / "scripts" / "check-complete.ps1"
        check_ps1_result = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(check_ps1),
                "task_plan.md",
            ],
            cwd=str(powershell_smoke_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        assert check_ps1_result.returncode == 0, check_ps1_result.stderr
        assert "Task in progress" in check_ps1_result.stdout
    elif sys.platform == "win32":
        raise AssertionError(
            "expected PowerShell to be available for bundle smoke on Windows"
        )

    bash = _bash_executable()
    assert bash, "expected bash to be available for bundle smoke"
    bash_smoke_dir = tmp_path / "bash-smoke"
    bash_smoke_dir.mkdir()
    init_sh = PLANNING_WITH_FILES_ROOT / "scripts" / "init-session.sh"
    init_sh_result = subprocess.run(
        [bash, _bash_path_arg(init_sh), "demo"],
        cwd=str(bash_smoke_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert init_sh_result.returncode == 0, init_sh_result.stderr
    assert "Planning files initialized!" in init_sh_result.stdout
    assert (bash_smoke_dir / "task_plan.md").is_file()
    assert (bash_smoke_dir / "findings.md").is_file()
    assert (bash_smoke_dir / "progress.md").is_file()

    check_sh = PLANNING_WITH_FILES_ROOT / "scripts" / "check-complete.sh"
    check_sh_result = subprocess.run(
        [
            bash,
            _bash_path_arg(check_sh),
            _bash_path_arg(bash_smoke_dir / "task_plan.md"),
        ],
        cwd=str(bash_smoke_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_sh_result.returncode == 0, check_sh_result.stderr
    assert "Task in progress" in check_sh_result.stdout


def test_planning_with_files_templates_render_without_unresolved_placeholders() -> None:
    template_dir = PLANNING_WITH_FILES_ROOT / "templates"
    for template_path in sorted(template_dir.glob("*.md")):
        template = template_path.read_text(encoding="utf-8")
        rendered = PLACEHOLDER_TOKEN_RE.sub("VALUE", template)
        unresolved = PLACEHOLDER_TOKEN_RE.findall(rendered)

        assert rendered != template, template_path
        assert not unresolved, (template_path, unresolved)


def test_planning_with_files_hook_frontmatter_is_structurally_valid() -> None:
    frontmatter = _frontmatter_block(PLANNING_WITH_FILES_ROOT / "SKILL.md")

    hook_names = set(
        re.findall(r"^  ([A-Za-z][A-Za-z0-9]+):$", frontmatter, flags=re.MULTILINE)
    )
    assert hook_names == {
        "UserPromptSubmit",
        "PreToolUse",
        "PostToolUse",
        "Stop",
    }
    assert 'matcher: "Write|Edit|Bash|Read|Glob|Grep"' in frontmatter
    assert 'matcher: "Write|Edit"' in frontmatter

    commands = re.findall(r'^\s+command: "(.*)"$', frontmatter, flags=re.MULTILINE)
    assert len(commands) == 4
    assert all(command.strip() for command in commands)

    stop_command = next(
        command for command in commands if "check-complete.ps1" in command
    )
    assert "powershell.exe" in stop_command
    assert "check-complete.sh" in stop_command

    referenced_scripts = {
        match.group(1)
        for command in commands
        for match in re.finditer(r"([\w-]+\.(?:ps1|sh|py))", command)
    }
    assert referenced_scripts == {"check-complete.ps1", "check-complete.sh"}
    for script_name in referenced_scripts:
        assert (PLANNING_WITH_FILES_ROOT / "scripts" / script_name).is_file()
