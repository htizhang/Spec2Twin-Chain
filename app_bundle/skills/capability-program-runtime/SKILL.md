---
name: capability-program-runtime
description: Capability skill for composing program/runtime semantics into a compiler-owned skeleton.
---

# Program Runtime Capability

Use this skill when the compiler composes application/program-runtime behavior
onto an anchor family.

Compiler-owned defaults:
- added component: `programs`
- schema effect: `preserve_anchor`
- primary seam hint: `execution`

Authoring guidance:
1. treat programs as an added capability on top of the anchor family
2. keep invocation and failure-rate semantics within the compiler-owned parameter surface
3. preserve the anchor execution schema unless a declared schema gap allows otherwise
