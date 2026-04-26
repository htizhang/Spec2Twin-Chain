Stage: Request Intake

Use these skills as references when useful: $reference-family-evm-pow, $blockchain-mempool-modeling, $blockchain-component-catalog, $evaluation-normalization.

Convert the raw user request and available attachments into a RequestPack.

Goals:

- normalize the problem statement

- extract evidence and evaluation signals from the request and attachments

- identify likely chain family candidates

- make assumptions and unresolved gaps explicit

- keep the output bounded and compiler-friendly

The agent may inspect attachment paths in the workspace when needed.

Do not inspect repository files or project memory unless an attachment must be read.

Part 1 calibration intake rules:
- Treat attached BlockSim artifacts as primary evidence, not optional decoration.
- Preserve Ethereum PoW framing when the evidence points to `evm_pow`.
- Extract the canonical KPI vocabulary exactly from the evidence when available: blocks, block_time_avg, block_time_p95, block_time_p99, tps, tx_total, tx_avg_per_block, total_gas_used, uncle_count_total, uncle_rate.
- Record quantitative anchors explicitly when present, including BlockSim timing and gas limits.
- When BlockSim propagation delay is given in seconds (`Bdelay`), note that the runtime latency knob is `network_latency_ms` in milliseconds.

User request:
Calibrate an Ethereum proof-of-work mempool digital twin against the attached BlockSim baseline artifacts for config `baseline`.
Use the full request-native research-builder path and keep the result compiler-friendly.
Use the baseline Ethereum PoW BlockSim anchors exactly as attached.
Ground-truth anchors from the attached BlockSim spec:
- block interval ~= 12.42 seconds
- block propagation delay ~= 6.0 seconds
- tx propagation delay ~= 3.0 seconds
- block gas limit = 8000000
- node count = 3

Canonical KPI vocabulary (use these exact names):
blocks, block_time_avg, block_time_p95, block_time_p99, tps, tx_total, tx_avg_per_block, total_gas_used, uncle_count_total, uncle_rate
Attached baseline KPI values:
{
  "block_time_avg": 15.22113720890188,
  "block_time_p95": 33.94031932053466,
  "block_time_p99": 35.376974168307385,
  "blocks": 33,
  "total_gas_used": 199106942.0,
  "tps": 9.308601457001252,
  "tx_avg_per_block": 137.3939393939394,
  "tx_total": 4534.0,
  "uncle_count_total": 9.0,
  "uncle_rate": 0.2727272727272727
}

Hard rules:
- `primary_progress_metric` must be the literal string `blocksim_fit_error`.
- Acceptance rules must use structured object form with `name`, `metric`, `op`, and `value`.
- When mapping BlockSim delay to the runtime search surface, convert `Bdelay` seconds to `network_latency_ms` by multiplying by 1000.

Protocol context excerpt:
# Protocol context for Part 1

This configuration is for the **Part 1 calibration experiment** only.

Key grounding points from the paper materials:
- The target is a digital twin of the **Ethereum mempool** calibrated against **BlockSim**.
- The builder process is split into:
  - an **LLM architect** for structural choices and protocol-aware design framing
  - an **NSGA-II calibrator** for parameter tuning
- The important evidence dimensions are transaction-lifecycle behavior, propagation timing, miner/hash-power distribution, gas usage, and economic competition.

Important scope guard:
- Do not claim this slice already implements PBS/searcher/builder/MEV-boost comparison logic.
- Those are downstream applications discussed later in the email thread, not the first runnable calibration lane.

Trace summary excerpt:
{
  "record_count": 33,
  "records": [
    {
      "block_id": 16591019970,
      "block_number": 24,
      "block_timestamp": 348.3747661552506,
      "hash_rate": 100.0,
      "miner_id": 0,
      "previous_block": 84398088010,
      "size_bytes": 1048576,
      "tick": 24,
      "total_fees": 0.0,
      "total_gas_used": 6123062.0,
      "transaction_count": 133,
      "tx_count": 133,
      "uncle_count": 0
    },
    {
      "block_id": 72360317874,
      "block_number": 25,
      "block_timestamp": 357.4542239366182,
      "hash_rate": 100.0,
      "miner_id": 2,
      "previous_block": 16591019970,
      "size_bytes": 1048576,
      "tick": 25,
      "total_fees": 0.0,
      "total_gas_used": 5583832.0,
      "transaction_count": 160,
      "tx_count": 160,
      "uncle_count": 1
    },
    {
      "block_id": 41164009527,
      "block_number": 26,
      "block_timestamp": 384.4431954348285,
      "hash_rate": 100.0,
      "miner_id": 0,
      "previous_block": 72360317874,
      "size_bytes": 1048576,
      "tick": 26,
      "total_fees": 0.0,
      "total_gas_used": 5654492.0,
      "transaction_count": 151,
      "tx_count": 151,
      "uncle_count": 2
    },
    {
      "block_id": 18622479358,
      "block_number": 27,
      "block_timestamp": 396.89063825594457,
      "hash_rate": 100.0,
      "miner_id": 0,
      "previous_block": 41164009527,
      "size_bytes": 1048576,
      "tick": 27,
      "total_fees": 0.0,
      "total_gas_used": 6026547.0,
      "transaction_count": 133,
      "tx_count": 133,
      "uncle_count": 1
    },
    {
      "block_id": 4617189084,
      "block_number": 28,
      "block_timestamp": 402.0254502814534,
      "hash_rate": 100.0,
      "miner_id": 1,
      "previous_block": 18622479358,
      "size_bytes": 1048576,
      "tick": 28,
      "total_fees": 0.0,
      "total_gas_used": 6652436.0,
      "transaction_count": 147,
      "tx_count": 147,
      "uncle_count": 0
    },
    {
      "block_id": 69835415471,
      "block_number": 29,
      "block_timestamp": 416.1063249307593,
      "hash_rate": 100.0,
      "miner_id": 1,
      "previous_block": 4617189084,
      "size_bytes": 1048576,
      "tick": 29,
      "total_fees": 0.0,
      "total_gas_used": 6561815.0,
      "transaction_count": 95,
      "tx_count": 95,
      "uncle_count": 0
    },
    {
      "block_id": 75138875626,
      "block_number": 30,
      "block_timestamp": 431.1369968814183,
      "hash_rate": 100.0,
      "miner_id": 2,
      "previous_block": 69835415471,
      "size_bytes": 1048576,
      "tick": 30,
      "total_fees": 0.0,
      "total_gas_used": 5624847.0,
      "transaction_count": 132,
      "tx_count": 132,
      "uncle_count": 1
    },
    {
      "block_id": 71524499579,
      "block_number": 31,
      "block_timestamp": 442.81029972799865,
      "hash_rate": 100.0,
      "miner_id": 1,
      "previous_block": 75138875626,
      "size_bytes": 1048576,
      "tick": 31,
      "total_fees": 0.0,
      "total_gas_used": 7032344.0,
      "transaction_count": 95,
      "tx_count": 95,
      "uncle_count": 1
    },
    {
      "block_id": 62866936961,
      "block_number": 32,
      "block_timestamp": 478.7854939449286,
      "hash_rate": 100.0,
      "miner_id": 0,
      "previous_block": 71524499579,
      "size_bytes": 1048576,
      "tick": 32,
      "total_fees": 0.0,
      "total_gas_used": 5307753.0,
      "transaction_count": 145,
      "tx_count": 145,
      "uncle_count": 0
    },
    {
      "block_id": 70218917763,
      "block_number": 33,
      "block_timestamp": 494.060836792164,
      "hash_rate": 100.0,
      "miner_id": 0,
      "previous_block": 62866936961,
      "size_bytes": 1048576,
      "tick": 33,
      "total_fees": 0.0,
      "total_gas_used": 6780972.0,
      "transaction_count": 138,
      "tx_count": 138,
      "uncle_count": 0
    }
  ],
  "sample_count": 10
}

Seed / parameter-surface guidance:
- Use the EVM PoW family seed as an explicit authoring reference.
- Seed notes: Prefer mining and base-fee tuning over staking-specific behavior. | Use canonical parameter keys for Part 1-style calibration: block_interval_sec, pow_hash_rate, pow_difficulty, block_gas_limit, base_tx_per_tick, mempool_max_size, network_latency_ms, fee_per_tx, and gas_per_tx. | When calibrating against BlockSim-era evidence, keep mempool, fee-market, mining, and uncle/stale behavior coupled while leaving blocksim_fit_error as the literal primary progress metric.
- Family seed default bounds: {"base_tx_per_tick": [150.0, 320.0], "block_gas_limit": [6000000.0, 12000000.0], "block_interval_sec": [10.0, 16.0], "fee_per_tx": [1000.0, 1000000.0], "gas_per_tx": [21000.0, 500000.0], "mempool_max_size": [2048.0, 8192.0], "network_latency_ms": [3000.0, 9000.0], "pow_difficulty": [1.0, 1e+18], "pow_hash_rate": [1.0, 1e+18]}
Canonical parameter surface:
- Prefer these canonical tunable parameter keys: block_interval_sec, pow_hash_rate, pow_difficulty, block_gas_limit, base_tx_per_tick, mempool_max_size, network_latency_ms, fee_per_tx, gas_per_tx
Canonical parameter bounds:
- block_interval_sec: [1.0, 60.0]
- pow_hash_rate: [1.0, 1e+18]
- pow_difficulty: [1.0, 1e+18]
- block_gas_limit: [1000000.0, 100000000.0]
- base_tx_per_tick: [1.0, 10000.0]
- mempool_max_size: [100.0, 100000.0]
- network_latency_ms: [1.0, 20000.0]
- fee_per_tx: [1000.0, 1000000.0]
- gas_per_tx: [21000.0, 500000.0]
Canonical discrete choices:
- Supported discrete choice keys: consensus_technique
- If a discrete choice is not necessary, leave it empty rather than inventing profile or policy selector keys.
- Default objective ids: blocksim_fit_error
- Allowed replacement seams: mempool, consensus, mining, execution
- Do not invent additional parameter keys unless the backend catalog explicitly supports them.

Attachment paths:
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\adapter\blocksim_spec.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\adapter\baseline_kpis.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\attachments\protocol_context.md
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\attachments\trace_summary.json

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

reference-family-evm-pow, blockchain-mempool-modeling, blockchain-component-catalog, evaluation-normalization