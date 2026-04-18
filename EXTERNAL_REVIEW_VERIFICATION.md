# External Review Verification — `dt_builder_research`

_Date:_ 2026-04-16

## Purpose

This document checks the external repository review claim-by-claim against the
**current local checkout**, rather than accepting the comments at face value.

The goal is to separate:

- **confirmed issues** that still need attention,
- **stale or no-longer-true claims**, and
- **nuanced claims** that are directionally right but need tighter wording.

## Method used

I verified the review against the current repo using direct code/doc inspection
and a few concrete runtime/build checks.

Representative checks run:

- `python3 -m pytest -q`
- `python3 scripts/sync_app_bundle.py --check`
- built a wheel with `python3.12 -m pip wheel . --no-deps -w /tmp/dt_review_wheel`
- inspected wheel contents with `zipfile`
- installed the built wheel into an isolated virtualenv and invoked
  `dt-builder-research`
- validated `app_bundle/manifests/bundle_manifest.json` against actual
  `app_bundle/` contents
- inspected file/type/path assumptions directly in source
- measured large-function sizes with an AST-based line-count script

## Executive summary

The external review is **partly correct and partly stale** against the current
checkout.

### Confirmed issues still present

1. **The installed-package path is broken** because the built wheel still omits
   required non-Python assets.
2. **The research layer still assumes a source checkout layout** in ways that
   conflict with the installed-package story.
3. **There is still no deterministic fixture-backed end-to-end build example**.
4. **There is still no public license file**.
5. **`sample_review_attachment.pdf` is not actually a PDF**.
6. **The custom-runtime validator is not a true security sandbox** even though
   it is substantially hardened.
7. **Several core orchestration/registry functions are still very large**.

### Not confirmed / stale against the current checkout

1. **The checked-in bundle manifest is stale** — **not confirmed anymore**.
   The current manifest checksums match the current `app_bundle/` contents.
2. The review's earlier test-count framing is also somewhat stale relative to
   the current checkout; the current full suite passes at `166 passed, 1 skipped`.

---

## Claim-by-claim verdict

| External-review claim | Status | Short conclusion |
|---|---|---|
| Installed-package path is broken | **CONFIRMED** | Built wheel still excludes required data assets; isolated installed CLI fails at import time. |
| Source-checkout assumptions conflict with installed-package story | **CONFIRMED** | `backend.py` and `catalog.py` still assume `pyproject.toml`, `src/`, and repo-root `app_bundle/`. |
| Checked-in bundle manifest is stale | **NOT CONFIRMED (stale review)** | Current manifest has 51 checksum entries for 51 files; missing/extra/bad counts are all zero. |
| No deterministic end-to-end build fixture yet | **NOT CONFIRMED (stale review)** | README now points to `tests/test_end_to_end_fixture.py` as an offline deterministic fixture-backed build example. |
| No public license yet | **CONFIRMED** | No top-level license file; `CONTRIBUTING.md` still says license choice is deferred. |
| `sample_review_attachment.pdf` is not actually a PDF | **CONFIRMED** | File is ASCII text containing `not numeric`. |
| Custom runtime execution is not a real security boundary | **CONFIRMED, with nuance** | Validator is significantly hardened, but it still compiles and executes generated code in-process. |
| Some core functions are very large | **CONFIRMED** | Multiple orchestration/registry functions are 300–645 lines long. |

---

# Confirmed issues

## 1. Installed-package path is still broken

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** packaging / installability / user-facing correctness

### What I verified

`README.md` still advertises the installed-package path as canonical for packaged
users:

- `README.md:37-45`
- `CONTRIBUTING.md:21-29`

But the current wheel build still does **not** include the required non-Python
assets.

### Concrete evidence

#### Packaging configuration is still missing package-data declarations

- `pyproject.toml` defines build-system metadata and package discovery only.
- It does **not** define `tool.setuptools.package-data`, `include-package-data`,
  or a `MANIFEST.in` strategy for JSON, Markdown, TOML, bundle assets, or
  catalog files.

Relevant file:

- `pyproject.toml:1-24`

#### Built wheel still omits required assets

I built a wheel directly from the current checkout:

```bash
python3.12 -m pip wheel . --no-deps -w /tmp/dt_review_wheel
```

Inspection of the wheel showed:

- total entries: **207**
- JSON assets: **0**
- Markdown assets: **0**
- TOML assets: **0**
- catalog profiles included: **0**
- catalog manifests included: **0**
- seed JSON included: **0**
- shipped skill `SKILL.md` files included: **0**

The only `_bundled_app_bundle` match found in the wheel was a single Python file
(`session-catchup.py`), which is not sufficient to make the package usable.

#### Isolated installed CLI still fails at import time

I installed that wheel into a clean Python 3.12 virtualenv and invoked
`dt-builder-research`.

It failed **before help output** with:

```text
FileNotFoundError: .../site-packages/dt_builder_backend/catalog/profiles/bitcoin.json
```

The import-time failing path is in:

- `src/dt_builder_backend/catalog/reference_skills.py:161-170`
- `src/dt_builder_backend/catalog/reference_skills.py:174-178`

Specifically, `_raw_profile_payload()` opens a profile JSON by filesystem path,
which is valid in the source tree but fails in the installed wheel because the
JSON files are absent.

### Why this matters

This is the most serious repo-quality problem in the external review, and it is
still real.

The current docs imply that the packaged entrypoint is usable, but the built
package is not self-contained enough to support that claim.

### Recommended follow-up

1. Add explicit package-data configuration for at least:
   - `dt_builder_backend/catalog/profiles/*.json`
   - `dt_builder_backend/catalog/manifests/*.json`
   - any schema JSON needed at runtime
   - `_bundled_app_bundle/**`
   - shipped `SKILL.md` / manifest / seed / policy / settings assets
2. Add a wheel-content regression test.
3. Add an isolated-wheel smoke test that runs at least:
   - `dt-builder-research --help`
   - ideally `dt-builder-research skills list`

---

## 2. Source-checkout assumptions still conflict with the installed-package story

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** runtime path assumptions / packaging boundary

### What I verified

The research layer still assumes that it is running inside a repo checkout with:

- `pyproject.toml`
- `src/dt_builder_research`
- repo-root `app_bundle/`
- repo-root `src/dt_builder_backend/catalog`

### Concrete evidence

#### `project_root()` is repo-layout specific

- `src/dt_builder_research/backend.py:8-17`

```python
for candidate in (current, *current.parents):
    if (candidate / "pyproject.toml").is_file() and (
        candidate / "src" / "dt_builder_research"
    ).exists():
        return candidate
raise RuntimeError("project_root_not_found")
```

That logic is source-checkout-oriented by design.

#### `ReferenceCatalog` uses repo-root filesystem paths

- `src/dt_builder_research/catalog.py:42-50`
- `src/dt_builder_research/catalog.py:52-117`

It hardcodes:

- `self.project_root / "src" / "dt_builder_backend" / "catalog"`
- `self.project_root / "app_bundle" / "seeds"`

That is incompatible with a normal wheel/site-packages installation model.

### Why this matters

Even if wheel data were fixed, the research layer would still not be fully
install-friendly while it depends on repo-root structure rather than resource
loading or install-aware path helpers.

### Recommended follow-up

Either:

1. narrow the docs to say the repo is supported in **source-checkout / editable**
   mode only, or
2. refactor the research-layer asset lookups to use install-aware resource
   access (`importlib.resources` or a unified runtime-path helper layer).

---

## 3. No deterministic fixture-backed end-to-end build example is published yet

- **Status:** NOT CONFIRMED (stale review)
- **Severity:** LOW
- **Type:** stale audit conclusion

### What I verified

The current README no longer says this. It now explicitly points to an offline deterministic fixture-backed build example:

- `README.md:78`

> The repo now also includes an offline deterministic fixture-backed build example in `tests/test_end_to_end_fixture.py`.

I also verified that the fixture-backed test exists:

- `tests/test_end_to_end_fixture.py`

What exists today:

- `experiments/packs/phase_e/*.json`
- these are partial benchmark/experiment fixtures, not full front-end authored
  `RequestPack` / `SkeletonDraft` / end-to-end offline runs
- `tests/test_end_to_end_fixture.py`
  - deterministic fixture-backed build-shaped regression exists

### Why this matters

The stale claim should not be mistaken for current repo truth. The remaining nuance is that the benchmark fixtures and the end-to-end fixture serve different purposes.

### Recommended follow-up

Keep the docs clear that `experiments/packs/phase_e/*` are partial benchmark inputs while `tests/test_end_to_end_fixture.py` is the deterministic build-shaped example.

---

## 4. No public license file is present

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** repository governance / distribution clarity

### What I verified

There is no top-level file matching common license names such as:

- `LICENSE`
- `LICENCE`
- `COPYING`

And `CONTRIBUTING.md` still says:

- `CONTRIBUTING.md:64-66`

> Repository license selection is currently **deferred pending owner decision**.

### Why this matters

For a public-facing repository, lack of an explicit license is a real adoption
and contribution blocker.

### Recommended follow-up

Choose and add a license before presenting the repo as an installable/open repo
for third-party reuse.

---

## 5. `sample_review_attachment.pdf` is not actually a PDF

- **Status:** CONFIRMED
- **Severity:** LOW
- **Type:** fixture naming / repo clarity

### What I verified

The file type is:

- `sample_review_attachment.pdf: ASCII text, with no line terminators`

Its contents are:

```text
not numeric
```

### Why this matters

This is a minor issue, but it is misleading at repo root. It looks like a real
sample attachment while actually behaving like an invalid/malformed fixture.

### Recommended follow-up

Move it under a test-fixture path with a clearer name, or replace it with a real
minimal PDF if it is intended to be a sample attachment.

---

## 6. Custom-runtime validation is not a true security sandbox

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** security-boundary clarity

### What I verified

The external review is directionally correct here, but the right phrasing is:

> the validator is significantly hardened, but it is still not a true sandbox

The code still does in-process compilation and execution:

- `src/dt_builder_backend/runtime/custom_components/validator.py:323-325`

```python
compiled = compile(source_code, "<custom_component>", "exec")
exec(compiled, sandbox_globals, sandbox_locals)
```

That means the repo should not overstate this as a robust adversarial-code
sandbox.

### Important nuance

This is **not** a casual or naive execution path. The validator also includes:

- AST checks
- restricted builtins
- signature validation
- state-contract checks
- dry-run validation
- post-verifier gating

So the review is right about the trust-boundary limitation, but it would be
wrong to describe this as “just raw exec with no hardening.”

### Recommended follow-up

Document explicitly that this is a **research/runtime validation boundary**, not
an adversarially hardened sandbox. If hostile code is in scope, move execution
into a stronger isolation boundary (subprocess/container/sandbox with resource
limits).

---

## 7. Several core functions are still very large

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** maintainability / reviewability

### What I verified

AST-based line counts on the current checkout still show very large functions,
including:

- `src/dt_builder_backend/catalog/spec/kpi_calculators.py:67-711` — `_register_all_kpis` — **645 lines**
- `src/dt_builder_backend/catalog/reference_skills.py:174-638` — `_build_registry` — **465 lines**
- `src/dt_builder_backend/app/commands/optimize.py:138-556` — `run` — **419 lines**
- `src/dt_builder_research/pipeline.py:262-647` — `_build_candidate_v2` — **386 lines**
- `src/dt_builder_research/pipeline.py:649-980` — `run_build` — **332 lines**

### Why this matters

Large orchestration/registry functions are not automatically wrong, but they do
increase change risk, narrow testability, and make localized refactors harder.

### Recommended follow-up

Refactor the largest paths by responsibility boundary rather than stylistic
micro-splitting. The highest-value targets remain:

- research pipeline orchestration
- reference-skill registry construction
- optimization CLI orchestration
- KPI registration bootstrap

---

# Claims that are not confirmed against the current checkout

## A. The checked-in bundle manifest is stale

- **Status:** NOT CONFIRMED against the current checkout
- **Why:** this appears to be stale relative to the repo as it exists now

### What I verified

I compared `app_bundle/manifests/bundle_manifest.json` against actual
`app_bundle/` contents.

Current result:

- checksum entries: **51**
- actual files: **51**
- missing files: **0**
- extra files: **0**
- bad checksums: **0**

So the current checkout no longer matches the external review’s manifest-drift
claim.

### Conclusion

This claim should be treated as **stale**, not as a current issue.

---

# Bottom line

The external review was **substantially right** about the repo’s remaining weak
spots, but it is **no longer fully current**.

## Confirmed high-signal issues still present

1. broken installed-package path / missing package data
2. source-checkout assumptions in the research layer
3. no deterministic fixture-backed end-to-end build example
4. no license
5. misleading sample PDF fixture
6. custom-runtime validator is not a true sandbox boundary
7. very large core orchestration/registry functions

## Not currently true anymore

1. stale bundle-manifest checksum claim

## Highest-priority fix

The top priority remains:

> **Make the built wheel self-contained and test it outside the source checkout.**

Until that is fixed, the repo should be described primarily as a
**source-checkout / editable-install research prototype**, not a robust
installed-package tool.
