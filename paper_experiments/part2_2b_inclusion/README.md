# Part 2.2b Inclusion-Policy Artifact

This directory is the tracked, paper-facing evidence bundle for Part 2.2b. It keeps the experiment README, the current runner/verifier scripts, and reported result summaries. Local configs, raw candidate folders, run manifests, feedback traces, config snapshots, and superseded runs are intentionally excluded from the public Git index; the current runner and verifier scripts are tracked under `scripts/`.

## Paper role

Part 2.2b is a DT-enabled downstream application. The calibrated mempool twin is used as a decision substrate for sender-side fee, replacement, and timing policy optimization. The upper level proposes the inclusion-policy structure, while the lower level tunes fee and timing parameters under reliability, stability, cost, and replacement guardrails.

## Reported artifact

The result reported in the manuscript is:

```text
paper_experiments/part2_2b_inclusion/results/live_codex_high_budget
```

Tracked files from that result root are limited to the paper-facing summaries:

| File | Role |
|---|---|
| `paper_table_inclusion.json`, `paper_table_inclusion.txt` | Table source files for the reported inclusion-policy comparison. |
| `inclusion_comparison_report.json` | Baseline and optimized-policy comparison. |
| `score_report.json` | Objective and guardrail summary. |
| `optimizer_summary.json` | Lower-level optimizer summary and inclusion metrics. |
| `candidate_architecture.json` | Selected sender-policy architecture. |
| `calibrated_parameters.json` | Reported tuned parameter values. |
| `acceptance_checklist.json` | Artifact-level acceptance status. |
| `resolution_target.json` | Resolution target. |

## Reported result

| Policy | Inclusion @ N (min) | Fee paid (gwei) | Overpayment (gwei) | Invalid replacements | Interpretation |
|---|---:|---:|---:|---:|---|
| Naive low-fee sender | `0.740373` | `156.6336` | `0.0000` | `0` | Cheap but unreliable. |
| Conservative high-fee sender | `0.955292` | `392.1200` | `109.0000` | `0` | Reliable but wasteful. |
| Codex + NSGA-II optimized sender | `0.801580` | `159.3803` | `0.5075` | `0` | Reliable and cost-efficient. |

The optimized policy crosses the target minimum inclusion probability while paying far less than the conservative high-fee baseline and adding only small overpayment. This is a controlled scenario result, not a live fee-market guarantee.

### Figure provenance

The manuscript's lower-level optimization frontier figure is tracked as:

- `results/live_codex_high_budget/inner_optimization_frontier.json`
- `results/live_codex_high_budget/part22b_inner_optimization_frontier.pdf`
- `results/live_codex_high_budget/part22b_inner_optimization_frontier.png`

The JSON file is a compact extract from the local `runtime_result.json` archive. It records the 29 run-scoped archive entries used for the figure, their 13 unique objective triples, the reported policy, and the optimizer counts. The full local runtime tree remains intentionally excluded from the public artifact set. The plot can be regenerated with `uv run python paper_experiments/scripts/plot_part2_2b_inner_frontier.py`.
