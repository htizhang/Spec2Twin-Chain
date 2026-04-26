---
name: redesign-contract-recipes
description: Contract-bounded Stage 2 redesign guidance that preserves engine-owned invariants and revision-gap limits.
---

# Redesign Contract Recipes

Use this reference when Stage 2 redesign is bounded by compiler-owned `RedesignIntent` and `PackageRevisionContract` artifacts.

Focus:
- revision-gap-local edits only
- no mutation of frozen package fields
- no new parameter keys outside the allowed surface
- no scoring changes outside bounded scoring fields

Rules:
- use declared `revision_gap_updates` only
- keep changes local to the named gap contract
- preserve anchor family, capability composition, enabled module set, and execution schema unless the contract explicitly permits otherwise
- if a requested redesign exceeds the contract, explain the blocked seam rather than drafting an out-of-contract revision

Patterns:
- tighten parameter bounds inside `allowed_parameter_keys`
- revise bounded scoring fields through `evaluation_scoring_gap`
- keep component edits inside `package_component_gap`
