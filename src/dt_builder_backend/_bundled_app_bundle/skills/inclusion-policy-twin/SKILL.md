---
name: inclusion-policy-twin
description: Operational skill for bounded sender-side inclusion policy-twin authoring, fee-curve evaluation, guardrails, and scoring over a mempool substrate.
---

# Inclusion Policy Twin

Use this skill when authoring or reviewing a bounded sender-side fee and timing
policy twin over a calibrated mempool digital-twin substrate.

Operating stance:
- treat the target as a **sender-policy twin over a calibrated mempool
  substrate**, using synthetic inclusion fixtures, not live mempool ingestion
- preserve compiler ownership of parameter admission, scoring compilation, and
  runtime authority
- keep all outputs artifact-focused and summary-safe

Required artifact language:
- `SenderPolicyArchitecture` for policy structure, fee-bidding rule family,
  replacement strategy, urgency-tier architecture, and parameter surface
- `ParameterSurfaceProposal` for bounded inclusion parameter admission
- `ComponentContractProposal` for custom runtime reads/writes/telemetry
- `GuardrailSpec` for executable inclusion feasibility rules
- `ScoringReviewVerdict` for objective/constraint review

Allowed runtime keys:
- `inclusion_prob_over_n_blocks`
- `inclusion_fee_paid`
- `inclusion_overpayment`
- `inclusion_invalid_replacement_count`
- `inclusion_target_horizon_satisfied`
- `inclusion_wall_clock_ms`
- `inclusion_guardrail_violations`

Telemetry guardrails:
- keep telemetry to aggregate counts, rates, booleans, and bounded summary
  values
- raw transaction payload dumps are not allowed
- when in doubt, emit summary telemetry rather than collection telemetry

Parameter-surface guidance:
- stable built-in inclusion keys belong in canonical registry space only when
  the repo has a checked-in runtime or scoring consumer
- otherwise keep parameters package-scoped and owner-bound, for example:
  - `inclusion_base_fee_multiplier` — scaling factor applied to base fee for
    initial bid
  - `inclusion_urgency_threshold` — urgency score above which replacement is
    triggered
  - `inclusion_retry_interval_ms` — wall-clock interval between replacement
    attempts
  - `inclusion_replacement_bump_pct` — minimum fee bump percentage for valid
    replacement (EIP-1559-compatible)
  - `inclusion_target_horizon_blocks` — target block count within which
    inclusion is required
  - `inclusion_fee_cap_eth` — maximum fee cap in ETH units
- every admitted parameter should have bounds, default, type, units, owner, and
  `runtime_config_key`

Required guardrails:
- `min_inclusion_prob_over_n_blocks >= floor` (hard floor; violation produces
  penalty and feasibility flag)
- `fee_paid <= inclusion_fee_cap_eth` (hard constraint; violation rejects
  candidate)
- `inclusion_invalid_replacement_count == 0` (replacement attempts violating
  minimum bump rules produce guardrail violation)
- `inclusion_target_horizon_blocks > 0` and within fixture range (target
  horizon must be a positive integer within fixture range)
- fixture-configured risk caps remain hard constraints rather than narrative
  suggestions

Scoring language:
- `J_fit` captures distance between achieved inclusion-probability curve and the
  `inclusion_reference.json` reference curve (e.g., RMS over N-block windows
  per scenario)
- `J_stab` captures variance of inclusion probability across congestion regimes
  (low, high, spike); penalizes policies that are highly regime-sensitive
- `J_cost` captures fee paid, overpayment penalty, replacement overhead, and
  computational sweep cost
- keep objectives compiler-ready and keyed to the bounded runtime surface above

Operational review checklist:
1. preserve the mempool-substrate-to-candidate-policy handoff
2. keep fee-bidding and replacement logic deterministic over synthetic fixtures
3. express urgency behavior through `inclusion_urgency_threshold` and
   `inclusion_target_horizon_blocks`
4. make invalid-replacement behavior visible through
   `inclusion_invalid_replacement_count`
5. route any optimizer-visible change through a bounded parameter or scoring
   artifact instead of prose-only advice
6. verify `inclusion_reference.json` provides the per-scenario reference
   inclusion-probability curve before scoring
