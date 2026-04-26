from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from paper_experiments.scripts import run_part1_calibration as wrapper


class _FakePackage:
    def __init__(self, revision: int = 1) -> None:
        self.revision = revision

    def to_dict(self) -> dict[str, object]:
        return {"revision": self.revision}


class _FakeCompiledPackage:
    def __init__(self) -> None:
        self.baseline_kpis = {}
        self.runtime_requirements = {}
        self.scoring_plan = {"primary_progress_metric": "blocksim_fit_error"}
        self.custom_components = []
        self.content_hash = "compiled_hash"
        self.skeleton_contract = {"skeleton_id": "skel_1"}


class _FakeCompileArtifacts:
    def __init__(self) -> None:
        self.compiled_package = _FakeCompiledPackage()


def _write_common_config(tmp_path: Path) -> Path:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    requirements_path = config_dir / "requirements.json"
    requirements_path.write_text(
        json.dumps(
            {
                "chain_profile": "evm_pow",
                "paper_context": {"scope": "part1", "protocol_context_markdown": ""},
                "enable_structural_feedback_loop": False,
                "structural_feedback_use_llm": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    template_path = config_dir / "resolved_requirements.template.json"
    template_path.write_text(
        json.dumps(
            {
                "chain_profile": "evm_pow",
                "paper_context": {"scope": "part1", "protocol_context_markdown": "{{protocol_context_markdown}}"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    protocol_context_path = config_dir / "protocol_context.md"
    protocol_context_path.write_text("Part 1 protocol context", encoding="utf-8")
    config_path = config_dir / "adapter_config.json"
    config_path.write_text(
        json.dumps(
            {
                "blocksim_root": str(tmp_path / "BlockSim"),
                "paths": {
                    "requirements": str(requirements_path),
                    "resolved_requirements_template": str(template_path),
                    "protocol_context": str(protocol_context_path),
                },
                "stage1": {"duration": "trace_block_count", "worker": "codex", "model": "gpt-5.4", "reasoning_effort": "high"},
                "stage2": {"max_iterations": 2, "seed": 7},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return config_path


def _write_adapter_outputs(adapter_dir: Path) -> dict[str, str | int | bool]:
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "inputs_config.py").write_text("class InputsConfig:\n    model = 2\n", encoding="utf-8")
    (adapter_dir / "blocksim_spec.json").write_text(
        json.dumps({"model": "ethereum", "raw": {"Bdelay": 6.0, "Tdelay": 3.0}}),
        encoding="utf-8",
    )
    (adapter_dir / "trace.jsonl").write_text(
        "{\"tick\": 1, \"block_timestamp\": 12.0, \"tx_count\": 10}\n",
        encoding="utf-8",
    )
    (adapter_dir / "baseline_kpis.json").write_text(
        json.dumps({"blocks": 1, "tx_total": 10, "block_time_avg": 12.0}),
        encoding="utf-8",
    )
    (adapter_dir / "adapter_metadata.json").write_text(
        json.dumps({"trace_block_count": 1, "delay_mapping": {"network_latency_ms": 6000.0}}),
        encoding="utf-8",
    )
    return {
        "inputs_config_path": str(adapter_dir / "inputs_config.py"),
        "blocksim_spec_path": str(adapter_dir / "blocksim_spec.json"),
        "trace_path": str(adapter_dir / "trace.jsonl"),
        "baseline_kpis_path": str(adapter_dir / "baseline_kpis.json"),
        "metadata_path": str(adapter_dir / "adapter_metadata.json"),
        "trace_block_count": 1,
        "fit_ready": True,
    }


def test_run_part1_calibration_replay_mode_uses_structured_stage1(tmp_path: Path, monkeypatch) -> None:
    config_path = _write_common_config(tmp_path)
    stage1_calls: dict[str, object] = {}
    stage2_calls: dict[str, object] = {}

    monkeypatch.setattr(wrapper, "run_adapter", lambda _config, output_dir: _write_adapter_outputs(Path(output_dir)))
    monkeypatch.setattr(wrapper, "write_authored_package", lambda package, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(wrapper, "write_compiled_package", lambda artifacts, destination: Path(destination).mkdir(parents=True, exist_ok=True))

    def fake_stage1(*, bundle, manifest_path, worker_runtime=None):
        stage1_calls["bundle"] = bundle
        stage1_calls["manifest_path"] = manifest_path
        stage1_calls["worker_runtime"] = worker_runtime
        return SimpleNamespace(
            authored_package=_FakePackage(revision=1),
            compiled_artifacts=_FakeCompileArtifacts(),
            orchestrator_worker=None,
        )

    def fake_stage2(*, authored_package, compiled_package, baseline_kpis, extra_requirements, max_iterations, seed, redesign_worker, redesign_context):
        stage2_calls["baseline_kpis"] = baseline_kpis
        stage2_calls["extra_requirements"] = extra_requirements
        stage2_calls["max_iterations"] = max_iterations
        stage2_calls["seed"] = seed
        stage2_calls["redesign_worker"] = redesign_worker
        return SimpleNamespace(
            summary={"best_iteration_index": 0, "best_objectives": {"blocksim_fit_error": 0.1}},
            best_simulation={"fit_error_metrics_compared": 3, "dt_kpis": {"blocks": 1}, "dt_block_history": [{"tick": 1}]},
            package_revisions={1: _FakePackage(revision=1)},
            final_package=_FakePackage(revision=1),
            final_compiled_artifacts=_FakeCompileArtifacts(),
        )

    monkeypatch.setattr(wrapper, "run_structured_stage1_pipeline", fake_stage1)
    monkeypatch.setattr(wrapper, "run_stage2_package_pipeline", fake_stage2)

    result = wrapper.run_part1_calibration(config_path, tmp_path / "run", mode="replay")

    bundle = stage1_calls["bundle"]
    assert bundle.use_llm is False
    assert bundle.duration == 1
    assert bundle.skip_calibration is False
    assert stage1_calls["worker_runtime"] is None
    assert stage2_calls["redesign_worker"] is None
    assert stage2_calls["baseline_kpis"]["blocks"] == 1
    assert stage2_calls["extra_requirements"]["paper_context"]["protocol_context_markdown"] == "Part 1 protocol context"
    assert stage2_calls["extra_requirements"]["structural_feedback_use_llm"] is False
    assert result["stage2"]["fit_error_metrics_compared"] == 3


def test_run_part1_calibration_author_mode_runs_preflight_and_worker_setup(tmp_path: Path, monkeypatch) -> None:
    config_path = _write_common_config(tmp_path)
    calls: dict[str, object] = {}

    monkeypatch.setattr(wrapper, "run_adapter", lambda _config, output_dir: _write_adapter_outputs(Path(output_dir)))
    monkeypatch.setattr(wrapper, "write_authored_package", lambda package, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(wrapper, "write_compiled_package", lambda artifacts, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    def fake_preflight(**kwargs):
        calls["preflight"] = kwargs
        return {"ok": True, "require_worker": kwargs.get("require_worker", False)}

    monkeypatch.setattr(wrapper, "run_preflight", fake_preflight)
    monkeypatch.setattr(
        wrapper,
        "create_worker_runtime",
        lambda worker, model=None, reasoning_effort=None: SimpleNamespace(
            worker_name=worker,
            client=object(),
            bundle_paths=("bundle",),
            bundle_manifest_path="manifest.json",
            runtime_root="runtime-root",
        ),
    )

    def fake_stage1(*, bundle, manifest_path, worker_runtime=None):
        calls["bundle"] = bundle
        calls["worker_runtime"] = worker_runtime
        return SimpleNamespace(
            authored_package=_FakePackage(revision=1),
            compiled_artifacts=_FakeCompileArtifacts(),
            orchestrator_worker=worker_runtime.worker_name if worker_runtime is not None else None,
        )

    monkeypatch.setattr(wrapper, "run_structured_stage1_pipeline", fake_stage1)
    monkeypatch.setattr(
        wrapper,
        "run_stage2_package_pipeline",
        lambda **kwargs: SimpleNamespace(
            summary={"best_iteration_index": 0, "best_objectives": {"blocksim_fit_error": 0.2}},
            best_simulation={"fit_error_metrics_compared": 2, "dt_kpis": {"blocks": 1}, "dt_block_history": [{"tick": 1}]},
            package_revisions={1: _FakePackage(revision=1)},
            final_package=_FakePackage(revision=1),
            final_compiled_artifacts=_FakeCompileArtifacts(),
        ),
    )

    result = wrapper.run_part1_calibration(config_path, tmp_path / "run_author", mode="author")

    assert calls["bundle"].use_llm is True
    assert calls["bundle"].skip_calibration is False
    assert calls["worker_runtime"].worker_name == "codex"
    assert calls["preflight"]["require_worker"] is True
    assert result["author_preflight"]["require_worker"] is True
