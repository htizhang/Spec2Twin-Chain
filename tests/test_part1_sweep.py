from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts import run_part1_sweep


def _write_matrix(tmp_path: Path) -> Path:
    base_config = tmp_path / 'base_config.json'
    base_config.write_text(json.dumps({'simulation': {'seed': 0}, 'stage2': {'seed': 0}}), encoding='utf-8')
    matrix = {
        'base_config_path': str(base_config),
        'modes': ['replay', 'author'],
        'seeds': [0, 1],
        'parallel_replay_workers': 2,
        'configs': [
            {'config_id': 'baseline', 'base_config_path': str(base_config), 'config_overrides': {}, 'notes': 'base'},
            {'config_id': 'variant', 'base_config_path': str(base_config), 'config_overrides': {'simulation': {'block_interval_sec': 10.0}}, 'notes': 'variant'},
        ],
    }
    matrix_path = tmp_path / 'matrix.json'
    matrix_path.write_text(json.dumps(matrix, indent=2), encoding='utf-8')
    return matrix_path


def test_run_sweep_smoke_creates_two_mode_entries(tmp_path: Path, monkeypatch) -> None:
    matrix_path = _write_matrix(tmp_path)
    calls: list[tuple[str, str]] = []

    def fake_run(config_path, output_dir, mode='replay', **_kwargs):
        calls.append((str(config_path), mode))
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
        (out / 'run_manifest.json').write_text(json.dumps({'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}), encoding='utf-8')
        return {
            'stage2': {
                'best_objectives': {'blocksim_fit_error': 0.2, 'constraint_satisfaction_ratio': 1.0},
                'fit_error_metrics_compared': 4,
            }
        }

    monkeypatch.setattr(run_part1_sweep, '_invoke_single_run', fake_run)

    result = run_part1_sweep.run_sweep(matrix_path, results_root=tmp_path / 'results', smoke=True)

    assert result['run_count'] == 2
    assert sorted(mode for _, mode in calls) == ['author', 'replay']
    entry = json.loads((tmp_path / 'results' / 'runs' / 'baseline' / 'replay' / 'seed_0' / 'sweep_entry.json').read_text(encoding='utf-8'))
    assert entry['stage2_package_path'].endswith('stage2\\final_package') or entry['stage2_package_path'].endswith('stage2/final_package')
    assert (tmp_path / 'results' / 'sweep_execution_smoke.json').is_file()
    assert not (tmp_path / 'results' / 'sweep_execution.json').exists()


def test_run_sweep_resume_uses_existing_entry(tmp_path: Path, monkeypatch) -> None:
    matrix_path = _write_matrix(tmp_path)
    results_root = tmp_path / 'results'
    existing_root = results_root / 'runs' / 'baseline' / 'replay' / 'seed_0'
    existing_root.mkdir(parents=True, exist_ok=True)
    (existing_root / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
    (existing_root / 'stage2' / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
    (existing_root / 'run_manifest.json').write_text(json.dumps({'stage2': {'best_objectives': {'blocksim_fit_error': 0.3}, 'fit_error_metrics_compared': 5}}), encoding='utf-8')
    (existing_root / 'sweep_entry.json').write_text(json.dumps({'config_id': 'baseline', 'mode': 'replay', 'seed': 0, 'status': 'completed'}), encoding='utf-8')

    calls: list[str] = []

    def fake_run(_config_path, output_dir, mode='replay', **_kwargs):
        calls.append(str(mode))
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
        (out / 'run_manifest.json').write_text(json.dumps({'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}), encoding='utf-8')
        return {'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}

    monkeypatch.setattr(run_part1_sweep, '_invoke_single_run', fake_run)
    result = run_part1_sweep.run_sweep(matrix_path, results_root=results_root, smoke=True)
    assert result['run_count'] == 2
    assert calls == ['author']


def test_run_sweep_full_writes_full_execution_ledger(tmp_path: Path, monkeypatch) -> None:
    matrix_path = _write_matrix(tmp_path)

    def fake_run(_config_path, output_dir, mode='replay', **_kwargs):
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
        (out / 'run_manifest.json').write_text(json.dumps({'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}), encoding='utf-8')
        return {'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}

    monkeypatch.setattr(run_part1_sweep, '_invoke_single_run', fake_run)
    result = run_part1_sweep.run_sweep(matrix_path, results_root=tmp_path / 'results', smoke=False)

    ledger = json.loads((tmp_path / 'results' / 'sweep_execution.json').read_text(encoding='utf-8'))
    assert result['run_count'] == 8
    assert ledger['run_count'] == 8
    assert ledger['smoke'] is False


def test_run_sweep_forwards_outer_loop_controls_and_records_metadata(tmp_path: Path, monkeypatch) -> None:
    matrix_path = _write_matrix(tmp_path)
    matrix = json.loads(matrix_path.read_text(encoding='utf-8'))
    matrix['outer_iterations'] = 2
    matrix['top_k_exemplars'] = 1
    matrix_path.write_text(json.dumps(matrix, indent=2), encoding='utf-8')
    calls: list[dict[str, object]] = []

    def fake_run(config_path, output_dir, mode='replay', *, outer_iterations=1, top_k_exemplars=3):
        calls.append(
            {
                'config_path': str(config_path),
                'mode': mode,
                'outer_iterations': outer_iterations,
                'top_k_exemplars': top_k_exemplars,
            }
        )
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        stage2_dir = out / 'iter_002' / 'stage2'
        (stage2_dir / 'final_package').mkdir(parents=True, exist_ok=True)
        (stage2_dir / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
        (out / 'run_manifest.json').write_text(
            json.dumps(
                {
                    'outer_iterations': outer_iterations,
                    'top_k_exemplars': top_k_exemplars,
                    'stage2': {
                        'output_dir': str(stage2_dir),
                        'best_objectives': {
                            'blocksim_fit_error': 0.2,
                            'constraint_satisfaction_ratio': 1.0,
                        },
                        'fit_error_metrics_compared': 4,
                    },
                }
            ),
            encoding='utf-8',
        )
        return {
            'outer_iterations': outer_iterations,
            'top_k_exemplars': top_k_exemplars,
            'stage2': {
                'output_dir': str(stage2_dir),
                'best_objectives': {'blocksim_fit_error': 0.2, 'constraint_satisfaction_ratio': 1.0},
                'fit_error_metrics_compared': 4,
            },
        }

    monkeypatch.setattr(run_part1_sweep, '_invoke_single_run', fake_run)

    result = run_part1_sweep.run_sweep(matrix_path, results_root=tmp_path / 'results', smoke=True)

    assert result['outer_iterations'] == 2
    assert result['top_k_exemplars'] == 1
    assert {call['outer_iterations'] for call in calls} == {2}
    assert {call['top_k_exemplars'] for call in calls} == {1}
    entry = json.loads((tmp_path / 'results' / 'runs' / 'baseline' / 'replay' / 'seed_0' / 'sweep_entry.json').read_text(encoding='utf-8'))
    assert entry['outer_iterations'] == 2
    assert entry['top_k_exemplars'] == 1
    assert entry['stage2_package_path'].endswith('iter_002/stage2/final_package')


def test_run_sweep_does_not_reuse_entry_with_mismatched_outer_loop_metadata(tmp_path: Path, monkeypatch) -> None:
    matrix_path = _write_matrix(tmp_path)
    matrix = json.loads(matrix_path.read_text(encoding='utf-8'))
    matrix['outer_iterations'] = 2
    matrix['top_k_exemplars'] = 1
    matrix_path.write_text(json.dumps(matrix, indent=2), encoding='utf-8')
    results_root = tmp_path / 'results'
    existing_root = results_root / 'runs' / 'baseline' / 'replay' / 'seed_0'
    existing_root.mkdir(parents=True, exist_ok=True)
    (existing_root / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
    (existing_root / 'stage2' / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
    (existing_root / 'run_manifest.json').write_text(json.dumps({'outer_iterations': 1, 'top_k_exemplars': 3, 'stage2': {'best_objectives': {'blocksim_fit_error': 0.3}, 'fit_error_metrics_compared': 5}}), encoding='utf-8')
    (existing_root / 'sweep_entry.json').write_text(json.dumps({'config_id': 'baseline', 'mode': 'replay', 'seed': 0, 'status': 'completed', 'outer_iterations': 1, 'top_k_exemplars': 3}), encoding='utf-8')
    calls: list[str] = []

    def fake_run(_config_path, output_dir, mode='replay', *, outer_iterations=1, top_k_exemplars=3):
        calls.append(str(mode))
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'final_package').mkdir(parents=True, exist_ok=True)
        (out / 'stage2' / 'summary.json').write_text(json.dumps({'best_iteration_index': 0}), encoding='utf-8')
        (out / 'run_manifest.json').write_text(json.dumps({'outer_iterations': outer_iterations, 'top_k_exemplars': top_k_exemplars, 'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}), encoding='utf-8')
        return {'outer_iterations': outer_iterations, 'top_k_exemplars': top_k_exemplars, 'stage2': {'best_objectives': {'blocksim_fit_error': 0.2}, 'fit_error_metrics_compared': 4}}

    monkeypatch.setattr(run_part1_sweep, '_invoke_single_run', fake_run)

    result = run_part1_sweep.run_sweep(matrix_path, results_root=results_root, smoke=True)

    assert result['run_count'] == 2
    assert calls == ['replay', 'author']
