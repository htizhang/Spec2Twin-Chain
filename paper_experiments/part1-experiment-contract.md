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
- Stage 1 consumes the same raw artifacts (`blocksim_spec.json`, `trace.jsonl`, `baseline_kpis.json`, `resolved_requirements.json`) as request-native attachments through the shared `run_request_native_methodology_iteration` shell, which calls `run_stage1_package_pipeline` without passing an `InputBundle` or calling the deprecated structured helper. Replay mode uses a deterministic request-native worker; author mode uses the configured Codex worker runtime.
- Stage 2 is invoked by the same shared methodology shell and performs parameter optimization against `blocksim_fit_error`.
- The BlockSim trace duration is a runtime contract, not only prompt text: `trace_block_count` must be represented as `max_ticks` / `duration_ticks` in resolved requirements and carried into request-envelope, skeleton, and Stage 2 optimization metadata.
- The Stage 1 input must preserve adapter-derived BlockSim facts as structured fields (`blocksim_reference`, `component_overrides`, `target_kpis`, `evaluation_targets`) so `reference_tx_rate_tps`, `reference_sim_time_sec`, propagation delays, hash-power split, and all 10 baseline KPI target values are auditable in Stage 1 artifacts.
- The wrapper and sweep runner expose run-scoped outer-loop controls (`outer_iterations`, `top_k_exemplars`) for Algorithm-2-style exemplar feedback; the refreshed locked matrix uses `outer_iterations=2` and `top_k_exemplars=3`.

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
- request-native Stage 1 outputs
- Stage 2 optimization outputs
- one run manifest tying them together
