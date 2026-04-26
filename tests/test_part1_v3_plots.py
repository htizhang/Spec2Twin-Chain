from __future__ import annotations

from pathlib import Path

from paper_experiments.scripts import plot_part1_v3_results


def test_plot_results_writes_phase_figures_and_data_json(tmp_path: Path) -> None:
    tables = tmp_path / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    (tables / "summary_by_tier.csv").write_text(
        "\n".join(
            [
                "phase,tier,config_id,n_runs,mean_blocksim_fit_error,mean_fit_error_metrics_compared,mean_wall_clock_sec,invalid_run_count",
                "exploratory,T1,baseline,1,0.31,10.0,12.5,0",
                "exploratory,T6,baseline,1,0.12,10.0,15.0,0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (tables / "summary_confirmatory.csv").write_text(
        "\n".join(
            [
                "phase,tier,config_id,n_runs,mean_blocksim_fit_error,mean_fit_error_metrics_compared,mean_wall_clock_sec,invalid_run_count",
                "confirmatory,T6,baseline,1,0.1,10.0,14.0,0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    result = plot_part1_v3_results.plot_results(tmp_path)

    assert result["figure_count"] == 2
    assert (tmp_path / "figures" / "ablation_tier_fit.png").is_file()
    assert (tmp_path / "figures" / "confirmatory_fit.png").is_file()
    assert (tmp_path / "figures" / "ablation_tier_fit_data.json").is_file()
