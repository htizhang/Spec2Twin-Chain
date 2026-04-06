---
name: capability-governance
description: Capability skill for composing governance behavior into a compiler-owned skeleton.
---

# Governance Capability

Use this skill when the compiler composes governance behavior onto an anchor
family.

Compiler-owned defaults:
- added component: `governance`
- schema effect: `preserve_anchor`
- primary seam hint: `consensus`

Authoring guidance:
1. treat governance as a composed capability, not a reason to rewrite the anchor family
2. preserve compiler-owned consensus choices and scoring scaffolds
3. keep any worker-authored changes inside declared gap contracts
