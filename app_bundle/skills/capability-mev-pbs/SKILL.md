---
name: capability-mev-pbs
description: Capability skill for composing MEV/PBS semantics into a compiler-owned skeleton.
---

# MEV / PBS Capability

Use this skill when the compiler composes MEV / proposer-builder separation
behavior onto an anchor family.

Compiler-owned defaults:
- added component: `mev_pbs`
- schema effect: `preserve_anchor`
- primary seam hints: `mempool`, `execution`
- preferred downstream operational skills: `mev-policy-twin`,
  `blockchain-mev-pbs`, `blockchain-mempool-modeling`

Authoring guidance:
1. preserve the anchor family and schema
2. keep builder-efficiency semantics within the compiler-owned parameter surface
3. do not widen replacement seams beyond the declared replaceable-node policy
4. keep MEV/PBS telemetry summary-only via runtime keys such as
   `candidate_txs`, `builder_efficiency`, `mev_captured_value`,
   `mev_bundle_conflicts_resolved`, and `mev_valid_block`
5. express MEV/PBS guardrails as executable rules such as
   `wall_clock_ms <= 12000`, `mev_valid_block == 1`, and
   `mev_invalid_conflict_count == 0`
6. use scoring language that maps proposed behavior onto `J_fit`, `J_stab`, and
   `J_cost` rather than free-form acceptance prose
