# Part 1 Calibration Artifact

This directory is the tracked, paper-facing evidence bundle for the Part 1 BlockSim/EVM-PoW calibration study. It is intentionally **not** a full raw experiment workspace in the public Git index. Local adapter configs, raw Codex runs, legacy sweeps, and provenance notes remain available only in the local research workspace. The current runner and verifier scripts are tracked under `scripts/` for provenance.

## Paper role

Part 1 validates the core Spec2Twin-Chain construction workflow: a natural-language request and BlockSim-derived evidence define the target mempool system; the upper level proposes a digital-twin structure; and the lower-level optimizer calibrates the architecture-conditioned parameter surface against KPI evidence.

The paper-facing claim is deliberately narrow:

> With sufficient BlockSim evidence, the builder recovers a calibrated mempool digital twin with aggregate `blocksim_fit_error < 0.05` over 10 comparable KPIs.

This supports controlled simulator-level calibration. It does not claim post-Merge Ethereum fidelity, PBS/MEV-Boost fidelity, or byte-for-byte BlockSim equivalence.

## Tracked artifacts

| File | Role |
|---|---|
| `expected_results.json` | Main paper-facing Part 1 calibration summary. |
| `feedback_recovery_ablation.json` | Ablation showing recovery when a weak initial request receives full diagnostic feedback. |
| `progressive_feedback_ablation.json` | Ablation showing gradual recovery under intentionally throttled feedback. |
| `tables/table_1_part1.json` | Machine-readable Table 1 source. |
| `tables/table_1_part1.txt` | Plain-text Table 1 source. |
| `README.md` | Human-readable interpretation and artifact boundary. |
| `scripts/` | Current runner and verifier scripts used for the paper-facing Part 1 evidence. |

## Main result and ablations

| Study | Input condition | Outer iterations | Best fit | Best iteration | Interpretation |
|---|---|---:|---:|---:|---|
| Main calibration | Full BlockSim evidence + evidence-guided bounds | 3 | `0.02248399661095732` | 1 | Sufficient evidence solves the calibration immediately. |
| Feedback-recovery ablation | Downgraded request, no evidence-guided bounds, full diagnostics after first iteration | 4 | `0.022484011614998193` | 4 | Rich feedback recovers from under-specification. |
| Progressive-feedback ablation | Downgraded request, no evidence-guided bounds, staged feedback curriculum | 6 | `0.02248581721528521` | 5 | Recovery appears gradually when diagnostic feedback is delayed. |

## Artifact boundary

The tracked files are the stable paper evidence. Raw run directories, local adapter configs, legacy results, and design/provenance notes are intentionally excluded from GitHub preparation to avoid uploading intermediate, unreported, or environment-specific material. The tracked `scripts/` folder keeps only the current runner and result verifiers.
