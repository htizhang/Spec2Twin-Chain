# Part 1 legacy inventory

This file prevents older Part 1 lanes from being mistaken for the canonical paper-facing surface.

## Canonical paper-facing surface

- `paper_experiments/part1_calibration/README.md` — concise paper-subsection contract.
- `paper_experiments/part1_calibration/expected_results.json` — expected current result and KPI comparison.
- `paper_experiments/scripts/run_part1_methodology_runtime_one_run.py` — current unified-runtime runner.
- `paper_experiments/config/part1/` — current BlockSim adapter/config/protocol inputs.

## Historical or support scripts

- `run_part1_calibration.py` — older broad wrapper retained for compatibility/provenance.
- `run_part1_methodology_runtime_one_run.py` — current canonical runner, still located in `scripts/` for import and CLI consistency.
- `run_part1_sweep.py` — historical sweep driver for earlier table generation.
- `run_part1_v3_smoke.py` and `run_part1_v3_sweep.py` — v3 refresh lanes retained as historical diagnostics.
- `part1_v3_request_builder.py` — v3 request-builder support code for the historical lane.
- `extract_part1_results.py`, `extract_part1_v3_results.py`, `plot_part1_results.py`, `plot_part1_v3_results.py`, `write_part1_results_draft.py`, `write_part1_v3_results_draft.py` — extraction/plot/draft helpers for older result layouts.

## Historical result roots

- `paper_experiments/results/part1/` — original sweep matrix and tables.
- `paper_experiments/results/part1_v2/` — early smoke lane.
- `paper_experiments/results/part1_v3/` — request-native v3 smoke lane.
- `paper_experiments/results/part1_v3_refresh_20260510*` — refresh/diagnostic reruns, including `part1_v3_refresh` variants.
- `paper_experiments/results/part1_outer_loop_smoke/` — outer-loop diagnostic smoke.
- `paper_experiments/results/part1_autoresearch_goal/` and `paper_experiments/results/part1_live_codex_current_repo/` — local live/ad-hoc reruns; ignored by git unless a specific summary is promoted.

## Rule

Use `paper_experiments/part1_calibration/` to write the paper subsection. Use the legacy paths only to audit provenance or reproduce older diagnostics.
