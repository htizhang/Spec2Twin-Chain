# Phase 4 Completion Log

_Date: 2026-04-22_

## Status

Phase 4 is complete for the **grounded shipped scope** used by the approved Phase 5 prelude. The repo now carries the Phase 4 polish / productionization slice that actually landed, while several intentionally deferred items remain deferred and should not be described as shipped.

## What Phase 4 completed

### 1. Prompt / app-server closeout

- Prompt-schema snapshot fixtures now cover the live four-pack registry:
  - `request_pack`
  - `skeleton_draft`
  - `architecture_critic`
  - `redesign_diagnostician`
- The shipped Codex config participates in startup policy through `required_min_version`, while the research app-server still owns the authoritative generated runtime config for research-builder turns.

Primary proof anchors:
- `tests/test_prompt_schema_snapshots.py`
- `tests/fixtures/prompt_schemas/`
- `scripts/update_prompt_schemas.py`
- `tests/test_app_server.py`
- `tests/test_app_server_live.py` (default-CI gate contract plus opt-in live app-server builder smoke)
- `app_bundle/manifests/worker_bundle.md`

Post-implementation live smoke addendum:
- `tests/test_app_server_live.py` exercises a real `codex app-server`
  structured turn and a minimal full `run_build(...)` builder flow under
  `DT_ENGINE_RUN_REAL_LLM_TESTS=1` and
  `DT_ENGINE_RUN_APP_SERVER_LIVE_TESTS=1`.
- `.github/workflows/repo-hygiene.yml` now includes
  `verify-py311-live-codex-contract`, which always runs the non-live gate
  contract in default CI and runs live Codex smoke coverage when both `codex`
  and credentials are present.
- observed live result: `7 passed in 48.13s`

### 2. Bundle / packaging / contributor-facing polish

- Executable bundle smoke landed on the current planning-with-files executable surface.
- `dt-engine` is packaged through `[project.scripts]` and verified in installed-wheel coverage.
- `.pre-commit-config.yaml` now exists at repo root and is documented as a local convenience surface.
- Repo hygiene CI now renders coverage artifacts and uploads build/test artifacts in the default Python 3.11 lane.

Primary proof anchors:
- `tests/test_bundle_assets.py`
- `pyproject.toml`
- `tests/test_dt_engine_entry.py`
- `tests/test_packaged_install.py`
- `.pre-commit-config.yaml`
- `.github/workflows/repo-hygiene.yml`

### 3. Compile-cache and warm-start polish

- Compile-cache landed as an explicit default-off surface.
- Warm-start landed as an explicit default-off surface (`--warm-start-fraction=0.0` remains the cold-start equivalent).
- Both surfaces now have deterministic/reporting coverage.
- Bench telemetry summaries now expose compile-cache and warm-start usage additively.

Primary proof anchors:
- `tests/test_compiler_cache.py`
- `tests/test_optimization_warmstart.py`
- `tests/test_backend_cli_telemetry_e2e.py`
- `tests/test_telemetry.py`

### 4. B7 legacy-lane retirement (partial only)

- The shipped Phase 4 slice migrated the in-scope optimize / benchmark callers to `authored_package_from_skeleton_contract`.
- The repo now has explicit regression coverage preventing those migrated callers from slipping back to the deprecated helper.
- The retirement did **not** reach full deletion. Remaining blockers are logged separately and remain live.

Primary proof anchors:
- `docs/maintenance/legacy_lane_retirement_log.md`
- `docs/maintenance/legacy_lane_inventory.md`
- `tests/test_legacy_lane_parity.py`
- `tests/test_no_legacy_lanes.py`

## Deliberately deferred after Phase 4

### Owner-gated public license

Deferred because repository license publication still requires an explicit owner decision. Current docs should continue to say:
- no public license artifact is shipped yet;
- follow-up work must not add or claim a public license without that decision.

Primary anchors:
- `CONTRIBUTING.md`
- `architecture.md`

### Full B7 deletion

Deferred because the remaining `compatibility_lane` branch points and the out-of-scope paper wrapper were not retired in the Phase 4 slice.

Primary anchors:
- `docs/maintenance/legacy_lane_retirement_log.md`
- `docs/maintenance/legacy_lane_inventory.md`

### Raw full Phase 3 committee / skill expansion

Deferred because the shipped repo still reflects the bounded grounded committee rollout, not the raw five-agent / bulk-skill expansion from the older aspirational planning docs.

Primary anchors:
- `architecture_audit.md`
- `architecture.md`

## Non-claims this log is intended to prevent

Do **not** describe Phase 4 as having shipped any of the following:

- a public license selection
- full B7 legacy-lane deletion
- raw full Phase 3 committee / skill expansion

## Handoff note for Phase 5

Phase 5 can treat this file as the Phase 4 truth anchor for later default-graduation work. If a later lane changes any of the deferred items above, update this log or supersede it with a dated follow-up note rather than silently editing surrounding docs to imply those items shipped earlier.
