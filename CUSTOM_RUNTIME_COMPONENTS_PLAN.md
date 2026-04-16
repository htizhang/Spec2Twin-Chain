# DT Builder Research - Custom Runtime Components Plan

> **Historical planning artifact — not the current source of truth.**
>
> This document records an earlier planning/review pass. The current
> implementation truth lives in `README.md`, `DESIGN.md`, and the live
> `src/dt_builder_research/` + `src/dt_builder_backend/` codepaths.
> Keep this file for historical reasoning only.

## Goal

Enable `dt_builder_research` to let Codex propose bounded runtime component intents and compile them into validated, package-scoped custom components before Stage 2, without redesigning the existing Stage 2 path.

The intended architecture is:

1. Codex authors `RequestPack`
2. Codex authors `SkeletonDraft`
3. `SkeletonDraft.component_intents` may describe bounded custom runtime components
4. the front-end compile path synthesizes validated package-scoped components
5. the final authored package is re-authored with those components
6. the existing backend compile / Stage 2 / runtime flow executes them

## Executive Verdict

The proposal is mostly correct.

The most important conclusion is:

> The downstream backend path is already prepared for package-scoped custom components.
> The missing work is almost entirely in the `dt_builder_research` front half.

Specifically:

- **No major Stage 2 rewrite is needed**
- **A worker adapter is missing**
- **The current prompt contract still forbids runtime generation**
- **The current `component_intents` schema is too narrow**
- **The current compile path hard-disables runtime generation**

## Statement-by-Statement Review

### 1. Relax the prompt contract so runtime generation is allowed

**Verdict: accurate**

Current prompt contract still explicitly forbids runtime generation:

- [src/dt_builder_research/prompts.py:27](src/dt_builder_research/prompts.py)
- [src/dt_builder_research/prompts.py:191](src/dt_builder_research/prompts.py)

Current wording says:

- do not invent arbitrary runtime code
- arbitrary runtime component code generation is out of scope

That directly blocks the intended package-scoped custom-component path.

### 2. Expand `component_intents` so the LLM can express useful runtime requests

**Verdict: accurate**

Current `SkeletonDraft.component_intents` in the front-end schema is too narrow:

- [src/dt_builder_research/contracts.py:770](src/dt_builder_research/contracts.py)
- [src/dt_builder_research/contracts.py:777](src/dt_builder_research/contracts.py)

It currently only allows:

- `name`
- `intent`
- `replacement_node`
- `notes`

But the backend synthesis path expects a richer contract surface through `ComponentSpec`:

- [src/dt_builder_backend/interfaces/contracts.py:16](src/dt_builder_backend/interfaces/contracts.py)

Relevant supported fields there include:

- `insert_after`
- `runtime_prefix`
- `reads`
- `writes`
- `parameters`
- `telemetry`
- `invariants`
- `calibration_targets`
- `mode`
- `replaces`
- `allowed_state_reads`
- `allowed_state_writes`
- `required_runtime_keys`
- `provided_runtime_keys`
- `produced_block_schema`

Important nuance:

- the backend package contracts already preserve `component_intents` as generic dicts
  - [src/dt_builder_backend/packages/contracts.py:210](src/dt_builder_backend/packages/contracts.py)
  - [src/dt_builder_backend/packages/contracts.py:606](src/dt_builder_backend/packages/contracts.py)
- so the missing piece is the **front-end schema**, not a deep backend contract redesign

### 3. Add an app-server-to-`WorkerClient` adapter

**Verdict: accurate**

Backend synthesis expects `WorkerClient.invoke(...)`:

- [src/dt_builder_backend/interfaces/contracts.py:121](src/dt_builder_backend/interfaces/contracts.py)

Worker request/response contracts are:

- [src/dt_builder_backend/interfaces/contracts.py:56](src/dt_builder_backend/interfaces/contracts.py)
- [src/dt_builder_backend/interfaces/contracts.py:82](src/dt_builder_backend/interfaces/contracts.py)

Current app-server layer only exposes:

- `start_thread`
- `list_available_skills`
- `run_structured_turn`

through:

- [src/dt_builder_research/app_server.py:489](src/dt_builder_research/app_server.py)
- [src/dt_builder_research/app_server.py:494](src/dt_builder_research/app_server.py)
- [src/dt_builder_research/app_server.py:503](src/dt_builder_research/app_server.py)

There is no current `invoke()` adapter.

### 4. Change `_compile_package_from_skeleton_draft()` to synthesize custom components

**Verdict: accurate**

Current compile path still authors the package with:

- `custom_components=tuple()`
- `runtime_codegen="disabled"`

at:

- [src/dt_builder_research/pipeline.py:1068](src/dt_builder_research/pipeline.py)
- [src/dt_builder_research/pipeline.py:1115](src/dt_builder_research/pipeline.py)
- [src/dt_builder_research/pipeline.py:1120](src/dt_builder_research/pipeline.py)

There is no provisional-package -> synthesize -> final-package flow yet.

The backend already contains exactly that reference flow:

- provisional package
  - [src/dt_builder_backend/packages/pipeline.py:143](src/dt_builder_backend/packages/pipeline.py)
- synthesize custom components
  - [src/dt_builder_backend/packages/pipeline.py:159](src/dt_builder_backend/packages/pipeline.py)
- re-author with `custom_components`
  - [src/dt_builder_backend/packages/pipeline.py:183](src/dt_builder_backend/packages/pipeline.py)

### 5. Thread the worker adapter into the candidate build path

**Verdict: accurate**

Current `_compile_package_from_skeleton_draft(...)` takes only:

- request text
- attachments
- request pack
- skeleton draft
- selected skills
- selected seeds

It does **not** take any worker client or verifier context.

See:

- [src/dt_builder_research/pipeline.py:1068](src/dt_builder_research/pipeline.py)

It is called from:

- [src/dt_builder_research/pipeline.py:1318](src/dt_builder_research/pipeline.py)

So worker synthesis context must be threaded from `_build_candidate_v2(...)`.

### 6. Stop forcing `runtime_codegen="disabled"`

**Verdict: accurate**

This is currently explicit:

- [src/dt_builder_research/pipeline.py:1120](src/dt_builder_research/pipeline.py)

This is not the main functional blocker by itself, but it is contradictory metadata once custom runtime synthesis is enabled.

### 7. Add an explicit feature flag

**Verdict: recommended**

Current CLI has no custom-runtime flag:

- [src/dt_builder_research/cli.py](src/dt_builder_research/cli.py)

Given that this changes the trust boundary and execution path, a gate such as `--enable-custom-runtime` is the right default.

### 8. Reuse existing downstream runtime support

**Verdict: strongly accurate**

The downstream backend path already supports package-scoped compiled custom components:

- Stage 2 packages pipeline forwards compiled custom components
  - [src/dt_builder_backend/packages/pipeline.py:244](src/dt_builder_backend/packages/pipeline.py)
  - [src/dt_builder_backend/packages/pipeline.py:261](src/dt_builder_backend/packages/pipeline.py)
- optimizer forwards them into evaluation
  - [src/dt_builder_backend/optimization/mixed_nsga2.py:1239](src/dt_builder_backend/optimization/mixed_nsga2.py)
  - [src/dt_builder_backend/optimization/mixed_nsga2.py:1281](src/dt_builder_backend/optimization/mixed_nsga2.py)
- evaluation runner forwards them into runtime
  - [src/dt_builder_backend/evaluation/runner.py:63](src/dt_builder_backend/evaluation/runner.py)
  - [src/dt_builder_backend/evaluation/runner.py:94](src/dt_builder_backend/evaluation/runner.py)
- runtime engine loads and uses them
  - [src/dt_builder_backend/runtime/engine/engine.py:20](src/dt_builder_backend/runtime/engine/engine.py)
  - [src/dt_builder_backend/runtime/engine/engine.py:209](src/dt_builder_backend/runtime/engine/engine.py)
  - [src/dt_builder_backend/runtime/engine/engine.py:245](src/dt_builder_backend/runtime/engine/engine.py)
- compiled custom components are validated during loading
  - [src/dt_builder_backend/runtime/custom_components/package_loader.py:68](src/dt_builder_backend/runtime/custom_components/package_loader.py)
  - [src/dt_builder_backend/runtime/custom_components/package_loader.py:104](src/dt_builder_backend/runtime/custom_components/package_loader.py)

So the comment is right: the downstream path is already prepared.

### 9. Add tests for the new path

**Verdict: accurate**

Current `tests/` do not cover:

- app-server worker adapter behavior
- synthesis-triggered compile path
- non-empty compiled custom component manifests
- runtime propagation of custom components
- invalid generated component rejection from the front-end path

Existing tests still only exercise empty `component_intents` / no custom synthesis.

### 10. Optional stronger fidelity governance

**Verdict: reasonable, but optional**

This is a sensible follow-up after the feature works, not before.

The current runtime capability layer already understands package-scoped components:

- [src/dt_builder_backend/packages/runtime_capabilities.py](src/dt_builder_backend/packages/runtime_capabilities.py)

So stronger gating is feasible later, but should not block the basic synthesis path.

## Main Gap Analysis

The system is currently split like this:

### Already present

- backend custom-component contracts
- backend authoring contracts
- backend synthesis loop
- backend compile support for package-scoped components
- Stage 2 propagation
- runtime loading / validation

### Still missing in `dt_builder_research`

- permission in the prompt contract
- expressive `component_intents` schema
- `WorkerClient` adapter over `codex app-server`
- front-end compile path that actually synthesizes components
- CLI/build flag
- regression tests

## Recommended Implementation Plan

## Phase 1 - Open the front-end contract

### Objective
Allow the model to propose custom runtime behavior, but only through bounded component intents.

### Files

- [src/dt_builder_research/prompts.py](src/dt_builder_research/prompts.py)
- [src/dt_builder_research/contracts.py](src/dt_builder_research/contracts.py)

### Changes

1. Replace the current blanket runtime prohibition in the developer instructions and skeleton prompt with a bounded rule:
   - package-scoped custom runtime components are allowed
   - only through `component_intents`
   - only through validated package compilation
   - built-in modules remain preferred
   - unrestricted arbitrary code generation remains forbidden

2. Expand the `component_intents` schema in `skeleton_draft_schema()` to allow richer structured intent fields.

### Recommended minimal schema expansion

Keep `component_intents` as `dict[str, Any]` in the front-end model, but broaden the JSON schema to include:

- `name`
- `intent`
- `mode`
- `insert_after`
- `replacement_node`
- `replaces`
- `runtime_prefix`
- `reads`
- `writes`
- `telemetry`
- `parameters`
- `invariants`
- `required_runtime_keys`
- `provided_runtime_keys`
- `produced_block_schema`
- `notes`

### Why minimal schema expansion is better than a new front-end dataclass

- the backend already accepts generic component-intent dicts
- the front-end currently serializes them as dicts anyway
- this avoids an unnecessary front-end type system rewrite

## Phase 2 - Add an app-server `WorkerClient` adapter

### Objective
Bridge `codex app-server` to the backend `WorkerClient` protocol.

### New file

- `src/dt_builder_research/worker_client.py`

### Implementation

Add `AppServerWorkerClient` implementing `dt_builder_backend.interfaces.WorkerClient`.

### Required behavior

`invoke(request: WorkerRequest) -> WorkerResponse`

Mapping:

- `request.session_id`
  - if present: reuse as thread id
  - if absent: start a new thread
- `request.prompt`
  - becomes the turn text
- `request.output_schema`
  - becomes the app-server output schema
- `request.cwd`
  - used for turn cwd

Return:

- `text`
- `success`
- `session_id`
  - use the app-server thread id
- `raw_stderr`
- metadata such as:
  - `turn_id`
  - `thread_id`
  - `notification_methods`

### Likely supporting changes

`app_server.py` currently exposes only `run_structured_turn(PromptPack, skills, ...)`.
The adapter will be simpler if you add one lower-level helper such as:

- `run_raw_structured_turn(thread_id, prompt_text, output_schema, cwd, timeout_seconds)`

That avoids manufacturing `PromptPack` objects purely for backend worker calls.

## Phase 3 - Thread the adapter through the front-end candidate loop

### Objective
Make the compile path capable of invoking backend synthesis.

### Files

- [src/dt_builder_research/pipeline.py](src/dt_builder_research/pipeline.py)

### Changes

1. Extend `run_build(...)` with:
   - `enable_custom_runtime: bool = False`

2. Create worker adapters once per run:
   - writer adapter
   - verifier adapter

3. Thread them into `_build_candidate_v2(...)`

4. Extend `_compile_package_from_skeleton_draft(...)` to accept:
   - `enable_custom_runtime`
   - `worker_client`
   - `worker_name`
   - `verifier_client`
   - `verifier_name`
   - `cwd`
   - bundle metadata if you want audit continuity

### Recommended naming

- `worker_name="codex_app_server"`
- `verifier_name="codex_app_server"`

## Phase 4 - Replace the single-step compile path with a two-step synthesis path

### Objective
Actually synthesize package-scoped custom components before final package compile.

### File

- [src/dt_builder_research/pipeline.py](src/dt_builder_research/pipeline.py)

### Current behavior

Current `_compile_package_from_skeleton_draft(...)`:

1. builds request / evidence / design / evaluation artifacts
2. authors package with `custom_components=tuple()`
3. compiles immediately

### New behavior when `enable_custom_runtime=True`

1. Build:
   - `RequestEnvelope`
   - `EvidencePack`
   - `DesignBrief`
   - `ProblemFormulation`
   - `EvaluationContract`
   - `SkeletonContract`

2. Create a provisional authored package:
   - `custom_components=tuple()`
   - request-native requirements
   - provisional runtime capability contract already included by backend package authoring

3. If `skeleton_draft.component_intents` is non-empty:
   - call `synthesize_custom_components(...)`
   - pass:
     - `design_brief`
     - worker adapter(s)
     - worker/verifier names
     - `runtime_capability_contract=provisional_package.runtime_capability_contract`

4. Re-author the final package with:
   - `custom_components=tuple(custom_components)`

5. Compile the final package.

### Backend reference implementation

- provisional package:
  - [src/dt_builder_backend/packages/pipeline.py:143](src/dt_builder_backend/packages/pipeline.py)
- synthesis:
  - [src/dt_builder_backend/packages/pipeline.py:159](src/dt_builder_backend/packages/pipeline.py)
- final authoring with custom components:
  - [src/dt_builder_backend/packages/pipeline.py:183](src/dt_builder_backend/packages/pipeline.py)

## Phase 5 - Fix contradictory metadata

### Objective
Stop advertising disabled runtime generation when it is enabled.

### File

- [src/dt_builder_research/pipeline.py](src/dt_builder_research/pipeline.py)

### Change

Replace:

- `runtime_codegen = "disabled"`

with:

- `runtime_codegen = "package_scoped"` when enabled
- `runtime_codegen = "disabled"` when not enabled

or remove the field entirely if it is no longer used.

## Phase 6 - Add explicit CLI / API control

### Objective
Gate the feature behind an explicit trust-boundary flag.

### Files

- [src/dt_builder_research/cli.py](src/dt_builder_research/cli.py)
- [src/dt_builder_research/pipeline.py](src/dt_builder_research/pipeline.py)

### Change

Add:

- `--enable-custom-runtime`

and thread it to `run_build(...)`.

### Default

- `False`

### Why

- this changes the execution/trust surface
- it should be deliberate and observable

## Phase 7 - Add tests before enabling by default

### Files

- [tests/test_app_server.py](tests/test_app_server.py)
- [tests/test_pipeline.py](tests/test_pipeline.py)
- possibly new:
  - `tests/test_worker_client.py`

### Minimum regression tests

1. **Worker adapter round-trip**
   - `WorkerRequest` -> app-server adapter -> `WorkerResponse`

2. **Schema expansion**
   - richer `component_intents` payload is accepted by `SkeletonDraft` schema

3. **Compile path synthesis**
   - when `enable_custom_runtime=True` and `component_intents` exist:
     - synthesis is invoked
     - final authored package contains non-empty `custom_components`

4. **Compiled package propagation**
   - final compiled package manifests include custom components

5. **Stage 2 propagation**
   - Stage 2 requirements include:
     - `compiled_custom_components`
     - `package_scoped_runtime`

6. **Invalid generated component rejection**
   - synthesis or package loader rejects invalid code via validator

7. **Feature-flag off path**
   - with flag disabled, the existing path remains unchanged

## Phase 8 - Optional stronger fidelity governance

### Objective
Add stricter gating only after the feature works.

### Candidates

- [src/dt_builder_backend/catalog/governance/capability.py](src/dt_builder_backend/catalog/governance/capability.py)
- [src/dt_builder_backend/packages/runtime_capabilities.py](src/dt_builder_backend/packages/runtime_capabilities.py)

### Recommendation

Do this only after the synthesis path is working and tested.

This is a governance hardening step, not the feature-enabling step.

## Minimal Safe Delivery Order

1. relax prompt contract
2. expand `component_intents` schema
3. add app-server `WorkerClient` adapter
4. add `--enable-custom-runtime`
5. refactor `_compile_package_from_skeleton_draft(...)` to provisional -> synthesize -> final compile
6. add tests proving non-empty custom component manifests flow into runtime
7. optionally add stronger fidelity/capability gates

## Non-Goals

This plan does **not** require:

- redesigning Stage 2
- redesigning the runtime engine
- replacing the existing package-scoped custom component backend
- enabling arbitrary unrestricted runtime code generation

## Bottom Line

The exact change to make is:

> Replace the current one-step compile path in `dt_builder_research` with:
> provisional package -> synthesize validated package-scoped custom components -> final package -> compile -> existing Stage 2

The backend already supports the downstream half.
The front-end still needs the prompt, schema, adapter, compile-path, and test work.

## Revisions After Second Review

The follow-up verdict is still mostly right. I am revising the plan in these ways:

1. **Feature flag is mandatory in v1**
   - `--enable-custom-runtime` should not be treated as a nice-to-have.
   - It should be included in the first implementation slice because this changes the trust boundary and compile behavior.

2. **Lower-level app-server helper is strongly preferred**
   - The adapter could manufacture `PromptPack` objects, but that is awkward and front-end-specific.
   - A lower-level helper such as `run_raw_structured_turn(...)` in `app_server.py` is the cleaner path and should be treated as the preferred implementation.

3. **Keep `component_intents` as generic dicts**
   - The backend package contracts already preserve `component_intents` as arbitrary structured mappings.
   - The front-end should broaden the JSON schema, not introduce a new front-end dataclass unless later evidence requires it.

4. **First version may use empty bundle paths**
   - The backend synthesis API still carries `bundle_paths`, `bundle_manifest_path`, and `task_kind` because it was built for the original worker-runtime layer.
   - For the first app-server bridge, it is acceptable to call synthesis with `bundle_paths=()`.
   - But the adapter should still preserve `task_kind`, `session_id`, and metadata so task-aware skill forwarding can be added later without redesign.

5. **Expose custom-runtime mode in run metadata**
   - The run manifest and candidate metadata should record whether custom runtime was enabled.
   - This should be treated as part of the implementation, not optional polish.

6. **Add one extra regression test**
   - In addition to adapter / compile / propagation tests, add a check that archived run metadata reflects custom-runtime enablement so the feature is visible in saved runs.

7. **Worker threads need explicit developer instructions**
   - `CodexAppServerAgent.start_thread(...)` requires `developer_instructions`.
   - The current research-builder instruction surface still forbids runtime generation.
   - So the worker adapter must not blindly create synthesis threads using the existing front-end instruction contract.
   - It should create or reuse threads whose developer instructions are specifically compatible with bounded custom component authoring and verification.

8. **Synthesis failures must remain candidate-local**
   - The existing `_build_candidate_v2(...)` path already treats compile-path exceptions as candidate-local failures with repair feedback.
   - Custom-component synthesis and validation must plug into that same failure model.
   - They must not introduce a new whole-run fatal path unless the entire run is structurally unrecoverable.
