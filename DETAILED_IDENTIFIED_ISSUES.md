# Detailed Identified Issues — `dt_builder_research`

## Purpose

This document records the issues I identified during the comprehensive repo read-through and re-checks them one by one against the current checkout.

This is intended to be:
- a **careful, evidence-backed inventory** of the repo's real issues,
- a **confirmation artifact** rather than a speculative brainstorm,
- and a **source document** for later remediation work.

## Methodology

I did not rely on a single summary or on prior memory alone. The issues below were confirmed by:

1. reading the relevant source files directly,
2. checking test coverage and fixtures,
3. comparing documentation claims against the current code,
4. spot-checking runtime/helper behavior with local commands where appropriate.

Representative commands used during confirmation included:

- `python3 run_builder.py --help`
- `python3 scripts/sync_app_bundle.py --check`
- `PYTHONPATH=src python3.12 - <<'PY' ... ProfileLoader ... PY`
- `PYTHONPATH=src python3.12 - <<'PY' ... _bundle_paths_from_manifest ... PY`
- targeted `rg` / `nl -ba` inspection of code and docs

## Status model

Each issue below is labeled with:

- **Status** — `CONFIRMED`
- **Severity** — `HIGH`, `MEDIUM`, or `LOW`
- **Type** — code, docs, test gap, asset drift, runtime contract, etc.

Where relevant, I also note if the issue is:
- a **behavioral mismatch**
- a **stale document**
- a **drift between assets and runtime**
- or a **trust-boundary / maintainability concern**

---

## 1. Stale top-level planning documents are still presented as if they were current

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** documentation drift / repo-trust issue

### Summary

Two tracked root-level planning documents materially lag the current codebase:

- `CUSTOM_RUNTIME_COMPONENTS_PLAN.md`
- `DT_ENGINE_INDEPENDENCE_PLAN.md`

They are not merely historical context; as currently placed and worded, they read like active guidance. That makes them dangerous because they contradict the live implementation.

### Evidence

#### `CUSTOM_RUNTIME_COMPONENTS_PLAN.md`

This document still claims key front-half custom-runtime capabilities are missing:

- `CUSTOM_RUNTIME_COMPONENTS_PLAN.md:27-32`
  - claims a worker adapter is missing
  - claims the prompt contract still forbids runtime generation
  - claims the `component_intents` schema is too narrow
  - claims the compile path hard-disables runtime generation

- `CUSTOM_RUNTIME_COMPONENTS_PLAN.md:188-193`
  - says the CLI has no explicit custom-runtime flag

- `CUSTOM_RUNTIME_COMPONENTS_PLAN.md:258-265`
  - lists the following as still missing in `dt_builder_research`:
    - permission in the prompt contract
    - expressive `component_intents` schema
    - `WorkerClient` adapter over `codex app-server`
    - front-end compile path that synthesizes components
    - CLI/build flag
    - regression tests

But the current codebase already has those pieces:

- CLI flag:
  - `src/dt_builder_research/cli.py:91-94`
- worker adapter:
  - `src/dt_builder_research/worker_client.py:18-171`
- rich `component_intents` schema:
  - `src/dt_builder_research/contracts.py:789-865`
- compile-path integration:
  - `src/dt_builder_research/pipeline_compile.py:255-279`
- tests:
  - `tests/test_cli.py:77-87`
  - `tests/test_worker_client.py:53-136`
  - `tests/test_pipeline.py:414-460, 775-795, 967-1114`

#### `DT_ENGINE_INDEPENDENCE_PLAN.md`

This document still describes the project as if it is actively coupled to a repo-level `dt_engine` package:

- `DT_ENGINE_INDEPENDENCE_PLAN.md:9-12`
  - says `src/dt_builder_research/` still imports `dt_engine.*`
  - says `ReferenceCatalog` still reads `../../src/dt_engine/catalog`

- `DT_ENGINE_INDEPENDENCE_PLAN.md:21-42`
  - describes backend bootstrap / import coupling through `dt_engine`

- `DT_ENGINE_INDEPENDENCE_PLAN.md:153-169`
  - says migration is only complete once active imports from `dt_engine.*` are gone

But current source says otherwise:

- `src/dt_builder_research/backend.py:8-16`
  - now only resolves `project_root()` via `pyproject.toml` and `src/dt_builder_research`
- `src/dt_builder_research/pipeline.py:64-90`
  - imports local `dt_builder_backend.*`, not `dt_engine.*`

I also confirmed via repo search that there are no active `from dt_engine` / `import dt_engine` uses under `src/` or `tests/`.

### Why this matters

These two files create a trust problem at the root of the repo:

- README / DESIGN / CONTRIBUTING are fairly current
- these plan docs are stale
- they live at the same level, so readers can reasonably mistake them for current source-of-truth

That means the repo’s top-level narrative is internally inconsistent.

### Recommended action

One of:

1. move them into a clearly historical/archive location,
2. prepend an explicit “historical planning artifact; not current source of truth” warning,
3. or refresh them to match the current implementation.

---

## 2. The front-half normalization path silently contracts user intent into defaults

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** behavior / semantic contraction

### Summary

The research-layer normalization path is deliberately strict, but it currently collapses several ambiguous or unsupported inputs into safe defaults with limited visibility.

This is not necessarily “wrong,” but it is a real architectural issue because it can change user intent silently.

### Evidence

#### Unknown chain profiles default to `evm_pos`

- `src/dt_builder_research/pipeline_request.py:78-87`

```python
def _normalize_chain_profile(raw_value: str) -> str:
    ...
    return "evm_pos"
```

If the input profile is not recognized, the code does not fail or preserve ambiguity — it defaults to `evm_pos`.

#### Empty module selections default to a canonical module set

- `src/dt_builder_research/pipeline_request.py:89-107`

If no enabled modules survive normalization, the code injects:

- `network`
- `mempool`
- `consensus`
- `execution`
- `state`
- `telemetry`

#### Acceptance rules are fully cleared when target evidence is absent

- `src/dt_builder_research/pipeline_skeleton.py:351-370`

```python
if allow_targets:
    return current
...
current["all_of"] = []
current["any_of"] = []
return current
```

Even though the note added says target-based acceptance rules were removed, the implementation clears *all* `all_of` / `any_of`, not just the target-dependent subset.

#### The tests explicitly lock this behavior

- `tests/test_pipeline.py:252-281`
- `tests/test_pipeline.py:388-411`

These tests assert:

- `draft.acceptance_rules["all_of"] == []`
- target references are removed
- unresolved gap notes are added

So this is not an accidental side effect; it is currently codified behavior.

### Why this matters

The code optimizes for compile-safe, backend-compatible artifacts. That is a legitimate design choice.

However:

- unknown profile intent can be silently converted into Ethereum PoS assumptions,
- broad acceptance logic can be dropped in one step,
- users may not realize how much their requested design was narrowed.

### Recommended action

Keep the strict behavior if desired, but surface it explicitly:

- record normalization warnings in artifacts/ledger/summary,
- make the fallback visible to users,
- distinguish “target-dependent rule removed” from “all acceptance logic removed.”

---

## 3. `ProfileLoader` is stale relative to the shipped profile format and canonical schema path

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** stale abstraction / misleading exported path

### Summary

The canonical contract/schema/profile machinery is coherent, but the exported convenience loader in `catalog/loader.py` still expects an older profile shape.

That means:

- the “real” catalog path works,
- the loader path is stale and misleading.

### Evidence

#### Loader still expects `component_defaults` / `component_overrides`

- `src/dt_builder_backend/catalog/loader.py:199-210`

```python
component_defaults=profile_data.get("component_defaults", {}),
component_overrides=profile_data.get("component_overrides", {}),
disabled_components=profile_data.get("disabled_components", profile_data.get("disabled_modules", [])),
enabled_components=profile_data.get("enabled_components", profile_data.get("enabled_modules", [])),
```

#### Actual shipped profiles use `parameter_overrides`

- `src/dt_builder_backend/catalog/profiles/evm_pos.json:5-116`

The profile includes:

- `enabled_modules`
- `disabled_modules`
- `parameter_overrides`

not `component_defaults` / `component_overrides`.

#### Canonical schema path expects richer config requirements

- `src/dt_builder_backend/catalog/spec/schema.json:6-10`

The schema requires:

- `spec_version`
- `chain_profile`
- `components`
- `evaluation_policies`

#### Runtime confirmation

I confirmed the mismatch directly:

```text
component_defaults_count 0
component_overrides_count 0
ValueError
Invalid configuration after profile merge: ["Schema validation error: 'spec_version' is a required property"]
```

That came from:

- `PYTHONPATH=src python3.12 ... ProfileLoader.load_profile("evm-pos")`
- `merge_profile_with_config("evm-pos", {})`

### Why this matters

This is not just cosmetic.

It means a public/exported loader path:

- yields empty defaults/overrides from real shipped profiles,
- and can fail when asked to merge config into a schema-valid shape.

So the loader no longer represents the actual canonical profile application path.

### Recommended action

Either:

1. update `ProfileLoader` to match the shipped profile format and schema expectations, or
2. explicitly demote it as legacy/convenience-only and route callers toward the canonical `DTContract` / schema path.

---

## 4. Bundle metadata and bundle docs drift around `seeds/`

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** asset metadata drift

### Summary

`app_bundle/seeds/` is treated as required by tests and by live code, but bundle manifest/docs omit it from the advertised bundle layout.

### Evidence

#### Tests/preflight require `seeds`

- `tests/test_backend_preflight.py:8-18`
- `tests/test_backend_preflight.py:141-168`

The test-side bundle layout explicitly includes:

- `root`
- `skills`
- `settings`
- `policies`
- `manifests`
- `seeds`
- `codex`

And missing `seeds` is treated as a preflight failure.

#### Runtime code loads seeds from `app_bundle/seeds`

- `src/dt_builder_research/catalog.py:42-49`
- `src/dt_builder_research/catalog.py:90-117`

#### Tests expect seeds to load

- `tests/test_catalog.py:14-18`

#### But manifest/docs omit them

- `app_bundle/manifests/bundle_manifest.json:2-9`
- `app_bundle/manifests/worker_bundle.md:7-13`

Manifest `bundle_paths` list:

- root
- skills
- settings
- policies
- manifests
- codex

No `seeds`.

### Why this matters

This creates drift among:

- source/runtime expectations,
- preflight/test expectations,
- and shipped metadata/documentation.

### Recommended action

- add `seeds` to bundle manifest `bundle_paths`
- include seed-file checksums
- update `worker_bundle.md` so the documented bundle layout matches reality

---

## 5. Several bundle skills still point at `blockchain_components` as if it were canonical

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** stale asset references

### Summary

`blockchain_components/` is mostly compatibility scaffolding now, but bundle skills still point to it as if it owns the active runtime/catalog surface.

### Evidence

#### Skills point to blockchain_components paths

- `app_bundle/skills/blockchain-component-catalog/SKILL.md:10-20`
- `app_bundle/skills/blockchain-mempool-modeling/SKILL.md:17-20`
- `app_bundle/skills/blockchain-mev-pbs/SKILL.md:17-20`

Examples include references like:

- `src/dt_builder_backend/blockchain_components/definitions/catalog/`
- `src/dt_builder_backend/blockchain_components/definitions/spec/`
- `src/dt_builder_backend/blockchain_components/runtime/handlers/...`

#### Actual `blockchain_components/` surface is compatibility-only

- `src/dt_builder_backend/blockchain_components/__init__.py:1-7`
- `src/dt_builder_backend/blockchain_components/runtime/__init__.py:1-4`

The namespace mostly contains marker/re-export code, not active canonical implementations.

I also confirmed there are no imports of `dt_builder_backend.blockchain_components` under `src/` or `tests/`.

### Why this matters

The skills are shipped guidance. If they direct users toward compatibility shims instead of the active catalog/runtime surface, they make the repo harder to understand correctly.

### Recommended action

Update the skills to reference the active surfaces under:

- `dt_builder_backend.catalog.*`
- `dt_builder_backend.runtime.*`

instead of legacy compatibility locations.

---

## 6. Packaged fallback bundle path resolution is cwd-sensitive

- **Status:** CONFIRMED
- **Severity:** HIGH
- **Type:** runtime path-resolution bug / brittle fallback behavior

### Summary

The packaged fallback bundle stores relative paths in its manifest, and runtime helpers resolve those paths against the current working directory.

This works at repo root, but becomes brittle elsewhere.

### Evidence

#### Bundled manifest stores relative bundle paths

- `src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json:2-9`

Example:

- `app_bundle`
- `app_bundle/skills`
- `app_bundle/settings`

#### Runtime helper resolves with `Path(value).resolve()`

- `src/dt_builder_backend/app/commands/_worker_runtime.py:159-173`

```python
str(Path(str(value)).resolve())
```

#### Runtime confirmation

I confirmed this directly:

```text
repo_root_bundle_paths_first /Users/htizhang/Documents/GitHub/dt_builder_research/app_bundle/codex
tmp_bundle_paths_first /private/var/folders/.../T/app_bundle/codex
```

So simply changing cwd changes the resolved fallback path.

### Why this matters

This makes packaged-only / non-repo-root execution fragile:

- repo-root works
- alternate cwd can mis-resolve to `/tmp/.../app_bundle/...`

### Recommended action

Anchor bundled manifest resolution to the manifest location (or another stable repo/bundle root), not to ambient cwd.

---

## 7. Custom component synthesis intentionally allows local validation to override verifier failure

- **Status:** CONFIRMED
- **Severity:** MEDIUM-HIGH
- **Type:** trust-boundary / policy issue

### Summary

The custom component synthesis flow can override a verifier result if local validation passes.

### Evidence

- `src/dt_builder_backend/packages/components.py:1462-1478`

If provisional local validation succeeds and verifier verdict is not `PASS`, the code synthesizes a replacement `PASS` verdict with metadata:

- `original_verdict`
- `overridden_by_local_validation: True`

### Why this matters

This may be an intentional robustness choice, but it is a high-impact trust decision because:

- verifier judgment is not final,
- local validation gets final authority in some cases,
- readers/reviewers may assume the opposite.

### Recommended action

At minimum:

- document this explicitly,
- explain why local validation has authority,
- and decide whether this is the intended long-term trust model.

---

## 8. Shipped bundle config/settings do not fully describe the app-server runtime actually used by `dt_builder_research`

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** config ownership drift

### Summary

The shipped bundle config says one thing, while `dt_builder_research.app_server` synthesizes another runtime configuration at execution time.

### Evidence

#### Shipped bundle config/settings

- `app_bundle/codex/config.toml:1-9`
- `app_bundle/settings/codex.json:1-6`

Examples:

- `model_reasoning_effort = "xhigh"`
- `multi_agent = true`
- `approval_mode = "never"`
- `sandbox_mode = "read-only"`

#### App-server runtime config

- `src/dt_builder_research/app_server.py:61-72`
- `src/dt_builder_research/app_server.py:123-137`
- `src/dt_builder_research/app_server.py:467-483`

The app-server client:

- defaults `reasoning_effort="medium"`
- defaults `sandbox_mode="workspace-write"`
- writes a fresh isolated config
- disables apps / multi-agent / hooks
- runs turns with workspace-write sandbox and no network

### Why this matters

Readers may assume the shipped bundle config is authoritative for the research-builder runtime. It is not clearly so.

### Recommended action

Clarify which configuration source is authoritative:

- shipped bundle config, or
- generated app-server runtime config.

If generated runtime config is intentionally authoritative, document that explicitly.

---

## 9. The repo-hygiene workflow guards only a subset of top-level docs

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** documentation governance gap

### Summary

The repo-hygiene workflow checks README / DESIGN / CONTRIBUTING narrative anchors, but not the older tracked planning docs that still live at repo root.

### Evidence

- `.github/workflows/repo-hygiene.yml:27-61`

It validates:

- stale forbidden references
- required repo anchors

across:

- `README.md`
- `DESIGN.md`
- `CONTRIBUTING.md`

But not:

- `CUSTOM_RUNTIME_COMPONENTS_PLAN.md`
- `DT_ENGINE_INDEPENDENCE_PLAN.md`

### Why this matters

That is why those historical docs can drift while the “canonical” docs stay fresh.

### Recommended action

Either:

- archive or clearly mark those plan docs as historical, or
- extend the hygiene policy to cover them too.

---

## 10. `CONTRIBUTING.md` hardcodes Python 3.12 even though repo policy is `>=3.11`

- **Status:** CONFIRMED
- **Severity:** LOW
- **Type:** minor doc drift

### Evidence

- `CONTRIBUTING.md:35-42`
  - hardcodes `python3.12 -m venv`
- `pyproject.toml:10-24`
  - requires `>=3.11`
- `.github/workflows/repo-hygiene.yml:17-25`
  - CI uses Python 3.11

### Why this matters

This is minor, but it is still drift between contributor guidance and the declared support floor.

### Recommended action

Use:

- “Python 3.11+”
or
- a version-agnostic venv example

unless there is a specific reason to recommend 3.12.

---

## 11. Experiment fixtures are partial / benchmark-oriented, not full front-end artifacts

- **Status:** CONFIRMED
- **Severity:** LOW-MEDIUM
- **Type:** fixture interpretation risk

### Summary

The `experiments/packs/phase_e/*` JSON files are benchmark fixtures, not full `SkeletonDraft`-style front-end artifacts.

### Evidence

- `experiments/packs/request_native_blocksim_components/manifest.json:1-5`
- `experiments/packs/request_native_blocksim_components/benchmark_guidance.json:1-72`
- `experiments/packs/phase_e/*.json`
- consumption path:
  - `src/dt_builder_backend/packages/live_quality_benchmarks.py:239-420`

### Why this matters

Without this context, readers may interpret those files as stale or malformed front-end schemas when they are really partial benchmark fixtures.

### Recommended action

Document that:

- `phase_e` files are partial fixtures,
- they are consumed by benchmark loaders,
- they are not intended to validate as full `SkeletonDraft` payloads by themselves.

---

## 12. Code behavior is better verified than bundle assets and skill bodies

- **Status:** CONFIRMED
- **Severity:** MEDIUM
- **Type:** asset verification gap

### Summary

The repo’s code coverage is strong, but the shipped asset/config/skill surface is not validated as deeply.

### Evidence

Direct bundle-skill tests are mostly limited to:

- registry/frontmatter/recommendation behavior
  - `tests/test_skills.py:13-33`
- prompt-surface checks
  - `tests/test_prompts.py:20-152`

There are no broad, direct execution-level tests for many shipped skills/config assets.

This is especially visible in:

- `app_bundle/manifests/*`
- `app_bundle/settings/*`
- `planning-with-files` hooks/scripts/templates
  - `app_bundle/skills/planning-with-files/SKILL.md:5-25`
  - `app_bundle/skills/planning-with-files/scripts/session-catchup.py:59-68`

### Why this matters

The repo can be strong on code correctness while still letting bundle metadata/docs/settings drift quietly.

### Recommended action

Add a lightweight asset-validation lane for:

- manifest completeness
- key config invariants
- major skill/reference integrity
- known sensitive bundle subtrees

---

## Confirmed / not included as primary issues

For clarity, these were *not* treated as primary confirmed issues in this document:

1. blanket “no `exec()` exists anywhere in the tree”
   - false; sandboxed `exec()` exists in custom component validation
2. stale README path complaints
   - already resolved
3. some earlier code-level items that were already fixed in later work
4. purely stylistic concerns without meaningful current impact

---

## Recommended remediation order

1. stale top-level planning docs
2. silent normalization/defaulting visibility
3. stale `ProfileLoader`
4. bundle manifest/docs drift around `seeds/`
5. stale blockchain_components skill references
6. cwd-sensitive bundled manifest resolution
7. config ownership clarification
8. validator-overrides-verifier policy documentation
9. broadened asset verification
10. minor docs/fixture clarification issues

---

## Confidence

High.

These issues were not inferred from a single file or from vague impressions. They were confirmed through direct file inspection, test inspection, and targeted runtime/loader/path checks across the current checkout.
