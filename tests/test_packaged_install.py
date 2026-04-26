from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from tests.packaging_support import (
    PROJECT_ROOT,
    build_wheel,
    create_venv,
    install_wheel,
    temp_script,
    venv_bin,
    venv_python,
)


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_wheel(tmp_path_factory.mktemp("wheel-build"))


@pytest.fixture(scope="module")
def installed_venv(tmp_path_factory: pytest.TempPathFactory, built_wheel: Path) -> Path:
    venv_dir = create_venv(tmp_path_factory.mktemp("wheel-venv"))
    install_wheel(venv_dir, built_wheel)
    return venv_dir


def test_installed_wheel_backend_assets_load(
    installed_venv: Path, tmp_path: Path
) -> None:
    script = temp_script(
        tmp_path,
        "backend_asset_smoke.py",
        """
from dt_builder_backend._paths import bundled_app_bundle_root
import json
from pathlib import Path
from dt_builder_backend.catalog.loader import ProfileLoader
from dt_builder_backend.catalog.registry import load_component_manifests
from dt_builder_backend.catalog.spec.schema import SchemaValidator

bundled = bundled_app_bundle_root()
assert bundled is not None and bundled.is_dir()
assert len(load_component_manifests()) == 19
assert set(ProfileLoader().get_available_profiles()) == {
    'bitcoin', 'bitcoin-reference', 'evm-pos', 'evm-pow', 'solana', 'tendermint'
}
manifest = json.loads((bundled / 'manifests' / 'bundle_manifest.json').read_text(encoding='utf-8'))
checksums = set(manifest.get('bundle_checksums', {}).keys())
assert 'app_bundle/codex/agents/architecture_critic.toml' in checksums
assert 'app_bundle/codex/agents/redesign_diagnostician.toml' in checksums
assert 'app_bundle/skills/planning-with-files/SKILL.md' in checksums
assert 'app_bundle/skills/redesign-diagnostic-playbook/SKILL.md' in checksums
assert (bundled / 'codex' / 'agents' / 'architecture_critic.toml').is_file()
assert (bundled / 'codex' / 'agents' / 'redesign_diagnostician.toml').is_file()
assert (bundled / 'skills' / 'planning-with-files' / 'SKILL.md').is_file()
assert (bundled / 'skills' / 'planning-with-files' / 'scripts' / 'session-catchup.py').is_file()
assert (bundled / 'skills' / 'planning-with-files' / 'templates' / 'task_plan.md').is_file()
assert (bundled / 'skills' / 'redesign-diagnostic-playbook' / 'SKILL.md').is_file()
assert SchemaValidator().schema
print('ok')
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


def test_installed_console_script_help_and_skills_list(
    installed_venv: Path, tmp_path: Path
) -> None:
    exe = venv_bin(installed_venv, "dt-builder-research")
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nname='foreign'\n", encoding="utf-8"
    )
    foreign_skill = tmp_path / "app_bundle" / "skills" / "foreign-skill" / "SKILL.md"
    foreign_skill.parent.mkdir(parents=True, exist_ok=True)
    foreign_skill.write_text(
        "---\nname: foreign-skill\ndescription: bogus\n---\n# bogus\n", encoding="utf-8"
    )

    help_result = subprocess.run(
        [str(exe), "--help"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert "build" in help_result.stdout
    assert "skills" in help_result.stdout
    assert "inspect-run" in help_result.stdout

    skills_result = subprocess.run(
        [str(exe), "skills", "list"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert skills_result.returncode == 0, skills_result.stderr
    payload = json.loads(skills_result.stdout)
    skill_names = {item["name"] for item in payload["skills"]}
    assert "reference-family-bitcoin" in skill_names
    assert "blockchain-component-catalog" in skill_names
    assert "foreign-skill" not in skill_names


def test_installed_dt_engine_console_script_help(
    installed_venv: Path, tmp_path: Path
) -> None:
    exe = venv_bin(installed_venv, "dt-engine")
    assert exe.is_file()

    help_result = subprocess.run(
        [str(exe), "--help"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert "Digital twin engine CLI" in help_result.stdout
    assert "build" in help_result.stdout
    assert "skeleton" in help_result.stdout
    assert "optimize" in help_result.stdout
    assert "preflight" in help_result.stdout
    assert "validate" in help_result.stdout


def test_installed_wheel_cli_build_smoke_uses_packaged_assets(
    installed_venv: Path, tmp_path: Path
) -> None:
    fixture_path = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "packaged_build_smoke"
        / "agent_payloads.json"
    )
    output_dir = tmp_path / "run"
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nname='foreign'\n", encoding="utf-8"
    )
    bogus_skill = tmp_path / "app_bundle" / "skills" / "foreign-skill" / "SKILL.md"
    bogus_skill.parent.mkdir(parents=True, exist_ok=True)
    bogus_skill.write_text(
        "---\nname: foreign-skill\ndescription: bogus\n---\n# bogus\n", encoding="utf-8"
    )
    script = temp_script(
        tmp_path,
        "packaged_build_smoke.py",
        f"""
from __future__ import annotations
import json
from pathlib import Path
from dt_builder_research.contracts import StructuredTurnResult
import dt_builder_research.cli as cli_module
from dt_builder_research.pipeline import run_build as real_run_build

fixture = json.loads(Path(r'{fixture_path}').read_text(encoding='utf-8'))

class FixtureAgent:
    def __init__(self, payload):
        self.stage_payloads = {{
            str(stage): [dict(item) for item in items or [] if isinstance(item, dict)]
            for stage, items in dict(payload.get('stage_payloads', {{}}) or {{}}).items()
        }}
    def close(self):
        return None
    def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
        return 'fixture-thread'
    def list_available_skills(self, *, cwd: str, extra_skill_root: str | None = None):
        return []
    def run_structured_turn(self, *, thread_id, prompt_pack, skills, cwd, timeout_seconds=900):
        stage = str(getattr(prompt_pack, 'stage', ''))
        queue = self.stage_payloads.setdefault(stage, [])
        if not queue:
            raise RuntimeError(f'fixture_agent_missing_stage_payload:{{stage}}')
        payload = queue.pop(0)
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id=f'fixture_{{stage}}_{{len(queue)}}',
            stage=stage,
            status='completed',
            final_text=json.dumps(payload, sort_keys=True),
            payload=payload,
        )
    def run_raw_structured_turn(self, *, thread_id, prompt_text, output_schema, cwd, timeout_seconds=900, stage='worker_request'):
        return StructuredTurnResult(thread_id=thread_id, turn_id='fixture_raw', stage=stage, status='completed', final_text='{{}}', payload={{}})


def run_build_with_fixture(**kwargs):
    return real_run_build(agent=FixtureAgent(fixture), **kwargs)

cli_module.run_build = run_build_with_fixture
status = cli_module.main([
    'build',
    '--request', 'Design a Bitcoin digital twin',
    '--output-dir', r'{output_dir}',
    '--candidate-budget', '1',
    '--stage2-max-iterations', '1',
    '--repair-attempts', '0',
    '--disable-stage2-redesign',
])
if status != 0:
    raise SystemExit(status)
run_manifest = json.loads((Path(r'{output_dir}') / 'run.json').read_text(encoding='utf-8'))
assert run_manifest['best_candidate_index'] == 1
assert run_manifest['status'] == 'completed'
assert run_manifest['selected_skills'] == [
    'blockchain-component-catalog',
    'evaluation-normalization',
    'reference-family-bitcoin',
]
print('ok')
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
    assert result.stdout.strip().endswith("ok")
    assert (output_dir / "run.json").is_file()
    assert (output_dir / "deliverables" / "manifest.json").is_file()


def test_installed_wheel_cli_build_smoke_defaults_to_foreign_cwd_runs_dir(
    installed_venv: Path, tmp_path: Path
) -> None:
    fixture_path = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "packaged_build_smoke"
        / "agent_payloads.json"
    )
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nname='foreign'\n", encoding="utf-8"
    )
    bogus_skill = tmp_path / "app_bundle" / "skills" / "foreign-skill" / "SKILL.md"
    bogus_skill.parent.mkdir(parents=True, exist_ok=True)
    bogus_skill.write_text(
        "---\nname: foreign-skill\ndescription: bogus\n---\n# bogus\n", encoding="utf-8"
    )
    script = temp_script(
        tmp_path,
        "packaged_build_default_output_smoke.py",
        f"""
from __future__ import annotations
import json
from pathlib import Path
from dt_builder_research.contracts import StructuredTurnResult
import dt_builder_research.cli as cli_module
from dt_builder_research.pipeline import run_build as real_run_build

fixture = json.loads(Path(r'{fixture_path}').read_text(encoding='utf-8'))

class FixtureAgent:
    def __init__(self, payload):
        self.stage_payloads = {{
            str(stage): [dict(item) for item in items or [] if isinstance(item, dict)]
            for stage, items in dict(payload.get('stage_payloads', {{}}) or {{}}).items()
        }}
    def close(self):
        return None
    def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
        return 'fixture-thread'
    def list_available_skills(self, *, cwd: str, extra_skill_root: str | None = None):
        return []
    def run_structured_turn(self, *, thread_id, prompt_pack, skills, cwd, timeout_seconds=900):
        stage = str(getattr(prompt_pack, 'stage', ''))
        queue = self.stage_payloads.setdefault(stage, [])
        if not queue:
            raise RuntimeError(f'fixture_agent_missing_stage_payload:{{stage}}')
        payload = queue.pop(0)
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id=f'fixture_{{stage}}_{{len(queue)}}',
            stage=stage,
            status='completed',
            final_text=json.dumps(payload, sort_keys=True),
            payload=payload,
        )
    def run_raw_structured_turn(self, *, thread_id, prompt_text, output_schema, cwd, timeout_seconds=900, stage='worker_request'):
        return StructuredTurnResult(thread_id=thread_id, turn_id='fixture_raw', stage=stage, status='completed', final_text='{{}}', payload={{}})


def run_build_with_fixture(**kwargs):
    return real_run_build(agent=FixtureAgent(fixture), **kwargs)

cli_module.run_build = run_build_with_fixture
status = cli_module.main([
    'build',
    '--request', 'Design a Bitcoin digital twin',
    '--candidate-budget', '1',
    '--stage2-max-iterations', '1',
    '--repair-attempts', '0',
    '--disable-stage2-redesign',
])
if status != 0:
    raise SystemExit(status)
runs_dir = Path.cwd() / 'runs'
run_roots = sorted(path for path in runs_dir.glob('run_*') if path.is_dir())
assert len(run_roots) == 1, list(run_roots)
run_dir = run_roots[0]
run_manifest = json.loads((run_dir / 'run.json').read_text(encoding='utf-8'))
assert run_manifest['best_candidate_index'] == 1
assert run_manifest['status'] == 'completed'
assert (run_dir / 'deliverables' / 'manifest.json').is_file()
print(run_dir)
print('ok')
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
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    assert lines[-1] == "ok"
    run_dir = Path(lines[-2])
    assert run_dir.parent == tmp_path / "runs"
    assert (run_dir / "run.json").is_file()
