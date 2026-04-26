from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

try:  # pragma: no cover
    from .part1_matrix import (
        is_complete_run,
        iter_matrix_runs,
        load_matrix,
        materialize_config,
        read_json,
        write_json,
    )
except ImportError:  # pragma: no cover
    from part1_matrix import (
        is_complete_run,
        iter_matrix_runs,
        load_matrix,
        materialize_config,
        read_json,
        write_json,
    )

DEFAULT_MATRIX = REPO_ROOT / 'paper_experiments' / 'results' / 'part1' / 'sweep_matrix.json'
DEFAULT_RESULTS_ROOT = REPO_ROOT / 'paper_experiments' / 'results' / 'part1'
RUN_SCRIPT = REPO_ROOT / 'paper_experiments' / 'scripts' / 'run_part1_calibration.py'


def _build_run_root(results_root: Path, row: Mapping[str, Any]) -> Path:
    return results_root / 'runs' / str(row['config_id']) / str(row['mode']) / f"seed_{int(row['seed'])}"


def _stage2_package_path(run_root: Path) -> Path:
    return run_root / 'stage2' / 'final_package'


def _recover_existing_entry(run_root: Path, row: Mapping[str, Any]) -> dict[str, Any] | None:
    entry_path = run_root / 'sweep_entry.json'
    if entry_path.exists():
        payload = read_json(entry_path)
        if str(payload.get('status', 'completed')) == 'completed':
            payload['config_id'] = str(row['config_id'])
            payload['mode'] = str(row['mode'])
            payload['seed'] = int(row['seed'])
            payload['notes'] = str(row.get('notes', ''))
            payload['base_config_path'] = str(row.get('base_config_path', ''))
            payload['stage2_package_path'] = str(_stage2_package_path(run_root).resolve())
            payload['run_manifest_path'] = str((run_root / 'run_manifest.json').resolve())
            payload['resolved_requirements_path'] = str((run_root / 'resolved_requirements.json').resolve())
            write_json(entry_path, payload)
            return payload
    if not is_complete_run(run_root):
        return None
    manifest = read_json(run_root / 'run_manifest.json')
    entry = {
        'config_id': str(row['config_id']),
        'mode': str(row['mode']),
        'seed': int(row['seed']),
        'status': 'completed',
        'wall_clock_sec': None,
        'blocksim_fit_error': dict(manifest.get('stage2', {}).get('best_objectives', {}) or {}).get('blocksim_fit_error'),
        'fit_error_metrics_compared': dict(manifest.get('stage2', {}) or {}).get('fit_error_metrics_compared'),
        'stage2_package_path': str(_stage2_package_path(run_root)),
        'run_manifest_path': str((run_root / 'run_manifest.json').resolve()),
        'resolved_requirements_path': str((run_root / 'resolved_requirements.json').resolve()),
        'notes': str(row.get('notes', '')),
    }
    write_json(entry_path, entry)
    return entry


def _invoke_single_run(config_path: Path, run_root: Path, mode: str) -> dict[str, Any]:
    result = subprocess.run(
        [
            sys.executable,
            str(RUN_SCRIPT),
            '--config',
            str(config_path),
            '--output-dir',
            str(run_root),
            '--mode',
            str(mode),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"single_run_failed:returncode={result.returncode};stdout={result.stdout};stderr={result.stderr}"
        )
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict):
        raise ValueError('single_run_output_must_be_json_object')
    return payload


def _execute_one(row: Mapping[str, Any], results_root: Path, *, force: bool = False) -> dict[str, Any]:
    run_root = _build_run_root(results_root, row)
    run_root.mkdir(parents=True, exist_ok=True)
    if not force:
        existing = _recover_existing_entry(run_root, row)
        if existing is not None:
            return existing

    effective_config_path = materialize_config(row, run_root / 'effective_adapter_config.json')
    matrix = row.get('_matrix', {}) if isinstance(row.get('_matrix', {}), Mapping) else {}
    mode = str(row['mode'])
    max_attempts = int(
        matrix.get('author_max_attempts', 3) if mode == 'author' else matrix.get('replay_max_attempts', 1)
    )
    attempts: list[dict[str, Any]] = []
    result: dict[str, Any] | None = None
    wall_clock_sec = None
    last_error: Exception | None = None
    for attempt in range(1, max(1, max_attempts) + 1):
        started = time.perf_counter()
        try:
            result = _invoke_single_run(effective_config_path, run_root, mode)
            wall_clock_sec = time.perf_counter() - started
            attempts.append({'attempt': attempt, 'status': 'completed', 'wall_clock_sec': wall_clock_sec})
            break
        except Exception as exc:  # pragma: no cover - exercised in real retries
            last_error = exc
            attempts.append({'attempt': attempt, 'status': 'failed', 'wall_clock_sec': time.perf_counter() - started, 'error': str(exc)})
    write_json(run_root / 'attempts.json', {'attempts': attempts})
    if result is None or wall_clock_sec is None:
        failure_entry = {
            'config_id': str(row['config_id']),
            'mode': mode,
            'seed': int(row['seed']),
            'status': 'failed',
            'notes': str(row.get('notes', '')),
            'base_config_path': str(row.get('base_config_path', '')),
            'effective_config_path': str(effective_config_path.resolve()),
            'attempt_count': len(attempts),
            'last_error': str(last_error) if last_error is not None else 'unknown_error',
        }
        write_json(run_root / 'sweep_entry.json', failure_entry)
        raise RuntimeError(f"sweep_run_failed:{row['config_id']}:{mode}:{row['seed']}:{failure_entry['last_error']}")

    effective_config = read_json(effective_config_path)
    stage1_config = dict(effective_config.get('stage1', {}) or {})
    stage2 = dict(result.get('stage2', {}) or {})
    entry = {
        'config_id': str(row['config_id']),
        'mode': mode,
        'seed': int(row['seed']),
        'status': 'completed',
        'notes': str(row.get('notes', '')),
        'base_config_path': str(row.get('base_config_path', '')),
        'effective_config_path': str(effective_config_path.resolve()),
        'wall_clock_sec': wall_clock_sec,
        'attempt_count': len(attempts),
        'blocksim_fit_error': dict(stage2.get('best_objectives', {}) or {}).get('blocksim_fit_error'),
        'constraint_satisfaction_ratio': dict(stage2.get('best_objectives', {}) or {}).get('constraint_satisfaction_ratio'),
        'fit_error_metrics_compared': stage2.get('fit_error_metrics_compared'),
        'stage2_package_path': str(_stage2_package_path(run_root).resolve()),
        'run_manifest_path': str((run_root / 'run_manifest.json').resolve()),
        'resolved_requirements_path': str((run_root / 'resolved_requirements.json').resolve()),
        'author_worker': stage1_config.get('worker') if mode == 'author' else None,
        'author_model': stage1_config.get('model') if mode == 'author' else None,
        'author_reasoning_effort': stage1_config.get('reasoning_effort') if mode == 'author' else None,
    }
    write_json(run_root / 'sweep_entry.json', entry)
    return entry


def _run_rows(rows: list[dict[str, Any]], results_root: Path, *, parallel_workers: int, force: bool) -> list[dict[str, Any]]:
    if not rows:
        return []
    if parallel_workers <= 1:
        return [_execute_one(row, results_root, force=force) for row in rows]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=parallel_workers) as pool:
        futures = {pool.submit(_execute_one, row, results_root, force=force): row for row in rows}
        for future in as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda item: (str(item['config_id']), str(item['mode']), int(item['seed'])))
    return results


def run_sweep(
    matrix_path: str | Path = DEFAULT_MATRIX,
    *,
    results_root: str | Path = DEFAULT_RESULTS_ROOT,
    smoke: bool = False,
    force: bool = False,
    parallel_replay_workers: int | None = None,
) -> dict[str, Any]:
    matrix = load_matrix(matrix_path)
    root = Path(results_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    matrix_rows = []
    for row in iter_matrix_runs(matrix):
        enriched = dict(row)
        enriched['_matrix'] = {
            'author_max_attempts': matrix.get('author_max_attempts', 3),
            'replay_max_attempts': matrix.get('replay_max_attempts', 1),
        }
        matrix_rows.append(enriched)
    if smoke:
        first_config = str(matrix_rows[0]['config_id']) if matrix_rows else ''
        matrix_rows = [row for row in matrix_rows if str(row['config_id']) == first_config and int(row['seed']) == int(matrix_rows[0]['seed'])]
    replay_rows = [row for row in matrix_rows if str(row['mode']) == 'replay']
    author_rows = [row for row in matrix_rows if str(row['mode']) == 'author']
    replay_workers = int(parallel_replay_workers or matrix.get('parallel_replay_workers', 1) or 1)

    replay_results = _run_rows(replay_rows, root, parallel_workers=max(1, replay_workers), force=force)
    author_results = _run_rows(author_rows, root, parallel_workers=1, force=force)
    entries = sorted(replay_results + author_results, key=lambda item: (str(item['config_id']), str(item['mode']), int(item['seed'])))

    summary = {
        'matrix_path': str(Path(str(matrix['_matrix_path'])).resolve()),
        'results_root': str(root),
        'smoke': bool(smoke),
        'force': bool(force),
        'parallel_replay_workers': max(1, replay_workers),
        'run_count': len(entries),
        'entries': entries,
    }
    execution_name = 'sweep_execution_smoke.json' if smoke else 'sweep_execution.json'
    write_json(root / execution_name, summary)
    return summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Run the locked Part 1 paper-results sweep.')
    parser.add_argument('--matrix', default=str(DEFAULT_MATRIX), help='Path to sweep_matrix.json')
    parser.add_argument('--results-root', default=str(DEFAULT_RESULTS_ROOT), help='Root directory for Part 1 results')
    parser.add_argument('--smoke', action='store_true', default=False)
    parser.add_argument('--force', action='store_true', default=False)
    parser.add_argument('--parallel-replay-workers', type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_sweep(
        args.matrix,
        results_root=args.results_root,
        smoke=bool(args.smoke),
        force=bool(args.force),
        parallel_replay_workers=args.parallel_replay_workers,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
