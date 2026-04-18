# Deferred Risk Team Review

_Date: 2026-04-17_

This document re-checks the currently remaining deferred/risk items using two inputs:

1. **direct source and test inspection**, and
2. an **OMX team-runtime review attempt** launched specifically for this check.

## Scope reviewed

Items reviewed:
1. `DTContract` permissiveness is still intentionally preserved by policy
2. CLI helper dedupe in:
   - `src/dt_builder_backend/app/commands/build.py`
   - `src/dt_builder_backend/app/commands/skeleton.py`
   - `src/dt_builder_backend/app/commands/optimize.py`
   was deferred at review time
3. If a real external/non-repo consumer of the removed Stage-1 duplicate skill paths appears later, the documented contingency is to restore compatibility via a shim/generated copy from the canonical source

## Checks run

### Direct checks
- `python scripts/sync_app_bundle.py --check`
  - Result: `missing: 0 / extra: 0 / different: 0`
- `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q tests/test_catalog_schema_validator.py tests/test_bundle_assets.py`
  - Result: `9 passed`
- Direct source inspection of:
  - `src/dt_builder_backend/catalog/spec/dt_contract.py`
  - `tests/test_catalog_schema_validator.py`
  - `src/dt_builder_backend/app/commands/build.py`
  - `src/dt_builder_backend/app/commands/skeleton.py`
  - `src/dt_builder_backend/app/commands/optimize.py`
  - `src/dt_builder_backend/app/commands/_command_common.py`
  - `src/dt_builder_backend/_paths.py`
  - `scripts/sync_app_bundle.py`
  - `tests/test_bundle_assets.py`
  - `docs/maintenance/high-value-risk-verification.md`
  - `.omx/plans/final-approval-candidate-high-value-risk-verification-resolved.md`
  - `.omx/plans/final-approval-candidate-high-value-risk-verification-deferred-followups.md`
  - `.omx/plans/final-approval-candidate-high-value-risk-verification-stage1-consumer-audit.md`

### Team-runtime check
I launched an OMX team review with 4 `code-reviewer` workers from a detached tmux leader pane.

Observed startup evidence:
- `Team started: comprehensively-verify-whether`
- `tmux target: omx-unknown-detached-1776407628599-1ylmu3:0`
- `workers: 4`
- `agent_type: code-reviewer`
- `tasks: total=2 pending=2 blocked=0 in_progress=0 completed=0 failed=0`

Observed during monitoring:
- leader mailbox received ACKs from workers 1-3
- team status later showed `pending=1 / in_progress=1`
- worker state files remained mostly `state: unknown` with `codex_startup_no_evidence_after_fallback:tmux_send_keys_sent`
- manual pane inspection showed at least one worker was not reliably following the assigned review task in the detached tmux context

Observed shutdown evidence:
- `omx team shutdown comprehensively-verify-whether --force --confirm-issues`
- all worker shutdown reports showed `merge_outcome: noop`
- team state removed after shutdown
- commit hygiene summary preserved at `.omx/reports/team-commit-hygiene/comprehensively-verify-whether.md`

## Team-runtime conclusion

The team runtime was **successfully invoked** and produced concrete startup/status/shutdown evidence, but it did **not** yield reliable substantive worker findings in this detached tmux setup.

Because of that, the final verdicts below are based primarily on the direct source/test inspection, while the team run serves as an execution-evidence layer rather than the primary analytical source.

## Verdict summary

| Item | Verdict | Severity | Where it belongs |
|---|---|---|---|
| `DTContract` permissiveness preserved by policy | Confirmed | Medium | Active maintenance / decision note |
| CLI helper dedupe remains deferred | Not confirmed in current state | Low | Historical deferred item now resolved by the current remediation |
| Future external-consumer contingency via shim/generated copy | Not confirmed | Low | Not a current repo claim; at most a future contingency note |

---

## 1) `DTContract` permissiveness is still intentionally preserved by policy

**Verdict:** Confirmed  
**Severity:** Medium

### Evidence

The current validator path still explicitly allows extra component-level parameters under `components`:

- `src/dt_builder_backend/catalog/spec/dt_contract.py:181-188`

The logic filters out `additionalProperties` failures when the error path is under `components`.

This behavior is regression-tested:

- `tests/test_catalog_schema_validator.py:58-66`

That test injects an extra key (`unexpected_knob`) into `config["components"]["consensus"]` and expects `validate_config()` to succeed.

The current maintenance note also states that permissiveness was deliberately preserved and tightening was deferred:

- `docs/maintenance/high-value-risk-verification.md:11-13`
- `docs/maintenance/high-value-risk-verification.md:95-110`

The approved plan likewise treats tightening as deferred rather than part of the completed remediation:

- `.omx/plans/final-approval-candidate-high-value-risk-verification-resolved.md:145-164`
- `.omx/plans/final-approval-candidate-high-value-risk-verification-deferred-followups.md:7-9`

### Nuance

This is a **real current behavior**, not just a hypothetical risk.

However, “preserved by policy” is only lightly formalized in repo documentation. The strongest evidence is in:
- code,
- regression tests,
- the approved plan,
- and the active maintenance note.

### Recommendation

Keep this item as an **active maintenance / decision note** until a future tightening proposal is formally approved or rejected.

---

## 2) CLI helper dedupe remains deferred

**Verdict:** Not confirmed in current state  
**Severity:** Low

### Current implementation status

The duplication identified in this review has now been addressed in the current remediation pass:

- `_custom_component_summary` was centralized into `src/dt_builder_backend/app/commands/_command_common.py`
- `_request_native_failure` was centralized into `src/dt_builder_backend/app/commands/_command_common.py`
- `_write_package_revisions` was centralized into `src/dt_builder_backend/app/commands/_command_common.py`
- dead command-local `_collect_package_revisions` helpers were removed from `build.py` and `optimize.py`
- the live collector remains in `src/dt_builder_backend/packages/pipeline.py`

### Evidence

At review time there was real helper duplication across the three command modules.

#### Shared helper duplicated in all three files
- `src/dt_builder_backend/app/commands/build.py:83-106`
- `src/dt_builder_backend/app/commands/skeleton.py:67-90`
- `src/dt_builder_backend/app/commands/optimize.py:82-105`

All three define `_custom_component_summary(...)`.

#### Shared request-native failure helper duplicated in two files
- `src/dt_builder_backend/app/commands/build.py:108-125`
- `src/dt_builder_backend/app/commands/skeleton.py:92-109`

Both define `_request_native_failure(...)`.

#### Package revision helpers duplicated between build and optimize
- `src/dt_builder_backend/app/commands/build.py:127-155`
- `src/dt_builder_backend/app/commands/optimize.py:107-136`

`_write_package_revisions(...)` is effectively identical; `_collect_package_revisions(...)` is near-identical, with `optimize.py` adding `initial_package: SkeletonPackage | None` handling.

There is already a shared command-helper module in use:

- `src/dt_builder_backend/app/commands/_command_common.py`

So the duplication is not a necessary architectural boundary; it is real localized maintainability debt.

That review state has since been superseded by the current cleanup implementation.

### Nuance

This was real low-severity maintainability debt when reviewed, but it should no longer be carried as a current remaining issue after the current remediation.

### Recommendation

Keep this item as a **historical resolved review finding** or remove it from active deferred lists.

---

## 3) Future external/non-repo consumer contingency via shim/generated copy from canonical source

**Verdict:** Not confirmed  
**Severity:** Low

### Evidence

What is confirmed:
- the duplicate Stage-1 skill files are gone, and tests now assert they must not exist:
  - `tests/test_bundle_assets.py:78-110`
- the current repo model is canonical bundle -> packaged mirror:
  - `src/dt_builder_backend/_paths.py:1-6`
  - `src/dt_builder_backend/_paths.py:38-67`
- the consumer audit found no in-repo consumer:
  - `.omx/plans/final-approval-candidate-high-value-risk-verification-stage1-consumer-audit.md:5-18`

What is **not** confirmed as a current repo issue:
- there is no live codepath implementing or requiring a shim/generated-copy restore path for `builder/stage1/input_parser/skills/**`
- `scripts/sync_app_bundle.py` only manages `app_bundle/` -> `_bundled_app_bundle/`
  - `scripts/sync_app_bundle.py:27-29`
  - `scripts/sync_app_bundle.py:130-149`

There **is** a contingency described in the approved plan:
- `.omx/plans/final-approval-candidate-high-value-risk-verification-resolved.md:52-53`
- `.omx/plans/final-approval-candidate-high-value-risk-verification-resolved.md:174-182`

But that is a **future fallback described in planning artifacts**, not a currently confirmed repo risk or implemented compatibility mechanism.

### Nuance

A future shim/generated-copy remedy is plausible and coherent with the repo’s canonical/mirror model.
But it is still hypothetical from the perspective of the current repository state.

### Recommendation

Do **not** present this as a currently confirmed issue.
If retained at all, keep it as a **future contingency note** in a deferred plan / follow-up artifact, and only promote it if an actual external consumer is discovered.

---

## Bottom line

### Keep as confirmed
1. **`DTContract` permissiveness is still intentionally preserved**
   - real current behavior
   - supported by code and regression tests
   - belongs in active maintenance/decision tracking

2. **CLI helper dedupe**
   - was a real maintainability issue at review time
   - should no longer be treated as a current deferred item once the helper cleanup lands
   - belongs in implementation history rather than active deferred tracking

### Do not keep as a current confirmed issue
3. **Future external-consumer shim/generated-copy contingency**
   - not supported as a current repo issue
   - only supported as a future contingency in planning artifacts

## Suggested placement

- Keep #1 in an **active maintenance / decision** document.
- Move #2 out of active deferred-followup tracking once the cleanup implementation is accepted.
- Remove or clearly downgrade #3 from current issue lists; if mentioned, label it as a **future contingency only**.
