# Legacy Lane Retirement Log

## 2026-04-22 — Phase 4 Wave 7 partial retirement

Status: **partial retirement**

Completed in this slice:

- added `authored_package_from_skeleton_contract` as the canonical authored-package
  rehydration helper for existing skeleton contracts
- migrated the in-scope optimize command callers from
  `authored_package_from_skeleton_payload` to
  `authored_package_from_skeleton_contract`
- migrated the in-scope Tier 6 benchmark helper from
  `authored_package_from_skeleton_payload` to
  `authored_package_from_skeleton_contract`
- refreshed `docs/maintenance/legacy_lane_inventory.md` to track the remaining
  live retirement surface
- added `tests/test_no_legacy_lanes.py` so the migrated optimize/benchmark
  callers do not regress back to the deprecated helper name

Remaining blockers to full retirement at the time of this 2026-04-22 slice
(superseded where noted by the 2026-05-01 entry below):

1. Historical blocker, now resolved: `paper_experiments/scripts/run_part1_calibration.py:225`
   called `run_structured_stage1_pipeline()` directly, and that caller was
   outside the approved write scope for this lane. The 2026-05-01 entry below
   records the direct Part 1 caller retirement.
2. `compatibility_lane` still participates in the live package pipeline across:
   - `src/dt_builder_backend/packages/compiler.py`
   - `src/dt_builder_backend/packages/evaluation.py`
   - `src/dt_builder_backend/packages/scoring.py`
   - `src/dt_builder_backend/packages/redesign.py`
   - `src/dt_builder_backend/packages/authoring_contracts.py`
   - `src/dt_builder_backend/packages/components.py`
   - `src/dt_builder_research/pipeline_compile.py`
3. Existing coverage that still proves/uses those surfaces remains live,
   including:
   - `tests/test_blocksim_parameter_surface.py`
   - `tests/test_blocksim_part1_wrapper.py`
   - `tests/test_pipeline.py`

Safe next step for a follow-up lane:

- migrate or explicitly defer the out-of-scope paper wrapper, then remove the
  remaining `compatibility_lane` branches behind fresh invariant tests that
  replace the current parity scaffolding.

## 2026-05-01 — Part 1 direct caller retired

Status: **direct structured Stage-1 caller retired**

Completed in this slice:

- migrated `paper_experiments/scripts/run_part1_calibration.py` to the
  request-native `run_stage1_package_pipeline(request_text=..., attachments=...,
  worker_runtime=...)` branch
- added deterministic request-native replay-worker coverage so replay mode still
  needs no credentials while exercising the Stage-0/Stage-1 request contract
- updated `tests/test_blocksim_part1_wrapper.py` and
  `tests/test_legacy_lane_parity.py` so Part 1 cannot silently regress to the
  structured helper
- refreshed `docs/maintenance/legacy_lane_inventory.md`

Remaining blockers to full retirement:

1. The structured helper definition and compatibility branches remain live for
   explicit parity tests and any downstream bundle callers.
2. `compatibility_lane` still participates in the same package modules listed
   in the 2026-04-22 section until those branches are deleted behind replacement
   invariants.
