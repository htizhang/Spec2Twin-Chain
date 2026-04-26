from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts import blocksim_adapter


def _write_config(tmp_path: Path, blocksim_root: Path) -> Path:
    config = {
        "blocksim_root": str(blocksim_root),
        "paths": {},
        "simulation": {
            "block_interval_sec": 12.42,
            "block_size_mb": 1.0,
            "block_propagation_delay_sec": 6.0,
            "block_gas_limit": 8000000,
            "block_reward_eth": 2.0,
            "tx_technique": "Light",
            "tx_rate_tps": 20.0,
            "tx_propagation_delay_sec": 3.0,
            "tx_size_mb": 0.000546,
            "sim_time_sec": 500,
            "runs": 1,
            "has_uncles": True,
            "max_uncles": 2,
            "uncle_generations": 7,
            "uncle_reward_eth": 0.0,
            "uncle_inclusion_reward_eth": 0.0625,
            "seed": 0,
            "nodes": [
                {"id": 0, "hash_power": 50.0},
                {"id": 1, "hash_power": 20.0},
                {"id": 2, "hash_power": 30.0},
            ],
        },
    }
    path = tmp_path / "adapter_config.json"
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path


def test_run_adapter_writes_normalized_artifacts(tmp_path: Path, monkeypatch) -> None:
    blocksim_root = tmp_path / "BlockSim"
    blocksim_root.mkdir()
    config_path = _write_config(tmp_path, blocksim_root)

    def fake_copy(_root: Path) -> Path:
        runtime_root = tmp_path / "runtime" / "BlockSim"
        runtime_root.mkdir(parents=True, exist_ok=True)
        return runtime_root

    capture_payload = {
        "reports": [
            {
                "input_config": {
                    "Bsize": 1.0,
                    "nodes": [
                        {"id": 0, "hash_power": 50.0},
                        {"id": 1, "hash_power": 20.0},
                        {"id": 2, "hash_power": 30.0},
                    ],
                },
                "chain": [
                    [0, "genesis", None, 0.0, -1, 0, 0, 0],
                    [1, "b1", "genesis", 12.0, 0, 20, 420000, 1],
                    [2, "b2", "b1", 24.5, 1, 18, 390000, 0],
                ],
            }
        ]
    }

    monkeypatch.setattr(blocksim_adapter, "_copy_blocksim_runtime", fake_copy)
    monkeypatch.setattr(blocksim_adapter, "_run_blocksim_capture", lambda _root, _seed: capture_payload)

    output_dir = tmp_path / "adapter_out"
    result = blocksim_adapter.run_adapter(config_path, output_dir)

    trace_lines = (output_dir / "trace.jsonl").read_text(encoding="utf-8").strip().splitlines()
    baseline = json.loads((output_dir / "baseline_kpis.json").read_text(encoding="utf-8"))
    spec = json.loads((output_dir / "blocksim_spec.json").read_text(encoding="utf-8"))
    metadata = json.loads((output_dir / "adapter_metadata.json").read_text(encoding="utf-8"))

    assert len(trace_lines) == 2
    first_trace = json.loads(trace_lines[0])
    assert first_trace["tx_count"] == 20
    assert first_trace["uncle_count"] == 1
    assert baseline["blocks"] == 2
    assert baseline["tx_total"] == 38
    assert baseline["block_time_avg"] == 12.5
    assert spec["raw"]["Bdelay"] == 6.0
    assert spec["raw"]["Tdelay"] == 3.0
    assert len(spec["raw"]["nodes"]) == 3
    assert metadata["delay_mapping"]["network_latency_ms"] == 6000.0
    assert result["fit_ready"] is True
    assert result["trace_block_count"] == 2


def test_run_adapter_fails_when_capture_has_no_reports(tmp_path: Path, monkeypatch) -> None:
    blocksim_root = tmp_path / "BlockSim"
    blocksim_root.mkdir()
    config_path = _write_config(tmp_path, blocksim_root)

    monkeypatch.setattr(
        blocksim_adapter,
        "_copy_blocksim_runtime",
        lambda _root: (tmp_path / "runtime2" / "BlockSim").mkdir(parents=True, exist_ok=True) or (tmp_path / "runtime2" / "BlockSim"),
    )
    monkeypatch.setattr(blocksim_adapter, "_run_blocksim_capture", lambda _root, _seed: {"reports": []})

    output_dir = tmp_path / "adapter_out"
    try:
        blocksim_adapter.run_adapter(config_path, output_dir)
    except RuntimeError as exc:
        assert "blocksim_capture_produced_no_reports" in str(exc)
    else:
        raise AssertionError("expected adapter to fail on empty capture")
