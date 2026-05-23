# Paper experiment script surface

This directory contains shared helpers used by the paper-facing experiment scripts:

- `blocksim_adapter.py` adapts BlockSim outputs into the Part 1 calibration evidence format.
- `analysis_metrics.py` contains small metric helpers used by result summarizers.
- `plot_part2_2b_inner_frontier.py` regenerates the manuscript's Part 2.2b lower-level optimization frontier figure from the compact tracked frontier JSON.

Experiment-specific runners and verifiers are tracked next to their reported result bundles:

- `paper_experiments/part1_calibration/scripts/`
- `paper_experiments/part2_1a_congestion/scripts/`
- `paper_experiments/part2_1b_adversarial/scripts/`
- `paper_experiments/part2_2a_mev_12s/scripts/`
- `paper_experiments/part2_2b_inclusion/scripts/`

Older sweeps, manifest generators, draft writers, and superseded extraction/plot scripts remain local-only and are intentionally excluded from the GitHub preparation set.
