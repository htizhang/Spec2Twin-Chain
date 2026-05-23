# Part 2.2a MEV-Style Block-Construction Artifact

This directory is the tracked, paper-facing evidence bundle for Part 2.2a. It keeps the experiment README, the current runner/verifier scripts, and reported result summaries. Local configs, raw candidate folders, run manifests, feedback traces, config snapshots, and superseded runs are intentionally excluded from the public Git index; the current runner and verifier scripts are tracked under `scripts/`.

## Paper role

Part 2.2a is a DT-enabled downstream application. The calibrated mempool twin is used as a decision substrate for validator-side, MEV-style block-construction policy search under a 12-second slot-time budget. The upper level proposes conflict-handling and block-building policy structure; the lower level tunes optimizer-visible numeric knobs for that fixed policy structure.

## Reported artifact

The result reported in the manuscript is:

```text
paper_experiments/part2_2a_mev_12s/results/live_codex_high_budget_objective_fixed
```

Tracked files from that result root are limited to the paper-facing summaries:

| File | Role |
|---|---|
| `paper_table_mev_12s.json` | Compact table row for the reported MEV-style result. |
| `mev_boost_comparison.json` | Controlled MEV-Boost-like reference comparison. |
| `conflict_resolution_report.json` | Conflict-validity and selected-bundle report. |
| `score_report.json` | Objective and guardrail summary. |
| `optimizer_summary.json` | Lower-level optimizer summary. |
| `candidate_architecture.json` | Selected upper-level policy architecture. |
| `calibrated_parameters.json` | Reported tuned parameter values. |
| `acceptance_checklist.json` | Artifact-level acceptance status. |
| `resolution_target.json`, `high_budget_objective_fixed_assessment.json` | Resolution target and high-budget assessment. |

## Reported result

| Metric | Value |
|---|---:|
| `J_fit` | `0.0` |
| `J_stab` | `0.0` |
| `J_cost` | `4200.0` ms |
| MEV capture rate | `1.0` |
| Reward delta | `1.6575000000000002` ETH |
| Valid block | `true` |
| Invalid conflicts | `0` |
| Slot-time guardrail | `4200 ms < 12000 ms` |

The controlled run recovers the reference profitable bundle set (`bundle_alpha`, `bundle_beta`) and remains within the 12-second slot budget. It is not a live MEV-Boost benchmark and should not be described as evidence of superiority over production relay or builder systems.
