from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Iterable

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

try:  # pragma: no cover
    from .analysis_metrics import compute_mean_smape, mean, stdev
    from .part1_matrix import iter_matrix_runs, load_matrix, read_json, write_json
except ImportError:  # pragma: no cover
    from analysis_metrics import compute_mean_smape, mean, stdev
    from part1_matrix import iter_matrix_runs, load_matrix, read_json, write_json

DEFAULT_RESULTS_ROOT = REPO_ROOT / 'paper_experiments' / 'results' / 'part1'


def _iter_run_roots(results_root: Path) -> Iterable[Path]:
    runs_root = results_root / 'runs'
    if not runs_root.exists():
        return []
    return sorted(path for path in runs_root.glob('*/*/seed_*') if path.is_dir())


def _load_run_entry(run_root: Path) -> dict[str, Any] | None:
    entry_path = run_root / 'sweep_entry.json'
    if not entry_path.exists():
        return None
    entry = read_json(entry_path)
    if str(entry.get('status', 'completed')) != 'completed':
        return None
    run_manifest = read_json(run_root / 'run_manifest.json')
    stage1_output_dir = dict(run_manifest.get('stage1', {}) or {}).get('output_dir')
    stage2_output_dir = dict(run_manifest.get('stage2', {}) or {}).get('output_dir')
    stage1_dir = Path(str(stage1_output_dir)) if stage1_output_dir else run_root / 'stage1'
    stage2_dir = Path(str(stage2_output_dir)) if stage2_output_dir else run_root / 'stage2'
    baseline_kpis = read_json(run_root / 'adapter' / 'baseline_kpis.json')
    dt_kpis = read_json(stage2_dir / 'dt_kpis.json')
    smape_mean, smape_count = compute_mean_smape(baseline_kpis, dt_kpis)
    skeleton_contract = read_json(stage1_dir / 'skeleton_contract.json')
    parameter_bounds = dict(skeleton_contract.get('parameter_bounds', {}) or {})
    entry = dict(entry)
    entry['blocksim_fit_error'] = (
        entry.get('blocksim_fit_error')
        if entry.get('blocksim_fit_error') is not None
        else dict(run_manifest.get('stage2', {}).get('best_objectives', {}) or {}).get('blocksim_fit_error')
    )
    entry['fit_error_metrics_compared'] = int(entry.get('fit_error_metrics_compared') or run_manifest.get('stage2', {}).get('fit_error_metrics_compared') or 0)
    entry['outer_iterations'] = int(entry.get('outer_iterations') or run_manifest.get('outer_iterations') or 1)
    entry['top_k_exemplars'] = int(entry.get('top_k_exemplars') if entry.get('top_k_exemplars') is not None else run_manifest.get('top_k_exemplars', 3))
    entry['smape_mean'] = smape_mean
    entry['smape_metrics_compared'] = smape_count
    entry['searched_parameter_keys'] = sorted(parameter_bounds.keys())
    entry['searched_parameter_count'] = len(parameter_bounds)
    entry['stage2_package_path'] = str((stage2_dir / 'final_package').resolve())
    entry['run_manifest_path'] = entry.get('run_manifest_path') or str((run_root / 'run_manifest.json').resolve())
    return entry


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _aggregate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row['config_id']), str(row['mode']))
        buckets.setdefault(key, []).append(row)
    summary_rows: list[dict[str, Any]] = []
    for (config_id, mode), items in sorted(buckets.items()):
        fit_values = [float(item['blocksim_fit_error']) for item in items if item.get('blocksim_fit_error') is not None]
        smape_values = [float(item['smape_mean']) for item in items if item.get('smape_mean') is not None]
        wall_values = [float(item['wall_clock_sec']) for item in items if item.get('wall_clock_sec') is not None]
        compared = [int(item['fit_error_metrics_compared']) for item in items]
        summary_rows.append(
            {
                'config_id': config_id,
                'mode': mode,
                'n_runs': len(items),
                'mean_blocksim_fit_error': mean(fit_values),
                'std_blocksim_fit_error': stdev(fit_values),
                'mean_smape': mean(smape_values),
                'std_smape': stdev(smape_values),
                'mean_wall_clock_sec': mean(wall_values),
                'mean_fit_error_metrics_compared': mean(compared),
            }
        )
    return summary_rows


def _allowed_run_keys(results_root: Path) -> set[tuple[str, str, int]]:
    matrix_path = results_root / 'sweep_matrix.json'
    if not matrix_path.exists():
        return set()
    matrix = load_matrix(matrix_path)
    return {
        (str(row['config_id']), str(row['mode']), int(row['seed']))
        for row in iter_matrix_runs(matrix)
    }


def extract_results(results_root: str | Path = DEFAULT_RESULTS_ROOT) -> dict[str, Any]:
    root = Path(results_root).resolve()
    allowed = _allowed_run_keys(root)
    rows = []
    for run_root in _iter_run_roots(root):
        entry = _load_run_entry(run_root)
        if entry is None:
            continue
        key = (str(entry['config_id']), str(entry['mode']), int(entry['seed']))
        if allowed and key not in allowed:
            continue
        rows.append(entry)
    rows.sort(key=lambda item: (str(item['config_id']), str(item['mode']), int(item['seed'])))
    write_json(root / 'sweep_results.json', {'runs': rows})

    summary_rows = _aggregate(rows)
    _write_csv(
        root / 'tables' / 'summary.csv',
        summary_rows,
        [
            'config_id', 'mode', 'n_runs', 'mean_blocksim_fit_error', 'std_blocksim_fit_error',
            'mean_smape', 'std_smape', 'mean_wall_clock_sec', 'mean_fit_error_metrics_compared'
        ],
    )
    _write_csv(
        root / 'tables' / 'run_rows.csv',
        rows,
        [
            'config_id', 'mode', 'seed', 'blocksim_fit_error', 'smape_mean', 'fit_error_metrics_compared',
            'outer_iterations', 'top_k_exemplars', 'wall_clock_sec', 'stage2_package_path',
            'run_manifest_path', 'searched_parameter_count'
        ],
    )

    replay_rows = [row for row in rows if str(row['mode']) == 'replay']
    replay_pairs: dict[tuple[str, int], list[float]] = {}
    for row in replay_rows:
        key = (str(row['config_id']), int(row['seed']))
        replay_pairs.setdefault(key, []).append(float(row['blocksim_fit_error']))
    determinism = {
        f'{config_id}:{seed}': {'count': len(values), 'identical': len(set(values)) == 1, 'values': values}
        for (config_id, seed), values in sorted(replay_pairs.items())
    }
    write_json(root / 'tables' / 'replay_determinism.json', determinism)

    return {
        'results_root': str(root),
        'run_count': len(rows),
        'summary_row_count': len(summary_rows),
        'sweep_results_path': str((root / 'sweep_results.json').resolve()),
        'summary_csv_path': str((root / 'tables' / 'summary.csv').resolve()),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Extract aggregate Part 1 paper results from persisted run artifacts.')
    parser.add_argument('--results-root', default=str(DEFAULT_RESULTS_ROOT), help='Results root to scan')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = extract_results(args.results_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
