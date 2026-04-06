---
name: capability-ibc-messaging
description: Capability skill for composing IBC messaging semantics into a compiler-owned skeleton.
---

# IBC Messaging Capability

Use this skill when the compiler composes cross-chain IBC messaging onto an
anchor family.

Compiler-owned defaults:
- added component: `ibc`
- schema effect: `preserve_anchor`
- primary seam hints: `consensus`, `execution`

Authoring guidance:
1. preserve anchor-family structure and schema unless a schema gap explicitly permits a change
2. keep IBC-related overrides within declared gap contracts
3. treat consensus-technique hints as compiler-owned discrete choices
