# Part 2.1b Adversarial-Stress Artifact

This directory is the tracked, paper-facing evidence bundle for Part 2.1b. It keeps the experiment README, the current runner/verifier scripts, and reported result summaries. Local configs, raw candidate folders, run manifests, feedback traces, aborted probes, and intermediate high-budget runs are intentionally excluded from the public Git index; the current runner and verifier scripts are tracked under `scripts/`.

## Paper role

Part 2.1b evaluates a controlled adversarial joint-system transformation of the calibrated mempool twin. The target system combines the normal mempool substrate with adversarial channels, observation surfaces, fingerprint logic, and guardrails. The upper level proposes the adversarial architecture, while the lower level tunes adversarial budget, timing, concealment, disruption, and detection parameters.

## Reported artifact

The result reported in the manuscript is:

```text
paper_experiments/part2_1b_adversarial/results/live_codex_resolved_timeout_latest
```

Tracked files from that result root are limited to the paper-facing summaries:

| File | Role |
|---|---|
| `paper_table_adversarial.json` | Compact table row for the reported adversarial-stress result. |
| `attack_frontier_table.json` | Frontier evidence across controlled attack classes. |
| `fingerprint_report.json` | Per-class fingerprint diagnostics. |
| `detection_oracle_report.json` | Detection-oracle summary. |
| `stability_impact_table.json` | Stability-impact summary. |
| `score_report.json` | Objective and guardrail summary. |
| `optimizer_summary.json` | Lower-level optimizer summary. |
| `candidate_architecture.json` | Selected upper-level architecture summary. |
| `calibrated_parameters.json` | Reported tuned parameter values. |
| `acceptance_checklist.json` | Artifact-level acceptance status. |
| `resolution_target.json`, `resolution_assessment.json` | Resolution target and assessment. |

## Reported result

| Metric | Value |
|---|---:|
| `J_fit` | `0.0` |
| `J_stab` | `0.33180336389755805` |
| `J_cost` | `169.19183206904623` |
| Attack classes | `5` |
| Strict fingerprint matches | `2 / 5` |
| Guardrails satisfied | `true` |

The run obtains exact aggregate profile fit and no guardrail violations, while strict class fingerprints match only mempool spam and frontrunning injection. The partial fingerprint match is reported as a diagnostic limitation, not hidden as a failure or overclaimed as real-world attack validation.
