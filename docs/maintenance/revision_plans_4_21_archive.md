# 2026-04-21 revision plans archive note

This note preserves the useful historical context from the removed `revision_plans_4_21/` planning workspace without keeping the stale source-plan folder in the active repository tree.

## Status

The removed folder was planning-only: it did not contain production code, tests, runtime assets, or CI configuration. Its phase sketches were superseded by later normalized implementation plans, live code, completion logs, and the current `architecture.md` crosswalk.

## Why the folder was removed

- It referenced root documents that have since been retired from the active repo surface, including `architecture_audit.md`, `DESIGN.md`, `DETAILED_IDENTIFIED_ISSUES.md`, and `EXTERNAL_REVIEW_VERIFICATION.md`.
- Its own `plan_docs_audit.md` judged the plan set useful as strategic brainstorming but not implementation-ready without normalization.
- Keeping the folder active created a second, stale source of architectural intent next to the current authorities: `METHODOLOGY.md`, `architecture.md`, and maintained notes under `docs/maintenance/`.

## Preserved historical decisions

- Phase 1 was not implemented by following every raw sketch in the original source plan. The finalized Phase 1 scope was normalized through `.omx/plans/prd-phase1-foundations-implementation.md` and the landed code/tests.
- Candidate/app-server concurrency was explicitly deferred from the completed Phase 1 scope.
- The raw 2026-04-21 Phase 3 plan described a larger five-agent / ten-skill committee expansion than the bounded implementation slices that later landed. Later architecture-audit notes should be read as grounded implementation records, not as proof that the raw Phase 3 source plan landed in full.

## Current authority order

1. `METHODOLOGY.md` for the frozen methodology target.
2. `architecture.md` for the live implementation crosswalk.
3. `docs/maintenance/phase_*_completion_log.md`, `docs/maintenance/legacy_lane_inventory.md`, and related maintained notes for implementation history and deferred risks.
4. `.omx/plans/` artifacts for normalized execution plans when they exist locally.

The removed `revision_plans_4_21/` files should not be treated as active implementation guidance.
