# Part 2.1a Congestion-Regime Artifact

This directory is the tracked, paper-facing evidence bundle for Part 2.1a. It keeps the experiment README, the current runner/verifier scripts, and the reported result summaries. Local configs, raw candidate folders, run manifests, feedback traces, and intermediate runs are intentionally excluded from the public Git index; the current runner and verifier scripts are tracked under `scripts/`.

## Paper role

Part 2.1a evaluates whether the calibrated mempool digital twin can be reused as a congestion-regime what-if substrate. The upper level proposes a stress-specific load/queue/backpressure/bottleneck architecture, while the lower level tunes the congestion parameter surface under throughput, stability, cost, and guardrail objectives.

## Reported artifact

The result reported in the manuscript is:

```text
paper_experiments/part2_1a_congestion/results/live_codex_high_budget_v2
```

Tracked files from that result root are limited to the paper-facing summaries:

| File | Role |
|---|---|
| `paper_table_congestion.json` | Compact table row used for the main/appendix result table. |
| `breakdown_curve_table.json` | Scenario-level congestion trajectory and threshold data. |
| `score_report.json` | Objective and guardrail summary. |
| `optimizer_summary.json` | Lower-level optimizer summary. |
| `candidate_architecture.json` | Selected upper-level architecture summary. |
| `calibrated_parameters.json` | Reported tuned parameter values. |
| `acceptance_checklist.json` | Artifact-level acceptance status. |
| `high_budget_v2_assessment.json` | High-budget run assessment. |

## Reported result

| Metric | Value |
|---|---:|
| `J_fit` | `0.0` |
| `J_stab` | `1254.4252680588122` |
| `J_cost` | `84.456491` |
| Conservative breakdown threshold | `76.0` TPS |
| Guardrails satisfied | `true` |

The result identifies the gas-spike scenario as the conservative threshold case and reports zero throughput error for the controlled target. This supports the claim that the calibrated twin can be used as a controlled congestion what-if engine; it is not a production-chain throughput guarantee.
