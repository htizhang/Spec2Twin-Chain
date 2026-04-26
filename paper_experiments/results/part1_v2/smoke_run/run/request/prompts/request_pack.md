Stage: Request Intake

Use these skills as references when useful: $blockchain-component-catalog, $evaluation-normalization, $blockchain-mempool-modeling, $capability-program-runtime, $reference-family-evm-pow.

Convert the raw user request and available attachments into a RequestPack.

Goals:

- normalize the problem statement

- extract evidence and evaluation signals from the request and attachments

- identify likely chain family candidates

- make assumptions and unresolved gaps explicit

- keep the output bounded and compiler-friendly

The agent may inspect attachment paths in the workspace when needed.

Do not inspect repository files or project memory unless an attachment must be read.

User request:
Calibrate an Ethereum proof-of-work mempool digital twin against the attached BlockSim baseline artifacts. The goal is to minimize blocksim_fit_error across the 10 canonical KPIs reported in the baseline.

The BlockSim ground truth used these parameters:
- Binterval = 12.42 seconds (block interval)
- Bdelay = 6.0 seconds (block propagation delay)
- Tn = 20 transactions per second (tx arrival rate)
- 3 nodes with hash power split 50/20/30
- Blimit = 8000000 (block gas limit)
- Uncles enabled (hasUncles=true, Buncles=2)

Please propose:
1. A chain profile (evm_pow is the canonical target)
2. Enabled modules (mempool, consensus, execution, mining, network, state, telemetry at minimum)
3. Parameter bounds for NSGA-II to search within, informed by the BlockSim ground truth
4. Objectives (blocksim_fit_error as primary progress metric)
5. Constraints appropriate for PoW mempool calibration

== CANONICAL KPI VOCABULARY (REQUIRED) ==

The DT runtime emits exactly these 10 KPI names and no others. Your `primary_progress_metric`, `objective_specs`, `derived_metrics`, and `acceptance_rules` MUST reference only names from this list:

  1. blocks
  2. block_time_avg
  3. block_time_p95
  4. block_time_p99
  5. tps
  6. tx_total
  7. tx_avg_per_block
  8. total_gas_used
  9. uncle_count_total
  10. uncle_rate

These are the exact keys in the attached baseline_kpis.json. Do NOT invent new KPI names (for example: do NOT use "throughput", "fit_error", "throughput_gas_fit_error", "throughput_gas", or any other name not in the list above). Invented names will either fail to compile or cause fit_error_metrics_compared=0, which makes the calibration result uninterpretable.

Hard rules:
- primary_progress_metric MUST be the literal string "blocksim_fit_error" — this is computed by the backend scoring module from the 10 canonical KPIs above; do not redefine it.
- Any objective_spec with a KPI reference must use one of the 10 canonical names exactly.
- Any derived_metric must be defined as a simple arithmetic combination of the 10 canonical KPIs (e.g., tx_total / blocks) — do not rename them inside the expression.
- Any acceptance_rule must compare blocksim_fit_error or one of the 10 canonical KPIs to a numeric threshold.

== ACCEPTANCE RULE FORMAT (REQUIRED STRUCTURED SCHEMA) ==

acceptance_rules MUST be a structured object with `all_of` and `any_of` lists. Each condition is a JSON object, NOT a plain string expression.

Correct format:

{
  "all_of": [
    {"name": "enough_blocks_sampled", "metric": "blocks", "op": ">=", "value": 25},
    {"name": "uncle_rate_bounded_above", "metric": "uncle_rate", "op": "<=", "value": 0.5}
  ],
  "any_of": []
}

Each condition object has these required keys:
- "name": a short snake_case label (string)
- "metric": one of the 10 canonical KPI names above, OR the literal string "blocksim_fit_error"
- "op": one of ">=", "<=", "==", "<", ">"
- "value": a numeric threshold

WRONG format (will fail to compile — do NOT do this):
- "blocks >= 25"  ← plain string expression, rejected by the normalizer
- {"rule": "blocks >= 25"}  ← missing required keys
- {"metric": "throughput", ...}  ← non-canonical KPI name

Attachments include the baseline KPIs (canonical names) and BlockSim spec for detailed reference.

Attachment paths:
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1\runs\baseline\replay\seed_0\adapter\baseline_kpis.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1\runs\baseline\replay\seed_0\adapter\blocksim_spec.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1\runs\baseline\replay\seed_0\adapter\adapter_metadata.json

Reference catalog summary:
Built-in components remain canonical execution templates and compiler anchors.
They are references/templates during authoring, not the only valid authoring path.
Replaceable runtime nodes: mempool, consensus, execution, mining

Shipped chain profiles:
- bitcoin: Bitcoin-like UTXO model with proof-of-work consensus
- bitcoin-reference: Bitcoin reference model profile with configurable arrival and mining distributions
- evm_pos: Ethereum-like EVM with Proof-of-Stake consensus
- evm_pow: Ethereum-like EVM with Proof-of-Work consensus
- solana: Solana Sealevel runtime with parallel execution and proof-of-history
- tendermint: Tendermint/CometBFT consensus with application-specific execution

Canonical component references:
- agents (behavior; deps: network, oracles): Market participant behaviors and decision policies.
- bridges (infrastructure; deps: state): Cross-domain message and asset transport logic.
- consensus (core; deps: network): Block production and finality semantics across consensus families.
- da (infrastructure; deps: execution): Data availability posting and settlement surfaces.
- execution (core; deps: mempool, consensus): State transition execution engine and transaction application.
- fee_market (economics; deps: mempool, execution): Fee mechanism and transaction pricing dynamics.
- governance (protocol; deps: state): On-chain/off-chain governance process and proposal lifecycle.
- ibc (protocol; deps: bridges): Inter-chain communication channels and packet validity.
- l2 (scaling; deps: da, bridges): Layer-2 batch submission and settlement integration.
- mempool (core; deps: network): Transaction pool admission, eviction, and ordering policies.
- mev_pbs (economics; deps: mempool): Builder/proposer interaction and MEV capture surface.
- mining (security; deps: consensus): Proof-of-work mining policy and block proposal economics.
- network (core; deps: none): P2P connectivity and propagation dynamics.
- oracles (infrastructure; deps: network): External data feed ingestion and liveness/freshness controls.
- programs (application; deps: execution): Program/runtime specific application surfaces (for example Solana programs).
- protocols (application; deps: execution, oracles): Higher-level protocol modules (for example DeFi) on top of execution.
- staking (security; deps: consensus): Validator stake lifecycle and slashing surface.
- state (core; deps: execution): Committed chain state and state root progression.
- telemetry (observability; deps: none): Tick-level and aggregate metric emission for evaluation.

Selected skills:

blockchain-component-catalog, evaluation-normalization, blockchain-mempool-modeling, capability-program-runtime, reference-family-evm-pow