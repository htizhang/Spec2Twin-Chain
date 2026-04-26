---
name: blockchain-mempool-modeling
description: Reference skill for mempool admission, eviction, propagation, replacement, and telemetry design in DT engine experiments.
---

# Blockchain Mempool Modeling

Use this skill when synthesizing or reviewing mempool-related experiment components.

Focus areas:
- admission and eviction policy
- replacement policy
- propagation assumptions
- inclusion latency telemetry
- congestion and fee sensitivity
- queue-pressure calibration for Ethereum PoW request-native runs
- synthetic mempool substrate assumptions for MEV/PBS policy twins

Canonical references:
- `dt_builder_backend.runtime.handlers.mempool`
- `dt_builder_backend.catalog.spec`
- `dt_builder_backend.catalog.manifests.mempool`

EVM PoW calibration guidance:
- couple mempool behavior to the compiler-owned parameter keys `base_tx_per_tick`, `mempool_max_size`, `network_latency_ms`, `fee_per_tx`, `gas_per_tx`, and `block_gas_limit`
- preserve price-bump replacement and lowest-price eviction assumptions unless the attached evidence justifies a different rule
- prefer canonical KPI language such as `block_time_avg`, `tx_avg_per_block`, `total_gas_used`, `tps`, and `uncle_rate`; keep queue pressure and `raw.mempool_utilization` as derived telemetry instead of inventing new KPI IDs
- express acceptance thresholds as one bounded rule per string inside `acceptance_rules.all_of` / `acceptance_rules.any_of`; keep narrative trace caveats in `acceptance_rules.notes`

MEV/PBS substrate guidance:
- preserve fixture-specified `time_budget_ms` as the upstream slot-budget
  context for downstream MEV/PBS policy evaluation
- keep the mempool surface compatible with `candidate_txs` handoff rather than
  inventing a second execution-entry channel
- use summary telemetry for mempool pressure, latency, and conflict context;
  raw transaction collection is not an allowed operational surface
- when the mempool substrate informs scoring, connect it to `J_fit`, `J_stab`,
  and `J_cost` through bounded summary telemetry and `mev_wall_clock_ms`, not
  raw traces
- if extra telemetry is needed, prefer summary telemetry names and bounded
  counts over any raw transaction or raw bundle payload export
