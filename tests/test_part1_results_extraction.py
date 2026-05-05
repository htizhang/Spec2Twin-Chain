from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts import extract_part1_results


def _write_run(root: Path, config_id: str, mode: str, seed: int, fit: float, wall: float) -> None:
    run_root = root / 'runs' / config_id / mode / f'seed_{seed}'
    (run_root / 'adapter').mkdir(parents=True, exist_ok=True)
    (run_root / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
    (run_root / 'stage1').mkdir(parents=True, exist_ok=True)
    (run_root / 'sweep_entry.json').write_text(
        json.dumps(
            {
                'config_id': config_id,
                'mode': mode,
                'seed': seed,
                'wall_clock_sec': wall,
                'outer_iterations': 2,
                'top_k_exemplars': 1,
                'blocksim_fit_error': fit,
                'fit_error_metrics_compared': 3,
                'stage2_package_path': str((run_root / 'stage2' / 'final_package').resolve()),
                'run_manifest_path': str((run_root / 'run_manifest.json').resolve()),
            }
        ),
        encoding='utf-8',
    )
    (run_root / 'run_manifest.json').write_text(json.dumps({'stage2': {'best_objectives': {'blocksim_fit_error': fit}, 'fit_error_metrics_compared': 3}}), encoding='utf-8')
    (run_root / 'adapter' / 'baseline_kpis.json').write_text(json.dumps({'blocks': 2.0, 'tx_total': 10.0}), encoding='utf-8')
    (run_root / 'stage2' / 'dt_kpis.json').write_text(json.dumps({'blocks': 2.0, 'tx_total': 11.0}), encoding='utf-8')
    (run_root / 'stage1' / 'skeleton_contract.json').write_text(json.dumps({'parameter_bounds': {'block_interval_sec': [10, 16], 'network_latency_ms': [3000, 9000]}}), encoding='utf-8')


def test_extract_results_writes_summary_and_run_rows(tmp_path: Path) -> None:
    _write_run(tmp_path, 'baseline', 'replay', 0, 0.2, 10.0)
    _write_run(tmp_path, 'baseline', 'author', 0, 0.4, 20.0)

    result = extract_part1_results.extract_results(tmp_path)

    payload = json.loads((tmp_path / 'sweep_results.json').read_text(encoding='utf-8'))
    assert result['run_count'] == 2
    assert len(payload['runs']) == 2
    summary_csv = (tmp_path / 'tables' / 'summary.csv').read_text(encoding='utf-8')
    run_rows_csv = (tmp_path / 'tables' / 'run_rows.csv').read_text(encoding='utf-8')
    assert 'baseline,replay,1,0.2' in summary_csv
    assert 'baseline,author,1,0.4' in summary_csv
    assert 'outer_iterations,top_k_exemplars' in run_rows_csv
    assert ',2,1,' in run_rows_csv
    determinism = json.loads((tmp_path / 'tables' / 'replay_determinism.json').read_text(encoding='utf-8'))
    assert determinism['baseline:0']['count'] == 1


def test_extract_results_reads_multi_iteration_manifest_layout(tmp_path: Path) -> None:
    run_root = tmp_path / 'runs' / 'outer' / 'replay' / 'seed_0'
    adapter_dir = run_root / 'adapter'
    stage1_dir = run_root / 'iter_001' / 'stage1'
    stage2_dir = run_root / 'iter_001' / 'stage2'
    adapter_dir.mkdir(parents=True, exist_ok=True)
    stage1_dir.mkdir(parents=True, exist_ok=True)
    (stage2_dir / 'final_package').mkdir(parents=True, exist_ok=True)
    (run_root / 'sweep_entry.json').write_text(
        json.dumps(
            {
                'config_id': 'outer',
                'mode': 'replay',
                'seed': 0,
                'wall_clock_sec': 12.0,
                'outer_iterations': 2,
                'top_k_exemplars': 1,
                'blocksim_fit_error': 0.25,
                'fit_error_metrics_compared': 3,
            }
        ),
        encoding='utf-8',
    )
    (run_root / 'run_manifest.json').write_text(
        json.dumps(
            {
                'outer_iterations': 2,
                'top_k_exemplars': 1,
                'stage1': {'output_dir': str(stage1_dir)},
                'stage2': {
                    'output_dir': str(stage2_dir),
                    'best_objectives': {'blocksim_fit_error': 0.25},
                    'fit_error_metrics_compared': 3,
                },
            }
        ),
        encoding='utf-8',
    )
    (adapter_dir / 'baseline_kpis.json').write_text(json.dumps({'blocks': 2.0, 'tx_total': 10.0}), encoding='utf-8')
    (stage2_dir / 'dt_kpis.json').write_text(json.dumps({'blocks': 2.0, 'tx_total': 12.0}), encoding='utf-8')
    (stage1_dir / 'skeleton_contract.json').write_text(json.dumps({'parameter_bounds': {'block_interval_sec': [10, 16]}}), encoding='utf-8')

    result = extract_part1_results.extract_results(tmp_path)

    payload = json.loads((tmp_path / 'sweep_results.json').read_text(encoding='utf-8'))
    assert result['run_count'] == 1
    assert payload['runs'][0]['outer_iterations'] == 2
    assert payload['runs'][0]['top_k_exemplars'] == 1
    assert payload['runs'][0]['searched_parameter_count'] == 1
