---
name: blockchain-mev-pbs
description: Reference skill for MEV, builder, relay, and PBS component synthesis and review in DT backend experiments.
---

# Blockchain MEV and PBS

Use this skill when synthesizing or reviewing builder, relay, or MEV/PBS behavior.

Focus areas:
- builder and relay policy
- latency and inclusion impacts
- censorship and ordering risk
- bundle conflict telemetry
- protocol-version assumptions
- validator-side policy authoring over a synthetic mempool substrate

Allowed summary runtime keys:
- `candidate_txs`
- `builder_efficiency`
- `mev_available_value`
- `mev_captured_value`
- `mev_capture_rate`
- `mev_baseline_value`
- `mev_reward_delta`
- `mev_bundle_conflicts_seen`
- `mev_bundle_conflicts_resolved`
- `mev_invalid_conflict_count`
- `mev_wall_clock_ms`
- `mev_timeout_used`
- `mev_valid_block`

Guardrails:
- `wall_clock_ms <= 12000`
- `mev_valid_block == 1`
- `mev_invalid_conflict_count == 0`

Scoring language:
- `J_fit` for fee/reward capture quality versus baseline/reference outcomes
- `J_stab` for validity, conflict, and risk behavior
- `J_cost` for elapsed search effort, timeout usage, and candidate pressure

Operational guidance:
- preserve the existing `candidate_txs` handoff into execution even when the
  policy gets richer
- keep telemetry summary-only; raw transaction or raw bundle dumps are not an
  allowed runtime surface
- prefer package-scoped parameters such as
  `mev_policy.bundle_value_weight`,
  `mev_policy.conflict_density_penalty`, and
  `mev_policy.late_slot_discount` unless the repo already has a stable built-in
  consumer for a canonical key
- tie timeout behavior to `mev_wall_clock_ms` and `mev_timeout_used` rather
  than vague "fast enough" narratives

Canonical references:
- `dt_builder_backend.runtime.handlers.mev_pbs`
- `dt_builder_backend.runtime.handlers.execution`
- `dt_builder_backend.catalog.spec`
- `dt_builder_backend.catalog.manifests.mev_pbs`
