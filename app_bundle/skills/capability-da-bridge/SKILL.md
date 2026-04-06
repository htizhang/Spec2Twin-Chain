---
name: capability-da-bridge
description: Capability skill for composing DA bridge behavior into a compiler-owned skeleton.
---

# DA Bridge Capability

Use this skill when the compiler composes DA bridge behavior onto an anchor
family.

Compiler-owned defaults:
- added component: `bridges`
- schema effect: `preserve_anchor`
- primary seam hint: `execution`

Authoring guidance:
1. treat DA posting as an attached capability, not as a family switch
2. preserve the anchor-family execution schema unless a schema gap is declared
3. keep overrides inside compiler-owned gap contracts only
