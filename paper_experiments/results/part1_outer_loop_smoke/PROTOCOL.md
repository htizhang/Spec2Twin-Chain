# Part 1 outer-loop smoke refresh protocol

## Scope

This result pack is a replay-only refresh created after the Part 1 audit/code-review follow-up on 2026-05-01.

It verifies that the Part 1 sweep runner can forward non-default outer-loop controls into `run_part1_calibration.py` and that multi-iteration result artifacts can be extracted from the nested `iter_###/` layout.

## Configuration

- Base config: `paper_experiments/config/part1/adapter_config.json`
- Matrix: `paper_experiments/results/part1_outer_loop_smoke/sweep_matrix.json`
- Mode: `replay` only
- Seed: `0`
- `outer_iterations`: `2`
- `top_k_exemplars`: `1`
- Parallel replay workers: `1`

## Why replay-only

This pack intentionally avoids credential-bearing live Codex author mode. It is a transport/result-layout smoke for the Algorithm-2-style outer-loop wiring, not a paper-grade author-mode L-max reproduction.

As of the later 2026-05-01 risk-closure pass, the locked Part 1 result root
(`paper_experiments/results/part1`) has also been regenerated with
`outer_iterations=2`, `top_k_exemplars=3`, and live Codex author rows. This
smoke pack is retained as a minimal replay-only fixture, not as the primary
paper-result surface.

## Current result

The refreshed run produced:

- `run_count = 1`
- `blocksim_fit_error = 0.3379501634617773`
- `fit_error_metrics_compared = 10`
- `outer_iterations = 2`
- `top_k_exemplars = 1`

## Boundary

This pack should not replace the locked 18-run Part 1 paper matrix under `paper_experiments/results/part1`. It is a separate reproducibility artifact proving the non-default outer-loop path and nested extraction layout.
