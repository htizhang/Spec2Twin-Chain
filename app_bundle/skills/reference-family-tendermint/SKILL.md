---
name: reference-family-tendermint
description: Reference skill for compiler-owned Tendermint-family skeleton resolution, schemas, parameter semantics, and bounded replacement seams.
---

# Tendermint Reference

Use this skill when resolving or reviewing a Tendermint/CometBFT-family DT skeleton.

Compiler-owned defaults:
- profile: `tendermint`
- execution schema: `tendermint_block_v1`
- canonical components: `network`, `mempool`, `consensus`, `execution`, `state`, `fee_market`, `staking`, `governance`, `ibc`, `protocols`, `agents`, `telemetry`
- required components: `network`, `mempool`, `consensus`, `execution`, `state`, `staking`, `governance`, `ibc`, `telemetry`
- allowed replacement seams: `mempool`, `consensus`, `execution`

Authoring guidance:
1. preserve BFT safety/liveness, validator, governance, and IBC invariants
2. keep optional protocol/fee/agent surfaces bounded and family-aware
3. emit only schema-compatible block output for KPI extraction
4. treat compiler-owned skeleton structure as authoritative
