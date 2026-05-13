# dt_builder_backend

`src/dt_builder_backend/` is the canonical backend and engine layer for this repository. It turns authored DT package structures into validated, executable, optimizable digital-twin artifacts.

Use this README as a local ownership boundary. Use [`../../architecture.md`](../../architecture.md) for the full implementation crosswalk and [`../../METHODOLOGY.md`](../../METHODOLOGY.md) for the frozen formal methodology target.

## What this folder owns

- Typed DT contracts, schemas, and catalog-backed validation surfaces.
- Package compilation from authored skeleton/package structures into executable backend artifacts.
- Runtime-capability checks and compiler-owned admission boundaries.
- Deterministic tick-runtime execution and runtime handler orchestration.
- Evaluation and scoring normalization used by compiled packages.
- NSGA-II lower-level optimization for fixed compiled architectures.
- The packaged methodology runtime facade for Algorithm-2 archive, top-K, prompt-history, feedback-context, and experiment-harness mechanics.
- The packaged `dt-engine` CLI entry point.

## What this folder does not own

- Concrete Codex app-server orchestration.
- Research-run ledgers or run-root artifact mirroring.
- Paper-specific experiment claims, result tables, or prose conclusions.
- Hand-authored app-bundle source assets under `app_bundle/`.
- The frozen formal methodology text in `METHODOLOGY.md`.

## Canonical entry points

- `dt_builder_backend.app.cli:main` — installed `dt-engine` CLI.
- `dt_builder_backend.packages.pipeline` — request-native package pipeline bridge.
- `dt_builder_backend.packages.compiler` — skeleton/package compilation boundary.
- `dt_builder_backend.methodology.runtime` — packaged Algorithm-2 runtime facade.
- `dt_builder_backend.methodology.experiment_harness` — reusable experiment harness choreography.
- `dt_builder_backend.runtime` — deterministic runtime engine and handlers.
- `dt_builder_backend.optimization.mixed_nsga2` — lower-level NSGA-II solver.

## Important subfolders / files

- `app/` — packaged CLI commands and local worker runtime helpers.
- `builder/` — Stage 0/1/2 builder stages used by package flows.
- `catalog/` — chain profiles, component manifests, schema authority, and parameter registry.
- `contracts/` — typed contracts shared across backend stages.
- `interfaces/` — backend protocols such as `WorkerClient`; this layer must not import concrete research workers.
- `methodology/` — backend-owned packaged methodology runtime, archive, context, feedback, replay, and harness utilities.
- `optimization/` — mixed-variable NSGA-II and Pareto utilities.
- `packages/` — middle-tier package compilation, scoring, custom component synthesis, redesign helpers, and request-native package pipeline.
- `runtime/` — deterministic tick engine, runtime configuration, timeline building, and handlers.
- `_bundled_app_bundle/` — packaged mirror of the canonical root `app_bundle/` source tree.

## How this connects to METHODOLOGY.md

`METHODOLOGY.md` defines digital-twin construction as a bi-level optimization problem: LLM-supported architecture search at the upper level and NSGA-II parameter refinement at the lower level. This backend owns the executable lower-level machinery and the packaged methodology runtime facade that carries Algorithm-2 state such as archive entries, top-K exemplars, prompt history, and feedback context.

The backend does not define new methodology semantics. It implements bounded, testable runtime and compilation surfaces that `architecture.md` cross-walks to the methodology.

## How this connects to architecture.md

`architecture.md` is the maintained deep implementation reference. Read it when you need cross-file details about the compiler/runtime boundary, package pipeline, runtime handler catalog, optimizer behavior, app-bundle mirror, or methodology crosswalk.

This README is only the local ownership map for `src/dt_builder_backend/`.
