from __future__ import annotations

# ruff: noqa: E402

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from dt_builder_backend.runtime.metrics.block_metrics import compute_dt_kpis


_CAPTURE_SCRIPT = r"""
from __future__ import annotations
import copy
import json
import random
import sys

import numpy as np

output_path = sys.argv[1]
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0
random.seed(seed)
np.random.seed(seed)

import Main

captured = []
seen = set()


def _input_config_payload():
    p = Main.p
    nodes = []
    for node in getattr(p, 'NODES', []) or []:
        nodes.append(
            {
                'id': getattr(node, 'id', None),
                'hash_power': getattr(node, 'hashPower', None),
            }
        )
    return {
        'model': getattr(p, 'model', None),
        'Binterval': getattr(p, 'Binterval', None),
        'Bsize': getattr(p, 'Bsize', None),
        'Bdelay': getattr(p, 'Bdelay', None),
        'Blimit': getattr(p, 'Blimit', None),
        'Breward': getattr(p, 'Breward', None),
        'Ttechnique': getattr(p, 'Ttechnique', None),
        'Tn': getattr(p, 'Tn', None),
        'Tdelay': getattr(p, 'Tdelay', None),
        'Tsize': getattr(p, 'Tsize', None),
        'simTime': getattr(p, 'simTime', None),
        'Runs': getattr(p, 'Runs', None),
        'hasUncles': getattr(p, 'hasUncles', None),
        'Buncles': getattr(p, 'Buncles', None),
        'Ugenerations': getattr(p, 'Ugenerations', None),
        'Ureward': getattr(p, 'Ureward', None),
        'UIreward': getattr(p, 'UIreward', None),
        'nodes': nodes,
    }


def _snapshot():
    stats = Main.Statistics
    return {
        'input_config': _input_config_payload(),
        'totalBlocks': getattr(stats, 'totalBlocks', None),
        'mainBlocks': getattr(stats, 'mainBlocks', None),
        'totalUncles': getattr(stats, 'totalUncles', None),
        'uncleBlocks': getattr(stats, 'uncleBlocks', None),
        'staleBlocks': getattr(stats, 'staleBlocks', None),
        'uncleRate': getattr(stats, 'uncleRate', None),
        'staleRate': getattr(stats, 'staleRate', None),
        'blocksResults': copy.deepcopy(getattr(stats, 'blocksResults', [])),
        'profits': copy.deepcopy(getattr(stats, 'profits', [])),
        'chain': copy.deepcopy(getattr(stats, 'chain', [])),
        'index': getattr(stats, 'index', None),
    }


def _capture(_fname):
    snap = _snapshot()
    key = json.dumps(snap, sort_keys=True, default=str)
    if key in seen:
        return
    seen.add(key)
    captured.append(snap)


Main.Statistics.print_to_excel = _capture
Main.main()

with open(output_path, 'w', encoding='utf-8') as handle:
    json.dump({'input_config': _input_config_payload(), 'reports': captured}, handle, indent=2)
"""


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, dict):
        raise ValueError(f'JSON object required: {path}')
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding='utf-8')


def _resolve_path(base: Path, raw: str | None) -> Path:
    if not raw:
        raise ValueError('expected path value')
    candidate = Path(str(raw)).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    base_resolved = (base / candidate).resolve()
    if base_resolved.exists():
        return base_resolved
    return (REPO_ROOT / candidate).resolve()


def load_adapter_config(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path).resolve()
    payload = _read_json(path)
    base = path.parent
    paths = dict(payload.get('paths', {}) or {})
    resolved = dict(payload)
    resolved['config_path'] = str(path)
    resolved['blocksim_root'] = str(_resolve_path(base, str(payload.get('blocksim_root') or '')))
    resolved['paths'] = {
        key: str(_resolve_path(base, str(value)))
        for key, value in paths.items()
        if value
    }
    return resolved


def _format_value(value: Any) -> str:
    if isinstance(value, str):
        return repr(value)
    return repr(value)


def render_inputs_config(simulation: Mapping[str, Any]) -> str:
    nodes = list(simulation.get('nodes', []) or [])
    node_lines = []
    for node in nodes:
        node_lines.append(
            f"        Node(id={int(node.get('id', 0))}, hashPower={float(node.get('hash_power', 0.0))})"
        )
    node_payload = ',\n'.join(node_lines)
    return f'''class InputsConfig:\n\n    model = 2\n\n    if model == 2:\n        Binterval = {_format_value(float(simulation.get('block_interval_sec', 12.42)))}\n        Bsize = {_format_value(float(simulation.get('block_size_mb', 1.0)))}\n        Blimit = {_format_value(int(simulation.get('block_gas_limit', 8000000)))}\n        Bdelay = {_format_value(float(simulation.get('block_propagation_delay_sec', 6.0)))}\n        Breward = {_format_value(float(simulation.get('block_reward_eth', 2.0)))}\n\n        hasTrans = True\n        Ttechnique = {_format_value(str(simulation.get('tx_technique', 'Light')))}\n        Tn = {_format_value(float(simulation.get('tx_rate_tps', 20.0)))}\n        Tdelay = {_format_value(float(simulation.get('tx_propagation_delay_sec', 3.0)))}\n        Tsize = {_format_value(float(simulation.get('tx_size_mb', 0.000546)))}\n\n        hasUncles = {_format_value(bool(simulation.get('has_uncles', True)))}\n        Buncles = {_format_value(int(simulation.get('max_uncles', 2)))}\n        Ugenerations = {_format_value(int(simulation.get('uncle_generations', 7)))}\n        Ureward = {_format_value(float(simulation.get('uncle_reward_eth', 0.0)))}\n        UIreward = {_format_value(float(simulation.get('uncle_inclusion_reward_eth', 0.0625)))}\n\n        Nn = {_format_value(len(nodes))}\n        NODES = []\n        from Models.Ethereum.Node import Node\n        NODES = [\n{node_payload}\n        ]\n\n        simTime = {_format_value(int(simulation.get('sim_time_sec', 500)))}\n        Runs = {_format_value(int(simulation.get('runs', 1)))}\n'''


def _copy_blocksim_runtime(blocksim_root: Path) -> Path:
    parent = Path(tempfile.mkdtemp(prefix='blocksim_runtime_'))
    runtime_root = parent / 'BlockSim'
    shutil.copytree(blocksim_root, runtime_root)
    return runtime_root


def _run_blocksim_capture(runtime_root: Path, seed: int) -> dict[str, Any]:
    capture_script = runtime_root / '__capture_run.py'
    capture_script.write_text(_CAPTURE_SCRIPT, encoding='utf-8')
    output_path = runtime_root / 'captured_output.json'
    env = os.environ.copy()
    result = subprocess.run(
        [sys.executable, str(capture_script), str(output_path), str(int(seed))],
        cwd=str(runtime_root),
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(
            'blocksim_capture_failed:'
            f'returncode={result.returncode};stdout={result.stdout};stderr={result.stderr}'
        )
    return _read_json(output_path)


def _coerce_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _non_genesis_chain_rows(chain_rows: list[Any]) -> list[list[Any]]:
    filtered: list[list[Any]] = []
    for row in chain_rows:
        if not isinstance(row, list):
            continue
        if len(row) < 6:
            continue
        depth = _coerce_float(row[0])
        if depth is not None and depth <= 0:
            continue
        filtered.append(row)
    return filtered


def _block_history_from_report(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    input_config = dict(report.get('input_config', {}) or {})
    chain_rows = _non_genesis_chain_rows(list(report.get('chain', []) or []))
    block_size_mb = _coerce_float(input_config.get('Bsize'))
    default_size_bytes = (
        int(round(block_size_mb * 1024 * 1024)) if block_size_mb is not None else None
    )
    total_hash_rate = sum(
        float(node.get('hash_power', 0.0))
        for node in list(input_config.get('nodes', []) or [])
        if isinstance(node, Mapping)
    )
    block_history: list[dict[str, Any]] = []
    for row in chain_rows:
        timestamp = _coerce_float(row[3])
        tx_count = int(_coerce_float(row[5]) or 0)
        total_gas_used = _coerce_float(row[6]) if len(row) > 6 else None
        uncle_count = int(_coerce_float(row[7]) or 0) if len(row) > 7 else 0
        block_history.append(
            {
                'tick': int(_coerce_float(row[0]) or len(block_history) + 1),
                'block_number': int(_coerce_float(row[0]) or len(block_history) + 1),
                'block_id': row[1],
                'previous_block': row[2],
                'block_timestamp': timestamp if timestamp is not None else float(len(block_history) + 1),
                'miner_id': row[4],
                'tx_count': tx_count,
                'transaction_count': tx_count,
                'size_bytes': default_size_bytes,
                'total_fees': 0.0,
                'total_gas_used': total_gas_used or 0.0,
                'uncle_count': uncle_count,
                'hash_rate': total_hash_rate or None,
            }
        )
    return block_history


def _baseline_kpis_from_history(block_history: list[dict[str, Any]]) -> dict[str, Any]:
    kpis = compute_dt_kpis(block_history, block_schema_id='evm_pow_block_v1')
    allow = {
        'blocks',
        'tx_total',
        'tx_avg_per_block',
        'tps',
        'block_time_avg',
        'block_time_p95',
        'block_time_p99',
        'total_gas_used',
        'uncle_count_total',
        'uncle_rate',
    }
    filtered = {
        key: value
        for key, value in kpis.items()
        if key in allow and isinstance(value, (int, float))
    }
    if 'blocks' not in filtered:
        filtered['blocks'] = float(len(block_history))
    return filtered


def _build_blocksim_spec_payload(simulation: Mapping[str, Any], block_history: list[dict[str, Any]]) -> dict[str, Any]:
    nodes = [
        {
            'id': int(node.get('id', 0)),
            'hash_power': float(node.get('hash_power', 0.0)),
        }
        for node in list(simulation.get('nodes', []) or [])
        if isinstance(node, Mapping)
    ]
    return {
        'model': 'ethereum',
        'consensus': {
            'type': 'proof_of_work',
            'interval_sec': float(simulation.get('block_interval_sec', 12.42)),
            'block_propagation_delay_sec': float(simulation.get('block_propagation_delay_sec', 6.0)),
            'max_uncles': int(simulation.get('max_uncles', 2)),
        },
        'block_size_mb': float(simulation.get('block_size_mb', 1.0)),
        'tx_model': {
            'technique': str(simulation.get('tx_technique', 'Light')),
            'rate': float(simulation.get('tx_rate_tps', 20.0)),
            'tx_delay_sec': float(simulation.get('tx_propagation_delay_sec', 3.0)),
            'size_mb': float(simulation.get('tx_size_mb', 0.000546)),
            'block_gas_limit': int(simulation.get('block_gas_limit', 8000000)),
        },
        'sim_time_sec': int(simulation.get('sim_time_sec', max(1, len(block_history)))),
        'runs': int(simulation.get('runs', 1)),
        'raw': {
            'Bdelay': float(simulation.get('block_propagation_delay_sec', 6.0)),
            'Blimit': int(simulation.get('block_gas_limit', 8000000)),
            'Tdelay': float(simulation.get('tx_propagation_delay_sec', 3.0)),
            'Breward': float(simulation.get('block_reward_eth', 2.0)),
            'hasUncles': bool(simulation.get('has_uncles', True)),
            'Buncles': int(simulation.get('max_uncles', 2)),
            'Ugenerations': int(simulation.get('uncle_generations', 7)),
            'Ureward': float(simulation.get('uncle_reward_eth', 0.0)),
            'UIreward': float(simulation.get('uncle_inclusion_reward_eth', 0.0625)),
            'nodes': nodes,
            'block_history_rows': len(block_history),
        },
    }


def run_adapter(config_path: str | Path, output_dir: str | Path) -> dict[str, Any]:
    config = load_adapter_config(config_path)
    output_root = Path(output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    blocksim_root = Path(str(config['blocksim_root']))
    if not blocksim_root.exists():
        raise FileNotFoundError(f'BlockSim root not found: {blocksim_root}')

    simulation = dict(config.get('simulation', {}) or {})
    seed = int(simulation.get('seed', 0))
    runtime_root = _copy_blocksim_runtime(blocksim_root)
    inputs_config_text = render_inputs_config(simulation)
    try:
        inputs_config_path = runtime_root / 'InputsConfig.py'
        inputs_config_path.write_text(inputs_config_text, encoding='utf-8')
        capture = _run_blocksim_capture(runtime_root, seed)
    finally:
        shutil.rmtree(runtime_root.parent, ignore_errors=True)

    reports = list(capture.get('reports', []) or [])
    if not reports:
        raise RuntimeError('blocksim_capture_produced_no_reports')
    report = reports[-1]
    block_history = _block_history_from_report(report)
    if not block_history:
        raise RuntimeError('blocksim_capture_produced_no_non_genesis_blocks')

    baseline_kpis = _baseline_kpis_from_history(block_history)
    blocksim_spec = _build_blocksim_spec_payload(simulation, block_history)
    metadata = {
        'config_path': str(config['config_path']),
        'blocksim_root': str(blocksim_root.resolve()),
        'seed': seed,
        'simulation': copy.deepcopy(simulation),
        'captured_report_count': len(reports),
        'trace_block_count': len(block_history),
        'baseline_keys': sorted(baseline_kpis.keys()),
        'delay_mapping': {
            'Bdelay_seconds': float(simulation.get('block_propagation_delay_sec', 6.0)),
            'network_latency_ms': float(simulation.get('block_propagation_delay_sec', 6.0)) * 1000.0,
            'Tdelay_seconds': float(simulation.get('tx_propagation_delay_sec', 3.0)),
        },
        'captured_input_config': report.get('input_config', {}),
    }

    generated_inputs = output_root / 'inputs_config.py'
    generated_inputs.write_text(inputs_config_text, encoding='utf-8')
    trace_path = output_root / 'trace.jsonl'
    with trace_path.open('w', encoding='utf-8') as handle:
        for record in block_history:
            handle.write(json.dumps(record, sort_keys=True) + '\n')
    baseline_path = output_root / 'baseline_kpis.json'
    _write_json(baseline_path, baseline_kpis)
    spec_path = output_root / 'blocksim_spec.json'
    _write_json(spec_path, blocksim_spec)
    metadata_path = output_root / 'adapter_metadata.json'
    _write_json(metadata_path, metadata)
    raw_capture_path = output_root / 'captured_report.json'
    _write_json(raw_capture_path, dict(report))

    return {
        'inputs_config_path': str(generated_inputs),
        'trace_path': str(trace_path),
        'baseline_kpis_path': str(baseline_path),
        'blocksim_spec_path': str(spec_path),
        'metadata_path': str(metadata_path),
        'raw_capture_path': str(raw_capture_path),
        'trace_block_count': len(block_history),
        'baseline_keys': sorted(baseline_kpis.keys()),
        'fit_ready': bool(baseline_kpis),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Run BlockSim externally and normalize Part 1 artifacts.')
    parser.add_argument('--config', required=True, help='Path to adapter_config.json')
    parser.add_argument('--output-dir', required=True, help='Destination directory for normalized artifacts')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_adapter(args.config, args.output_dir)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
