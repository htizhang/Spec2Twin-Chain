# Part 1 v3 smoke status

## Current verdict
- **Pre-hardening diagnostic smoke:** ARCHIVED
- **Post-hardening T4 smoke:** PASS
- **Post-hardening T6 smoke:** PASS

## Recorded smoke results

### Pre-hardening diagnostic smoke
- archived note: `paper_experiments/results/part1_v3/PRE_HARDENING_DIAGNOSTIC.md`
- archived run root: `paper_experiments/results/part1_v3/smoke_run/T4/baseline/seed_0/`
- run status: `failed`
- candidate status: `compile_failed`
- representative failure: `acceptance_rule_not_normalizable:{"name":"enough_blocks_sampled","metric":"blocks","op":">=","value":25}`

### T4 baseline smoke
- run root: `paper_experiments/results/part1_v3/smoke/runs/baseline/T4/seed_0/`
- status: `completed`
- `candidate_budget=1`
- `stage2_max_iterations=3`
- `reasoning_effort=high`
- `enable_stage2_redesign=false`
- `fit_error_metrics_compared=10`
- `blocksim_fit_error=0.8650841471429601`
- selected seeds: `family-evm-pow`, `capability-mev-pbs`, `evaluation-part1-evm-pow-calibration`
- wall clock: `215.54303180001443` s

### T6 baseline smoke
- run root: `paper_experiments/results/part1_v3/smoke/runs/baseline/T6/seed_0/`
- status: `completed`
- `candidate_budget=5`
- `stage2_max_iterations=3`
- `reasoning_effort=high`
- `enable_stage2_redesign=false`
- `fit_error_metrics_compared=10`
- `blocksim_fit_error=0.8586887181224`
- selected seeds: `family-evm-pow`, `capability-mev-pbs`, `evaluation-part1-evm-pow-calibration`
- prior feedback root: `paper_experiments/results/part1_v3/smoke/runs/baseline/T4/seed_0/`
- wall clock: `743.0880706000025` s

## What these smokes prove
- Request-native `dt_builder_research.run_build` now completes with canonical baseline comparability.
- `compiled_package.baseline_kpis` is populated on the research-builder path.
- Main-study harness correctly forces `enable_stage2_redesign=false`.
- Prompt / request plan / run manifests / proposal-delta artifacts are being archived in the v3 tree.
