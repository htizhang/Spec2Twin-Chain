---
name: mev-policy-twin
description: Operational skill for bounded validator-side MEV/PBS policy-twin authoring, review, guardrails, and scoring.
---

# MEV Policy Twin

Use this skill when authoring or reviewing a bounded validator-side MEV/PBS
policy twin for package synthesis.

Operating stance:
- treat the system as a **validator-policy twin over a synthetic mempool
  substrate**, not live relay or mainnet integration
- preserve compiler ownership of admission, scoring compilation, and runtime
  authority
- keep all outputs artifact-focused and summary-safe

Required artifact language:
- `MEVPolicyArchitectureDraft` for policy structure and execution handoff
- `ParameterSurfaceProposal` for bounded parameter admission
- `ComponentContractProposal` for custom runtime reads/writes/telemetry
- `GuardrailSpec` for executable feasibility rules
- `ScoringReviewVerdict` for objective/constraint review

Allowed runtime keys (summary-only surface):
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

Telemetry guardrails:
- keep telemetry to aggregate counts, rates, booleans, and bounded summary
  values
- raw transaction and raw bundle payload dumps are not allowed
- when in doubt, emit summary telemetry instead of collection telemetry

Parameter-surface guidance:
- stable built-in keys belong in canonical registry space only when the repo has
  a checked-in runtime or scoring consumer
- otherwise keep parameters package-scoped and owner-bound, for example:
  - `mev_policy.bundle_value_weight`
  - `mev_policy.conflict_density_penalty`
  - `mev_policy.late_slot_discount`
- every admitted parameter should have bounds, default, type, units, owner, and
  `runtime_config_key`

Required guardrails:
- `wall_clock_ms <= 12000`
- `mev_valid_block == 1`
- `mev_invalid_conflict_count == 0`
- fixture-configured risk caps remain hard constraints rather than narrative
  suggestions

Scoring language:
- `J_fit` captures fee/reward capture quality against the fixture baseline or
  reference outcome
- `J_stab` captures validity, conflict resolution, and risk behavior
- `J_cost` captures search effort, wall-clock usage, timeout pressure, and
  candidate-count pressure
- keep objectives compiler-ready and keyed to the bounded runtime surface above

Operational review checklist:
1. preserve the mempool-to-`candidate_txs` handoff
2. keep bundle selection and conflict resolution deterministic
3. express timeout behavior through `mev_wall_clock_ms` and `mev_timeout_used`
4. make invalid-block behavior visible through `mev_valid_block` and
   `mev_invalid_conflict_count`
5. route any optimizer-visible change through a bounded parameter or scoring
   artifact instead of prose-only advice
