# DT Builder Research Design

This document records the agreed next-step design for `projects/dt_builder_research` after reviewing `AutoResearchClaw` and `SGA`.

The goal is not to turn the research builder into another large platform. The goal is to keep the prototype flat, agent-driven, and inspectable while preserving the DT backend's compiler and runtime boundary.

## Core Position

- `codex app-server` remains the control plane.
- The agent owns request interpretation, skeleton authoring, and skeleton revision.
- The backend owns compilation, validation, deterministic execution, and Stage 2 optimization.
- Built-in DT components stop being the only hardcoded authoring path.
- Built-in DT components remain canonical execution templates and compile/runtime anchors.
- There is no separate cheap evaluation pass. Every compile-valid skeleton goes directly into the real Stage 2.

## Borrowed Patterns

From `SGA`, the research builder should borrow these patterns:

- A flat outer loop: seed references, propose a candidate, evaluate it, summarize feedback, propose again.
- Prompt packs assembled from reusable fragments instead of one giant prompt string.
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
   - prior iteration history
   - prior compile or Stage 2 feedback
5. The backend compiles the draft into:
   - `DesignBrief`
   - `ProblemFormulation`
   - `EvaluationContract`
   - `SkeletonContract`
   - authored package
   - compiled package
   - compiled skeleton / optimization-ready search surface
6. If compilation fails, normalized compiler feedback is returned to Codex and the draft is revised.
7. If compilation succeeds, the builder runs the real Stage 2 immediately on that compiled skeleton.
8. The builder archives:
   - prompt packs
   - raw worker outputs
   - selected skills and references
   - `RequestPack`
   - `SkeletonDraft`
   - compiled artifacts
   - Stage 2 outputs
   - summarized feedback for the next iteration
9. The builder repeats the outer loop until the search budget is exhausted.
10. The builder selects the best final compiled package / best configuration from the evaluated skeletons.

## Design Diagram

```mermaid
flowchart TD
    A["User request + files"] --> B["Codex intake turn -> RequestPack"]
    B --> C["Seed/template selection"]
    C --> D["Prompt pack assembly with history + references"]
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

## Core Contracts

The outer loop should revolve around these contracts:

- `RequestPack`
  - normalized problem statement
  - evidence summary
  - chain-family candidates
  - requested outcomes
  - evaluation signals
  - assumptions and unresolved gaps
- `SkeletonDraft`
  - chain/profile hypothesis
  - enabled modules / subsystem graph
  - component selections
  - parameter intents
  - discrete choices
  - objectives
  - constraints
  - evaluation contract content
  - rationale and unresolved gaps
- `CompiledSkeleton`
  - normalized executable component mapping
  - normalized parameter surface
  - normalized objective and constraint set
  - compiled scoring/evaluation plan
  - runtime capability report
- `SkeletonCandidateRecord`
  - iteration id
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
  - no provider-specific SDK branching
- `skills.py`
  - keep metadata-bearing `SKILL.md` loading
  - extend toward seed/reference selection support
- `catalog.py`
  - continue exposing DT catalog references
  - grow into a seed/template registry rather than only a summary formatter
- `prompts.py`
  - keep stage-specific prompt packs
  - add reusable history, feedback, and seed-reference sections
- `pipeline.py`
  - become the outer skeleton-search loop
  - current compile-repair loop becomes one inner step of that search
- `run_ledger.py`
  - extend from per-attempt compile tracking to per-candidate archive tracking
- `contracts.py`
  - keep `RequestPack` and `SkeletonDraft`
  - add explicit candidate-history / compiled-skeleton / ranking contracts

## Alignment Check Against The Current Codebase

As of `2026-04-01`, the agreed outer-loop design is now implemented in the prototype.

### Already Implemented

- App-server transport is real in [app_server.py](./src/dt_builder_research/app_server.py).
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
- The CLI now exposes outer-loop controls in [cli.py](./src/dt_builder_research/cli.py).

### Now Realized In Code

- The discrete/continuous seam is explicit:
  - discrete side: `SkeletonDraft`
  - continuous side: compiled search surface plus Stage 2 score report
- Each candidate now archives:
  - prompt packs
  - worker turns
  - compile attempts
  - compiled artifacts
  - Stage 2 outputs
  - feedback summary
- The winner selection step is now explicit and uses normalized score-report data rather than `stage2.summary` alone.
- The run root now mirrors only the selected winner while preserving full per-candidate history under `candidates/candidate_XX/`.

## Practical Interpretation

The prototype now matches the intended structure:

- `request -> RequestPack -> seed references -> SkeletonDraft search loop -> compile/repair -> Stage 2 per candidate -> archive feedback -> next skeleton -> best final result`

## Remaining Follow-Ups

1. Add one gated live outer-loop smoke with `candidate_budget=2`.
2. Remove the now-obsolete single-pass code path left in `pipeline.py` as a cleanup pass.
3. Consider adding richer capability and evaluation seed templates once more real runs are available.

## Non-Goals For This Phase

- No arbitrary runtime code generation.
- No removal of the DT compiler/package boundary.
- No replacement of Stage 2 with a differentiable optimizer.
- No provider-SDK transport layer; keep `codex app-server`.
