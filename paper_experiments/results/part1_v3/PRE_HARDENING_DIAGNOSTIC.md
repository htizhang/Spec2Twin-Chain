# Part 1 v3 pre-hardening diagnostic smoke

## Status
Archived historical diagnostic smoke evidence exists.

## Archived artifact
- run root: `paper_experiments/results/part1_v3/smoke_run/T4/baseline/seed_0/`
- request-native run manifest: `paper_experiments/results/part1_v3/smoke_run/T4/baseline/seed_0/run/run.json`

## What this artifact shows
- run status: `failed`
- candidate budget: `1`
- reasoning effort: `high`
- `enable_stage2_redesign=false`
- best candidate: none selected
- candidate status: `compile_failed`

## Recorded failure mode
The archived pre-hardening smoke failed during compile/repair on acceptance-rule normalization:

- `acceptance_rule_not_normalizable:{"name":"enough_blocks_sampled","metric":"blocks","op":">=","value":25}`

This failure is recorded in:
- `paper_experiments/results/part1_v3/smoke_run/T4/baseline/seed_0/run/candidates/candidate_01/attempts/attempt_01/compile_error.json`

Related later compile attempts in the same archived diagnostic root show the same acceptance-rule normalization family of failures.

## Interpretation
This artifact serves as the **pre-hardening diagnostic baseline evidence** required by PRD R1a.

It predates the later research-builder hardening that:
- preserved structured / JSON-encoded acceptance-rule objects in `dt_builder_research.pipeline_skeleton`
- completed the research-builder baseline-KPI plumbing path
- enabled successful post-hardening T4/T6 smoke runs with `fit_error_metrics_compared=10`

## Why this is archived instead of rerun
The codebase has since been hardened, so a fresh rerun would no longer represent the pre-hardening state. The historical `smoke_run/...` artifact is the correct archived evidence of the original pre-hardening failure.
