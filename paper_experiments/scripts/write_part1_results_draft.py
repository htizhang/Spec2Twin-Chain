from __future__ import annotations

import argparse
import csv
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RESULTS_ROOT = REPO_ROOT / 'paper_experiments' / 'results' / 'part1'
DEFAULT_DRAFT = REPO_ROOT / 'paper_experiments' / 'paper_drafts' / 'part1_results.md'

try:  # pragma: no cover
    from .part1_matrix import read_json
except ImportError:  # pragma: no cover
    from part1_matrix import read_json


def _read_summary_rows(path: Path) -> list[dict[str, str]]:
    with path.open('r', encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))


def write_part1_results_draft(results_root: str | Path = DEFAULT_RESULTS_ROOT, output_path: str | Path = DEFAULT_DRAFT) -> Path:
    root = Path(results_root).resolve()
    summary_rows = _read_summary_rows(root / 'tables' / 'summary.csv')
    results_payload = read_json(root / 'sweep_results.json')
    replay_determinism = read_json(root / 'tables' / 'replay_determinism_check.json')
    runs = list(results_payload.get('runs', []) or [])
    run_count = len(runs)
    outer_values = sorted({str(row.get('outer_iterations', '')) for row in runs if row.get('outer_iterations') is not None})
    top_k_values = sorted({str(row.get('top_k_exemplars', '')) for row in runs if row.get('top_k_exemplars') is not None})
    outer_label = outer_values[0] if len(outer_values) == 1 else 'mixed'
    top_k_label = top_k_values[0] if len(top_k_values) == 1 else 'mixed'
    best_replay = min((row for row in summary_rows if row['mode'] == 'replay'), key=lambda row: float(row['mean_blocksim_fit_error'])) if any(row['mode'] == 'replay' for row in summary_rows) else None
    author_rows = [row for row in summary_rows if row['mode'] == 'author']
    author_beats_replay = []
    for author_row in author_rows:
        matching = next((row for row in summary_rows if row['config_id'] == author_row['config_id'] and row['mode'] == 'replay'), None)
        if matching is not None and float(author_row['mean_blocksim_fit_error']) < float(matching['mean_blocksim_fit_error']):
            author_beats_replay.append(author_row['config_id'])

    lines = [
        '# Part 1 Results',
        '',
        '## Experimental setup',
        '',
        f'- Locked sweep runs: {run_count}',
        '- Modes reported: replay and author',
        f'- Outer-loop controls: `outer_iterations={outer_label}`, `top_k_exemplars={top_k_label}`',
        '- Optimized metric: `blocksim_fit_error`',
        '- Additional metrics are analysis-only and derived from persisted artifacts.',
        '',
        '## Aggregated results',
        '',
        '| Config | Mode | N | Mean fit | Std fit | Mean SMAPE | Mean wall clock (s) |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for row in summary_rows:
        lines.append(
            f"| {row['config_id']} | {row['mode']} | {row['n_runs']} | {row['mean_blocksim_fit_error']} | {row['std_blocksim_fit_error']} | {row['mean_smape']} | {row['mean_wall_clock_sec']} |"
        )
    lines.extend(
        [
            '',
            '## Interpretation',
            '',
            '- This first results pass is grounded in the implemented two-mode Part 1 harness.',
            f"- Best replay configuration by mean fit: {best_replay['config_id']} with mean `blocksim_fit_error={best_replay['mean_blocksim_fit_error']}`." if best_replay else '- No replay rows were available.',
            f"- Author mode improved over replay only for: {', '.join(author_beats_replay)}." if author_beats_replay else '- Author mode did not show a consistent improvement over replay across the locked configs.',
            f"- Replay determinism check on baseline seed 0: identical={replay_determinism.get('identical')} with rerun fit `{replay_determinism.get('rerun_fit')}`.",
            '- The results should be read as BlockSim-grounded Ethereum mempool calibration outcomes, not PBS / MEV-boost fidelity claims.',
            '- An author-mode win is not assumed; a null or negative result remains publishable if reported honestly.',
            '',
            '## Fidelity boundary',
            '',
            '- The underlying BlockSim checkout is PoW-era.',
            '- This Part 1 slice does not claim post-Merge, PBS, or MEV-boost parity.',
        ]
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return target


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Write a paper-ready Part 1 results draft from extracted results.')
    parser.add_argument('--results-root', default=str(DEFAULT_RESULTS_ROOT))
    parser.add_argument('--output', default=str(DEFAULT_DRAFT))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    path = write_part1_results_draft(args.results_root, args.output)
    print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
