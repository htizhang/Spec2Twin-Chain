# Part 1 Results Protocol

## Scope
This protocol governs the first paper-results pass for the implemented Part 1 harness.

It uses only the currently implemented execution modes:
- `replay`
- `author`

It does **not** add new optimizer semantics, new baseline families, or new runtime backends.

The locked paper-results matrix now exercises the run-scoped Part 1
Algorithm-2-style outer loop:
`outer_iterations=2`, `top_k_exemplars=3`. The sweep runner can still forward
other outer-loop controls for explicit smoke or follow-up runs, but those should
be reported as separate result packs unless the locked matrix policy is revised
again.

## Locked facts
- Optimization metric: `blocksim_fit_error`
- Hard run-validity gate: `fit_error_metrics_compared > 0`
- Single-run primitive: `paper_experiments/scripts/run_part1_calibration.py`
- Sweep primitive: `paper_experiments/scripts/run_part1_sweep.py`
- Locked outer-loop controls: `outer_iterations=2`, `top_k_exemplars=3`
- Duration contract: use the BlockSim adapter's `trace_block_count` as `max_ticks` / `duration_ticks` for request-native Stage 1 metadata and Stage 2 simulation, so the DT run window matches the 33-block baseline trace instead of the engine/compiler default of 100 ticks.
- Stage 1 evidence contract: `resolved_requirements.json` should include adapter-derived `blocksim_reference`, `component_overrides`, `target_kpis`, and `evaluation_targets`; these preserve the offered tx rate, 500-second reference window, propagation delays, miner hash-power split, and all 10 baseline KPI target values as machine-readable inputs.
- Fidelity boundary: PoW-era BlockSim baseline, not PBS / MEV-boost / post-Merge fidelity

## Matrix policy
- Locked matrix for the refreshed paper-results pass: 3 configs x 5 replay seeds + 3 live Codex author sample runs = 18 runs.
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
Successful raw runs now exist under this result root and confirm the harness is
working end to end:
- `paper_experiments/results/part1/runs/baseline/replay/seed_0/run_manifest.json`
- `paper_experiments/results/part1/runs/baseline/author/seed_0/run_manifest.json`

The older `tmp/runs/part1_*_postdeslop` pilots are context only, not locked
sweep rows.
