# DT Builder Research — dt_engine Independence Plan

> **Historical planning artifact — not the current source of truth.**
>
> This document records an earlier migration plan from a `dt_engine`-based
> structure. The current implementation truth lives in `README.md`,
> `DESIGN.md`, and the live `src/dt_builder_research/` +
> `src/dt_builder_backend/` codepaths.
> Keep this file for historical reasoning only.

## Goal

Make `projects/dt_builder_research/` operationally independent from the repo-level `dt_engine` package while preserving the current request-pack → candidate search → compile → Stage 2 → winner-selection workflow.

In practical terms, independence means:

1. `projects/dt_builder_research/` no longer searches upward for `src/dt_engine`.
2. `src/dt_builder_research/` no longer imports `dt_engine.*`.
3. `ReferenceCatalog` no longer reads from `../../src/dt_engine/catalog`.
4. Tests for this project pass in an environment where the repo-level `dt_engine` package is absent.

---

## Current State

### Where `dt_engine` lives now

- Relative to this folder, `dt_engine` is at `../../src/dt_engine/`.
- `dt_builder_research` discovers that location dynamically in `src/dt_builder_research/backend.py`.

### Current coupling points

#### 1. Import-time backend bootstrap
- `src/dt_builder_research/backend.py`
  - `repo_root()` searches upward for `src/dt_engine`
  - `ensure_repo_backend_on_path()` injects the repo `src/` into `sys.path`

#### 2. Direct backend imports in the active pipeline
- `src/dt_builder_research/pipeline.py`
  - imports from:
    - `dt_engine.packages.compiler`
    - `dt_engine.packages.contracts`
    - `dt_engine.packages.evaluation`
    - `dt_engine.packages.pipeline`
    - `dt_engine.catalog.kpi_extractors`

#### 3. Catalog/data-path coupling
- `src/dt_builder_research/catalog.py`
  - points `catalog_root` at `repo_root / "src" / "dt_engine" / "catalog"`

#### 4. Test coupling
- `tests/test_pipeline.py`
  - imports `evaluation_contract_from_design_brief` from `dt_engine.packages.evaluation`

---

## Why a “copy a few functions” approach will fail

The direct imports in `pipeline.py` are only the visible surface. Their transitive dependencies are much wider.

### Direct dependency surface used by this project

- From `dt_engine.packages.compiler`
  - `deterministic_lineage_id`
  - `build_attachment_record`
  - `skeleton_contract_from_design_brief`
  - `authored_package_from_request_intake`
  - `compile_skeleton_package`
  - `build_score_report`

- From `dt_engine.packages.evaluation`
  - `problem_formulation_from_design_brief`
  - `evaluation_contract_from_design_brief`

- From `dt_engine.packages.pipeline`
  - `run_stage2_package_pipeline`

- From `dt_engine.packages.contracts`
  - `DesignBrief`
  - `EvidencePack`
  - `RequestEnvelope`

- From `dt_engine.catalog.kpi_extractors`
  - `supported_kpi_names`

### Why those direct imports are not self-contained

- `dt_engine/packages/compiler.py` depends on:
  - `packages/authoring_contracts.py`
  - `packages/evaluation.py`
  - `packages/runtime_capabilities.py`
  - `packages/scoring.py`
  - `contracts/skeleton_contract.py`
  - catalog templates/node contracts

- `dt_engine/packages/authoring_contracts.py` depends on:
  - block schemas
  - components
  - reference skills
  - capability skills
  - node contracts
  - parameter registry
  - templates
  - runtime helpers

- `dt_engine/packages/runtime_capabilities.py` depends on:
  - runtime backend registry
  - component bindings
  - runtime handlers
  - catalog support metadata

- `dt_engine/builder/stage2/orchestrator.py` depends on:
  - evaluation registry
  - optimization (`mixed_nsga2`)
  - redesign logic
  - compiler/package revision helpers

So the real unit of extraction is a **backend slice**, not a loose list of utility functions.

---

## Recommended Strategy

## Create a local backend package inside this project

Recommended new package:

```text
projects/dt_builder_research/
  src/
    dt_builder_research/
      ...
    dt_builder_backend/
      builder/
      catalog/
      contracts/
      evaluation/
      optimization/
      packages/
      runtime/
```

`dt_builder_research` remains the orchestrator.

`dt_builder_backend` becomes the local replacement for the `dt_engine` subset this project actually needs.

### Why this is the best path

- keeps orchestration and backend concerns separated
- preserves the current architecture shape
- avoids pretending backend logic belongs inside the front-end package
- gives a clear place to vendor first and prune later

---

## Definition of Done

This migration is complete only when all of the following are true:

### Code boundary
- no active imports from `dt_engine.*` remain under `projects/dt_builder_research/`
- `src/dt_builder_research/backend.py` is removed or no longer used for `dt_engine` discovery
- `ReferenceCatalog` resolves local backend catalog assets only

### Runtime behavior
- `run_builder.py build ...` still performs:
  - request intake
  - candidate drafting
  - compile/repair
  - Stage 2 optimization
  - score report generation
  - winner mirroring

### Verification
- local test suite passes
- one gated live run succeeds without importing repo-level `dt_engine`
- renaming/removing the repo-level `src/dt_engine` no longer breaks this project

---

## Migration Phases

## Phase 0 — Freeze Current Behavior

### Objective
Establish the behavioral baseline before extraction.

### Tasks
1. Record the current direct dependency surface.
2. Keep the current passing test suite as the local safety net.
3. Add one explicit note in docs/tests that current behavior must be preserved through extraction.

### Verification gate
- `python -m pytest tests -q`
- existing CLI commands still work before extraction starts

### Deliverables
- dependency map in `findings.md`
- this migration plan document

---

## Phase 1 — Create the local backend foundation

### Objective
Create the minimal package structure for `dt_builder_backend` and move the lowest-risk foundational modules first.

### Copy first

#### Contracts / shared package primitives
- `../../src/dt_engine/packages/contracts.py`

#### Catalog schema / KPI support
- `../../src/dt_engine/catalog/block_schemas.py`
- `../../src/dt_engine/catalog/kpi_extractors.py`

#### Normalization support
- `../../src/dt_engine/packages/normalization_assets.py`

#### Evaluation helper state
- `../../src/dt_engine/evaluation/registry.py`

### Why these first
- they are foundational
- they have relatively low orchestration coupling
- they unlock local evaluation normalization and KPI gating

### Local import rewiring after this phase
- switch `supported_kpi_names` imports to `dt_builder_backend.catalog.kpi_extractors`
- switch `DesignBrief`, `EvidencePack`, `RequestEnvelope` imports to `dt_builder_backend.packages.contracts`

### Verification gate
- tests still pass after import rewiring
- no behavior change in `RequestPack`/draft normalization logic

---

## Phase 2 — Localize evaluation normalization

### Objective
Make `ProblemFormulation` and `EvaluationContract` local.

### Copy
- `../../src/dt_engine/packages/evaluation.py`

### Why this matters
`dt_builder_research` currently depends on backend evaluation normalization to turn `DesignBrief` into canonical evaluation artifacts.

### Switch imports
- replace:
  - `dt_engine.packages.evaluation.problem_formulation_from_design_brief`
  - `dt_engine.packages.evaluation.evaluation_contract_from_design_brief`
- with local `dt_builder_backend.packages.evaluation.*`

### Verification gate
- unit tests around design-brief/evaluation conversion still pass
- objective/constraint normalization behavior remains stable

---

## Phase 3 — Localize package authoring and compilation

### Objective
Make package authoring and compilation fully local.

### Core compiler slice to copy
- `../../src/dt_engine/packages/compiler.py`

### Required transitive dependencies

#### Contracts / structure
- `../../src/dt_engine/contracts/skeleton_contract.py`

#### Compiler support
- `../../src/dt_engine/packages/authoring_contracts.py`
- `../../src/dt_engine/packages/scoring.py`
- `../../src/dt_engine/packages/runtime_capabilities.py`

#### Catalog support required by those modules
- `../../src/dt_engine/catalog/templates.py`
- `../../src/dt_engine/catalog/node_contracts.py`
- `../../src/dt_engine/catalog/components.py`
- `../../src/dt_engine/catalog/capability_skills.py`
- `../../src/dt_engine/catalog/reference_skills.py`
- `../../src/dt_engine/catalog/parameter_registry.py`

#### Runtime support required by runtime capability checks
- `../../src/dt_engine/runtime/backend_registry.py`
- `../../src/dt_engine/runtime/component_bindings.py`
- `../../src/dt_engine/runtime/handlers.py`
- `../../src/dt_engine/runtime/custom_components.py`

### Local import rewiring after this phase
- replace all `dt_engine.packages.compiler.*` imports with local `dt_builder_backend.packages.compiler.*`

### Verification gate
- compile path still produces:
  - request envelope
  - evidence pack
  - design brief
  - problem formulation
  - evaluation contract
  - authored package
  - compiled package
  - compiled skeleton
  - compile report

---

## Phase 4 — Localize Stage 2, but do not copy the old package pipeline verbatim

### Important rule
Do **not** directly vendor `dt_engine/packages/pipeline.py` unchanged as the final shape.

### Why
That module imports extra Stage 0 / Stage 1 workflow code at module load:
- request-native stage 0
- stage 1 setup
- input bundle machinery

But `dt_builder_research` only needs:
- `run_stage2_package_pipeline(...)`

### Recommended implementation
Create a **local slim `dt_builder_backend.packages.pipeline`** containing only:
- `Stage2PackagePipelineResult`
- helpers needed to build it
- `run_stage2_package_pipeline(...)`

### Backend Stage 2 components to vendor
- `../../src/dt_engine/builder/stage2/...`
- `../../src/dt_engine/optimization/mixed_nsga2.py`
- `../../src/dt_engine/packages/redesign.py`
- any stage2 loop helpers transitively required by `builder/stage2/orchestrator.py`

### Why this is the hardest phase
Stage 2 is where execution, scoring, redesign, optimization, and evaluation all meet.

### Verification gate
- candidate-local Stage 2 still runs
- score report still builds
- candidate ranking still works
- stage2 failure handling remains candidate-local

---

## Phase 5 — Localize catalog assets and reference loading

### Objective
Remove the file-path dependency on `../../src/dt_engine/catalog`.

### Current coupling
- `src/dt_builder_research/catalog.py` points directly at repo-level backend catalog data

### Required work
1. Move the required catalog assets under local backend ownership
2. update `ReferenceCatalog` to resolve from the local backend package/directory
3. ensure all required profiles/manifests/schemas still load

### Verification gate
- `tests/test_catalog.py` still passes
- skill/seed selection still works
- reference summaries still render correctly

---

## Phase 6 — Remove repo-root backend discovery

### Objective
Delete the final monorepo-level coupling.

### Required work
1. stop using `ensure_repo_backend_on_path()`
2. remove or replace `src/dt_builder_research/backend.py`
3. switch all internal imports to local backend imports
4. update tests to import from local backend package

### Verification gate
- `rg "dt_engine" projects/dt_builder_research` returns no active code dependency
- the project imports cleanly without mutating `sys.path`

---

## Phase 7 — Independence verification and cutover

### Objective
Prove the folder is actually independent, not just “mostly local.”

### Required checks
1. Run full local test suite
2. Run `python -m compileall src tests`
3. Run one gated live build
4. Temporarily hide or rename repo-level `src/dt_engine`
5. Re-run the local test suite

### Pass condition
Everything still works with only this project’s local code present.

---

## Suggested PR / patch slices

To keep this reversible, split implementation into small reviewable slices.

### PR 1
- add `dt_builder_backend` package skeleton
- copy low-risk foundation modules
- rewire KPI + contracts imports

### PR 2
- copy evaluation normalization
- switch local evaluation imports

### PR 3
- copy compiler slice + immediate support modules
- switch compile path

### PR 4
- copy/runtime-capability + catalog support
- stabilize local compile outputs

### PR 5
- implement slim local Stage 2 pipeline wrapper
- vendor stage2/optimization/redesign dependencies

### PR 6
- rewire catalog pathing
- remove `backend.py` dt_engine lookup
- remove remaining `dt_engine` imports

### PR 7
- independence verification
- cleanup/prune unused vendored backend files

---

## Copy Matrix

| Local target area | Source area | Why needed | Notes |
|---|---|---|---|
| `dt_builder_backend.packages.contracts` | `dt_engine/packages/contracts.py` | core artifact types | foundational |
| `dt_builder_backend.catalog.block_schemas` | `dt_engine/catalog/block_schemas.py` | schema support | needed by KPI + authoring |
| `dt_builder_backend.catalog.kpi_extractors` | `dt_engine/catalog/kpi_extractors.py` | KPI gating | directly used by draft normalization |
| `dt_builder_backend.packages.evaluation` | `dt_engine/packages/evaluation.py` | canonical evaluation normalization | directly used |
| `dt_builder_backend.packages.compiler` | `dt_engine/packages/compiler.py` | package authoring + compilation | heavy transitive slice |
| `dt_builder_backend.packages.authoring_contracts` | `dt_engine/packages/authoring_contracts.py` | skeleton resolution | compiler dependency |
| `dt_builder_backend.packages.scoring` | `dt_engine/packages/scoring.py` | scoring compilation/evaluation | compiler dependency |
| `dt_builder_backend.packages.runtime_capabilities` | `dt_engine/packages/runtime_capabilities.py` | capability gating | compiler dependency |
| `dt_builder_backend.contracts.skeleton_contract` | `dt_engine/contracts/skeleton_contract.py` | canonical skeleton type | compiler/stage2 dependency |
| `dt_builder_backend.builder.stage2` | `dt_engine/builder/stage2/...` | Stage 2 orchestration | required for optimization parity |
| `dt_builder_backend.optimization` | `dt_engine/optimization/...` | optimizer runtime | required by Stage 2 |
| `dt_builder_backend.packages.redesign` | `dt_engine/packages/redesign.py` | stage2 redesign path | keep even if redesign is disabled, unless deliberately pruned |

---

## Non-Goals

This plan does **not** assume:

- rewriting the architecture around a new backend API
- replacing Stage 2 with a different optimizer
- simplifying semantics first and extracting second
- preserving line-by-line file history inside the new local backend

The first milestone is **independence with parity**, not elegance.

---

## Risks

### Risk 1 — Silent semantic drift
If copied modules are manually rewritten too early, local behavior may drift from current backend semantics.

**Mitigation:** vendor first, prune later.

### Risk 2 — Stage 2 pulls in more than expected
The Stage 2 slice has the deepest transitive coupling.

**Mitigation:** isolate it into its own migration phase and keep a slim local `packages.pipeline`.

### Risk 3 — Catalog/runtime assets are easy to overlook
Even if imports are localized, direct file reads can still keep the project dependent on repo-level `dt_engine`.

**Mitigation:** explicitly re-home catalog assets during Phase 5.

### Risk 4 — Tests may pass while runtime still depends on repo state
Unit tests alone may miss remaining path coupling.

**Mitigation:** final cutover test must run with repo-level `src/dt_engine` hidden or renamed.

---

## Recommendation

Use this strategy:

> **Vendor the required backend slice locally first, then prune and simplify after independence is proven.**

That is the safest and most realistic way to make this folder standalone without breaking current behavior.

---

## Immediate Next Action

Start with **Phase 1 only**:

1. scaffold `src/dt_builder_backend/`
2. copy:
   - `packages/contracts.py`
   - `catalog/block_schemas.py`
   - `catalog/kpi_extractors.py`
   - `packages/normalization_assets.py`
   - `evaluation/registry.py`
3. rewire the easiest local imports
4. run the project tests

Do **not** start with Stage 2.
