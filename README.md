# DT Builder Research

`dt_builder_research` is an app-server-first research builder for blockchain digital twins.

This repository has three primary layers:

- **`src/dt_builder_research/`** — the research orchestration layer: Codex app-server turns, request intake, candidate search, prompt/skill selection, and run-ledger archiving.
- **`src/dt_builder_backend/`** — the canonical backend/engine layer: typed contracts, package compilation, runtime-capability checks, deterministic runtime execution, evaluation/scoring, and Stage 2 optimization/redesign.
- **`app_bundle/`** — shipped worker/reference assets: skills, settings, policies, seeds, and Codex agent configs used by local tooling and packaged fallback flows.

`README.md` is the **primary navigation surface** for the repository. Use [`architecture.md`](./architecture.md) as the maintained architectural deep dive and [`METHODOLOGY.md`](./METHODOLOGY.md) as the frozen formal methodology target.

## Repository map

- `run_builder.py` — repo-local convenience launcher for the research builder CLI
- `src/dt_builder_research/cli.py` — canonical research-builder CLI surface (`build`, `skills`, `inspect-run`)
- `src/dt_builder_research/pipeline.py` — candidate-search orchestration loop
- `src/dt_builder_backend/packages/pipeline.py` — canonical backend stage-1 / stage-2 package pipeline
- `src/dt_builder_backend/catalog/spec/dt_contract.py` — `DTContract` and contract validation entrypoint
- `app_bundle/` — bundle seeds, worker settings, policies, and reference skills
- `experiments/packs/` — committed benchmark/request fixtures; `experiments/packs/phase_e/*` are partial benchmark fixtures, not full authored `RequestPack`/`SkeletonDraft` artifacts
- `tests/` — executable spec across orchestration, backend/runtime, redesign, and bundle drift

## Core ownership READMEs

For local ownership boundaries, use these short READMEs before deep-diving into `architecture.md`:

- [`src/dt_builder_backend/README.md`](./src/dt_builder_backend/README.md) — backend contracts, compilation, runtime, optimization, and packaged methodology runtime.
- [`src/dt_builder_research/README.md`](./src/dt_builder_research/README.md) — research-builder orchestration, Codex app-server turns, candidate loop, and run artifacts.
- [`app_bundle/README.md`](./app_bundle/README.md) — canonical worker/reference assets mirrored into the packaged fallback bundle.

## Entry points

### Repo-local contributor path

Use the repo-local launcher when working from a checkout:

```bash
python3 run_builder.py build --request "Design a Bitcoin digital twin"
python3 run_builder.py skills list
python3 run_builder.py skills show reference-family-evm-pos
python3 run_builder.py inspect-run /path/to/run_dir
```

### Installed-package path

When the package is installed from `pyproject.toml`, the console script is:

```bash
dt-builder-research build --request "Design a Bitcoin digital twin"
```

The repo-local `python3 run_builder.py ...` flow is the canonical contributor path for this repository. The installed `dt-builder-research ...` path is the canonical packaged-user entrypoint.
Installed-package execution uses the bundled fallback assets shipped under
`dt_builder_backend/_bundled_app_bundle/` rather than requiring a repo checkout.

## Workflow

1. User provides raw request text plus optional attachments.
2. Codex authors a `RequestPack`.
3. The builder selects deterministic seed templates from `app_bundle/seeds/`.
4. Codex authors one `SkeletonDraft` candidate using the request pack, selected skills, selected seeds, and prior candidate feedback.
5. The backend compiles that draft into:
   - `DesignBrief`
   - `ProblemFormulation`
   - `EvaluationContract`
   - `SkeletonPackage`
   - `CompiledPackage`
6. If compilation fails, the compiler error is fed back to Codex for a bounded repair turn within that candidate only.
7. If compilation succeeds, the builder immediately runs the real Stage 2 on that candidate.
8. The builder archives the candidate, summarizes Stage 2 feedback, and moves to the next candidate until the outer-loop budget is exhausted.
9. The best candidate is mirrored back to the run root under `package/`, `optimize/`, and `deliverables/`.

This workflow is documented in more depth in [`architecture.md`](./architecture.md).

## Deterministic local checks

Use these commands in a Python 3.11+ environment with `.[dev]` installed to verify repository state without depending on live app-server credentials:

```bash
python3 run_builder.py --help
python3 scripts/sync_app_bundle.py --check
python3 -m pytest -q tests/test_cli.py tests/test_pipeline.py tests/test_app_server.py tests/test_backend_preflight.py tests/test_bundle_sync.py tests/test_worker_runtime.py tests/test_stage2_redesign.py
```

Full live `build` runs still require a working Codex app-server environment and suitable authentication (`--auth-mode chatgpt`, `api_key`, or `auto`). The repo now also includes an offline deterministic fixture-backed build example in `tests/test_end_to_end_fixture.py`; use that when you need a reproducible build-shaped check without live app-server credentials.

## Design notes

- Built-in DT components are treated as reference templates and execution anchors.
- Seed templates in `app_bundle/seeds/` are advisory authoring references, not executable truth.
- Optional custom runtime synthesis is bounded, package-scoped, and compiler-validated.
- Custom runtime validation is a hardened research/runtime guardrail, not a hardened adversarial sandbox; generated handlers are still validated and executed in-process.
- The skill system is deterministic and explicit; it does not rely on fuzzy skill matching.
- `dt_builder_backend` is the canonical backend implementation for compilation, runtime, evaluation/scoring normalization, and Stage 2 optimization.

## Development and repository-hygiene notes

See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for:

- local Python-first development guidance
- bundle-sync and test commands
- current license status
- current containerization scope

Root-level historical planning and audit Markdown files have been retired to keep the top-level documentation surface small. Current implementation guidance lives in this file, [`architecture.md`](./architecture.md), [`METHODOLOGY.md`](./METHODOLOGY.md), and focused records under `docs/maintenance/`.
