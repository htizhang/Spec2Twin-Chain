# High-Value Risk Verification

_Date: 2026-04-16_

## Implementation update

As of the current remediation pass:

- `SchemaValidator.validate_chain_profile()` has been fixed to read `chain_profile` from the correct schema location.
- The broken `render_docx.py` reference has been removed from the maintained DOCX skill surface.
- The unmanaged Stage-1 duplicate `doc` / `pdf` / `spreadsheet` skill files under `src/dt_builder_backend/builder/stage1/input_parser/skills/` have been removed because no in-repo consumer was found.
- `DTContract` permissiveness for extra component-level parameters remains preserved by explicit policy decision; tightening was deferred.
- CLI helper duplication in `src/dt_builder_backend/app/commands/build.py`, `src/dt_builder_backend/app/commands/skeleton.py`, and `src/dt_builder_backend/app/commands/optimize.py` has been reduced by centralizing the remaining shared command helpers and removing dead local collector duplicates.
- The stale maintenance/audit notes identified below were refreshed where they contradicted the live repo state.

This note verifies a set of previously identified risks against the **current** repository state.
It distinguishes between:

- **Confirmed** — the current code or docs clearly support the claim
- **Partially confirmed** — some part of the claim is real, but the original wording overstates it or mixes risk with intentional design
- **Not confirmed** — the current repo does not support the claim

## Review method

I verified the claims by reading the relevant source files and running a small set of targeted checks:

- `python scripts/sync_app_bundle.py --check`
- repo-wide file search for `render_docx.py`
- direct inspection of the cited files under:
  - `src/dt_builder_research/`
  - `src/dt_builder_backend/catalog/spec/`
  - `src/dt_builder_backend/runtime/custom_components/`
  - `src/dt_builder_backend/app/commands/`
  - `app_bundle/`
  - `src/dt_builder_backend/_bundled_app_bundle/`
  - top-level audit / planning markdown files

## Verdict summary

| # | Claim | Verdict | Severity | Notes |
|---|---|---|---|---|
| 1 | Permissive normalization can hide bad model output | Partially confirmed | Medium | Chain profiles are defaulted; module claim was overstated |
| 2 | Schema / validation looseness | Partially confirmed | Medium | `chain_profile` lookup bug was fixed; extra component params remain allowed by policy |
| 3 | Custom component execution trust boundary | Confirmed | High | Code explicitly says it is not an adversarial sandbox and executes code in-process |
| 4 | Bundle duplication risk | Not confirmed | Low | Canonical/mirror bundle is in sync and the unmanaged Stage-1 duplicate skill files were removed |
| 5 | Broken bundle reference to `scripts/render_docx.py` | Not confirmed | Low | The broken DOCX helper reference was removed from the maintained skill surface |
| 6 | Some docs / audit files are stale | Partially confirmed | Low | Historical docs are intentionally historical; stale active audit conclusions were refreshed |
| 7 | CLI command duplication | Not confirmed | Low | The remaining shared command helpers were centralized and dead local collector duplicates were removed in the current remediation |

---

## 1) Permissive normalization can hide bad model output

**Verdict:** Partially confirmed  
**Severity:** Medium

### What is real

Unknown chain profiles are silently coerced to `evm_pos`:

- `src/dt_builder_research/pipeline_request.py:78-86`
- `src/dt_builder_research/pipeline_request.py:95-96`

The code explicitly returns `"evm_pos"` for an unrecognized profile and emits a normalization note such as:

- `Unrecognized chain profile ...; defaulted to evm_pos`

This means a bad model output can survive intake and continue deeper into the pipeline.

### What was overstated

The original wording said that **unknown modules** are also coerced into defaults. That is not exactly what the current code does.

- `src/dt_builder_research/pipeline_request.py:102-120`

Current behavior:

- known aliases are normalized
- empty / missing module lists default to a standard set
- unknown module names are lowercased and preserved rather than rewritten to the default set

So the risk is real for **missing module lists** and **unknown chain profiles**, but the original claim overstates the behavior for **unknown module names**.

### Careful wording

> The current request normalization is permissive. Unrecognized chain profiles are defaulted to `evm_pos`, and empty module lists are backfilled with a standard module set. This reduces hard failures, but it can also let low-quality model output survive longer than intended.

---

## 2) Schema / validation looseness

**Verdict:** Partially confirmed  
**Severity:** Medium

### Current implementation status

- `SchemaValidator.validate_chain_profile()` now reads `chain_profile` from the correct schema location.
- The remaining looseness is intentional: extra component-level parameters still remain allowed under `DTContract` by explicit preserve-by-default policy.

### 2a) Extra component parameters can survive validation

- `src/dt_builder_backend/catalog/spec/dt_contract.py:181-188`

The code explicitly says:

- `Allow extra component parameters without failing validation.`

It filters out `additionalProperties` errors under `components`, so unknown component fields can survive schema validation.

This may be an intentional forward-compatibility choice, but it is still real validation looseness.

### 2b) `validate_chain_profile()` previously read the schema from the wrong level

- Pre-fix evidence: `src/dt_builder_backend/catalog/spec/schema.py:251`

The old code path used:

- `profile_schema = self.schema.get("chain_profile", {})`

But `chain_profile` lives under `properties` in `schema.json`, not at the top level.

That helper was previously reading the JSON Schema field from the wrong location. It has now been corrected; the remaining behavior is preserved alias/fallback handling, not the old lookup bug.

### Careful wording

> Validation is intentionally permissive in at least one important place: extra component-level parameters are not rejected. The previously incorrect `SchemaValidator.validate_chain_profile()` schema lookup has now been fixed, while alias/fallback handling remains intentionally preserved.

---

## 3) Custom component execution trust boundary

**Verdict:** Confirmed  
**Severity:** High

### Evidence

The validator module states this explicitly at the top of the file:

- `src/dt_builder_backend/runtime/custom_components/validator.py:1-6`

It says the module is:

- a hardened research/runtime validation boundary
- **not** a hardened adversarial sandbox
- and that validated handlers are still compiled and executed in-process

The implementation does exactly that:

- `src/dt_builder_backend/runtime/custom_components/validator.py:331`

It uses `exec(compiled, sandbox_globals, sandbox_locals)` during handler compilation/validation.

### Why this matters

This is not necessarily a bug if the system assumes trusted or semi-trusted generated code. But it is a real trust-boundary limitation and should not be described as a sandbox.

### Careful wording

> The custom-component validator is a guardrail, not a real sandbox. The code explicitly documents that validated handlers are still compiled and executed in-process, so this path should be treated as trusted-code extension rather than adversarial isolation.

---

## 4) Bundle duplication risk

**Verdict:** Not confirmed  
**Severity:** Low

### Current implementation status

- `app_bundle/**` and `src/dt_builder_backend/_bundled_app_bundle/**` remain in sync.
- The unmanaged Stage-1 duplicate `doc` / `pdf` / `spreadsheet` skill files under `src/dt_builder_backend/builder/stage1/input_parser/skills/` were removed after a no-consumer audit.

### What is confirmed

#### 4a) `app_bundle/**` and `_bundled_app_bundle/**` are currently in sync

Observed command result:

```text
Bundle sync check
missing: 0
extra: 0
different: 0
```

Verified with:

- `python scripts/sync_app_bundle.py --check`

So there is **no current drift** between the canonical bundle and the packaged mirror.

#### 4b) `sync_app_bundle.py` only manages canonical -> packaged mirror

- `scripts/sync_app_bundle.py:27`
- `scripts/sync_app_bundle.py:130-133`

The script only syncs:

- source: `app_bundle/`
- destination: `src/dt_builder_backend/_bundled_app_bundle/`

### Careful wording

> There is no active bundle drift between `app_bundle/` and `_bundled_app_bundle/`. The previously unmanaged third copy of attachment-oriented Stage-1 skill files was removed, so the original multi-copy maintenance risk no longer exists in that form.

---

## 5) Broken bundle reference to `scripts/render_docx.py`

**Verdict:** Not confirmed  
**Severity:** Low

### Current implementation status

The broken DOCX helper reference was removed from the maintained bundle skill surface.

### Evidence

The DOCX skill previously referenced the helper in multiple places:

- `app_bundle/skills/doc/SKILL.md:3`
- `app_bundle/skills/doc/SKILL.md:17`
- `app_bundle/skills/doc/SKILL.md:67`

But a repo-wide file search found no non-OMX file named `render_docx.py`.

Observed result:

```text
NO_NON_OMX_RENDER_DOCX_FILE
```

That issue has now been fixed by removing the missing-helper reference from the maintained skill surface.

### Careful wording

> The shipped DOCX skill previously referenced `scripts/render_docx.py`, but that broken guidance has now been removed.

---

## 6) Some docs / audit files are stale

**Verdict:** Partially confirmed  
**Severity:** Low

### Current implementation status

- Explicitly historical planning documents remain historical by design.
- Stale active conclusions in `DETAILED_IDENTIFIED_ISSUES.md` and `EXTERNAL_REVIEW_VERIFICATION.md` were refreshed where they contradicted the live repo state.

### 6a) `CUSTOM_RUNTIME_COMPONENTS_PLAN.md` and `DT_ENGINE_INDEPENDENCE_PLAN.md`

These are explicitly historical by design, so their age is **not** a bug by itself.

- `CUSTOM_RUNTIME_COMPONENTS_PLAN.md:3-7`
- `DT_ENGINE_INDEPENDENCE_PLAN.md:3-8`

Both files clearly say they are historical planning artifacts and not the current source of truth.

### 6b) Parts of `DETAILED_IDENTIFIED_ISSUES.md` are stale

Confirmed stale examples:

- `DETAILED_IDENTIFIED_ISSUES.md:324` says bundle manifest/docs omit `seeds/`
- current manifest includes `seeds` (`app_bundle/manifests/bundle_manifest.json:2-8`)
- current worker bundle doc includes `seeds` (`app_bundle/manifests/worker_bundle.md:13`, `:39`)

Another stale example:

- `DETAILED_IDENTIFIED_ISSUES.md:394` says bundle skills still point to `blockchain_components` as canonical
- current bundle skills instead point to `dt_builder_backend.catalog.*` / `dt_builder_backend.runtime.*`

### 6c) Parts of `EXTERNAL_REVIEW_VERIFICATION.md` are stale

- `EXTERNAL_REVIEW_VERIFICATION.md:68` says there is no deterministic end-to-end fixture yet
- current README says there **is** one (`README.md:78`)

### Careful wording

> The two planning docs are intentionally historical and should stay treated as such. The real staleness problem is narrower: some conclusions in `DETAILED_IDENTIFIED_ISSUES.md` and `EXTERNAL_REVIEW_VERIFICATION.md` no longer match the current codebase and tests.

---

## 7) CLI command duplication

**Verdict:** Not confirmed  
**Severity:** Low

### Current implementation status

The remaining command-helper duplication identified in the original review has been addressed in the current remediation pass:

- shared command helpers were centralized into `src/dt_builder_backend/app/commands/_command_common.py`
- dead command-local `_collect_package_revisions(...)` helpers were removed from `build.py` and `optimize.py`
- live package-revision collection remains in `src/dt_builder_backend/packages/pipeline.py`

### Evidence

The current command modules now import the shared helpers rather than defining the targeted duplicates locally, and the regression tests were expanded to lock that post-cleanup state.

### Careful wording

> The original localized helper duplication across `build.py`, `skeleton.py`, and `optimize.py` was real, but it has now been remediated in the current cleanup pass. Broader command-architecture cleanup remains out of scope.

---

## Recommended follow-up priority

1. **High**
   - Clarify or tighten the trust-boundary documentation around custom components.

2. **Medium**
   - Decide whether extra component parameters should remain allowed.

3. **Low**
   - Refresh stale audit markdown conclusions.

## Bottom line

The strongest confirmed issues are:

- permissive validation in a few important places
- a non-sandbox custom-component execution model

The weakest / most overstated original claim was claim **#1**: chain-profile coercion is real, but the module-defaulting part was broader than what the current code actually does.
