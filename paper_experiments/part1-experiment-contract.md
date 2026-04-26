# Part 1 experiment contract

## Source grounding
This contract is derived from:
- `paper_experiments/docs/experiment_design.pdf`
- `paper_experiments/docs/UC Berkeley Mail - DT experiments.pdf`

## Scope
Part 1 is the **permissionless calibration and replica construction** slice:
- construct a digital twin of the Ethereum mempool
- use BlockSim as the simulated baseline
- use an architect/calibrator split:
  - LLM architect for structural choices
  - NSGA-II calibrator for parameter tuning

## Explicit in-scope claims
- The first runnable lane targets the currently available **Ethereum PoW-shaped BlockSim baseline**.
- The experiment wrapper should preserve BlockSim evidence about:
  - block interval
  - block propagation delay
  - tx propagation delay
  - gas limit / gas usage shape
  - tx rate
  - node/hash-power distribution
  - uncle-related settings
- Stage 1 consumes structured artifacts (`blocksim_spec.json`, `trace.jsonl`, `baseline_kpis.json`, `requirements.json`) through the canonical `run_stage1_package_pipeline` facade (the Phase 4 B7 migration target that replaces the retiring `compatibility_lane` branch).
- Stage 2 performs parameter optimization against `blocksim_fit_error`.

## Explicit out-of-scope claims
- This slice does **not** implement the later PBS / searcher / builder / MEV optimization experiments.
- This slice does **not** prove post-Merge Ethereum fidelity.
- This slice does **not** vendor BlockSim or add a new runtime backend.

## Fidelity boundary
The checked-out BlockSim implementation provides a usable external baseline for Part 1 calibration, but it is a PoW-era simulator. Any write-up or run manifest for this slice must avoid implying that this baseline already captures modern PBS / MEV-boost behavior.

## Required outputs
Each runnable Part 1 experiment should produce:
- BlockSim provenance/config artifacts
- normalized `blocksim_spec.json`
- normalized `trace.jsonl`
- normalized `baseline_kpis.json`
- structured Stage 1 outputs
- Stage 2 optimization outputs
- one run manifest tying them together
