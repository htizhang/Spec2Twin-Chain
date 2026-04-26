# Part 1 v3 request-native protocol

## Scope
- Request-native Part 1 publication harness rooted in `dt_builder_research.run_build`
- Exploratory phase: T1-T6 across `baseline`, `long_interval`, and `low_latency`
- Confirmatory phase: scaffolded as `T4` / `T6` placeholders until Phase A winners are frozen

## Non-negotiable controls
- Stage 2 redesign stays disabled in the main study.
- Every reported run must preserve request text, selected skills, selected seeds, prompt/run manifests, and fit comparability metadata.
- This remains a PoW-era BlockSim calibration study; do not claim post-Merge or PBS fidelity.

## Current scaffold status
- Sweep matrix scaffold committed.
- Current executable sweep matrix uses `T4` / `T6` as placeholder confirmatory tiers and must be rewritten after Phase A winner selection.
- Request builder / sweep / extraction / plot / draft scripts exist.
- Historical pre-hardening diagnostic evidence is archived in `paper_experiments/results/part1_v3/PRE_HARDENING_DIAGNOSTIC.md`.
- Bundle guidance was upgraded for Part 1 v3, including dedicated Part 1 skill/seed surfaces.
- Research-builder hardening landed for:
  - baseline KPI attachment plumbing
  - reasoning-effort propagation
  - acceptance-rule normalization of structured / JSON-encoded rule objects
- Post-hardening baseline smokes passed for T4 and T6.
- Confirmatory winning-tier selection remains a follow-up after exploratory evidence lands.

## Locked main-study controls
- `enable_stage2_redesign=false` in the main study
- per-run request plans and request text are persisted under each run root
- per-run proposal-delta artifacts are persisted when package artifacts are available
- canonical comparability gate for reported runs: `fit_error_metrics_compared > 0`

## Operational envelope
- Exploratory request-native matrix: 54 new runs
- Confirmatory request-native matrix: 30 new runs
- Total request-native runs planned: 84
- Actual runtime and spend should be recorded from the persisted sweep ledgers once Phase A starts; the smoke evidence currently shows:
  - T4 baseline smoke wall clock `215.54303180001443` s with `blocksim_fit_error=0.8650841471429601`
  - T6 baseline smoke wall clock `743.0880706000025` s with `blocksim_fit_error=0.8586887181224`
