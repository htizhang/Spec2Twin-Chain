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

Authoring guidance:
1. preserve the anchor family and schema
2. keep builder-efficiency semantics within the compiler-owned parameter surface
3. do not widen replacement seams beyond the declared replaceable-node policy
