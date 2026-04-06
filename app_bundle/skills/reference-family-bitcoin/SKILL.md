---
name: reference-family-bitcoin
description: Reference skill for compiler-owned Bitcoin-family skeleton resolution, schemas, parameter semantics, and bounded replacement seams.
---

# Bitcoin Family Reference

Use this skill when resolving or reviewing a Bitcoin-family DT skeleton.

Compiler-owned defaults:
- profile: `bitcoin`
- execution schema: `btc_block_v1`
- canonical components: `network`, `mempool`, `consensus`, `execution`, `state`, `mining`, `fee_market`, `agents`, `telemetry`
- required components: `network`, `mempool`, `consensus`, `execution`, `state`, `mining`, `telemetry`
- allowed replacement seams: `mempool`, `consensus`, `mining`, `execution`

Authoring guidance:
1. treat built-in handlers as reference defaults, not implicit authority over skeleton shape
2. preserve Bitcoin-family invariants such as PoW validity, subsidy schedule, and UTXO consistency
3. keep new parameters within the compiler-provided effective parameter surface
4. do not invent unsupported KPIs or block fields outside the declared schema without updating the registries
