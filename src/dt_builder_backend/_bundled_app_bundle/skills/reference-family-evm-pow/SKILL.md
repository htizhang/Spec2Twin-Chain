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
2. keep optional DeFi, bridge, oracle, and MEV surfaces as bounded family extensions
3. use the declared execution schema for KPI-compatible block output
4. treat compiler-owned structure as authoritative
