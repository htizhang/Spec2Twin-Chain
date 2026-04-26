from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

REPO_ROOT = Path(__file__).resolve().parents[2]
try:  # pragma: no cover
    from .part1_matrix import read_json, write_json
except ImportError:  # pragma: no cover
    from part1_matrix import read_json, write_json

DEFAULT_RESULTS_ROOT = REPO_ROOT / 'paper_experiments' / 'results' / 'part1'


def plot_results(results_root: str | Path = DEFAULT_RESULTS_ROOT) -> dict[str, Any]:
    root = Path(results_root).resolve()
    payload = read_json(root / 'sweep_results.json')
    rows = list(payload.get('runs', []) or [])
    figures_root = root / 'figures'
    figures_root.mkdir(parents=True, exist_ok=True)

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row['config_id']), str(row['mode']))
        grouped.setdefault(key, []).append(row)

    labels = []
    fit_means = []
    wall_means = []
    for key in sorted(grouped):
        config_id, mode = key
        labels.append(f'{config_id}\n{mode}')
        fit_vals = [float(item['blocksim_fit_error']) for item in grouped[key] if item.get('blocksim_fit_error') is not None]
        wall_vals = [float(item['wall_clock_sec']) for item in grouped[key] if item.get('wall_clock_sec') is not None]
        fit_means.append(sum(fit_vals) / len(fit_vals) if fit_vals else 0.0)
        wall_means.append(sum(wall_vals) / len(wall_vals) if wall_vals else 0.0)

    fit_data = {'labels': labels, 'mean_blocksim_fit_error': fit_means}
    write_json(figures_root / 'fit_by_config_mode_data.json', fit_data)
    plt.figure(figsize=(10, 5))
    plt.bar(labels, fit_means)
    plt.ylabel('mean blocksim_fit_error')
    plt.title('Part 1 fit by config and mode')
    plt.tight_layout()
    plt.savefig(figures_root / 'fit_by_config_mode.png')
    plt.close()

    wall_data = {'labels': labels, 'mean_wall_clock_sec': wall_means}
    write_json(figures_root / 'wall_clock_by_config_mode_data.json', wall_data)
    plt.figure(figsize=(10, 5))
    plt.bar(labels, wall_means)
    plt.ylabel('mean wall_clock_sec')
    plt.title('Part 1 wall clock by config and mode')
    plt.tight_layout()
    plt.savefig(figures_root / 'wall_clock_by_config_mode.png')
    plt.close()

    return {
        'results_root': str(root),
        'figure_count': 2,
        'figures': [
            str((figures_root / 'fit_by_config_mode.png').resolve()),
            str((figures_root / 'wall_clock_by_config_mode.png').resolve()),
        ],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Plot Part 1 paper results from persisted sweep_results.json')
    parser.add_argument('--results-root', default=str(DEFAULT_RESULTS_ROOT), help='Results root to plot from')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = plot_results(args.results_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
