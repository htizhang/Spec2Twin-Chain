from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from dt_builder_research import cli
from dt_builder_research.pipeline import run_build

from tests.fixture_agent_support import FixtureAgent


FIXTURE_PATH = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "end_to_end_fixture"
    / "agent_payloads.json"
)


def test_cli_build_forwards_reasoning_effort(monkeypatch, capsys) -> None:
    captured: dict[str, object] = {}

    class _FakeBuildResult:
        def to_dict(self) -> dict[str, object]:
            return {"status": "ok"}

    def fake_run_build(**kwargs):
        captured.update(kwargs)
        return _FakeBuildResult()

    monkeypatch.setattr(cli, "run_build", fake_run_build)
    parser = cli.create_parser()
    args = parser.parse_args(
        [
            "build",
            "--request",
            "Calibrate Ethereum PoW",
            "--reasoning-effort",
            "high",
        ]
    )

    assert args.command_fn(args) == 0
    assert captured["reasoning_effort"] == "high"
    stdout = capsys.readouterr().out
    assert '"status": "ok"' in stdout


def test_run_build_persists_reasoning_effort_in_manifest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}
    artifact = SimpleNamespace(
        baseline_kpis={"blocks": 100},
        content_hash="compiled-hash",
        to_dict=lambda: {"content_hash": "compiled-hash", "baseline_kpis": {"blocks": 100}},
    )

    class _FakeAgent:
        def __init__(self, config):
            captured["config"] = config
            self._fixture = FixtureAgent.from_path(FIXTURE_PATH)

        def close(self) -> None:
            return None

        def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
            return self._fixture.start_thread(
                cwd=cwd,
                developer_instructions=developer_instructions,
            )

        def list_available_skills(self, *, cwd: str, extra_skill_root: str | None = None):
            return self._fixture.list_available_skills(
                cwd=cwd,
                extra_skill_root=extra_skill_root,
            )

        def run_structured_turn(
            self,
            *,
            thread_id: str,
            prompt_pack,
            skills,
            cwd: str,
            timeout_seconds: int = 900,
        ):
            return self._fixture.run_structured_turn(
                thread_id=thread_id,
                prompt_pack=prompt_pack,
                skills=skills,
                cwd=cwd,
                timeout_seconds=timeout_seconds,
            )

    def fake_compile(**kwargs):
        return {
            "authored_package": SimpleNamespace(to_dict=lambda: {"candidate_index": 1}),
            "compiled_artifacts": SimpleNamespace(compiled_package=artifact, compile_report={}),
            "compiled_skeleton": {"chain_profile": "bitcoin"},
            "design_brief": SimpleNamespace(to_dict=lambda: {}),
            "problem_formulation": SimpleNamespace(to_dict=lambda: {}),
            "evaluation_contract": SimpleNamespace(to_dict=lambda: {}),
            "request_envelope": SimpleNamespace(to_dict=lambda: {}),
            "evidence_pack": SimpleNamespace(to_dict=lambda: {}),
            "baseline_kpis": {"blocks": 100},
            "custom_components": tuple(),
        }

    def fake_stage2(**kwargs):
        return SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"dt_kpis": {"blocks": 100}, "fit_error_metrics_compared": 1},
            final_package=SimpleNamespace(revision=1),
            package_revisions={1: SimpleNamespace(revision=1)},
            final_compiled_artifacts=SimpleNamespace(
                compiled_package=artifact
            ),
            final_compiled_package=artifact,
        )

    def fake_score_report(*, compiled_package, best_record, summary):
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr("dt_builder_research.pipeline.CodexAppServerAgent", _FakeAgent)
    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline",
        fake_stage2,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        fake_score_report,
    )

    result = run_build(
        request_text="Design a Bitcoin digital twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        repair_attempts=0,
        reasoning_effort="high",
    )

    assert captured["config"].reasoning_effort == "high"
    manifest = json.loads(Path(result.run_manifest_path).read_text(encoding="utf-8"))
    assert manifest["metadata"]["reasoning_effort"] == "high"
