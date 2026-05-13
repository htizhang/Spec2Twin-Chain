# dt_builder_research

`src/dt_builder_research/` is the research orchestration layer. It owns the repo-local builder workflow around Codex app-server turns, request interpretation, candidate generation, run ledgers, and artifact layout.

Use this README as a local ownership boundary. Use [`../../architecture.md`](../../architecture.md) for the full implementation crosswalk and [`../../METHODOLOGY.md`](../../METHODOLOGY.md) for the frozen formal methodology target.

## What this folder owns

- The repo-local `dt-builder-research` workflow and CLI behavior.
- Codex app-server client integration and request/response handling.
- Natural-language request intake orchestration at the research layer.
- Candidate-loop orchestration over authored skeletons and backend package execution.
- Prompt, skill, seed, and feedback selection for research-builder turns.
- Run ledger writing, run-root artifact mirroring, and inspection helpers.
- Compatibility wrappers around backend runtime and methodology surfaces where older callers still use the research path.

## What this folder does not own

- Backend package compilation rules.
- Deterministic runtime semantics.
- Backend optimizer behavior or runtime handler behavior.
- App-bundle source-of-truth assets.
- Paper-specific result claims.
- Frozen formal methodology text.

## Canonical entry points

- `dt_builder_research.cli:main` — installed `dt-builder-research` console script.
- `pipeline.py` — main research-builder candidate-search orchestration.
- `app_server.py` — Codex app-server client surface.
- `prompts.py` — prompt-pack construction for research-builder turns.
- `worker_client.py` — worker-client adapter used by research orchestration.
- `contracts.py` — research-layer run and feedback dataclasses.
- `pareto_archive.py` — bounded research-side archive utilities retained for compatibility with the research wrapper.

## Important subfolders / files

- `cli.py` — command-line entry point for build, skills, and run inspection flows.
- `pipeline.py` and `pipeline_*.py` helpers — request normalization, candidate construction, compilation handoff, ranking, and artifact handling.
- `app_server.py` — live Codex app-server subprocess/client integration.
- `skills.py` — deterministic skill discovery and selection support.
- `run_ledger.py` — run metadata and artifact tracking.
- `backend.py` — workspace-root resolution helper for research-builder paths.

## How this connects to METHODOLOGY.md

`METHODOLOGY.md` defines the formal bi-level builder strategy. This research layer is where natural-language requests, Codex-authored architecture candidates, selected skills/seeds, and feedback history are assembled into builder turns that can exercise that strategy.

The research layer does not define methodology semantics. It coordinates worker-facing turns and delegates compilation, runtime execution, scoring, and lower-level optimization to `src/dt_builder_backend/`.

## How this connects to architecture.md

`architecture.md` describes how the research layer fits into the three-layer repo topology, how the candidate loop works, and where compatibility wrappers remain. Read it when changing cross-layer behavior or when deciding whether logic belongs in research orchestration or backend execution.

This README is only the local ownership map for `src/dt_builder_research/`.
