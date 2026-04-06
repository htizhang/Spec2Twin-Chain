---
name: reference-family-evm-pos
description: Reference skill for compiler-owned EVM PoS skeleton resolution, schemas, parameter semantics, and bounded replacement seams.
---

# EVM PoS Reference

Use this skill when resolving or reviewing an EVM proof-of-stake DT skeleton.

Compiler-owned defaults:
- profile: `evm-pos`
- execution schema: `evm_pos_block_v1`
- canonical components: `network`, `mempool`, `consensus`, `execution`, `state`, `fee_market`, `mev_pbs`, `staking`, `oracles`, `bridges`, `l2`, `protocols`, `agents`, `telemetry`
- required components: `network`, `mempool`, `consensus`, `execution`, `state`, `staking`, `telemetry`
- allowed replacement seams: `mempool`, `consensus`, `execution`

Authoring guidance:
1. keep the family contract aligned with PoS/finality semantics
2. treat MEV/PBS, oracles, bridges, L2, and protocols as optional family skill extensions
3. use only compiler-approved parameter keys and schemas
4. preserve validator-set and fee-market invariants when proposing refinements
