---
name: capability-rollup-l2
description: Capability skill for composing rollup/L2 behavior into a compiler-owned skeleton without changing the anchor family.
---

# Rollup L2 Capability

Use this skill when the compiler composes an L2 / rollup capability onto an
anchor family.

Compiler-owned defaults:
- added component: `l2`
- schema effect: `preserve_anchor`
- primary seam hints: `execution`, `mempool`

Authoring guidance:
1. treat L2 behavior as a capability layered on top of the anchor family
2. do not change the anchor family or execution schema unless a declared schema gap allows it
3. keep overrides within the compiler-owned parameter surface and declared gap contracts
