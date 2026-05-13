# Core ownership READMEs design

Date: 2026-05-13
Status: Approved design; implementation not started
Scope: Core repo ownership documentation only

## Purpose

The repository is intentionally centered on `METHODOLOGY.md` as the formal Spec2Twin-Chain target and `architecture.md` as the implementation crosswalk, but the core implementation spans several ownership layers. This design adds local README files at the three core ownership boundaries so future agents, developers, and maintainers can understand where to look before editing.

This design deliberately excludes `paper_experiments/` and `docs/` as documentation targets for the first pass. It also avoids adding new root-level Markdown files.

## Goals

1. Add concise local orientation docs for the three core ownership boundaries:
   - `src/dt_builder_backend/README.md`
   - `src/dt_builder_research/README.md`
   - `app_bundle/README.md`
2. Make each ownership boundary explicit:
   - what the folder owns;
   - what it does not own;
   - canonical entry points;
   - important subfolders/files;
   - how it relates to `METHODOLOGY.md` and `architecture.md`.
3. Keep root documentation small by adding only a compact navigation patch to `README.md`.
4. Avoid duplicating the deep explanations already maintained in `architecture.md`.

## Non-goals

- Do not document `paper_experiments/` in this first pass.
- Do not document `docs/maintenance/` in this first pass.
- Do not add new root-level Markdown files.
- Do not change methodology semantics.
- Do not change runtime code, tests, or package behavior.
- Do not move historical/provenance files.

## Documentation graph

The intended first-pass graph is:

```text
README.md
  ├── METHODOLOGY.md
  ├── architecture.md
  ├── src/dt_builder_backend/README.md
  ├── src/dt_builder_research/README.md
  └── app_bundle/README.md
```

`README.md` remains the primary navigation surface. The three local READMEs are boundary markers, not replacements for `architecture.md`.

## Shared README template

Each new README should use the same lightweight structure:

```md
# <Folder name>

## What this folder owns

## What this folder does not own

## Canonical entry points

## Important subfolders / files

## How this connects to METHODOLOGY.md

## How this connects to architecture.md
```

Each README should be short enough to orient a reader without becoming a second architecture document.

Recommended size limits:

- `src/dt_builder_backend/README.md`: about 100-150 lines maximum.
- `src/dt_builder_research/README.md`: about 80-120 lines maximum.
- `app_bundle/README.md`: about 80-120 lines maximum.

## Backend README content boundary

`src/dt_builder_backend/README.md` should describe the backend as the canonical engine/library layer.

It should state that the backend owns:

- typed DT contracts and schemas;
- package compilation;
- runtime-capability checks;
- deterministic tick runtime;
- evaluation and scoring normalization;
- NSGA-II optimization;
- packaged methodology runtime facade;
- packaged CLI entry point `dt-engine`.

It should state that the backend does not own:

- concrete Codex app-server orchestration;
- research-run ledgers;
- paper-specific experiment claims;
- hand-authored app-bundle source assets.

Canonical references should include:

- `dt_builder_backend.app.cli:main`
- `dt_builder_backend.packages.pipeline`
- `dt_builder_backend.methodology.runtime`
- `dt_builder_backend.methodology.experiment_harness`
- `dt_builder_backend.runtime`
- `dt_builder_backend.optimization.mixed_nsga2`

## Research README content boundary

`src/dt_builder_research/README.md` should describe the research layer as the request/candidate orchestration layer.

It should state that the research layer owns:

- repo-local `dt-builder-research` workflow;
- Codex app-server client integration;
- request intake and candidate loop orchestration;
- prompt, skill, and seed selection;
- run ledger and artifact mirroring;
- compatibility wrappers around backend runtime surfaces.

It should state that the research layer does not own:

- backend package compilation rules;
- deterministic runtime semantics;
- app-bundle source-of-truth assets;
- frozen formal methodology text.

## App bundle README content boundary

`app_bundle/README.md` should describe the bundle as the hand-authored worker/reference asset layer.

It should state that the app bundle owns:

- worker skills;
- seed templates;
- Codex agent config files;
- worker policy;
- worker settings;
- bundle manifest.

It should state that the app bundle does not own:

- runtime execution logic;
- optimizer behavior;
- methodology semantics;
- paper result claims.

It should also explain that `app_bundle/` is mirrored into `src/dt_builder_backend/_bundled_app_bundle/`, and that `scripts/sync_app_bundle.py --check` is the parity gate.

## Root README patch

`README.md` should receive only a small navigation patch, for example a compact subsection named `Core ownership READMEs` that links to:

- `src/dt_builder_backend/README.md`
- `src/dt_builder_research/README.md`
- `app_bundle/README.md`

The patch should preserve the current root-doc policy: no new root-level Markdown files beyond the current approved set.

## Anti-sprawl rules

1. Keep local READMEs short and boundary-focused.
2. Link upward to `METHODOLOGY.md` and `architecture.md` instead of duplicating their content.
3. Include a `does not own` section in every local README.
4. Mention paper experiments only as a boundary, not as content.
5. Do not introduce additional local docs unless a later design explicitly approves them.

## Validation expectations

The implementation should be validated with documentation and hygiene checks rather than runtime tests:

- root Markdown hygiene should still allow only the approved root docs;
- `README.md` links should point to existing files;
- the three local README files should exist;
- bundle parity should remain clean after adding `app_bundle/README.md` if package-data or sync behavior requires mirror updates;
- no runtime code behavior should change.

## Open decisions intentionally deferred

- Whether `tests/`, `experiments/`, `paper_experiments/`, or `docs/maintenance/` need similar local READMEs.
- Whether historical/provenance docs should be further reorganized.
- Whether `architecture.md` should eventually shrink after local READMEs exist.
