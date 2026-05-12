from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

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
        json.dumps(
            {
                "model": "ethereum",
                "consensus": {
                    "type": "proof_of_work",
                    "interval_sec": 12.42,
                    "block_propagation_delay_sec": 6.0,
                    "max_uncles": 2,
                },
                "tx_model": {
                    "rate": 20.0,
                    "tx_delay_sec": 3.0,
                    "block_gas_limit": 8_000_000,
                    "size_mb": 0.000546,
                    "technique": "Light",
                },
                "block_size_mb": 1.0,
                "sim_time_sec": 500,
                "runs": 1,
                "raw": {
                    "Bdelay": 6.0,
                    "Tdelay": 3.0,
                    "Ugenerations": 7,
                    "Ureward": 0.0,
                    "UIreward": 0.0625,
                    "nodes": [
                        {"id": 0, "hash_power": 50.0},
                        {"id": 1, "hash_power": 20.0},
                        {"id": 2, "hash_power": 30.0},
                    ],
                },
            }
        ),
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
        json.dumps(
            {
                "trace_block_count": 1,
                "delay_mapping": {"network_latency_ms": 6000.0},
                "simulation": {"sim_time_sec": 500, "tx_rate_tps": 20.0, "seed": 0},
            }
        ),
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


def test_run_part1_calibration_replay_mode_uses_request_native_stage1(tmp_path: Path, monkeypatch) -> None:
    config_path = _write_common_config(tmp_path)
    stage1_calls: dict[str, Any] = {}
    stage2_calls: dict[str, Any] = {}

    monkeypatch.setattr(wrapper, "run_adapter", lambda _config, output_dir: _write_adapter_outputs(Path(output_dir)))
    monkeypatch.setattr(wrapper, "write_authored_package", lambda package, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(wrapper, "write_compiled_package", lambda artifacts, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(
        wrapper,
        "run_structured_stage1_pipeline",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("structured Stage 1 lane must not be called")),
        raising=False,
    )

    def fake_stage1(
        *,
        request_text,
        attachments,
        manifest_path,
        worker_runtime,
        requirements,
        baseline_kpis,
        agentic_authoring_mode,
        enable_custom_runtime,
        benchmark_metadata,
    ):
        stage1_calls["request_text"] = request_text
        stage1_calls["attachments"] = tuple(attachments)
        stage1_calls["manifest_path"] = manifest_path
        stage1_calls["worker_runtime"] = worker_runtime
        stage1_calls["requirements"] = requirements
        stage1_calls["baseline_kpis"] = baseline_kpis
        stage1_calls["agentic_authoring_mode"] = agentic_authoring_mode
        stage1_calls["enable_custom_runtime"] = enable_custom_runtime
        stage1_calls["benchmark_metadata"] = benchmark_metadata
        return SimpleNamespace(
            authored_package=_FakePackage(revision=1),
            compiled_artifacts=_FakeCompileArtifacts(),
            orchestrator_worker=worker_runtime.worker_name,
            verifier_worker=worker_runtime.worker_name,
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

    monkeypatch.setattr(wrapper, "run_stage1_package_pipeline", fake_stage1, raising=False)
    monkeypatch.setattr(wrapper, "run_stage2_package_pipeline", fake_stage2)

    output_dir = tmp_path / "run"
    stale_structured_manifest = output_dir / "structured_stage1_manifest.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    stale_structured_manifest.write_text("{}", encoding="utf-8")

    result = wrapper.run_part1_calibration(config_path, output_dir, mode="replay")

    assert "request-native Part 1" in str(stage1_calls["request_text"])
    attachment_names = {Path(str(path)).name for path in stage1_calls["attachments"]}
    assert {
        "blocksim_spec.json",
        "trace.jsonl",
        "baseline_kpis.json",
        "resolved_requirements.json",
    }.issubset(attachment_names)
    assert Path(str(stage1_calls["manifest_path"])).name == "request_stage1_manifest.json"
    assert stage1_calls["worker_runtime"].worker_name == "part1_replay"
    assert stage1_calls["requirements"]["paper_context"]["protocol_context_markdown"] == "Part 1 protocol context"
    assert stage1_calls["requirements"]["max_ticks"] == 1
    assert stage1_calls["requirements"]["duration_ticks"] == 1
    reference = stage1_calls["requirements"]["blocksim_reference"]
    assert reference["transactions"]["tx_rate_tps"] == 20.0
    assert reference["simulation"]["sim_time_sec"] == 500
    assert reference["simulation"]["trace_block_count"] == 1
    assert reference["network"]["block_propagation_delay_sec"] == 6.0
    assert reference["network"]["tx_propagation_delay_sec"] == 3.0
    assert reference["mining"]["hash_power_distribution"] == [50.0, 20.0, 30.0]
    assert stage1_calls["requirements"]["target_kpis"]["tx_total"] == 10
    assert stage1_calls["requirements"]["evaluation_targets"]["kpi_names"] == [
        "block_time_avg",
        "blocks",
        "tx_total",
    ]
    assert (
        stage1_calls["requirements"]["component_overrides"]["mempool"]["fixed_context"][
            "reference_tx_rate_tps"
        ]
        == 20.0
    )
    assert "blocksim_reference" in str(stage1_calls["request_text"])
    assert "reference_tx_rate_tps" in str(stage1_calls["request_text"])
    assert "evaluation_targets" in str(stage1_calls["request_text"])
    assert stage1_calls["baseline_kpis"]["blocks"] == 1
    assert stage1_calls["agentic_authoring_mode"] == "off"
    assert stage1_calls["enable_custom_runtime"] is False
    assert stage1_calls["benchmark_metadata"]["paper_experiment"] == "part1_calibration"
    assert stage2_calls["redesign_worker"] is None
    assert stage2_calls["baseline_kpis"]["blocks"] == 1
    assert stage2_calls["extra_requirements"]["paper_context"]["protocol_context_markdown"] == "Part 1 protocol context"
    assert stage2_calls["extra_requirements"]["structural_feedback_use_llm"] is False
    assert stage2_calls["extra_requirements"]["max_ticks"] == 1
    assert stage2_calls["extra_requirements"]["duration_ticks"] == 1
    assert stage2_calls["extra_requirements"]["blocksim_reference"]["simulation"]["sim_time_sec"] == 500
    assert stage2_calls["extra_requirements"]["target_kpis"]["blocks"] == 1
    resolved_payload = json.loads((output_dir / "resolved_requirements.json").read_text(encoding="utf-8"))
    assert resolved_payload["max_ticks"] == 1
    assert resolved_payload["duration_ticks"] == 1
    assert resolved_payload["blocksim_reference"]["transactions"]["tx_rate_tps"] == 20.0
    assert resolved_payload["evaluation_targets"]["kpi_values"]["blocks"] == 1
    assert result["request_manifest_path"].endswith("request_stage1_manifest.json")
    assert result["structured_manifest_path"] is None
    assert not stale_structured_manifest.exists()
    assert result["stage1"]["pipeline_surface"] == "request_native"
    assert result["stage1"]["orchestrator_worker"] == "part1_replay"
    assert result["stage2"]["fit_error_metrics_compared"] == 3


def test_run_part1_calibration_author_mode_runs_preflight_and_worker_setup(tmp_path: Path, monkeypatch) -> None:
    config_path = _write_common_config(tmp_path)
    calls: dict[str, Any] = {}

    monkeypatch.setattr(wrapper, "run_adapter", lambda _config, output_dir: _write_adapter_outputs(Path(output_dir)))
    monkeypatch.setattr(wrapper, "write_authored_package", lambda package, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(wrapper, "write_compiled_package", lambda artifacts, destination: Path(destination).mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(
        wrapper,
        "run_structured_stage1_pipeline",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("structured Stage 1 lane must not be called")),
        raising=False,
    )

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

    def fake_stage1(
        *,
        request_text,
        attachments,
        manifest_path,
        worker_runtime,
        requirements,
        baseline_kpis,
        agentic_authoring_mode,
        enable_custom_runtime,
        benchmark_metadata,
    ):
        calls["request_text"] = request_text
        calls["attachments"] = tuple(attachments)
        calls["manifest_path"] = manifest_path
        calls["worker_runtime"] = worker_runtime
        calls["requirements"] = requirements
        calls["baseline_kpis"] = baseline_kpis
        calls["agentic_authoring_mode"] = agentic_authoring_mode
        calls["enable_custom_runtime"] = enable_custom_runtime
        calls["benchmark_metadata"] = benchmark_metadata
        return SimpleNamespace(
            authored_package=_FakePackage(revision=1),
            compiled_artifacts=_FakeCompileArtifacts(),
            orchestrator_worker=worker_runtime.worker_name if worker_runtime is not None else None,
            verifier_worker=worker_runtime.worker_name if worker_runtime is not None else None,
        )

    monkeypatch.setattr(wrapper, "run_stage1_package_pipeline", fake_stage1, raising=False)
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

    assert "request-native Part 1" in str(calls["request_text"])
    assert Path(str(calls["manifest_path"])).name == "request_stage1_manifest.json"
    assert calls["worker_runtime"].worker_name == "codex"
    assert calls["baseline_kpis"]["blocks"] == 1
    assert calls["agentic_authoring_mode"] == "off"
    assert calls["enable_custom_runtime"] is False
    assert calls["preflight"]["require_worker"] is True
    assert any(str(path).endswith("request_stage1_manifest.json") for path in calls["preflight"]["input_paths"])
    assert result["stage1"]["pipeline_surface"] == "request_native"
    assert result["author_preflight"]["require_worker"] is True
