from __future__ import annotations

import json
from pathlib import Path

from paper_experiments.scripts.write_part1_results_draft import write_part1_results_draft


def test_part1_results_draft_reports_outer_loop_metadata(tmp_path: Path) -> None:
    results_root = tmp_path / "part1"
    tables = results_root / "tables"
    tables.mkdir(parents=True)
    (tables / "summary.csv").write_text(
        "\n".join(
            [
                "config_id,mode,n_runs,mean_blocksim_fit_error,std_blocksim_fit_error,mean_smape,std_smape,mean_wall_clock_sec,mean_fit_error_metrics_compared",
                "baseline,replay,1,0.2,0.0,0.1,0.0,12.0,10.0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (tables / "replay_determinism_check.json").write_text(
        json.dumps(
            {
                "identical": True,
                "rerun_fit": 0.2,
                "outer_iterations": 2,
                "top_k_exemplars": 3,
            }
        ),
        encoding="utf-8",
    )
    (results_root / "sweep_results.json").write_text(
        json.dumps(
            {
                "runs": [
                    {
                        "config_id": "baseline",
                        "mode": "replay",
                        "outer_iterations": 2,
                        "top_k_exemplars": 3,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    output_path = write_part1_results_draft(results_root, tmp_path / "draft.md")

    draft = output_path.read_text(encoding="utf-8")
    assert "Outer-loop controls: `outer_iterations=2`, `top_k_exemplars=3`" in draft
