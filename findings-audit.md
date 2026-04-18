# Findings Audit

_Date: 2026-04-17_

This document audits `findings.md` against the **current working tree**. It is intended as a current-state correction layer, not a replacement for `findings.md`'s architectural survey sections.

## Method

I checked `findings.md` section-by-section against the live repository by directly reading the referenced source, tests, docs, and manifests.

Representative verification surfaces included:
- `pyproject.toml`
- `README.md`, `DESIGN.md`, `CONTRIBUTING.md`
- `src/dt_builder_research/**`
- `src/dt_builder_backend/**`
- `app_bundle/**`
- `tests/**`
- `docs/maintenance/**`
- `DETAILED_IDENTIFIED_ISSUES.md`
- `EXTERNAL_REVIEW_VERIFICATION.md`
- `python scripts/sync_app_bundle.py --check`

## Overall verdict

`findings.md` is **useful as a repository map and architectural survey**, but it is **not reliable as a current issue register without edits**.

### Totals
- **Confirmed:** 7
- **Partially confirmed:** 3
- **Not confirmed / stale:** 7

## High-level assessment

### What is strong in `findings.md`
- Top-level package/layout description is mostly accurate.
- Major workflow description is broadly correct.
- Catalog / builder / runtime / package architecture overview is broadly useful.
- The later "Phase 11 — Verification Pass" section improves accuracy substantially.

### What is weak in `findings.md`
- The earlier issue list under Phase 1 still contains several stale or superseded claims.
- Some items are overstated because they describe former behavior that has since been fixed.
- A few items mix live code issues with historical or documentation-only concerns.
- The document partially contradicts itself: some earlier claims are corrected later in Phase 11, but not consistently normalized throughout.

---

## Issue-by-issue verdicts

| # | Claim in `findings.md` | Verdict | Current-state correction |
|---|---|---|---|
| 1 | Silent research-layer normalization | **Partially confirmed** | The normalization is real, but not truly silent because notes are recorded. |
| 2 | `ProfileLoader` stale vs shipped profile shape / legacy loader does not work | **Not confirmed** | Loader now accepts `parameter_overrides`; stale-API concern is much narrower. |
| 3 | Packaged fallback bundle path resolution is cwd-sensitive | **Not confirmed** | Current `_worker_runtime.py` resolves through `app_bundle_layout(__file__)`, not plain cwd. |
| 4 | Installed-package path still flaky in some installations | **Not confirmed** | Current package-data shipping plus install tests materially weaken this claim. |
| 5 | Source-checkout assumptions in research layer | **Partially confirmed** | `project_root()` still prefers source checkout, but catalog/seeds resolution claim is partly outdated. |
| 6 | Local validation overrides verifier failure in custom components | **Not confirmed** | Current code uses the real verifier verdict for final validation. |
| 7 | Shipped bundle config vs generated app-server config drift | **Confirmed** | Still real, though intentionally documented. |
| 8 | Validator is hardened but not a true sandbox | **Confirmed** | Still real and explicitly documented. |
| 9 | Repo-hygiene now covers historical plan docs | **Confirmed (resolved)** | This is accurate, but it is resolved rather than an active issue. |
| 10 | Very large core functions remain | **Confirmed** | Still true. |
| 11 | `CONTRIBUTING.md` hardcodes Python 3.12 | **Not confirmed** | Current doc uses generic `python`/`python3`, not a fixed 3.12 path. |
| 12 | `experiments/packs/phase_e/*` are partial benchmark fixtures | **Confirmed** | Still true. |
| 13 | Asset verification gap | **Not confirmed** | Current tests and sync checks provide real asset/bundle coverage. |
| 14 | Invalid PDF fixture is plain ASCII | **Partially confirmed** | True conceptually, but the filename/details in `findings.md` are stale. |
| 15 | No public license file | **Confirmed** | Still true. |
| 16 | CLI helper duplication remains in build/skeleton/optimize | **Not confirmed in current working tree** | This was true historically, but the current working tree has already centralized the targeted helpers. |
| 17 | `DTContract` permissive component-level validation | **Confirmed** | Still true and regression-tested. |

---

## Detailed corrections

### 1) Silent research-layer normalization
**Verdict:** Partially confirmed

Current code still:
- defaults unknown chain profiles to `evm_pos`
- defaults empty enabled-module lists to the canonical module set
- clears target-based acceptance rules when no target evidence is available

Evidence:
- `src/dt_builder_research/pipeline_request.py:78-86`
- `src/dt_builder_research/pipeline_request.py:102-120`
- `src/dt_builder_research/pipeline_skeleton.py:362-381`
- `tests/test_pipeline.py` lock noted in current repo and maintenance docs

Correction:
- The behavior is **not silent** in the strict sense because normalization notes are added to metadata.

### 2) `ProfileLoader` stale vs shipped profile shape
**Verdict:** Not confirmed

Evidence:
- `src/dt_builder_backend/catalog/loader.py:188-195`
- `src/dt_builder_backend/catalog/loader.py:246`
- `tests/test_catalog_loader.py`

Correction:
- The loader now reads `component_overrides` **or** `parameter_overrides`.
- The stronger claim that the legacy loader no longer works is outdated.
- The residual issue is mainly that the legacy API surface still exists and is partially stale, not that it flatly fails on the shipped profiles.

### 3) Packaged fallback path resolution is cwd-sensitive
**Verdict:** Not confirmed

Evidence:
- `src/dt_builder_backend/app/commands/_worker_runtime.py:102-112`
- `src/dt_builder_backend/app/commands/_worker_runtime.py:175-190`

Correction:
- Current resolution is anchored through `app_bundle_layout(__file__)`, which makes the earlier cwd-sensitive diagnosis outdated.

### 4) Installed-package path still flaky
**Verdict:** Not confirmed

Evidence:
- `pyproject.toml` package-data entries
- `src/dt_builder_backend/catalog/reference_skills.py:164-172`
- `tests/test_wheel_contents.py`
- `tests/test_packaged_install.py`

Correction:
- The working tree now includes package-data shipping and install/wheel tests that materially weaken this claim.
- It may have been true historically, but it is not well-supported as a current-state issue.

### 5) Source-checkout assumptions in research layer
**Verdict:** Partially confirmed

Evidence:
- `src/dt_builder_research/backend.py:18-23`
- `src/dt_builder_research/catalog.py` no longer supports the strongest old hardcoding claim around seeds in the same way previously described

Correction:
- The research layer still has source-checkout assumptions.
- But at least part of the catalog/seeds path claim in `findings.md` is outdated.

### 6) Local validation overrides verifier failure
**Verdict:** Not confirmed

Evidence:
- `src/dt_builder_backend/packages/components.py:1399-1469`

Correction:
- The provisional `{"verdict": "PASS"}` is only used for the provisional local validation step.
- Final validation uses the actual verifier verdict (`effective_verdict = verdict`).
- The stronger override claim is stale.

### 7) Shipped bundle config vs generated runtime config drift
**Verdict:** Confirmed

Evidence:
- `app_bundle/codex/config.toml`
- `app_bundle/settings/codex.json`
- `src/dt_builder_research/app_server.py:61-68`
- `src/dt_builder_research/app_server.py:123-137`

Correction:
- This drift is real.
- But it is also intentionally documented, so it should be framed as an explicit ownership split rather than an unexplained mismatch.

### 8) Validator is hardened but not a sandbox
**Verdict:** Confirmed

Evidence:
- `src/dt_builder_backend/runtime/custom_components/validator.py:1-6`
- `src/dt_builder_backend/runtime/custom_components/validator.py:331`

Correction:
- No correction needed. This remains accurate.

### 9) Repo-hygiene covers historical plan docs
**Verdict:** Confirmed (resolved)

Evidence:
- `.github/workflows/repo-hygiene.yml`

Correction:
- This is accurate, but should be treated as a resolved condition, not as open risk.

### 10) Very large core functions remain
**Verdict:** Confirmed

Evidence from direct AST measurement:
- `src/dt_builder_backend/catalog/reference_skills.py::_build_registry` → 465 lines
- `src/dt_builder_backend/app/commands/optimize.py::run` → 419 lines
- `src/dt_builder_research/pipeline.py::_build_candidate_v2` → 386 lines
- `src/dt_builder_research/pipeline.py::run_build` → 333 lines

Correction:
- Mostly accurate.
- One numeric detail in `findings.md` is slightly stale (`run_build` is 333, not 332).

### 11) `CONTRIBUTING.md` hardcodes Python 3.12
**Verdict:** Not confirmed

Evidence:
- `CONTRIBUTING.md:35-42`
- `pyproject.toml:5-10`

Correction:
- Current contributor commands are generic `python` / `python3`; I did not find the claimed hardcoded 3.12 command in the current file.

### 12) `phase_e` fixtures are partial benchmark/request fixtures
**Verdict:** Confirmed

Evidence:
- `README.md`
- `experiments/packs/phase_e/*.json`
- `src/dt_builder_backend/packages/live_quality_benchmarks.py`

Correction:
- No meaningful correction needed.

### 13) Asset verification gap
**Verdict:** Not confirmed

Evidence:
- `tests/test_bundle_assets.py`
- `tests/test_wheel_contents.py`
- `tests/test_packaged_install.py`
- `python scripts/sync_app_bundle.py --check`

Correction:
- The claimed verification gap is outdated. Current repo state has meaningful asset/bundle/config verification.

### 14) Invalid PDF fixture is plain ASCII
**Verdict:** Partially confirmed

Evidence:
- `tests/fixtures/invalid_pdf/sample_review_attachment.not_pdf.txt`
- `tests/test_repo_hygiene_additional.py`

Correction:
- The underlying concept is correct.
- The filename/details in `findings.md` are stale.

### 15) No public license file
**Verdict:** Confirmed

Evidence:
- repo root
- `CONTRIBUTING.md:70-72`

Correction:
- No correction needed.

### 16) CLI helper duplication remains in build/skeleton/optimize
**Verdict:** Not confirmed in current working tree

Evidence:
- `src/dt_builder_backend/app/commands/_command_common.py`
- `src/dt_builder_backend/app/commands/build.py`
- `src/dt_builder_backend/app/commands/skeleton.py`
- `src/dt_builder_backend/app/commands/optimize.py`
- `tests/test_backend_cli.py`
- `tests/test_backend_packages.py`

Correction:
- This claim is stale relative to the current working tree.
- The targeted helpers have now been centralized and dead command-local collectors removed.

### 17) `DTContract` permissive component-level validation
**Verdict:** Confirmed

Evidence:
- `src/dt_builder_backend/catalog/spec/dt_contract.py:181-188`
- `tests/test_catalog_schema_validator.py:58-66`

Correction:
- No meaningful correction needed.

---

## Recommended use of `findings.md`

### Safe to keep
- repository map
- architecture overview
- layer descriptions
- workflow description
- contract summaries
- bundle/catalog/runtime overviews
- large-function inventory

### Should be revised before relying on it as current issue tracker
- the “Current known issues” section in Phase 1
- any claims that were already superseded by the later Phase 11 verification pass
- any references to helper duplication as still current
- any references to cwd-sensitive bundle resolution or verifier override behavior as live issues

## Bottom line

If `findings.md` is intended to be:
- **an architecture memo** → mostly fine
- **a current issue register** → it needs revision before it is trustworthy

The most important stale items to fix are:
- #3
- #4
- #6
- #11
- #13
- #16

And the most important nuance to add is:
- several earlier claims are superseded by the later “Phase 11 — Verification Pass,” but the document does not consistently normalize them throughout.
