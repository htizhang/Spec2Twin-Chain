from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts import plot_part1_results


def test_plot_results_writes_png_and_data_json(tmp_path: Path) -> None:
    (tmp_path / 'figures').mkdir(parents=True, exist_ok=True)
    (tmp_path / 'sweep_results.json').write_text(
        json.dumps(
            {
                'runs': [
                    {'config_id': 'baseline', 'mode': 'replay', 'blocksim_fit_error': 0.2, 'wall_clock_sec': 10.0},
                    {'config_id': 'baseline', 'mode': 'author', 'blocksim_fit_error': 0.3, 'wall_clock_sec': 20.0},
                ]
            }
        ),
        encoding='utf-8',
    )
    result = plot_part1_results.plot_results(tmp_path)
    assert result['figure_count'] == 2
    assert (tmp_path / 'figures' / 'fit_by_config_mode.png').is_file()
    assert (tmp_path / 'figures' / 'fit_by_config_mode_data.json').is_file()
