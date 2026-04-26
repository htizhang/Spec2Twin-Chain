# DT Builder Research Design

This document records the agreed next-step design for `dt_builder_research` after reviewing `AutoResearchClaw` and `SGA`.

The goal is not to turn the research builder into another large platform. The goal is to keep the prototype flat, agent-driven, and inspectable while preserving the DT backend's compiler and runtime boundary.

## Where this lives in code today

For first-time navigation, start with [`README.md`](./README.md). It is the primary repository map. This document is the **design-intent companion**, not the current implementation source of truth; current implementation architecture lives in [`architecture.md`](./architecture.md).

The main implementation anchors for the current design are:

- [`run_builder.py`](./run_builder.py) — repo-local launcher
- [`src/dt_builder_research/cli.py`](./src/dt_builder_research/cli.py) — research-builder CLI surface
- [`src/dt_builder_research/pipeline.py`](./src/dt_builder_research/pipeline.py) — candidate-search orchestration loop
- [`src/dt_builder_research/app_server.py`](./src/dt_builder_research/app_server.py) — Codex app-server transport and isolated `CODEX_HOME` runtime
- [`src/dt_builder_backend/packages/pipeline.py`](./src/dt_builder_backend/packages/pipeline.py) — canonical backend stage-1 / stage-2 package pipeline
- [`src/dt_builder_backend/builder/stage0/intake.py`](./src/dt_builder_backend/builder/stage0/intake.py) — Stage 0 request-native intake and bounded author/verify loops
- [`src/dt_builder_backend/builder/stage2/orchestrator.py`](./src/dt_builder_backend/builder/stage2/orchestrator.py) — Stage 2 optimize/redesign orchestration
- [`src/dt_builder_backend/builder/stage2/orchestrator.py`](./src/dt_builder_backend/builder/stage2/orchestrator.py) also now exposes typed `DesignLoopInputs` / `DesignLoopConfig` so Stage-2 call sites do not need to thread large keyword bundles manually
- [`src/dt_builder_backend/runtime/engine/engine.py`](./src/dt_builder_backend/runtime/engine/engine.py) — deterministic runtime execution
- [`src/dt_builder_backend/catalog/spec/dt_contract.py`](./src/dt_builder_backend/catalog/spec/dt_contract.py) — `DTContract` and contract validation
- [`app_bundle/`](./app_bundle/) — canonical worker/reference bundle
- [`experiments/packs/`](./experiments/packs/) — committed benchmark/request fixtures; `phase_e/*` contains partial benchmark inputs rather than full front-end authored artifacts
- [`tests/`](./tests/) — executable regression/spec surface

## Core Position

- `codex app-server` remains the control plane.
- The agent owns request interpretation, skeleton authoring, skeleton revision, and bounded custom-runtime intent specification.
- The backend owns compilation, validation, deterministic execution, Stage 2 optimization, and validation of any package-scoped custom components.
- Built-in DT components stop being the only hardcoded authoring path.
- Built-in DT components remain canonical execution templates and compile/runtime anchors.
- There is no separate cheap evaluation pass. Every compile-valid skeleton goes directly into the real Stage 2.
- There is no arbitrary or unbounded runtime code generation path; optional runtime synthesis remains bounded, package-scoped, and compiler-validated.

## Borrowed Patterns

From `SGA`, the research builder should borrow these patterns:

- A flat outer loop: seed references, propose a candidate, evaluate it, summarize feedback, propose again.
- Prompt packs assembled from stage-specific reusable sections instead of one giant orchestration prompt.
- A lightweight registry for named references, seeds, and authoring variants.
- A clean seam between discrete structure and continuous tuning.
- Strong run-artifact hygiene: prompts, raw outputs, candidate drafts, compile results, optimization results, and iteration history are all persisted.

It should not borrow these `SGA` choices:

- direct provider SDK branching inside the orchestration class
- regex parsing of markdown sections as the main contract
- free-form model-written runtime code as the canonical executable artifact
- differentiable Adam-based inner optimization as the DT optimizer

## Target Workflow

The intended workflow is:

1. The user provides unstructured request text plus optional attachments, traces, notes, or datasets.
2. Codex authors a `RequestPack`.
3. The builder selects a small set of seed references from a template registry and the DT catalog.
4. Codex authors a `SkeletonDraft` using:
   - the `RequestPack`
   - the selected skills
   - the selected seed references
   - canonical parameter-surface guidance from the DT backend catalog
   - prior iteration history
   - prior compile or Stage 2 feedback
5. If bounded custom runtime is explicitly enabled and the draft contains valid `component_intents`, the backend first synthesizes package-scoped custom components.
6. The backend compiles the draft into:
   - `DesignBrief`
   - `ProblemFormulation`
   - `EvaluationContract`
   - `SkeletonContract`
   - authored package
   - compiled package
   - compiled skeleton / optimization-ready search surface
7. If compilation fails, normalized compiler feedback is returned to Codex and the draft is revised.
8. If compilation succeeds, the builder runs the real Stage 2 immediately on that compiled skeleton.
9. The builder archives:
   - prompt packs
   - raw worker outputs
   - selected skills and references
   - `RequestPack`
   - `SkeletonDraft`
   - compiled artifacts
   - Stage 2 outputs
   - summarized feedback for the next iteration
10. The builder repeats the outer loop until the search budget is exhausted.
11. The builder selects the best final compiled package / best configuration from the evaluated skeletons.

## Design Diagram

```mermaid
flowchart TD
    A["User request + files"] --> B["Codex intake turn -> RequestPack"]
    B --> C["Seed/template selection"]
    C --> D["Prompt pack assembly with history + references + parameter surface"]
    D --> E["Codex -> SkeletonDraft"]
    E --> F["Compile draft -> compiled search surface"]

    F --> G{"Compile valid?"}
    G -- "No" --> H["Normalize compile errors"]
    H --> D

    G -- "Yes" --> I["Run real Stage 2 on this skeleton"]
    I --> J["Archive outputs + summarize feedback"]
    J --> K{"Outer-loop budget left?"}
    K -- "Yes" --> D
    K -- "No" --> L["Select best final package/configuration"]
```

The diagram intentionally flattens one level of nesting. The concrete implementation is:

- outer candidate loop
- inner compile-repair loop per candidate
- Stage 2 run after the first successful compile for that candidate

## Core Contracts

The outer loop should revolve around these contracts:

- `RequestPack`
  - normalized problem statement
  - evidence summary
  - chain-family candidates
  - requested outcomes
  - evaluation signals
  - assumptions and unresolved gaps
  - attachment inventory and intake metadata
- `SkeletonDraft`
  - chain/profile hypothesis
  - requested capabilities
  - enabled modules / subsystem graph
  - component selections
  - parameter intents
  - discrete choices
  - objectives
  - constraints
  - evaluation contract content
  - derived metrics and acceptance rules
  - parameter priors
  - redesign policy metadata for the bounded default-on Stage-2 helper in the research path
  - assumptions and unresolved gaps
  - bounded `component_intents` when custom runtime is explicitly enabled
  - primary progress metric, evidence confidence, and metadata
  - rationale
- `CompiledSkeleton`
  - conceptual compiled-search-surface contract materialized as:
    - the richer `compiled_skeleton` payload written by the pipeline
    - a lighter `CompiledSkeletonArtifact` summary stored in candidate records
  - normalized executable component mapping
  - normalized parameter surface
  - normalized objective and constraint set
  - compiled scoring/evaluation plan
  - runtime capability report
  - canonical parameter/discrete-choice keys and compiled package hash
- `SkeletonCandidateRecord`
  - iteration id
  - Stage 2 seed
  - selected seeds/references
  - `SkeletonDraft`
  - compile status
  - compile report
  - Stage 2 summary
  - feedback summary
  - final rank / selection status

## Target Module Responsibilities

- `app_server.py`
  - keep the current `codex app-server` transport
  - run turns inside an isolated `CODEX_HOME` with a minimal Codex config tuned for the builder
  - explicitly handle or fail fast on app-server server-request methods
  - no provider-specific SDK branching
- `skills.py`
  - keep metadata-bearing `SKILL.md` loading
  - extend toward seed/reference selection support
- `catalog.py`
  - continue exposing DT catalog references
  - render canonical parameter-surface guidance from the backend registry
  - grow into a seed/template registry rather than only a summary formatter
- `prompts.py`
  - keep stage-specific prompt packs
  - keep reusable history, feedback, seed-reference, and parameter-surface sections
  - avoid one monolithic orchestration prompt even when individual stage prompts remain large
- `pipeline.py`
  - become the outer skeleton-search loop
  - current compile-repair loop becomes one inner step of that search
  - preserve the explicit seam between outer-loop structure search and inner-loop Stage 2 tuning
- `run_ledger.py`
  - extend from per-attempt compile tracking to per-candidate archive tracking
  - mirror only the selected winner into the run root while preserving full candidate history
- `contracts.py`
  - keep `RequestPack` and `SkeletonDraft`
  - add explicit candidate-history / compiled-skeleton / ranking contracts

## Alignment Check Against The Current Codebase

As of `2026-04-08`, the agreed outer-loop design is implemented in the prototype, with the clarifications below reflecting how the current code actually behaves.

### Already Implemented

- App-server transport is real in [app_server.py](./src/dt_builder_research/app_server.py).
- The app-server client now runs inside an isolated `CODEX_HOME` with a minimal generated Codex config and model-instructions file in [app_server.py](./src/dt_builder_research/app_server.py).
- That generated isolated config is the authoritative runtime config for `dt_builder_research` app-server turns; the shipped bundle config under `app_bundle/codex/` exists for bundle delivery and related worker/tooling flows, not as the exact research-runtime mirror.
- Structured request intake exists through `RequestPack` in [contracts.py](./src/dt_builder_research/contracts.py).
- Structured skeleton authoring exists through `SkeletonDraft` in [contracts.py](./src/dt_builder_research/contracts.py).
- Prompt packs are already separated by stage in [prompts.py](./src/dt_builder_research/prompts.py).
- Skills are already metadata-bearing and deterministic in [skills.py](./src/dt_builder_research/skills.py).
- Built-ins are already presented as references/templates in prompts and catalog summaries:
  - [prompts.py](./src/dt_builder_research/prompts.py)
  - [catalog.py](./src/dt_builder_research/catalog.py)
- The prototype now runs an outer skeleton-search loop in [pipeline.py](./src/dt_builder_research/pipeline.py).
- Stage 2 reuse now happens per compile-valid candidate in [pipeline.py](./src/dt_builder_research/pipeline.py).
- Prompt and run artifact persistence now includes per-candidate archives in [run_ledger.py](./src/dt_builder_research/run_ledger.py).
- The catalog now includes a named seed/template registry under `app_bundle/seeds/`, loaded by [catalog.py](./src/dt_builder_research/catalog.py).
- The catalog now also contributes canonical parameter-surface guidance to skeleton authoring in [catalog.py](./src/dt_builder_research/catalog.py) and [pipeline.py](./src/dt_builder_research/pipeline.py).
- The CLI now exposes outer-loop controls in [cli.py](./src/dt_builder_research/cli.py).
- The prototype now supports bounded package-scoped custom runtime synthesis through the custom-runtime gate in [cli.py](./src/dt_builder_research/cli.py) and [pipeline_compile.py](./src/dt_builder_research/pipeline_compile.py). The current no-flag high-level research path defaults to bounded custom runtime plus compiler-owned parameter admission, while explicit flags still provide compatibility rollback.
- Package-scoped custom runtime synthesis now requires both local validator success and verifier PASS; local dry-run validation is necessary evidence, but it does not override verifier failure.
- The validator boundary is intentionally a hardened research/runtime guardrail, not a strong adversarial sandbox; custom handler code is still compiled and executed in-process after AST and contract checks.

### Now Realized In Code

- The discrete/continuous seam is explicit:
  - discrete side: `SkeletonDraft`
  - continuous side: compiled search surface plus Stage 2 score report
- App-server runtime hardening is explicit:
  - isolated `CODEX_HOME`
  - generated minimal config
  - minimal model instructions
  - explicit handling of approval / elicitation server requests
- Each candidate now archives:
  - prompt packs
  - worker turns
  - compile attempts
  - compiled artifacts
  - Stage 2 outputs
  - feedback summary
- The winner selection step is now explicit and uses normalized score-report data rather than `stage2.summary` alone.
- The run root now mirrors only the selected winner while preserving full per-candidate history under `candidates/candidate_XX/`.

### Practical Clarifications To The Original Design Language

- Prompt packs are stage-specific and assembled from reusable sections, but some stage prompts are still composed as large joined strings in [prompts.py](./src/dt_builder_research/prompts.py) rather than tiny fragment objects.
- Canonical parameter bounds, discrete-choice keys, and allowed seams are now injected into skeleton authoring from the backend catalog rather than being left implicit.
- The outer loop now maintains a **bounded run-scoped global Pareto archive** across candidates on the no-flag research path. This is not yet the idealized unbounded/global methodology form, but it does preserve a formal archive surface rather than only per-candidate artifacts.
- The lower-level loop is not perfectly “fixed architecture only” in every path, because bounded Stage-2 redesign can intervene as a helper inside Stage 2 when enabled.
- "No arbitrary runtime code generation" now means:
  - no free-form or unbounded runtime code generation path
  - optional bounded package-scoped custom components are compiler-validated and can be enabled by the current default research path; explicit flags still provide compatibility rollback and hard-block incompatible authoring requests

## Bilevel Interpretation And Boundaries

The current `dt_builder_research` path can be read as an **agentic outer structural/problem-formulation loop** wrapped around an **inner numerical optimization loop**:

- Codex/LLM authors the structured outer-loop candidate through `RequestPack` and `SkeletonDraft`.
- The backend compiles that candidate into executable contracts and a compiled search surface.
- Stage 2 then runs numerical optimization over the compiled surface and returns summarized feedback.
- The next outer-loop candidate is authored from that feedback.

This interpretation is useful, but it needs a few important boundaries:

- The **loop-control logic is orchestrator-owned**, not LLM-owned:
  - `candidate_budget` controls the outer candidate loop
  - `repair_attempts` controls the inner compile-repair retries
  - `stage2_max_iterations` controls the Stage 2 optimization iterations
- The LLM **proposes the next structured candidate**, but it does not decide by itself whether the loop should continue.
- This reading is strongest for the **`dt_builder_research` research-builder path**, not every path in the broader repository.
- The broader backend can support Stage-2 structural redesign when enabled, and the research-builder path now enables it by default as a bounded helper while keeping primary structural ownership in the outer loop.
- The lower level is therefore **mostly** conditioned on a fixed architecture, but not perfectly so: bounded Stage-2 redesign means the system can still revise structure within a candidate when that helper is enabled.
- The outer loop now carries forward candidate-level summaries **plus** a bounded run-scoped archive, so “history” is preserved both as narrative feedback and as a formal archive surface.
- The current prototype is therefore better described as an **architecturally bilevel system** than as a single explicit mathematical bilevel program.

## Relationship To SGA

The current research-builder path is similar in spirit to SGA:

- SGA describes a bilevel setup where LLMs handle **discrete scientific hypotheses/components** and simulations optimize **continuous parameters**.
- `dt_builder_research` similarly uses Codex for the semantic/discrete structure of the problem and the backend for the compiled numerical search and simulation loop.

However, the implementation here differs from SGA in a few important ways:

- the research builder routes all proposals through a **typed compiler/package boundary**
- the inner optimization loop uses **mixed-variable NSGA-II** over compiled search surfaces
- the outer loop is a **budgeted orchestrated search** over candidates rather than a separately formalized upper-level optimizer
- Stage 2 structural redesign exists in the broader backend, and the research-builder path now uses it as a bounded helper while outer-loop structure search stays explicit
- the research builder now keeps a **bounded run-level global Pareto archive** across outer candidates, while still selecting a single winner for the final package/configuration
- outer-loop winner selection is therefore more scalarized than the idealized methodology, even though Stage 2 can still expose Pareto structure internally

## Practical Interpretation

The prototype now **largely** matches the intended structure:

- `request -> RequestPack -> seed references + canonical parameter surface -> SkeletonDraft search loop -> compile/repair -> Stage 2 per candidate -> archive feedback -> next skeleton -> best final result`

The main remaining methodological simplifications are:

- the run-level global archive is **bounded and run-scoped**, not yet the full idealized methodology-wide archive form
- bounded Stage-2 redesign weakens strict lower-level fixed-architecture purity
- outer-loop selection still resolves to a winner rather than preserving a final multi-candidate frontier artifact

## Remaining Follow-Ups

1. Add one gated live outer-loop smoke with `candidate_budget=2`.
2. Continue incremental prompt-pack cleanup so stage prompts rely on smaller reusable section builders instead of large `"\n\n".join(...)` blocks.
3. Consider adding richer capability and evaluation seed templates once more real runs are available.

## Non-Goals For This Phase

- No arbitrary or unbounded runtime code generation; only bounded package-scoped custom components when explicitly enabled and compiler-validated.
- No removal of the DT compiler/package boundary.
- No replacement of Stage 2 with a differentiable optimizer.
- No provider-SDK transport layer; keep `codex app-server`.
