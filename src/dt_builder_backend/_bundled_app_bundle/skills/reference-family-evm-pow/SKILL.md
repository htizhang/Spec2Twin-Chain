---
name: reference-family-evm-pow
description: Reference skill for compiler-owned EVM PoW skeleton resolution, schemas, parameter semantics, and bounded replacement seams.
---

# EVM PoW Reference

Use this skill when resolving or reviewing an EVM proof-of-work DT skeleton.

Compiler-owned defaults:
- profile: `evm-pow`
- execution schema: `evm_pow_block_v1`
- canonical components: `network`, `mempool`, `consensus`, `execution`, `state`, `fee_market`, `mev_pbs`, `mining`, `oracles`, `bridges`, `protocols`, `agents`, `telemetry`
- required components: `network`, `mempool`, `consensus`, `execution`, `state`, `mining`, `telemetry`
- allowed replacement seams: `mempool`, `consensus`, `mining`, `execution`

Authoring guidance:
1. preserve PoW timing, difficulty, and uncle/stale semantics when extending execution
2. treat mempool, fee-market, and mining coupling as a first-class calibration surface for Ethereum PoW requests
3. use canonical evaluation vocabulary: `blocksim_fit_error` as the primary progress metric and supported KPI names such as `block_time_avg`, `uncle_rate`, `tx_avg_per_block`, `total_gas_used`, `tps`, `hash_rate_avg`, `hash_rate_stability`, and `stale_probability_avg`
4. express `acceptance_rules` as `all_of` / `any_of` / `notes`; keep `all_of` and `any_of` to one threshold sentence per item using literal numbers from attached evidence
5. keep optional DeFi, bridge, oracle, and MEV surfaces as bounded family extensions
6. use the declared execution schema for KPI-compatible block output and inspect attached baseline artifacts before inventing new knobs
7. treat compiler-owned structure as authoritative
