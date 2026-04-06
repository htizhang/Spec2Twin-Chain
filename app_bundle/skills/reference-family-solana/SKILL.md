---
name: reference-family-solana
description: Reference skill for compiler-owned Solana-family skeleton resolution, schemas, parameter semantics, and bounded replacement seams.
---

# Solana Reference

Use this skill when resolving or reviewing a Solana-family DT skeleton.

Compiler-owned defaults:
- profile: `solana`
- execution schema: `solana_block_v1`
- canonical components: `network`, `mempool`, `consensus`, `execution`, `state`, `fee_market`, `staking`, `programs`, `agents`, `telemetry`
- required components: `network`, `mempool`, `consensus`, `execution`, `state`, `staking`, `programs`, `telemetry`
- allowed replacement seams: `mempool`, `consensus`, `execution`

Authoring guidance:
1. preserve slot/leader/program semantics and parallel-execution assumptions
2. keep proposed knobs within the compiler-provided parameter surface
3. do not bypass the declared schema/KPI compatibility rules
4. use family-specific invariants as safety constraints, not optional prose
