# Part 1 Results Protocol

## Scope
This protocol governs the first paper-results pass for the implemented Part 1 harness.

It uses only the currently implemented execution modes:
- `replay`
- `author`

It does **not** add new optimizer semantics, new baseline families, or new runtime backends.

## Locked facts
- Optimization metric: `blocksim_fit_error`
- Hard run-validity gate: `fit_error_metrics_compared > 0`
- Single-run primitive: `paper_experiments/scripts/run_part1_calibration.py`
- Fidelity boundary: PoW-era BlockSim baseline, not PBS / MEV-boost / post-Merge fidelity

## Matrix policy
- Default locked matrix for the first paper-results pass: 3 configs x 5 replay seeds + 3 author sample runs = 18 runs.
- Rationale: replay mode is the statistically replicated lane; author mode is sampled once per config in this first pass because the worker-backed lane is materially slower and less stable.
- Every `config_id` must map to either:
  - a concrete config path, or
  - a base config path plus explicit overrides
- All runs land under `paper_experiments/results/part1/runs/<config>/<mode>/seed_<seed>/`

## Reported fields per run
Each extracted row must contain at least:
- `config_id`
- `mode`
- `seed`
- `blocksim_fit_error`
- `fit_error_metrics_compared`
- `wall_clock_sec`
- `stage2_package_path`
- `run_manifest_path`

## Optional analysis metrics
Additional reporting metrics may be added in the **analysis layer only**.
They must be derived from persisted artifacts and must not change the optimizer contract.

## Pilot context
Successful pilot runs already exist and confirm the harness is working end to end:
- `tmp/runs/part1_replay_postdeslop/run_manifest.json`
- `tmp/runs/part1_author_postdeslop/run_manifest.json`

These are context only, not locked sweep rows.
