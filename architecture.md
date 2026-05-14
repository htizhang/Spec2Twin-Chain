# DT Builder — Architecture Reference

> **Scope.** This document is the comprehensive architectural reference and implementation crosswalk for the `dt_builder_research` repository, derived from direct inspection of the live working tree. It is maintained implementation commentary, not a substitute for behavioral evidence: code and tests are the final authority for current behavior. [`METHODOLOGY.md`](./METHODOLOGY.md) is the frozen formal methodology target; per-phase implementation evidence lives in `docs/maintenance/`.
>
> **Read order.** Start with §1–§3 for framing, then §4–§9 for the per-subsystem deep dives. §10–§12 cover cross-cutting surfaces (bundle, tests, CI). §13 is a brief reconciliation pointer for retired audit content; §14 is a quick operator reference; §15 is the open-issues + non-goals + paper-methodology gap register; §16 is the Spec2Twin-Chain methodology crosswalk.
>
> **Companion docs.** [`README.md`](./README.md) is the primary navigation surface. This file is the maintained implementation deep dive and [`METHODOLOGY.md`](./METHODOLOGY.md) is the frozen formal methodology target. Historical root-level planning/audit Markdown files were removed from the repo root; retained maintenance evidence lives under `docs/maintenance/`.
>
> **Phase 4–10 status note (2026-04-24 through 2026-04-28).** Phase 4 shipped executable bundle smoke on the current planning-with-files script surface, packaged `dt-engine`, a repo-local `.pre-commit-config.yaml`, default-off compile-cache / warm-start, and deterministic/telemetry-focused tests. Phase 5 graduated the bounded methodology path: run-scoped archive, archive-aware `top_k` utility selection, `--three-axis=always`, and `--committee-mode=advisory` on the no-flag research path. Phase 6 shipped bounded agentic authoring plus a deterministic MEV/PBS 2.2a slice: package-scoped custom-runtime admission now defaults to `admit` when custom runtime is enabled, rolls back to `off` with `--disable-custom-runtime`, and is hard-blocked if a caller explicitly requests non-`off` authoring without custom runtime. Phase 7 added a deterministic congestion/scaling 2.1a slice: synthetic high-load fixtures, a congestion evaluator/oracle, scoring/guardrails, harness/extraction scripts, a reusable congestion skill/agent/seed surface, and deterministic result artifacts. Phases 8–10 added deterministic inclusion-policy, adversarial joint-system, historical MEV/PBS, manifest 1.1.0, and paper-table-generator surfaces; those later additions are detailed in §4.2 and §16.4. B7 legacy-lane retirement remains partial (see `docs/maintenance/legacy_lane_retirement_log.md`), and public license selection is still owner-gated and deferred.

---

## Table of contents

1. [What this repo is](#1-what-this-repo-is)
2. [Three-layer topology](#2-three-layer-topology)
3. [End-to-end flow: NL request → winning compiled package](#3-end-to-end-flow-nl-request--winning-compiled-package)
4. [Research-layer orchestration (`src/dt_builder_research/`)](#4-research-layer-orchestration-srcdt_builder_research)
5. [Backend builder stages (`src/dt_builder_backend/builder/`)](#5-backend-builder-stages-srcdt_builder_backendbuilder)
6. [Backend packages middle tier (`src/dt_builder_backend/packages/`)](#6-backend-packages-middle-tier-srcdt_builder_backendpackages)
7. [Domain schema authority (catalog, contracts, interfaces, evaluation)](#7-domain-schema-authority-catalog-contracts-interfaces-evaluation)
8. [Runtime tick engine and NSGA-II optimizer](#8-runtime-tick-engine-and-nsga-ii-optimizer)
9. [App bundle: canonical delivery and packaged mirror](#9-app-bundle-canonical-delivery-and-packaged-mirror)
10. [Test suite](#10-test-suite)
11. [Engine CLI, experiments, scripts, and CI](#11-engine-cli-experiments-scripts-and-ci)
12. [Packaging, entry points, and configuration](#12-packaging-entry-points-and-configuration)
13. [Reconciliation summary](#13-reconciliation-summary)
14. [Operator quick reference](#14-operator-quick-reference)
15. [Known issues, open follow-ups, and non-goals](#15-known-issues-open-follow-ups-and-non-goals)
16. [Mapping to the Spec2Twin-Chain methodology](#16-mapping-to-the-spec2twin-chain-methodology)

---

## 1. What this repo is

`dt_builder_research` is an **app-server-first research builder for blockchain Digital Twins (DTs)**. A Digital Twin in this context is a deterministic, per-block simulation of a blockchain network — a parameterized executable model whose structural choices (which components, which seams, which interaction template) and continuous parameters (block interval, latency, hash rate, fee market, validator count, etc.) are both searched by a nested LLM + NSGA-II loop. The repository produces compiled, simulation-ready DT packages, not live blockchains.

The DT is a general-purpose simulation target, not a single experiment class. Supported experiment families include (but are not limited to):

- **Trace calibration** (e.g., BlockSim-derived reference traces, or any empirical block-level trace) — the `evaluation-calibration` seed, `blocksim_fit_error` primary metric, and the request-native BlockSim-components pack in `experiments/packs/request_native_blocksim_components/`.
- **Bounded structural replacement** — e.g., replacing the execution component with a custom handler while preserving the anchor schema (`experiments/packs/phase_e/scenario_1_execution_replacement.json`).
- **Custom scoring experiments** — design goals other than trace fit, with bespoke acceptance rules and constraints (`scenario_5_custom_scoring.json`; `evaluation-stability-cost` seed at priority 5).
- **Novel-chain design** — composing canonical capability overlays (MEV/PBS, congestion, governance, IBC, rollup/L2, DA bridge, program runtime) onto an anchor family to evaluate hypothetical chains (`scenario_6_novel_chain.json`).
- **Paper-style systematic studies** — broader sweeps, ablations, and comparative analyses, with current executable scope summarized in §16.4. These are paper-facing collateral and evidence layers built on shared package/runtime surfaces where domain-specific evaluators exist; they are not themselves the core runtime authority.

Trace-fit calibration is the default framing when an evaluation seed prefers `blocksim_fit_error` and a baseline-KPI trace is available, but Stage-2 optimizes **whatever objective the compiled skeleton declares** — the primary metric is skeleton-controlled, not hardcoded.

**What the builder does, end-to-end:**

1. Accepts unstructured natural-language request text plus optional attachments (traces, spec files, baseline KPI files, PDFs, spreadsheets).
2. Spawns a **Codex app-server** subprocess under an isolated `CODEX_HOME` and authors a structured `RequestPack` via a JSON-RPC turn against that subprocess.
3. Runs an **outer candidate-search loop**: for each candidate budget slot, selects seed templates, asks Codex to author a `SkeletonDraft`, compiles the draft into a runnable `CompiledPackage`, and runs a real Stage 2 NSGA-II optimization over that compiled surface.
4. Ranks candidates by a scalarized rank key (acceptance + primary metric + constraints + index), mirrors the winner to the run-root `package/` / `optimize/` / `deliverables/` subdirs, and preserves full per-candidate history under `candidates/candidate_XX/`.

**What the repo is not.** It is not a platform, not a cloud service, not an orchestrator with a message bus. It is a flat, agent-driven prototype that keeps a clean **compiler / runtime boundary** between the agent-authored structural side and the deterministic numerical side.

**Domain.** Six shipped chain families: `bitcoin`, `bitcoin_reference`, `evm_pos`, `evm_pow`, `solana`, `tendermint`. Canonical capability overlays in `catalog/capability_skills.py`: MEV/PBS, congestion, governance, IBC, rollup/L2, DA bridge, program runtime. Later inclusion/adversarial/MEV-historical paper surfaces are package-scoped seed/skill assets and harness layers rather than canonical capability-registry overlays.

**Core invariants enforced by code:**

- The **outer candidate loop is orchestrator-owned**, not LLM-owned — budgets, repair caps, and Stage 2 iteration counts are set before the LLM runs.
- Every compile-valid skeleton feeds the *real* Stage 2; there is no cheap evaluation pass.
- No arbitrary LLM-authored runtime code path. Custom runtime components are **bounded**, package-scoped, compiler-validated, and controlled by the default-enabled custom-runtime gate (`--enable-custom-runtime` as a compatibility/on alias, `--disable-custom-runtime` as the rollback path).
- The DT compiler / package boundary is preserved: the research layer owns request interpretation and candidate authoring; the backend owns compilation, optimization, and runtime execution.

---

## 2. Three-layer topology

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 1 — RESEARCH ORCHESTRATION       src/dt_builder_research/              │
│ ─────────────────────────────────────────────────────────────────────────── │
│  cli.py                      argparse subcommands: build, skills, inspect-run │
│  pipeline.py                 outer candidate loop (run_build)               │
│  pipeline_request.py         RequestPack normalization (chain / module)     │
│  pipeline_skeleton.py        SkeletonDraft normalization + AST sanitizer    │
│  pipeline_compile.py         SkeletonDraft → backend compile bridge          │
│  pipeline_candidates.py      skill merging + mirror-to-root                 │
│  pipeline_ranking.py         scalarized candidate ranking + feedback        │
│  app_server.py               Codex JSON-RPC client + isolated CODEX_HOME    │
│  worker_client.py            AppServerWorkerClient (impl WorkerClient proto)│
│  catalog.py                  ReferenceCatalog + seed selection scoring     │
│  skills.py                   SkillRegistry (SKILL.md frontmatter loader)    │
│  prompts.py                  PromptManager (stage-specific prompt packs)    │
│  run_ledger.py               RunLedger / CandidateLedger (disk layout)      │
│  contracts.py                frozen dataclasses (RequestPack, SkeletonDraft)│
└─────────────────────────────────────────────────────────────────────────────┘
                                    │  calls into
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 2 — BACKEND ENGINE               src/dt_builder_backend/               │
│ ─────────────────────────────────────────────────────────────────────────── │
│                                                                              │
│  builder/          Stage 0 intake  ─┐                                        │
│    stage0/intake   NL → IntakeArts  │                                        │
│    stage1/         perception→design→safety→compile→validate                │
│    stage2/         run_design_loop (+redesign_graph when enabled)            │
│                                                                              │
│  packages/         Middle tier — SkeletonPackage → CompiledPackage           │
│    pipeline.py     run_request_native_stage1_pipeline / run_stage2_*        │
│    compiler.py     compile_skeleton_package                                 │
│    components.py   synthesize_custom_components (6-layer hardening)         │
│    runtime_cap.*   fidelity_gate: ok/warning/blocked                         │
│    scoring.py      compile_scoring_spec + evaluate_scoring_plan             │
│    redesign.py     reauthor_request_native_package                          │
│                                                                              │
│  catalog/          schema authority                                          │
│    parameter_registry  83 numeric entries (46 canonical) + 3 discrete        │
│    chain_profiles      6 JSON profiles                                      │
│    manifests/          19 component manifest cards                          │
│    spec/               DTContract + JSON schema + KPI registry              │
│    governance/         drift detection + version windows                    │
│                                                                              │
│  contracts/        SkeletonContract + InputBundle + Stage1GraphState         │
│  interfaces/       WorkerClient Protocol (never imports concrete workers)   │
│  evaluation/       evaluate_configuration + score_against_baseline          │
│  experiment_runner run_build_pipeline + methodology iteration API           │
│                                                                              │
│  optimization/     mixed-variable NSGA-II                                    │
│    mixed_nsga2     run_mixed_nsga2 (pop=12, gen=3, sbx_eta=20.0)            │
│    _genome / _operators / _evaluation / _selection / _types                  │
│    constraints / objectives / pareto                                        │
│                                                                              │
│  runtime/          tick engine                                               │
│    engine/engine.py   EngineOrchestrator, OrchestratorState                  │
│    handlers/*.py      19 handler types registered (network → … → decide);   │
│                        per-run timeline is a subset built from enabled       │
│                        components plus 3 always-on nodes                     │
│    timeline.py        build_timeline (3 always-on + required)               │
│    custom_components/ registry + validator (AST + dry-run)                  │
│    execution_profiles deterministic_opt / production_realistic              │
│                        (behavior-flag dataclasses, not pluggable backends)  │
│                                                                              │
│  app/              dt-engine CLI (packaged console script + module entry)          │
│    cli.py          argparse: build, skeleton, optimize, preflight, validate │
│    commands/       per-subcommand helpers + _worker_runtime                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │  resolves assets from
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ LAYER 3 — APP BUNDLE                                                         │
│ ─────────────────────────────────────────────────────────────────────────── │
│  app_bundle/                        ← canonical, hand-authored               │
│    codex/config.toml + agents/      15 Codex agents                          │
│    settings/                        codex.json, claude.json                  │
│    policies/worker_policy.md        4 worker rules                           │
│    manifests/bundle_manifest.json   SHA-256 checksums                        │
│    seeds/*.json                     22 seed templates                        │
│    skills/*/SKILL.md                27 skill directories                     │
│                                                                              │
│  src/dt_builder_backend/_bundled_app_bundle/                                 │
│     committed mirror, wheel-shipped, drift-checked in CI                    │
│                                                                              │
│  scripts/sync_app_bundle.py  --sync / --check                               │
│  src/dt_builder_backend/_paths.py  two-tier resolution (repo vs packaged)    │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Layer boundaries are enforced, not aspirational:**

- `dt_builder_backend/**` contains **no imports** of `dt_builder_research`. The backend exposes a `WorkerClient` Protocol in `interfaces/contracts.py`; concrete worker implementations live in the research layer (`AppServerWorkerClient`) and the engine-CLI layer (`_LocalCodexWorker`). The backend never imports either.
- `packages/` does call selected builder-layer helpers (`run_request_intake`, `run_stage1_setup`, `run_design_loop`) as the request-native/package pipeline bridge; the enforced boundary is that it does not import `dt_builder_research` or concrete research-layer workers.
- Research-layer modules import from `dt_builder_backend` freely (backend is the library surface) but the backend stays agnostic of the research layer.

### 2.1 Runtime topology and reproducibility boundaries

The asset bundle (Layer 3) is fully unified: canonical `app_bundle/` and the packaged fallback `_bundled_app_bundle/` are kept identical by `scripts/sync_app_bundle.py`, and `_paths.app_bundle_root()` resolves them transparently in repo and wheel installs. The **worker/runtime materialization** remains split across three surfaces, while the METHODOLOGY.md Algorithm-2 semantics are centralized in `dt_builder_backend.methodology`:

| Runtime surface | Materialization | External dependency |
|---|---|---|
| Research-layer Codex app-server | `src/dt_builder_research/app_server.py` (`CodexAppServerClient`) — subprocess `codex app-server` under isolated `CODEX_HOME` | `codex` CLI on PATH; ChatGPT auth (`~/.codex/auth.json` + `cap_sid`) or `CODEX_API_KEY` env |
| Backend worker runtime | `src/dt_builder_backend/app/commands/_worker_runtime.py` (`_LocalCodexWorker`) — separate isolated runtime root under `tempfile.gettempdir()/dt_engine_worker_runtime/` | Same as above (independent CODEX_HOME materialization) |
| Deterministic simulation runtime | `src/dt_builder_backend/runtime/` — in-process Python tick engine | None beyond `numpy`, `pandas`, `jsonschema` |

This asymmetry shapes paper-experiment reproducibility (`paper_experiments/`):

| Paper-experiment class | Runtime tier needed | External deps |
|---|---|---|
| Part 1 calibration — replay tier | Packaged methodology runtime + request-native replay worker + deterministic simulation | None |
| Part 1 calibration — live author tier | Packaged methodology runtime + backend worker (Codex) + deterministic simulation | `codex` CLI + auth; opt-in/credential-bearing |
| 2.1a congestion | Deterministic simulation | None |
| 2.1b adversarial joint-system | Deterministic simulation | None |
| 2.2a MEV/PBS — deterministic synthetic tier | Deterministic simulation | None |
| 2.2a — opt-in live-archive tier | Backend worker (Codex) + external archive | `codex` CLI + auth, `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1`, licensed archive credentials |
| 2.2b inclusion | Deterministic simulation | None |
| Phase 6 live MEV authoring evidence | Research app-server | `codex` CLI + ChatGPT auth or `CODEX_API_KEY` |

The default reproducibility tier for every shipped paper-experiment pack is **deterministic synthetic**: re-running its harness script (e.g., `paper_experiments/scripts/run_part2_*.py`) against the committed fixtures requires only the wheel install and produces byte-identical artifacts modulo `completion_metadata.timestamp`. Part 1 is the exception only in its paper-facing summary: the canonical subsection now reads the validated methodology-runtime result from `paper_experiments/part1_calibration/expected_results.json`, while older v2/v3/sweep result roots remain provenance rather than table sources. Live-LLM and live-archive tiers are opt-in behind env gates (`DT_ENGINE_RUN_REAL_LLM_TESTS`, `DT_RUN_LIVE_REDESIGN_TESTS`, `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST`, `DT_ENGINE_RUN_PHASE6_MEV_LIVE_TESTS`) and are non-default by design.

Per-experiment reproducibility metadata lives in `paper_experiments/manifest.json` (schema 1.1.0): `reproducibility_status`, `deterministic_fallback`, `live_data_source`, `historical_fixture_path`. §16.4 has the per-class executable-status detail.

---

## 3. End-to-end flow: NL request → winning compiled package

```
  User input: request text + attachments + candidate_budget + flags
       │
       ▼
 [cli.py:main → _run_build] → pipeline.run_build(...)
       │
       ├─ 1. INIT                                                 [pipeline.py ~670-743]
       │    _run_dir → RunLedger → SkillRegistry → ReferenceCatalog → PromptManager
       │    CodexAppServerAgent(AppServerConfig(...))   # construct
       │    agent.start_thread(cwd, developer_instructions) → thread_id   # explicit start
       │       └─ subprocess `codex app-server` under isolated CODEX_HOME
       │       └─ minimal config.toml (project_doc_max_bytes = 0, web_search=disabled, features.{apps,multi_agent,codex_hooks}=false)
       │       └─ copy auth.json/cap_sid for chatgpt auth; or CODEX_API_KEY
       │
       ├─ 2. REQUEST INTAKE                                       [pipeline.py ~745-797]
       │    prompt_manager.build_request_pack_prompt(...)
       │    agent.run_structured_turn(...) → StructuredTurnResult
       │    pipeline_request._normalize_request_pack(payload, attachments)
       │       └─ _attachment_inventory records `{path, kind, exists, notes}` per attachment
       │          (research RequestPack has no chain_profile/enabled_modules fields)
       │    → RequestPack
       │
        ├─ 3. CANDIDATE LOOP                                       [pipeline.py ~1630-2060]
        │    for candidate_index in 1..candidate_budget:
        │      seeds = catalog.bundle_for_candidate(request_pack, candidate_index=index)
        │         (score = priority + 100-pos for chain match + 10/token)
        │      IF --three-axis=off: filter `evaluation-three-axis`
        │      IF archive enabled: build bounded top-K exemplar payload from current run archive
        │
        │      _build_candidate_v2:
        │        ┌─ 3a. REPAIR LOOP  [attempts 1..repair_attempts+1]
        │        │    build_skeleton_draft_prompt(feedback_history, exemplars, prior_error, seeds)
        │        │    agent.run_structured_turn(...) → SkeletonDraft payload
        │        │    _normalize_skeleton_draft
        │        │       ├─ AST-sanitize expressions (safe ops, no raw.*, no comprehensions)
        │        │       ├─ three-axis aliases/presets gated by `--three-axis {off,opt_in,always}`
        │        │       ├─ fallback objectives (tps/block_time/gas/fees/validator tokens)
        │        │       └─ strip acceptance rules if no numeric target evidence
        │        │    IF --committee-mode != off:
        │        │       _run_architecture_critic(...) → candidate_XX/committee/architecture_critic.json
        │        │       (advisory only; safe-degrades to `{skipped: true, ...}` on turn failure)
        │        │    _compile_package_from_skeleton_draft:
        │        │       ├─ _design_brief_from_skeleton_draft
        │        │       ├─ backend.packages.problem_formulation_from_design_brief
        │        │       ├─ backend.packages.evaluation_contract_from_design_brief
        │        │       ├─ backend.packages.skeleton_contract_from_design_brief
        │        │       ├─ backend.packages.authored_package_from_request_intake
        │        │       ├─ IF --enable-custom-runtime AND component_intents:
        │        │       │    synthesize_custom_components(max_workers=--component-synthesis-workers)
        │        │       │    parallel initial generation, serial verifier/finalization
        │        │       │    re-author package with custom components
        │        │       └─ backend.packages.compile_skeleton_package
        │        │            └─ runtime_capability_contract: ok/warning/blocked
        │        │    on compile error → feedback → next attempt
        │        │    on success → break, save artifacts
        │        │
        │        └─ 3b. STAGE 2                                 [pipeline.py ~2063-2110]
        │             backend.packages.run_stage2_package_pipeline(
        │                authored, compiled, max_iterations, seed=seed+(i-1),
        │                redesign_worker, redesign_context )
        │             └─ builder.stage2.run_design_loop → per iteration:
        │                  optimization.run_mixed_nsga2(skeleton, baseline, reqs)
        │                    ├─ Latin Hypercube init + SBX crossover + polynomial mutation
        │                    ├─ for each genome: evaluate_configuration → engine.run_simulation
        │                    │    build_timeline → per-run handler tick loop (subset of the 19 registered handlers) → compute_dt_kpis
        │                    │    score_against_baseline → primary_progress_metric (typically blocksim_fit_error for calibration seeds; skeleton-controlled)
        │                    └─ NSGA-II selection (fast non-dom sort + crowding distance)
        │                  apply_design_guardrails (bounds clamping)
        │                  should_trigger_structural_redesign (policy gates)
        │                  IF triggered: run_structural_redesign_graph
        │                     → reauthor_request_native_package (request-native path)
        │                     → compile_skeleton_package (revised)
        │             IF --committee-mode=full:
        │                _run_redesign_diagnostician(...) → candidate_XX/committee/redesign_diagnostician.json
        │                (shadow-only; records legacy-trigger parity and safe-degrades on turn failure)
        │             IF archive enabled:
        │                merge local Stage-2 frontier into run-scoped archive; persist archive artifacts
        │
        ├─ 4. RANK / FINAL SELECTION                              [pipeline_ranking.py]
        │    archive disabled or strategy=legacy_rank:
        │      key = (acceptance, normalized_primary_value, constraint_ratio, -index)
        │    archive enabled:
        │      pipeline_ranking.select_best_candidate(...)
        │      strategy ∈ {legacy_rank, top_k, hypervolume}
        │      deterministic fallback to legacy_rank outside compatible buckets
        │    (single mirrored run winner remains the public output)
       │
       ├─ 5. MIRROR WINNER TO RUN ROOT                            [pipeline_candidates.py]
       │    _mirror_candidate_to_root_v2 copies package/, optimize/ artifacts
       │    from candidates/candidate_XX/ to run_dir/package/, run_dir/optimize/
       │
       ├─ 6. DELIVERABLES MANIFEST
       │    run_ledger.save_deliverables_manifest(...)
       │
       └─ 7. RETURN BuildResult
```

**Loop-ownership invariant.** Six bounded loops, each owned by code rather than the LLM:

| Loop | Owner | Control variable | Default |
|---|---|---|---|
| Outer candidate loop | `dt_builder_research.pipeline.run_build` | `candidate_budget` | CLI arg |
| Inner compile-repair loop | `_build_candidate_v2` | `repair_attempts + 1` | CLI arg |
| Stage 2 iteration loop | `builder.stage2.orchestrator.run_design_loop` | `max_iterations` | CLI arg |
| NSGA-II generations | `optimization.run_mixed_nsga2` | `ga_generations` | 3 |
| NSGA-II population | same | `population_size` | 12 |
| Tick loop | `runtime.engine.EngineOrchestrator.run_simulation` | `duration_ticks` | ~100 |

None of these budgets is LLM-owned. The LLM proposes structured candidates *within* the budget.

---

## 4. Research-layer orchestration (`src/dt_builder_research/`)

### 4.1 Module responsibilities

| Module | Owns | Does not own |
|---|---|---|
| `__init__.py` | Re-exports `run_build` | — |
| `__main__.py` | Delegates to `cli.main()` | — |
| `cli.py` | Argparse for `build`, `skills`, `inspect-run`; flag validation; calls `run_build` | Orchestration logic |
| `backend.py` | `project_root()` discovery | Path construction beyond root |
| `pipeline.py` | Outer candidate loop; init; intake; rank; mirror; deliverables write | Stage internals (delegates) |
| `pipeline_request.py` | RequestPack normalization, attachment inventory, shared alias helpers used by the skeleton normalizer | Schema definition |
| `pipeline_skeleton.py` | SkeletonDraft normalization, AST sanitizer, fallback objectives, module-gated metrics | Backend compilation |
| `pipeline_compile.py` | SkeletonDraft → backend-compile bridge; custom-runtime gate | Compilation internals |
| `pipeline_candidates.py` | Skill merging, mirror-to-root, request-turn write | Candidate loop |
| `pipeline_ranking.py` | Rank key, score summary, feedback assembly | Stage 2 execution |
| `app_server.py` | Codex JSON-RPC client; subprocess lifecycle; isolated `CODEX_HOME` | High-level orchestration |
| `worker.py` | Compat shim re-exporting `app_server` | — |
| `worker_client.py` | `AppServerWorkerClient` implementing backend `WorkerClient` Protocol; schema sanitization | Request intake |
| `catalog.py` | `ReferenceCatalog`, seed selection scoring, parameter-surface rendering | Seed file authoring |
| `contracts.py` | Frozen dataclasses (RequestPack, SkeletonDraft, PromptPack, SeedTemplate, SkeletonCandidateRecord, RunManifest, BuildResult) + JSON schemas | Mutations |
| `skills.py` | `SkillRegistry` with SKILL.md frontmatter parsing; recommendation heuristics | Skill content |
| `prompts.py` | Stage-specific prompt packs with reusable sections | Agent turn execution |
| `run_ledger.py` | `RunLedger` / `CandidateLedger` filesystem layout + manifest write | Orchestration |

### 4.2 Codex app-server runtime

`CodexAppServerClient` (`app_server.py:94-826`) manages a `codex app-server` subprocess. The critical hardening is the **isolated `CODEX_HOME`**:

1. Creates `{runtime_root}/codex-home/`.
2. For `auth_mode in {chatgpt, auto}`: copies `~/.codex/auth.json` and `cap_sid` into that isolated home.
3. Writes a minimal `builder_instructions.md` containing isolated model instructions. The active builder developer instructions are also sent at `thread/start` as `developerInstructions`.
4. Writes a minimal `config.toml` containing:
   - `model` from `AppServerConfig`
   - `model_reasoning_effort` from `AppServerConfig` — the CLI default is **`medium`**, not `xhigh` (overridable via `--reasoning-effort` or `DT_ENGINE_CODEX_EFFORT`). See `cli.py:133-134` and `app_server.py:147-153`.
   - `project_doc_max_bytes = 0` (disables repo-file parsing by the agent)
   - `web_search = disabled`
   - `apps`, `multi_agent`, `codex_hooks` all `false`
   - startup version preflight against shipped `required_min_version` before launching `codex app-server`
   - **No sandbox mode is written into the generated config.** The thread is started with `sandbox=self.config.sandbox_mode`, and each turn receives an explicit workspace-write `sandboxPolicy` with `networkAccess=False`.

**This generated config is authoritative for research-runtime turn behavior.** The shipped `app_bundle/codex/config.toml` is still not a mirror of the runtime-generated config, but it now contributes the minimum supported Codex version (`required_min_version`) used by startup preflight. See §15.1 (M1) for the remaining drift status.

**Turn protocol (JSON-RPC):** `turn/start` with prompt + output schema → notifications until `turn/completed` → extract final text → try raw JSON, then code-block extraction, then `{…}` substring → `jsonschema.Draft202012Validator` validation. Defaults: 900 s turn timeout, 60 s `turn/start` RPC timeout, 5 s graceful subprocess shutdown before `SIGKILL`.

**Server-request handling** (`app_server.py:527-561`) explicitly *declines* elicitation, command/file approvals, legacy exec/patch approvals, and permissions requests; returns empty answer maps to user-input prompts. This keeps turns fully autonomous.

**Grounded Phase 3 reuse.** The same app-server thread now powers a bounded committee shell around the main build loop rather than launching a separate orchestration layer. In `--committee-mode=advisory|full`, `_run_architecture_critic(...)` performs a pre-compile advisory review and writes `candidate_XX/committee/architecture_critic.json`. In `--committee-mode=full`, `_run_redesign_diagnostician(...)` runs after Stage 2 with the shipped `redesign-diagnostic-playbook` skill and writes `candidate_XX/committee/redesign_diagnostician.json`. Both paths are advisory/shadow-only and safe-degrade to `{skipped: true, reason: ...}` on turn failure or non-completed status.

**Grounded Phase 6 authoring gate.** The research CLI now also exposes `--agentic-authoring {off,audit,admit}`. This flag controls **compiler-owned parameter admission**, not free-form runtime power: `off` preserves canonical-only behavior, `audit` classifies/report-only component-owned parameters, and `admit` allows component-owned optimizer-visible parameters only when paired with the custom-runtime path and when the existing custom-component validator/verifier gates pass. The no-flag high-level research/backend path now defaults to bounded custom runtime plus `--agentic-authoring=admit`; `--disable-custom-runtime` automatically falls back to canonical-only `off` unless the caller explicitly requests an incompatible non-`off` authoring mode, which is hard-blocked. The lower compiler/runtime layers still keep their own no-admission safeguards as a second line of defense.

**Grounded Phase 8 sender-policy pack + unified manifest v1.** Phase 8 landed a deterministic 2.2b sender-inclusion-policy twin plus the first unified experiment manifest. New executable surfaces: `paper_experiments/config/part2_inclusion/` (5 synthetic scenarios: low-congestion, high-congestion, fee-spike, replacement, target-horizon), `src/dt_builder_backend/inclusion/` (fixture loader + sender-policy evaluator + KS-distance fee-curve scorer + EIP-1559 replacement model), `app_bundle/codex/agents/sender_inclusion_policy_architect.toml` + phase-agnostic `inclusion-policy-twin` skill, package-scoped inclusion parameters via `app_bundle/seeds/capability-inclusion-policy.json` (NOT in canonical `parameter_registry.py`), paper harness at `paper_experiments/scripts/run_part2_inclusion.py`, and `paper_experiments/manifest.json` v1 with published classification whitelist `{construction, application, hybrid_calibration_policy_twin}` — the hybrid value is reserved for Phase 9 and the validator accepts additive extensions without schema version bump. Full detail: `docs/maintenance/phase_8_completion_log.md`.

**Grounded Phase 9 adversarial joint-system pack + hybrid template.** Phase 9 landed a deterministic 2.1b adversarial joint-system twin using a HYBRID template (environment side = Part 1 calibration; adversary side = 2.2a policy-twin). New executable surfaces: `paper_experiments/config/part2_adversarial/` (5 canonical attack scenarios: mempool_spam, frontrunning_injection, eclipse_network_impairment, selfish_mining_timing, covert_replacement), `src/dt_builder_backend/adversarial/` (joint-system evaluator + pure-function detection oracle + joint-system telemetry), two specialist agents (`adversarial_scenario_architect`, `detection_oracle_reviewer`) + two phase-agnostic skills (`adversarial-mempool-modeling`, `fingerprint-oracle-authoring`), eight package-scoped adversarial parameters via `app_bundle/seeds/capability-adversarial-injection.json` (NOT in canonical `parameter_registry.py`), paper harness at `paper_experiments/scripts/run_part2_adversarial.py` emitting an attack-intensity-vs-detectability frontier table, and `paper_experiments/manifest.json` extended to 5 entries with the adversarial entry classified as `hybrid_calibration_policy_twin`. Full detail: `docs/maintenance/phase_9_completion_log.md`.

**Grounded Phase 10 historical MEV/PBS upgrade + cross-experiment paper table generator + manifest 1.1.0.** Phase 10 is the close-out phase. It promotes the 2.2a flagship from "deterministic synthetic only" to "deterministic synthetic + committed archive-shaped historical comparison + opt-in live-archive tier", broadens the policy family, lands the cross-experiment paper-table generator, and evolves the manifest additively to schema 1.1.0. New executable surfaces: `src/dt_builder_backend/mev_pbs/dataset/` (relay archive loader + `RelayArchiveRecord` schema with strict + relaxed-unknown-field modes + relay-name aliasing + `HistoricalDataGateError` + pure-function `compare_to_historical` returning `HistoricalComparisonReport`); broadened policy family in `policy_evaluator.py` (`PolicyFamily` enum {`conflict_aware_greedy` default, `conflict_aware_exact_subset`, `conflict_aware_beam_search`} with `ExactSubsetBudgetExceeded` budget guard and deterministic value-descending tie-breaks); three new package-scoped numeric knobs `mev_beam_search_width` / `mev_beam_search_depth` / `mev_exact_subset_max_n` in `app_bundle/seeds/capability-mev-pbs.json` (NOT in canonical `parameter_registry.py`); new `app_bundle/seeds/evaluation-mev-pbs-historical.json` for historical-comparison evaluation seeding; committed license-safe deterministic archive-shaped CI fixtures at `paper_experiments/config/part2_mev/historical/default/`; committed deterministic 2.2a result root at `paper_experiments/results/part2_mev/deterministic_smoke/` including the new `historical_synthetic_per_slot.json` Table 4 source; `paper_experiments/scripts/generate_paper_tables.py` (manifest-driven 5-table generator with named `MissingArtifactError`); `paper_experiments/scripts/run_part2_mev_12s.py` extended with `--policy-family` + `--historical-comparison` + `--beam-width` + `--beam-depth` + `--exact-subset-max-n` flags; and `paper_experiments/manifest.json` evolved additively to schema **1.1.0** with new fields (`live_data_source`, `license_notes`, `historical_fixture_path`, `deterministic_fallback`, `result_root`, `paper_table_slot`, `table_source_artifacts`). The runtime handler at `src/dt_builder_backend/runtime/handlers/mev_pbs.py` remains greedy-only by design (Option A): broadened-family dispatch lives only in the harness/research-runner layer. The default-CI path requires no network, no credentials, no live endpoints. Live archive ingestion is opt-in behind the existing `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` env gate; tests in `tests/test_phase10_live_mev_historical.py` skip cleanly when the gate is absent. Wave 0 data-source decision (defer; no licensed openly-redistributable archive identified within the recorded ceilings), Phase 10 claim tier, gap-resolution delta, and named regression slices are recorded in `docs/maintenance/phase_10_completion_log.md`.

### 4.3 Seed selection algorithm (`catalog.py:250-312`)

Seed bundles are selected deterministically per request:

```
score = seed.priority                                # base (default 0)
if seed.kind == "family" and family_candidates present:
    disqualify seeds whose chain_profile isn't in family_candidates
    score += 100 - position_index_in_family_candidates
for token in seed.match.get("tokens", []):
    if token.lower() in normalized_request_tokens:
        score += 10
sort by (score desc, name asc) within each kind
```

`select_seed_bundles()` consumes the request fields that affect scoring — normalized problem text, evidence summary, requested outcomes, evaluation signals, and chain-family candidates — not just raw request text plus candidate index. Bundle assembly does **not** build a full family × capability × evaluation cross-product; it pairs per-kind top picks with a small number of alternative bundle variants. `bundle_for_candidate(N)` returns `bundles[N-1]` if that index is within bounds, otherwise falls back to `bundles[0]` — it is **not** modulo-based wrap-around. Scoring is a pure function of the RequestPack + candidate index, so same input ⇒ same bundle.

### 4.4 Skeleton draft sanitization (`pipeline_skeleton.py`)

Every LLM-authored draft is normalized before it reaches the backend:

- **Chain profile** — aliased forms (`ethereum`, `ETH-POS`, `evm-pos`) canonicalize to `evm_pos`; unknown → `evm_pos`. This is **not** a silent fallback: the request normalizer produces explicit notes (`pipeline_request.py:87-109`), and the skeleton normalizer appends them into `metadata["notes"]` (`pipeline_skeleton.py:648-656`); tests assert these notes are present.
- **Enabled modules** — shorthand (`consensus_pos` → `consensus`, `execution_evm` → `execution`) canonicalizes; empty → default 6 modules (`network, mempool, consensus, execution, state, telemetry`). The backend catalog's `default_enabled_modules()` (`catalog/defaults.py`) separately exposes a **4-module** Stage-1 default (`network, mempool, consensus, execution`) — these two default surfaces are distinct and apply at different points: the 6-module surface is a research-layer fallback on empty input; the 4-module surface is the backend's Stage-1 authoring scaffold.
- **Expression sanitizer** — AST-based. Allows arithmetic, comparison, boolean, and whitelisted aggregation functions (`abs, avg, min, max, sum, round, clamp`). Rejects loops, comprehensions, imports, `eval`, subscripts, and any reference starting with `raw.*`. Bare KPI names are rewritten to `dt_kpis.<name>`.
- **Module-gated metrics** — some metrics require specific modules (e.g., `base_fee_per_gas_avg` requires `fee_market`). Objectives referencing missing modules are dropped with a warning.
- **Fallback objectives** — the normalizer **always** extends the surviving objective set with `_fallback_objective_specs()`, not only when no objectives remain. The fallback always attempts `blocksim_fit_error` first (`pipeline_skeleton.py:457-463`) and is appended to surviving objectives at `pipeline_skeleton.py:770-779`; request-keyword-derived additions include `tps`/`throughput` → `tps`, `block time`/`latency` → `block_time_avg`, `gas` → `avg_gas_used_per_block`, etc.
- **Target evidence** — `_request_has_numeric_target_evidence()` (`pipeline_skeleton.py:168-205`) checks `request_pack.metadata["dataset_kinds"]`, **not** attachment file suffixes. If no numeric-dataset kind is present, acceptance rules are stripped. This behavior is codified in tests.

These are codified in tests, not accidental; callers should be aware that the *normalized* skeleton may differ from what Codex authored, and the normalizer's choices are recorded in `metadata["notes"]` rather than hidden.

### 4.5 Candidate ranking (`pipeline_ranking.py:190-218`)

Candidates with `score_summary is None` (compile-failed or Stage-2-failed) are **ineligible**.

**Conservative rollback path.** When archive selection is explicitly disabled (or `--archive-strategy=legacy_rank` is selected), the winner key remains the same direction-aware scalar ranking:

```python
rank_key = (
    1 if score_summary.acceptance_passed else 0,   # acceptance (primary)
    normalized_value,                              # primary metric (negated if min)
    constraint_ratio,                              # constraints satisfied
    -candidate_index                               # earlier candidates preferred
)
```

**Archive-enabled path.** When the bounded run-scoped archive is enabled, `pipeline_ranking.select_best_candidate(...)` can instead choose the final winner via `legacy_rank`, `top_k`, or bounded `hypervolume` over the threaded archive bucket, with deterministic fallback to `legacy_rank` outside compatible single-bucket 2D/3D conditions.

The public output is still a **single mirrored winner** copied to the run root. Archive state, exemplar history, selection summaries, and optional hypervolume history are additive run artifacts, not a change to the one-winner delivery contract.

### 4.6 Run-ledger disk layout

```
<run_dir>/
  run.json                              RunManifest, updated throughout
  run_summary.json
  request/
    input.json  request_pack.json
    reference_catalog.json  reference_catalog.md
    prompts/<turn>.json + .md
    worker/<turn>.json + .txt
  skills/
    registry.json  selected_request_skills.json  selected_design_skills.json
    discovered_by_app_server.json
  candidates/
    candidate_01/, candidate_02/, ...
      prompts/  worker/  attempts/
      package/    design_brief.json, problem_formulation.json, evaluation_contract.json,
                  authored_package.json, compiled_package.json, compiled_skeleton.json,
                  request_envelope.json, evidence_pack.json, compile_report.json
      optimize/   stage2_summary.json, score_report.json, best_configuration.json,
                  best_simulation.json, stage2_redesign.json (if present), *_journal.json
      feedback/summary.json
      candidate.json
  package/     ← mirrored from winning candidate
  optimize/    ← mirrored from winning candidate
  deliverables/manifest.json
```

---

## 5. Backend builder stages (`src/dt_builder_backend/builder/`)

Three stages plus a `shared/` helper layer:

### 5.1 Stage 0 — request-native intake (`builder/stage0/intake.py`)

Converts unstructured request text + attachments into structured artifacts.

**Public surface:** `IntakeArtifacts` dataclass + `run_request_intake(...)`.

**Inputs:** `request_text`, `attachments` (supports `.md, .txt, .pdf, .docx, .xlsx, .csv, .json, .jsonl`), `worker_client` (Codex), optional `verifier_client`, bundle paths, optional `manifest_path`.

**Outputs (`IntakeArtifacts`):** `request_envelope, evidence_pack, problem_formulation, evaluation_contract, design_brief`.

**Bounded author/verify loops:**
- Attachment parsing dispatches by suffix; extracts excerpts (≤ 4000 chars), preview rows (≤ 10), detects guidance signals (`enabled_modules`, `canonical_parameter_bounds`, `suggested_scoring_intent`). Stage 0 wraps parsed attachments with `build_attachment_record(...)`, including SHA-256 and media type; the research-layer `_attachment_inventory` remains intentionally lighter and records only `{path, kind, exists, notes}`.
- Fidelity guardrails sanitize overreaching claims about core-runtime fidelity (e.g., "protocol-faithful" → "protocol-level").
- Problem-formulation refinement: **up to 2 worker attempts** (`_STAGE0_REFINEMENT_ATTEMPTS`), validated against `_PROBLEM_FORMULATION_OUTPUT_SCHEMA`. On failure: required-fixes are appended, retry. On final strict failure: raises; else falls back to deterministic output.
- Separate verdict worker pass returns `{verdict: PASS|FAIL, confidence, required_fixes, ...}` (the Stage-0 verifier schema uses `PASS|FAIL` — see `stage0/intake.py:1211-1212, 1457, 1677`) and merges into evidence confidence. Note: the Stage-1 safety-review `SafetyDecision` enum (separate from the Stage-0 verifier) uses `APPROVE|MODIFY|REJECT`.

### 5.2 Stage 1 — setup + skeleton compilation (`builder/stage1/`)

Two paths feed into Stage 1:

- **Request-native path** (used by `dt_builder_research` pipeline, request-native CLI, and the Part 1 methodology-runtime paper adapter): Stage 0 → authored package → `compile_skeleton_package`. Deterministic Stage 1 is skipped.
- **Structured path** (used by `dt-engine build --manifest ...` with an `InputBundle`): deterministic Stage 1 with perception → design → safety nodes.

**Entry point (structured):** `run_stage1_setup(inputs: InputBundle, worker_client=None) -> SetupArtifacts` (`stage1/orchestrator.py:22-118`).

**Workflow node sequence** (`workflow.py:11-24`):

```
perception_node(state)   ── once (deterministic + optional worker enrichment)
       │
       ▼
LOOP while design_attempts ≤ max_retries:
   design_node(state)         ── optional worker gap-fill; deterministic fallback
   safety_node(state)          ── deterministic policy + optional worker verdict
   if state.safety_decision.decision == "APPROVE": break
       │
       ▼
compile_skeleton_contract(context, graph_state)
validate_skeleton_contract(skeleton)   ── raises if no objectives
       │
       ▼
return SetupArtifacts
```

**Each node is optional-LLM, deterministic-default.** Perception derives baseline stats (block count, avg block time, baseline TPS) from the trace file; worker-enrichment is gated behind `use_llm` and tolerates worker failure. Design uses `design_spec_from_skeleton_authoring_contract(..., gap_fill_payload={})` as the deterministic fallback; workers fill *gaps only*, never author the whole spec. Safety merges a deterministic policy decision with an optional worker verdict via `merge_safety_decisions` (takes maximum severity: REJECT > MODIFY > APPROVE).

**Compiler helpers** (`stage1/compiler/`):
- `skeleton_compiler.compile_skeleton_contract` — builds a stable SHA-256 skeleton ID, normalizes design via authoring contract, produces `SkeletonContract` with metadata (duration_ticks, trace_stats, calibration_summary, llm_journal, reference_family, resolved_skill_set).
- `skeleton_validator.validate_skeleton_contract` — calls `contract.normalize()` then `contract.validate()`; raises if no objectives.
- `calibration_adapter` — heuristic overrides (slot_duration from avg block time, mempool max_size from throughput).
- `context_builder.build_stage1_context` — loads spec, requirements, trace, KPIs; runs calibration.
- `input_preparation/connectors/` — four connectors: `baseline.py`, `files.py`, `requirements.py`, `trace.py`.

### 5.3 Stage 2 — design loop (`builder/stage2/`)

**Entry point:** `run_design_loop(skeleton_contract, *, baseline_kpis=None, requirements=None, max_iterations=1, seed=0, redesign_worker=None, redesign_context=None, authored_package=None, compiled_package=None, config: DesignLoopConfig|None=None) -> List[LoopIterationRecord]`. Inputs can be passed directly or bundled via `DesignLoopInputs`/`DesignLoopConfig`.

**Typed inputs:** `DesignLoopInputs` and `DesignLoopConfig` dataclasses provide the preferred typed call path, while `run_design_loop(...)` still accepts legacy direct keyword arguments for compatibility. `LoopIterationRecord` captures `{index, best_objectives, best_configuration, constraints_satisfied, artifacts}`.

**Per-iteration pipeline:**

```
run_mixed_nsga2(skeleton, baseline, requirements, seed+idx)
    → {best_candidate, pareto_frontier, total_evaluations, all_candidates}
apply_design_guardrails(best_configuration, parameter_bounds)   # clamp to bounds
summarize_iteration_feedback(payload)                           # fit_error, acceptance, status
should_trigger_structural_redesign(feedback, constraints_satisfied, iteration_index, ...)
    → {triggered: bool, reason: str}
if triggered:
    run_structural_redesign_graph(design_worker, safety_worker, context, strict)
        → bounded loops (max_design_attempts × max_safety_attempts)
            design worker → validate design payload → safety worker → APPROVE/MODIFY/REJECT
    if request_native and llm_provider:
        reauthor_request_native_package(...)
    else:
        revise_skeleton_package(...)
    compile_skeleton_package(revised)
```

**Redesign trigger policy order** (`loop/redesign.py:156-277`):
1. `enabled` — `redesign_policy.enabled or enable_structural_feedback_loop`
2. Not `last_iteration` (index < max_iterations)
3. Not over `redesign_budget` (redesign_count < max_redesigns)
4. `force` shortcut
5. `on_constraint_failure` (default True) when constraints not satisfied
6. Acceptance already passed **only blocks redesign when `require_acceptance_failure` is enabled** (`loop/redesign.py:209-213`); otherwise acceptance does not short-circuit the trigger check
7. `minimum_iterations_before_redesign` gate
8. `primary_metric_plateau` + `no_improvement_streak ≥ patience`

**Research-layer posture.** `dt_builder_research.run_build` can still use bounded Stage 2 redesign as a request-build repair helper; that helper is not the canonical packaged METHODOLOGY.md lower-level lane. The packaged methodology harness keeps lower-level Stage 2 fixed-architecture by forcing structural feedback off and passing Algorithm-2 feedback through an explicitly named methodology feedback context.

### 5.4 Shared helpers

- `shared/json_tools.py:extract_json(content)` — tries raw JSON, ` ```json … ``` ` fencing, brace-matching heuristic. Returns `{}` on total failure.
- `shared/prompt_context.py:build_design_prompt_context` — standardized prompt structure with `response_rules`, `schema_hint`, `retry_feedback`, reference-skill fragment.
- `shared/runtime_config.py:Stage1RuntimeConfig` — loads env vars (`DT_ENGINE_USE_LLM`, `DT_ENGINE_LLM_PROVIDER`, ...). Worker-name env var `DT_ENGINE_STAGE1_WORKER` is **not** read here; it's resolved separately in `shared/worker_config.py:default_worker_name()`.
- `shared/safety.py:SafetyDecision` — `{APPROVE, MODIFY, REJECT}` envelope; MODIFY/REJECT require non-empty required_fixes.
- `shared/worker_config.py` — `DEFAULT_CODEX_CLI_SETTINGS`, `DEFAULT_CLAUDE_CLI_SETTINGS`, precedence-tracking `resolve_worker_settings_report`.

---

## 6. Backend packages middle tier (`src/dt_builder_backend/packages/`)

The `packages/` module sits between the research/CLI orchestrators and the builder/runtime engine. It owns the SkeletonPackage → CompiledPackage lifecycle, custom-component synthesis, runtime-capability gating, preflight, and Stage-2 redesign hooks.

### 6.1 Lazy re-export hub (`__init__.py`)

Uses `__getattr__` to defer module loading and avoid circular imports during test collection. `_EXPORT_MAP` holds **54 symbols** grouped by domain:

- Authoring: `SkeletonPackage, CompiledPackage, DesignBrief, EvaluationContract, EvidencePack, ProblemFormulation, RequestEnvelope, ScoringSpec, CustomComponentArtifact`
- Redesign: `RedesignIntent, RevisionGapContract, PackageRevisionContract`
- Runtime capability: `RuntimeCapabilityContract`
- Compiler: `compile_skeleton_package, compiled_package_from_skeleton_package, deterministic_lineage_id, skeleton_contract_from_design_brief, authored_package_from_request_intake/_stage1/_skeleton_payload, revise_skeleton_package, build_score_report, build_attachment_record`
- Components: `synthesize_custom_components, compile_component_spec_from_source`
- I/O: `load_authored_package, load_compiled_package, ensure_compiled_package, write_authored_package, write_compiled_package, read_json`
- Scoring: `compile_scoring_spec, evaluate_scoring_plan, scoring_plan_requests_fit_metric, ScoringDslError, ScoringEvaluation`
- Runtime-capability: `build_runtime_capability_contract/_report/_summary/_prompt_context, validate_runtime_capability_coherence`, writers
- Preflight: `run_preflight`
- Pipelines: `run_request_native_stage1_pipeline, run_stage2_package_pipeline`
- Redesign entry: `reauthor_request_native_package`
- Authoring contracts: `resolve_component_authoring_contract`
- Pilots/benchmarks: `run_tier13_runtime_fidelity_pilot, run_tier7_live_quality_benchmarks`

### 6.2 Two orchestration pipelines (`pipeline.py`)

**`run_request_native_stage1_pipeline`** (about 140 lines): If `baseline_kpis` is not supplied, the pipeline auto-loads them from the request attachments via `load_baseline_kpis_from_attachments(attachments)` (see `packages/pipeline.py:44-69, 155-159`). The synthesizer is called only when `enable_custom_runtime` is true; otherwise the package-author path receives an empty custom-component tuple. When custom runtime is enabled but no intents are present, synthesis returns no components.

```
1. run_request_intake(request_text, attachments, worker, ...) → IntakeArtifacts
2. Extract/compile SkeletonContract from design_brief metadata (or via skeleton_contract_from_design_brief)
3. First package_author() call (provisional, empty custom_components) — needed to compute runtime_capability_contract
4. If `enable_custom_runtime`: synthesize_custom_components(worker, provisional_package, ...) - 6 hardening layers
5. Second package_author() call (with custom_components)
6. Sync intake artifacts with authored package (envelope, evidence, formulations propagate back)
7. compile_skeleton_package(authored_package) → CompileArtifacts
8. Return RequestNativeStage1PipelineResult(intake, skeleton_contract, custom_components, authored_package, compiled_artifacts, orchestrator_worker, verifier_worker)
```

**`run_stage2_package_pipeline`:**

```
1. Build Stage-2 requirements from compiled_package, merge extra_requirements
2. run_design_loop(DesignLoopInputs, DesignLoopConfig) → records
3. summarize_design_loop(records)
4. Collect package_revisions from records; extract final_package, final_simulation
5. compile_skeleton_package(final_package) → final compiled artifacts
6. Return Stage2PackagePipelineResult(records, summary, best_record, best_simulation, final_package, package_revisions, final_compiled_artifacts, final_compiled_package)
```

Both pipelines are fully pluggable: `intake_runner`, `component_synthesizer`, `package_author`, `compiler`, `design_loop_runner`, `summarize_runner` can all be injected for testing.

### 6.3 Runtime-capability gating (`runtime_capabilities.py`)

`RuntimeCapabilityContract` (`contracts.py:943-1063`) captures:

- `runtime_family` (e.g., `"heuristic_core"`)
- `runtime_fidelity` (`coarse_heuristic | full_heuristic | deterministic`)
- `registered_backends`, `requested_backend`, `effective_backend`, `backend_resolution`
- `enabled_modules, replaceable_nodes, kernel_owned_nodes`
- `effective_block_schema` (`core_block_v1 | btc_block_v1 | evm_pos_block_v1 | evm_pow_block_v1 | solana_block_v1 | tendermint_block_v1`)
- `supported_kpis, partial_kpis, unsupported_kpis`
- `component_runtime_coverage` (per custom component)
- `fidelity_notes`
- **`fidelity_gate_status: "ok" | "warning" | "blocked"`**
- `capability_warnings`, `capability_blockers`

**Gate semantics:**
- `"ok"` — Stage 2 proceeds, no warnings.
- `"warning"` — Stage 2 proceeds with degraded fidelity; partial/unsupported KPIs logged.
- `"blocked"` — compiler raises `ValueError("runtime_capability_blocked:...")` in `_apply_runtime_capability_contract` (`compiler.py:167-170`). Triggers include requested-capability unavailable, custom-component incompatible with kernel state contracts, unsupported schema.

### 6.4 Custom-component synthesis (`components.py`) — 6 hardening layers

Invoked only on custom-runtime-enabled paths; research calls it only when `component_intents` are present, while the backend request-native pipeline calls the synthesizer behind its `enable_custom_runtime` gate and receives an empty tuple when no component intents exist. The engine is **not** a subprocess/container sandbox; it is an in-process hardened validator (`README.md` line 85 acknowledges this explicitly).

1. **AST static validation** — `ast.parse`, handler signature `def run(state, *, ...)`, no `import`/`eval`/`exec`/`__builtins__`, walk AST to reject disallowed node types.
2. **Restricted builtins** — executes in sandbox `exec(compiled, sandbox_globals, sandbox_locals)` with policy-defined restricted builtins and module/name/attribute deny lists; no `open`, `subprocess`, `socket`, or other forbidden names.
3. **Signature + state-contract validation** — validates `component_spec` (mode: overlay/replace, insert_after, replaces), enforces `replaces == component_name` for replace mode, checks `allowed_state_reads/writes` against `_ALLOWED_STATE_FIELDS`, verifies `required_runtime_keys / provided_runtime_keys`.
4. **Dry-run execution** — runs handler for 3–5 ticks with synthetic state (`_TrackingRuntimeDict`); verifies state mutation patterns and no unauthorized reads/writes; collects `validation_report`.
5. **Verifier gating (worker-backed)** — invokes a verifier worker using the current orchestration task kind; verifier returns a `PASS|FAIL`-style verdict. **If verdict ≠ PASS, the component is rejected.** Local validation does **not** override verifier failure; see §15.1 (H7) for the reconciliation against prior audit-doc disagreement.
6. **Signature normalization + materialization** — normalizes the handler source, stores `source_code` and `component_spec` separately, computes source hash, and constructs `CustomComponentArtifact` with `{validation_report, verifier_verdict, source_code, component_spec, metadata}`.

Retry: up to 3 refinement attempts (`_CUSTOM_COMPONENT_REFINEMENT_ATTEMPTS`). Only components with `validation_report.valid == True` **and** `verifier_verdict.verdict == "PASS"` enter the compiled manifest.

### 6.5 Scoring (`scoring.py`)

`compile_scoring_spec(scoring_spec, baseline_kpis, package_metadata)` builds a `scoring_plan`:

- `objective_weights` (normalized)
- `objective_specs` (metric expressions, targets)
- `constraints` (metric, op ∈ `{>=, <=, ==, >, <, !=}`, value)
- `acceptance_rules`
- `primary_progress_metric`
- `redesign_policy`
- `schema_compatibility_warnings`

AST-based expression validation (allowed roots: `baseline_kpis, derived, dt_kpis, episode_kpis, metadata, objectives, raw, targets`). Allowed safe funcs: `abs, avg, average, clamp, max, mean, min, round, sum`. This is a second layer of sanitization, independent of the research-layer sanitizer.

### 6.6 Preflight (`preflight.py`, 313 lines)

`run_preflight(...)` checks:
1. Worker executable found (via `shutil.which`), auth status from env or artifact files.
2. Attachment parser dependencies (`pypdf`, `docx`, `openpyxl` available for requested formats).
3. Bundle integrity (`compare_bundle_roots` against the canonical and packaged mirrors).
4. Input paths exist and readable.
5. Output dir writable.
6. Runtime capability summary (`build_runtime_capability_summary`) and backend resolution (`resolve_backend_request`).

Returns a **superset** of `{ok, worker, bundle, inputs, output, parsers, failures, warnings}` — additional keys include `requested_backend, effective_backend, backend_resolution, runtime_fidelity, component_runtime_coverage, runtime_capability, verification_outcome, transport_status`.

### 6.7 Redesign hooks (`redesign.py`, 997 lines)

`reauthor_request_native_package(package, skeleton, worker, verifier, feedback, redesign_artifact, redesign_intent, package_revision_contract) -> SkeletonPackage`.

- `compile_redesign_intent` extracts failing_objectives, safety_findings, allowed_modules/parameter_keys/schemas (frozen from current contract), canonical `redesign_reason`.
- `compile_package_revision_contract` builds two `RevisionGapContract` instances: a component gap (allows modifying component_intents within allowed keys) and a scoring gap (`allowed_scoring_fields`: derived_metrics, objectives, acceptance_rules, redesign_policy, targets, primary_progress_metric, parameter_priors; frozen: enabled_modules, component_overrides, reference/anchor families, resolution_mode, execution_schema).
- `reauthor_request_native_package` drives the redesign-worker turn with `_package_reauthor_prompt`, parses the revised `design_brief` respecting the revision-gap contract, re-runs custom-component synthesis, re-authors the package, updates metadata with `revision_history`.

### 6.8 Pilot modules

Five pilot/benchmark modules exercise the package pipeline in specific regimes; none is exercised by production runs.

| File | Purpose | Typical caller |
|---|---|---|
| `quality_benchmarks.py` | Tier 6 deterministic replay-based validation (formulation, evaluation, redesign) | Dev scripts |
| `runtime_fidelity_pilot.py` | Tier 13 runtime-fidelity replacement sufficiency, EVM-PoW only | Dev/research callers; exported helper, no current production CLI flag |
| `live_quality_benchmarks.py` | Tier 7 live quality benchmarks | Research/monitoring |
| `skeleton_decision_pilot.py` | Tier 3 skeleton sufficiency across 3 authoring modes | Research |
| `novel_skeleton_pilot.py` | Tier 3.5 novel archetype composition | Research |

---

## 7. Domain schema authority (catalog, contracts, interfaces, evaluation)

### 7.1 `catalog/` — single source of "what is valid"

Public surface (`catalog/__init__.py`):

| Export | Source module | Role |
|---|---|---|
| `CHAIN_PROFILE_ALIASES`, `canonicalize_chain_profile` | `aliases.py` | Profile name normalization |
| `available_chain_profiles`, `default_profiles_dir`, `resolve_profile_path` | `chain_profiles.py` | Profile file discovery |
| `known_components`, `module_to_component`, `normalize_enabled_modules` | `components.py` | Canonical component tokens (19) |
| `DEFAULT_CHAIN_PROFILE` (`"evm-pos"`), `default_enabled_modules`, `default_stage1_objectives`, `default_stage1_parameter_bounds` | `defaults.py` | Stage 1 defaults |
| `DEFAULT_EXECUTION_PROFILE`, `canonical_execution_profile` | `execution_profiles.py` | Runtime behavior-flag profile selection (deterministic vs production-realistic flag bundle, **not** a pluggable backend adapter) |
| `DEFAULT_INTERACTION_TEMPLATE` | `templates.py` | LLM design prompt scaffold |
| `get_catalog_snapshot`, `load_component_manifests`, `validate_catalog_consistency`, `validate_manifest_coverage` | `registry.py` | Registry operations |

Legacy shim: `src/dt_builder_backend/blockchain_components/` re-exports these for backward-compatibility. Production code should prefer `catalog/`; some legacy tests may still import the shim to preserve compatibility.

### 7.2 Parameter registry (`parameter_registry.py`)

**The canonical parameter-surface authority.** Two index structures:

- `_PARAMETER_ENTRIES` — **83** numeric entries (`ParameterEntry(config_key, canonical_name, consuming_node, expected_type, units, typical_range, tunable, canonical_key, canonical_scale)`; currently 67 `float` and 16 `int` entries); these collapse to **46** unique canonical display names because many config-key aliases share a canonical (e.g., `block_interval_sec` / `consensus_interval_sec` / `slot_duration_sec` all canonical to `"Block Interval"`).
- `_DISCRETE_CHOICE_ENTRIES` — **3** alias entries keyed to the single canonical key `consensus_technique` and canonical display name `"Consensus Technique"` (the alias keys are `consensus_technique`, `consensus.technique`, `technique`).

Sample entries: `block_interval_sec` / `consensus_interval_sec` / `slot_duration_sec` all canonical to `"Block Interval"`; `base_tx_per_tick` has 10 config-key aliases; `block_gas_limit` has 5; `network_latency_ms` / `propagation_delay_sec` have a 1000× scale.

Public API: `get_parameter_entry, get_discrete_choice_entry, get_parameter_entries(node_name=None), get_discrete_choice_entries, tunable_parameters, all_config_keys, parameter_registry_prompt_fragment`.

This is injected into skeleton authoring via `reference_skills.py` and `capability_skills.py` and rendered into the prompt by `dt_builder_research.catalog.render_parameter_surface`.

### 7.3 Chain profiles (`catalog/profiles/`)

Six shipped profile JSONs:

| Profile | Consensus | Execution | Enabled modules | Disabled | Notes |
|---|---|---|---|---|---|
| `bitcoin` | PoW | UTXO | 9 | 11 | 7 required + `fee_market, agents` optional |
| `bitcoin_reference` | PoW | UTXO | — | — | Reference variant |
| `evm_pos` | PoS | EVM | 14 | 3 | + staking, mev_pbs, oracles, bridges, l2, protocols |
| `evm_pow` | PoW | EVM | 12 | 5 | + mining, mev_pbs, oracles, bridges, protocols, agents, telemetry |
| `solana` | PoS | Sealevel | 10 | 9 | + programs, staking |
| `tendermint` | BFT/PoS | — | 12 | 6 | + governance, ibc, staking, protocols |

Structure (all use `parameter_overrides`, not `component_overrides`):

```json
{
  "profile_name": "bitcoin",
  "compatibility_version": "1.0.0",
  "enabled_modules": [...], "disabled_modules": [...],
  "parameter_overrides": {"consensus": {...}, "network": {...}, ...},
  "invariants": {"consensus": [...], "execution": [...], ...},
  "kpi_targets": {"block_time": {"target": 600, "tolerance": 120}, ...}
}
```

### 7.4 Component manifests (`catalog/manifests/`, 19 JSONs)

One JSON per component with `{id, description, category, maturity, version, dependencies, conflicts, kpi_refs, invariant_refs, runtime_binding, config_schema_refs, metadata}`.

### 7.5 Spec layer (`catalog/spec/`)

| File | Role | Authority |
|---|---|---|
| `dt_contract.py` (465 lines) | **`DTContract`** — loads `schema.json` + profiles, validates config, enforces cross-component invariants | Yes |
| `design_spec.py` | LLM-emitted skeleton shape (intermediate) | Intermediate |
| `blocksim_spec.py` | BlockSim baseline spec parser; infers chain profile | Helper |
| `schema.py` + `schema.json` | JSON Schema Draft 7 validator | Backs `DTContract` |
| `kpis.py` | KPI registry wrapper + `DEFAULT_CALCULATOR` singleton | Registry |
| `kpi_calculators.py` (≈1190 lines) | **Computation engine** — 14 category calculators + `calculate_all_kpis` | Yes |
| `formal.py` (1,048 lines) | Formal property registry implementation — `FormalPropertyRegistry`, `AtomicPredicate`/`TemporalProperty`/`LogicalProperty`/`PreCondition`/`PostCondition` classes, temporal operators (`ALWAYS`, `EVENTUALLY`, `NEXT`, `UNTIL`, `RELEASE`), trace-based property verification | **Implemented** |
| `invariants.py` | Safety invariant checker registry | Governance |

Validation hierarchy: `DTContract.validate_config` runs JSON Schema → component bounds → formal properties (e.g., fee-market `target_gas < max_gas`, consensus `slot_duration * epoch_length < 86400`, staking `min_balance < max_balance`, protocol lending `liquidation_threshold > liquidation_bonus`).

### 7.6 KPI system — three-layer separation

| Layer | File | Role |
|---|---|---|
| Definition | `catalog/spec/kpi_calculators.py` | `KPIRegistry` with **60 KPI registrations** spread across **19 categories** (the `KPICategory` enum in `kpi_calculators.py:16-37` defines: NETWORK, MEMPOOL, FEE_MARKET, MEV_PBS, CONSENSUS, EVM, STATE, DA, STAKING, ORACLES, BRIDGES, L2, IBC, PROTOCOLS, PROGRAMS, GOVERNANCE, MINING, AGENTS, OVERALL) |
| Calculation | `catalog/spec/kpi_calculators.py` | `KPICalculator.calculate_all_kpis` dispatches the implemented calculator groups and emits KPI values into the 19-category registry surface |
| Extraction | `catalog/kpi_extractors.py` (**at `catalog/` root, not `catalog/spec/`**) | Schema-aware block-level extractors for 6 schemas |
| Registry | `catalog/spec/kpis.py` | Convenience wrapper + `DEFAULT_CALCULATOR` |

**`blocksim_fit_error`** is not a catalog-registered KPI — it is a **special evaluation/scoring metric** defined in `evaluation/scoring.py`, computed as a normalized fit error against a reference baseline. It is the **default primary metric for calibration-flavored experiments** (selected when the skeleton picks it as its `primary_progress_metric` — typically via the `evaluation-calibration` seed or the `evaluation-part1-evm-pow-calibration` seed). It is **not** the mandatory Stage-2 objective; Stage-2 optimizes whatever objectives the compiled skeleton declares.

When a trace-baseline is available and selected, it is computed as:

```
1. baseline_kpis extracted from the reference trace (BlockSim-derived or any other empirical block trace)
2. evaluate_configuration(config, baseline, ...) runs engine.run_simulation
   → returns sim_result with dt_kpis dict
3. score_against_baseline(sim_result, baseline):
     blocksim_fit_error = sum(|dt[k] - base[k]| / |base[k]|) / count_compared
4. Fed to NSGA-II as a minimization objective (one of many)
```

Alternative primary metrics observed in shipped seeds and experiment packs include raw `tps`, `block_time_avg`, `avg_gas_used_per_block`, composite stability scores, and custom scoring expressions compiled from the `EvaluationContract` DSL (see §6.5). Skeletons without comparable baseline entries still get a deterministic fit-error result (`fit_error_metrics_compared=0`) rather than an invented match against unsupported evidence.

KPI registry surface: 60 registrations across 19 categories: network, mempool, fee_market, mev_pbs, consensus, evm, state, da, staking, oracles, bridges, l2, ibc, protocols, programs, governance, mining, agents, overall. Telemetry coverage lives under `OVERALL`, not a separate `telemetry` enum category.

### 7.7 Governance layer (`catalog/governance/`)

| File | Role |
|---|---|
| `capability.py` (301 lines) | Drift detection — 6-dim coverage matrix across catalog/schema/runtime/KPI/invariant/profile; raises in strict mode on hard drift |
| `compatibility.py` | Profile lookup (handles `-` vs `_`); version compat |
| `policy.py` | Module enable/disable policy application |
| `provenance.py` | SHA-256 sorted-JSON config hashing |
| `safety.py` | `ComponentSafetyPolicy` — forbidden imports/names/attrs, collection size limits, nonnegative tokens |
| `versioning.py` (153 lines) | Semver parsing, compat window checks |

### 7.8 Reference and capability skills

**`reference_skills.py`** (≈540 lines) — 5 shipped family skills (bitcoin, evm_pos, evm_pow, solana, tendermint) each exposing canonical components, required/optional lists, default schema, default parameters, safety invariants, allowed replacement seams, and scoring defaults. The scoring defaults nominate `blocksim_fit_error` as the default `primary_progress_metric` because trace calibration is the most common anchor, but the skeleton authoring turn can override this (see §6.5 / §7.6 for the metric-selection path).

**`capability_skills.py`** (≈400 lines) — 7 canonical composable overlays (rollup_l2, da_bridge, ibc_messaging, governance, mev_pbs, congestion, program_runtime) each adding components, parameter bounds, constraints/scoring deltas where applicable, schema effect (`preserve_anchor`), replacement hints. All bounds are validated against `parameter_registry`; unknown keys raise `ValueError`. Inclusion/adversarial/historical-MEV package-scoped paper seeds live in `app_bundle/seeds/` and are intentionally not additional entries in this canonical registry.

### 7.9 Contracts (`contracts/`)

**`SkeletonContract`** (12 fields, `skeleton_contract.py:94 lines`):

| Field | Type | Required | Default |
|---|---|---|---|
| `skeleton_id` | str | Y | — |
| `chain_profile` | str | Y | — |
| `enabled_modules` | List[str] | Y | — |
| `interaction_template` | Optional[str] | N | None |
| `timeline` | List[str] | N | `[]` |
| `parameter_bounds` | Dict[str, Tuple[float, float]] | N | `{}` |
| `discrete_choices` | List[Dict] | N | `[]` |
| `objectives` | Dict[str, float] | N | `{}` |
| `constraints` | List[Dict] | N | `[]` |
| `assumptions` | List[str] | N | `[]` |
| `warnings` | List[str] | N | `[]` |
| `metadata` | Dict | N | `{}` |

Methods: `normalize()`, `validate()`, `to_dict()` / `from_dict()`. Validation raises on empty `skeleton_id`, empty `chain_profile`, empty `enabled_modules`, unknown modules, or `min > max` bounds.

### 7.10 Interfaces — `WorkerClient` Protocol

`interfaces/contracts.py:121-125`:

```python
class WorkerClient(Protocol):
    def invoke(self, request: WorkerRequest) -> WorkerResponse: ...
```

`WorkerRequest` carries: `worker, prompt, task_id, cwd, timeout_seconds (default 900), session_id, bundle_manifest_path, bundle_paths, stream, resume_session, task_kind, output_schema, output_contract_name, require_session_id_on_success, metadata`.

Concrete implementations:
- `dt_builder_research.worker_client.AppServerWorkerClient` (Codex app-server, in the research layer)
- `dt_builder_backend.app.commands._worker_runtime._LocalCodexWorker` (engine CLI layer — **inside** the backend at `app/commands/_worker_runtime.py:271`)

Backend guarantee: **`dt_builder_backend.interfaces` never imports a concrete worker** — the Protocol is consumed everywhere in the engine library, with concrete workers provided by `dt_builder_backend.app.commands._worker_runtime` (engine CLI) or by the research layer (`AppServerWorkerClient`) at call time.

### 7.11 Evaluation (`evaluation/`)

**Five** files (`__init__.py`, `benchmarks.py`, `registry.py`, `runner.py`, `scoring.py`) plus package-level evaluation normalization providing:

- `EvaluationRegistry` — in-memory record list with `append, latest, best_by(objective, direction)`.
- `evaluate_configuration(config, baseline_kpis, duration_ticks=10, execution_profile=DEFAULT_EXECUTION_PROFILE, metadata=None, package_scoped_runtime=False, compiled_custom_components=None)` — builds `SimulationRequest`, runs `orchestrator.run_simulation`, merges scoring into the result.
- `score_against_baseline(dt_kpis, baseline)` — returns `{blocksim_fit_error, fit_error_abs_sum, fit_error_rel_mean, fit_error_metrics_compared}`.
- `benchmark_record(...)` — canonical benchmark-run dataclass.

### 7.12 `experiment_runner/` — programmatic API

Two request-native programmatic surfaces live here; neither owns CLI parsing:

- `run_build_pipeline(request_inputs, *, max_iterations=1, seed=0, redesign_context=None, worker_runtime=None, verifier_runtime=None) -> BuildPipelineResult` — notebook/script convenience API for a complete request-native build.
- `run_request_native_methodology_iteration(RequestNativeMethodologyInputs(...)) -> RequestNativeMethodologyResult` — compatibility adapter for older paper wrappers. It now delegates through `run_methodology_runtime(...)` with one Algorithm-2 iteration, so it is no longer a separate Stage 1 → Stage 2 methodology lane.

The important architectural distinction is: experiments can define different `R`, `E`, `J_R`, constraints, and runtime controls, but they should not each reimplement a divergent Stage 1 package-authoring → Stage 2 optimization shell.

---

## 8. Runtime tick engine and NSGA-II optimizer

### 8.1 Runtime engine lifecycle

```
SimulationRequest
  → _merged_contract_config (merge compiled custom-component metadata)
  → canonicalize_contract_config (aliased → canonical keys)
  → _resolve_runtime_execution
       ├─ registry-backed path: build_timeline(..., include_custom=True) + get_node_handlers(include_custom=True)
       └─ package-scoped path: load compiled component specs, build base timeline with include_custom=False, then apply build_runtime_overlay(...) for overlay/replace handlers
  → _initial_runtime_state (seed from node contracts)
  → OrchestratorState(tick=0, max_ticks, config, metadata, runtime=_initial_runtime_state(...) (pre-seeded from node contracts), block_history=[], ...)
  → TICK LOOP:
       while not simulation_completed and not simulation_failed:
           state.tick += 1
           for node_name in timeline:
               handler(state, rng=rng, profile=profile) → mutates state, returns state
           if state.tick >= state.max_ticks: simulation_completed = True
  → compute_dt_kpis(block_history, backend_metrics, block_schema_id)
  → SimulationResult(success, dt_kpis, episode_kpis, dt_block_history, final_telemetry, execution_profile, error)
```

### 8.2 Handler catalog — 19 registered handler types (canonical order); per-run timeline is a subset

`DEFAULT_RUNTIME_NODE_ORDER` from `component_bindings.py:21-41`:

| # | Handler | State mutations (summary) |
|---|---|---|
| 1 | `network` | latency, partition, stability |
| 2 | `oracles` | price feeds, freshness |
| 3 | `market_participants` | transaction demand / agent-count state |
| 4 | `mempool` | tx queue, eviction |
| 5 | `mev_pbs` | builder bids, proposer payoff |
| 6 | `consensus` | consensus permission/finality flags |
| 7 | `staking` | validator set, rewards, slashing |
| 8 | `mining` | PoW blocks, difficulty, uncles |
| 9 | `execution` | block production, gas, fee accrual, execution safety events |
| 10 | `programs` | contract state |
| 11 | `protocols` | pool TVL, LP fees, swaps |
| 12 | `ibc` | packets, acks |
| 13 | `l2` | sequencing, proofs |
| 14 | `governance` | proposals, votes |
| 15 | `state_commit` | merkle root |
| 16 | `da_bridges` | blob posting |
| 17 | `telemetry` | per-tick snapshot (**always on**) |
| 18 | `invariants` | safety violations (**always on**) |
| 19 | `decide` | terminal condition (**always on**) |

`_ALWAYS_ON_NODES = {"telemetry", "invariants", "decide"}` — these three always run even if no component enables them.

Handler signatures are not source-identical, but the engine invocation is uniform: each handler is called as `handler(state, rng=rng, profile=profile)`. Builtin handlers that do not consume those values accept them through `**_`. The stricter kw-only form (`def run(state, *, rng=None, profile=None, **_) -> OrchestratorState`) is enforced for **custom components** by `runtime/custom_components/validator.py`.

### 8.3 `OrchestratorState` (`runtime/engine/state.py`)

| Field | Mutated by |
|---|---|
| `tick` | engine (pre-handler) |
| `max_ticks` | init only |
| `seed` | init only |
| `profile_name`, `profile_metadata` | init |
| `config` (canonicalized) | init |
| `metadata` | init (reference_family, resolved_skill_set, ...) |
| `runtime` (transient dict) | many stateful handlers and custom components; not every builtin handler writes it |
| `block_history` | **`execution`** (primary appender, `execution.py:261`); `state_commit` finalizes state-root metadata |
| `tick_telemetry` | `telemetry` |
| `policy_events` | applicable handlers |
| `safety_events` | **`execution`** (safety-veto block, `execution.py:192-198`); `invariants` records `invariant_violations` separately |
| `invariant_violations` | `invariants` |
| `backend_name` | init (hardcoded `"core"`) |
| `backend_metrics` | engine post-loop |
| `simulation_completed / simulation_failed / failure_reason` | `decide`, engine, plus `invariants` via `state.mark_failed(reason)` (state.py:36-39) |

### 8.4 Configuration canonicalization (`runtime/configuration.py`)

`canonicalize_contract_config(config)` maps aliased keys → canonical keys before the tick loop. **Eleven** canonicals are populated (not overwriting any key already present in `config`):

| Canonical | Aliases (in order checked) | Coercion |
|---|---|---|
| `block_interval_sec` | `consensus.interval_sec`, `consensus.slot_duration_sec`, `interval_sec`, `slot_duration_sec` | `float()` |
| `network_latency_ms` | `network.latency_ms`, `latency_ms` | `float()` |
| `pow_hash_rate` | `mining.hash_rate`, `hash_rate` | `float()` |
| `pow_difficulty` | `mining.difficulty`, `consensus.difficulty`, `difficulty` | `float()` |
| `block_size_bytes` | `block_size_mb` × 1024² | `max(1, int(round(...)))` |
| `bytes_per_tx` | `tx_model.size_mb`, `size_mb` × 1024² | `max(1, int(round(...)))` |
| `gas_per_tx` | `tx_model.gas_per_tx`, `gas_per_tx`, `gas_used_per_tx` | `max(1, int(round(...)))` |
| `fee_per_tx` | `tx_model.fee_per_tx`, `tx_model.gas_price`, `fee_per_tx`, `gas_price` | `float()` |
| `base_tx_per_tick` | `tx_model.rate`, `rate`, `tx_rate`, `transactions_per_second` | derived: `max(1, int(round(tx_rate × max(0.1, block_interval_sec or 12.0))))` |
| `consensus_technique` | `consensus.technique`, `technique` | string |
| `block_gas_limit` | `gas_limit`, `execution.block_gas_limit`, `block_gas_limit` | `max(1, int(round(...)))` |

Does not overwrite canonicals already present. Searches aliased dotted paths via `_get_path()` and coerces via `_to_float()` (bools → 1.0/0.0) / `_first_string()`.

### 8.5 Custom-component runtime pipeline (`runtime/custom_components/`)

1. `validate_component_handler_code(source)` → `ComponentValidationOutcome(report, handler)` where `report` is a `ComponentValidationReport(valid, errors: List[str], warnings: List[str])` (AST + restricted builtins + contract validation + dry-run with `_TrackingRuntimeDict`). Note: the report uses `errors`/`warnings` fields, not `violations`.
2. `materialize_custom_component_spec(...)` → `CustomComponentSpec(name, handler, runtime_prefix="custom_", insert_after, component_spec, validation_report, verifier_verdict)`.
3. `register_custom_component(spec)` — requires `validation_report.valid == True` **and** `verifier_verdict.verdict == "PASS"`; thread-safe; idempotent (overwrite flag).
4. `extend_timeline_with_custom_components()` — inserts spec name after `insert_after` anchor.
5. `resolve_node_handlers_from_specs()` — handler dict with custom handlers overlaid or replacing base handlers.

**Sandboxing model: in-process, not subprocess.** Validator comment (line 1-7): "hardened research/runtime validation boundary, not a hardened adversarial sandbox." The kernel-owned safety invariants (fidelity gate) remain the primary safety boundary.

### 8.6 Execution profiles

Execution profiles are **behavior-flag dataclasses**, not pluggable backend adapters: the engine reports a single core backend identifier (`backend_name="core"`) and the profile flips runtime behavior flags consumed by built-in handlers.

- `DeterministicOptProfile`: `enable_llm_nodes=False, enable_safety_veto=False, enable_policy_mutation=False, fixed_seed_required=True, stochasticity=0.0`.
- `ProductionRealisticProfile`: `enable_llm_nodes=True, enable_safety_veto=True, enable_policy_mutation=True, fixed_seed_required=False, stochasticity=0.2`.

Handlers primarily branch on `_profile_flag(profile, flag_name)` and may also consume concrete profile fields such as `fixed_seed_required` and `stochasticity`.

### 8.7 Mixed-variable NSGA-II

Entry point: `run_mixed_nsga2(skeleton_contract, baseline_kpis=..., requirements=..., seed=...)`. Two return shapes: the main dict form returns `{best_candidate, pareto_frontier, all_candidates, total_evaluations, summary}`; the sequence-input **fast path** returns only `{best_candidate, pareto_frontier}`. Corresponds to **Algorithm 1** ("Lower-Level Solver: NSGA-II for Fixed Architecture") in [`METHODOLOGY.md`](./METHODOLOGY.md) §2.2; see §16 below for the full crosswalk.

**Default parameters** (verified in `mixed_nsga2.py`):
- `population_size = 12`
- `max_generations = 3` via the `ga_generations` fallback
- `sbx_eta = 20.0`
- `crossover_probability = 0.9`
- `mutation_probability`, `categorical_mutation_probability`: from requirements, else polynomial mutation defaults

**Stopping criteria.** The lower-level solver uses standard NSGA-II-style budget/convergence termination, not an absolute target-objective threshold:
- Hard generation budget: `max_generations` (or `optimizer_generations` / `ga_generations` fallback).
- Optional hard evaluation budget: `optimizer_max_evaluations`, `max_evaluations`, `n_max_evals`, or `n_max_eval`.
- Optional convergence/plateau stop: `optimizer_convergence_patience` generations without improvement of the primary progress metric, with `optimizer_min_delta` as the improvement tolerance.
- `fit_error_threshold`, `primary_progress_threshold`, and similarly named acceptance thresholds are **not** optimizer termination criteria. They belong to scoring/acceptance or redesign policy, while NSGA-II continues until its budget or convergence stop fires.

The returned `summary` includes termination evidence: `stop_reason`, `generations_completed`, `evaluations_used`, `evaluation_budget`, and per-architecture `architecture_stop_summaries`. `builder.stage2.orchestrator.summarize_design_loop(...)` exposes the best iteration's `optimizer_summary` so Stage-2 artifacts can explain whether the inner loop stopped by generation budget, evaluation budget, plateau, or the single-evaluation path.

**Per-architecture-candidate flow:**
1. Parse LLM architecture candidates (up to `max_architecture_candidates`, default 16) — each is a patch-like architecture-candidate payload supplied through requirements or skeleton metadata.
2. For each architecture candidate:
   - Init population: **row 0 is seeded specially** from the base configuration (`_categorical_indices_from_config` in `_genome.py:110-120`, categorical seeding in `mixed_nsga2.py:356-379`, and `_latin_hypercube_population` midpoint in `mixed_nsga2.py:464-475`); rows 1..N-1 are Latin-Hypercube samples on continuous + uniform sampling on categorical indices.
   - For each generation:
     - **Operators:** `_sbx_crossover` (SBX η=20 on continuous), `_polynomial_mutation`, `_uniform_categorical_crossover`, `_categorical_mutation`. Binary tournament selection (`_crowded_tournament`).
     - **Evaluation:** `_evaluate_genomes` — sequential by default, with an opt-in real-process `parallel_genomes` path via `ProcessPoolExecutor` when the requirement is set; each genome → `_config_from_mixed_genome` → `_evaluate_candidate` → `evaluate_configuration` → full simulation → `score_against_baseline`. Each candidate yields both the objective vector **J** and the constraint-violation vector **v**.
     - **Selection via Deb (2002) constraint-domination:** `_fast_non_dominated_sort` (O(N²)) + `_assign_crowding_distance` + `_environmental_selection` keeping top `population_size` by front rank then crowding. Constraint-dominance rule (Deb 2002): `θ_a` constraint-dominates `θ_b` iff (1) `θ_a` feasible and `θ_b` infeasible, or (2) both infeasible and `θ_a` has smaller aggregate violation, or (3) both feasible and `θ_a` Pareto-dominates `θ_b` in **J**.
3. `select_pareto_front(all_candidates, directions, max_size=20)` — feasibility-first, dominance check, return non-dominated.
4. Return `best_candidate = pareto_frontier[0]`, plus frontier, full history, summary.

**Discrete handling.** `DiscreteChoice(component, parameter, options)` stored in `_types.py` (new module; was previously inline in `mixed_nsga2`). Represented in genome as indices `[0, len(options))`; mutation is a random flip; crossover is uniform-swap.

**Performance envelope.** Dominant cost is simulation execution, not NSGA-II bookkeeping:

```
total ≈ architecture_candidates × ga_generations × population_size × max_ticks × avg_handler_ms × num_handlers
     = 16 × 3 × 12 × 100 × 5ms × 10 ≈ ~290 s
```

`_evaluate_genomes` is sequential by default but now supports a real-process `parallel_genomes` path with deterministic order-preservation tests. The remaining large performance cost is simulation execution and outer candidate/app-server concurrency.

---

## 9. App bundle: canonical delivery and packaged mirror

### 9.1 Two-tier resolution

Two-tier fallback with a final safety path (`_paths.app_bundle_root`):

1. **Tier 1 — repo mode.** `<repo_root>/app_bundle/` (canonical, hand-authored, committed).
2. **Tier 2 — packaged mode.** `src/dt_builder_backend/_bundled_app_bundle/` (committed mirror shipped in the wheel).
3. **Tier 3 — predictable fallback.** If neither exists, returns `<repo_root>/app_bundle/` anyway; downstream fails but the error is locatable.

`app_bundle_layout(__file__)` returns `{root, skills, settings, policies, manifests, seeds, codex}` — each an absolute `Path`. `find_repo_root(start)` walks ancestors for `pyproject.toml`; `bundled_app_bundle_root()` returns `Path(__file__).resolve().parent / "_bundled_app_bundle"` when present, else `None`.

**Which tier activates where:**

| Scenario | Tier chosen |
|---|---|
| In-repo `python run_builder.py ...` | Tier 1 |
| `pip install dt-builder-research` + `dt-builder-research build ...` | Tier 2 |
| Isolated Codex worker subprocess | Tier 2 (no repo-root access) |
| CI `repo-hygiene.yml` | Tier 1 for runtime, Tier 2 via `--check` compare |
| `tests/test_packaged_install.py` (wheel smoke) | Tier 2 |

### 9.2 `scripts/sync_app_bundle.py` — sync + drift check

**Comparison:** `compare_bundle_roots(repo_root, bundled_root)` computes SHA-256 per file, skipping `.DS_Store`, `*.pyc`, and anything under `__pycache__/` (from `_paths._BUNDLE_IGNORE_NAMES / SUFFIXES / PARTS`). Returns `{in_sync, missing_in_bundled, extra_in_bundled, different_files}`.

**Modes:**

- `--check` — verify only. Exit 0 if in sync, 1 if drift. CI uses this.
- `--sync` (default) — copy missing/different files, delete extras, `_prune_empty_directories`, re-verify.

**CI consumption** (`.github/workflows/repo-hygiene.yml`): `python scripts/sync_app_bundle.py --check`. Failure fails the workflow. Fix is `python scripts/sync_app_bundle.py` locally.

### 9.3 Codex agents (15 TOMLs in `app_bundle/codex/agents/`)

All fifteen share `model = gpt-5.4` and inherit tool access from the parent Codex session (no per-agent allowlist). Thirteen agents keep `model_reasoning_effort = xhigh`; the bounded Phase 3 committee agents (`architecture_critic`, `redesign_diagnostician`) use `medium` because they are advisory/shadow-only same-thread turns rather than autonomous write-owning workers.

| Agent | Role | Inputs | Output |
|---|---|---|---|
| `request_planner` | Stage-1 plan synthesis | request text, chain candidates, capability keywords | build plan with family, components, evaluation framing |
| `component_author` | Component payload authoring/refinement | compiler-owned component contract, schema, telemetry requirements | JSON component payload respecting contract invariants |
| `evaluation_reviewer` | Pre-Stage-2 evaluation sanity check | proposed objectives, KPI surface, acceptance rules, evidence | advisory review; final contract artifacts |
| `redesign_reviewer` | Stage-2 redesign guidance | optimization feedback, redesign intent, package revision contract | bounded revision proposals within the gap contract |
| `architecture_critic` | Pre-compile advisory committee pass | current request pack, normalized `SkeletonDraft`, bounded methodology/exemplar context | `committee/architecture_critic.json` advisory accept/revise artifact |
| `redesign_diagnostician` | Post-Stage-2 shadow redesign diagnosis | Stage-2 summary, legacy-trigger parity context, redesign diagnostic playbook | `committee/redesign_diagnostician.json` advisory/shadow diagnosis |
| `parameter_surface_designer` | Phase 6 parameter-surface design | user/evidence goals, registry surface, component contracts | schema-bound parameter-intent artifact |
| `component_contract_author` | Phase 6 component-contract authoring | bounded component intent, state reads/writes, telemetry/parameters | component authoring contract consumed before code generation |
| `guardrail_formulator` | Phase 6 guardrail formulation | objective/constraint goals, runtime limits | guardrail artifact for scoring/validation |
| `scoring_plan_reviewer` | Phase 6 scoring review | `J_fit/J_stab/J_cost`, constraints, evidence | scoring-plan review artifact |
| `mev_policy_architect` | Phase 6 MEV/PBS policy architecture | 2.2a validator-side policy request, bundle conflict evidence | MEV/PBS policy architecture artifact |
| `congestion_regime_architect` | Congestion/scaling architecture | peak-load fixture evidence, queue/backpressure goals | `CongestionRegimeArchitecture` artifact |
| `sender_inclusion_policy_architect` | Phase 8 sender-inclusion-policy architecture | inclusion fixture evidence, fee/replacement/horizon goals | `InclusionPolicyArchitecture` artifact |
| `adversarial_scenario_architect` | Phase 9 adversarial joint-system scenario authoring | environment evidence, attack goals, detection oracle context | `AdversarialScenarioArchitecture` artifact |
| `detection_oracle_reviewer` | Phase 9 detection-oracle review | adversarial fingerprint signals, oracle pure-function contracts | detection-oracle review artifact |

### 9.4 Four config authorities (with intentional drift)

| Authority | File | Consumed by | Model / effort / sandbox |
|---|---|---|---|
| **Shipped project config** | `app_bundle/codex/config.toml` | Bundle delivery, standard tooling, some isolated Codex runtimes, app-server minimum-version preflight | `gpt-5.4` / `xhigh` / — / `required_min_version=0.47.0` |
| **CLI Codex settings** | `app_bundle/settings/codex.json` | `interfaces/worker_settings.py:DEFAULT_CODEX_CLI_SETTINGS` → `_LocalCodexWorker` | inherited / `xhigh` / `read-only` / approval=never |
| **CLI Claude settings** | `app_bundle/settings/claude.json` | `DEFAULT_CLAUDE_CLI_SETTINGS` | inherited / `xhigh` / — (permission_mode=acceptEdits, output_format=json) |
| **App-server generated config** | `src/dt_builder_research/app_server.py` (runtime-written) | **Research-builder path only** (authoritative for turn behavior here) | `gpt-5.4` / `medium` / `workspace-write` sandbox policy sent per turn + minimal isolated config (`project_doc_max_bytes=0`, `web_search=disabled`, `features.apps=false`, `features.multi_agent=false`, `features.codex_hooks=false`) |

**Drift is still intentional but narrower than before.** The research-builder app-server still generates its own isolated `CODEX_HOME` `config.toml` at runtime, so editing the shipped config does **not** directly change per-turn model/sandbox behavior. However, the shipped config now contributes `required_min_version`, which is checked during startup preflight before the subprocess launches.

### 9.5 Worker policy (advisory, not enforced)

`app_bundle/policies/worker_policy.md` encodes 4 rules, parsed by no Python code:

1. Workers may use `app_bundle/skills` as reference only (not executable authority).
2. Canonical execution logic stays in `src/dt_builder_backend/`.
3. Generated code must pass engine-side validation before registration.
4. Production runs must not depend on workspace-local `.deepagents/` or `AGENTS.md`.

Rule 3 has practical code-level gates (there is **no** `engine.validate()` call in the build pipeline — that phrasing was inaccurate): compile-time contract validation in `packages/compiler.py` (fidelity-gate check + `_validate_compiled_component_contract`) and custom-component validation in `packages/components.py` (`validate_component_handler_code`). The other three rules rely on model conformance.

### 9.6 Bundle manifest

`app_bundle/manifests/bundle_manifest.json` — **79** file entries in `bundle_checksums` (top-level keys: `bundle_paths`, `bundle_checksums`), all SHA-256. The checked-in set now includes the bounded Phase 3/6 assets plus the congestion/scaling bundle assets (`architecture_critic.toml`, `redesign_diagnostician.toml`, Phase 6 specialist agent TOMLs, `evaluation-three-axis.json`, `evaluation-mev-pbs-12s.json`, `redesign-diagnostic-playbook/SKILL.md`, `mev-policy-twin/SKILL.md`, `congestion-regime-modeling/SKILL.md`, `capability-congestion.json`, `evaluation-congestion-breakdown.json`, `congestion_regime_architect.toml`) in addition to the pre-existing codex agent TOMLs, `config.toml`, seed JSONs, SKILL.md files, settings JSONs, policy markdown, audit markdown, and auxiliary files under `skills/planning-with-files/` (scripts, templates, references).

### 9.7 Seeds catalog (22 entries)

Scored per §4.3 (priority + 100-pos family match + 10-per-token).

| Name | Kind | Priority | Match tokens | Recommended skills |
|---|---|---|---|---|
| `family-bitcoin` | family | 10 | bitcoin, utxo, pow, mining | `reference-family-bitcoin` |
| `family-evm-pos` | family | 10 | ethereum, evm, pos, proof, stake | `reference-family-evm-pos` |
| `family-bitcoin-reference` | family | 8 | bitcoin, reference | `reference-family-bitcoin` |
| `family-evm-pow` | family | 8 | ethereum, evm, pow, proof, work | `reference-family-evm-pow` |
| `family-solana` | family | 8 | solana, program, parallel | `reference-family-solana`, `capability-program-runtime` |
| `family-tendermint` | family | 8 | tendermint, cosmos, ibc, governance | `reference-family-tendermint`, `capability-ibc-messaging`, `capability-governance` |
| `capability-mev-pbs` | capability | 7 | mev, pbs, builder, proposer | `capability-mev-pbs`, `blockchain-mev-pbs`, `mev-policy-twin` |
| `capability-governance` | capability | 6 | governance, voting, proposal, dao | `capability-governance` |
| `capability-ibc-messaging` | capability | 6 | ibc, interchain, cross-chain, cosmos | `capability-ibc-messaging` |
| `capability-rollup-l2` | capability | 6 | rollup, layer, l2, sequencer | `capability-rollup-l2` |
| `evaluation-calibration` | evaluation | 9 | calibration, fit, error, trace, kpi | `evaluation-normalization` |
| `evaluation-stability-cost` | evaluation | 5 | stability, robust, cost | `evaluation-normalization` |
| **`evaluation-three-axis`** (**NEW**) | evaluation | 7 | three axis, stability, cost, fit | `evaluation-normalization` |
| **`evaluation-mev-pbs-12s`** (**NEW**) | evaluation | 8 | mev, pbs, bundle, validator, 12s, 12-second | `mev-policy-twin`, `blockchain-mev-pbs`, `blockchain-mempool-modeling` |
| **`capability-congestion`** (**NEW**) | capability | 4 | congestion, breakdown, backpressure | `congestion-regime-modeling`, `blockchain-mempool-modeling`, `evaluation-normalization` |
| **`evaluation-congestion-breakdown`** (**NEW**) | evaluation | 9 | congestion, breakdown, latency, queue, backpressure | `congestion-regime-modeling`, `blockchain-mempool-modeling`, `evaluation-normalization` |
| **`evaluation-part1-evm-pow-calibration`** (**NEW**) | evaluation | 0 | BlockSim / EVM-PoW / mempool calibration keywords | `part1-evm-pow-calibration`, `blockchain-mempool-modeling`, `evaluation-normalization`, `reference-family-evm-pow` |
| **`capability-inclusion-policy`** (Phase 8) | capability | 6 | inclusion, sender, fee, replacement, resubmission | `inclusion-policy-twin`, `blockchain-mempool-modeling`, `evaluation-normalization` |
| **`evaluation-inclusion-policy`** (Phase 8) | evaluation | 9 | inclusion, sender, fee, replacement, horizon | `inclusion-policy-twin`, `blockchain-mempool-modeling`, `evaluation-normalization` |
| **`capability-adversarial-injection`** (Phase 9) | capability | 6 | adversarial, attack, injection, adversary, concealment | `adversarial-mempool-modeling`, `blockchain-mempool-modeling`, `evaluation-normalization` |
| **`evaluation-adversarial-fingerprint`** (Phase 9) | evaluation | 8 | adversarial, attack, disruption, concealment, detection | `adversarial-mempool-modeling`, `blockchain-mempool-modeling`, `evaluation-normalization` |
| **`evaluation-mev-pbs-historical`** (Phase 10) | evaluation | 7 | historical, relay, archive, mev-boost, boost | `mev-policy-twin`, `blockchain-mev-pbs`, `blockchain-mempool-modeling` |

**Seed-to-skill coverage gap:** `capability-da-bridge` and `capability-program-runtime` skills exist but have no dedicated capability seed (referenced indirectly through family seeds).

### 9.8 Skills catalog (27 directories)

All 27 `SKILL.md` files now **begin with `---` YAML frontmatter**. The grounded Phase 3 slice added `redesign-diagnostic-playbook`, while the earlier frontmatter gaps on `evaluation-normalization` and `redesign-contract-recipes` remain resolved. Phases 8–9 added `inclusion-policy-twin`, `adversarial-mempool-modeling`, and `fingerprint-oracle-authoring`.

| Skill | Theme | Has seed mirror? |
|---|---|---|
| `reference-family-bitcoin` | Family reference | `family-bitcoin`, `family-bitcoin-reference` |
| `reference-family-evm-pos` | Family reference | `family-evm-pos` |
| `reference-family-evm-pow` | Family reference | `family-evm-pow` |
| `reference-family-solana` | Family reference | `family-solana` |
| `reference-family-tendermint` | Family reference | `family-tendermint` |
| `capability-governance` | Capability | `capability-governance` |
| `capability-ibc-messaging` | Capability | `capability-ibc-messaging` |
| `capability-mev-pbs` | Capability | `capability-mev-pbs` |
| `capability-rollup-l2` | Capability | `capability-rollup-l2` |
| `capability-da-bridge` | Capability | — (in family seeds) |
| `capability-program-runtime` | Capability | — (in `family-solana`) |
| `blockchain-component-catalog` | Domain reference | — |
| `blockchain-mempool-modeling` | Domain reference | — |
| `blockchain-mev-pbs` | Domain reference | `capability-mev-pbs` (indirect) |
| `mev-policy-twin` | Phase 6 MEV/PBS policy-twin guidance | `evaluation-mev-pbs-12s`, `capability-mev-pbs` |
| `congestion-regime-modeling` | Congestion-regime breakdown guidance | `capability-congestion`, `evaluation-congestion-breakdown` |
| `evaluation-normalization` | Evaluation reference | `evaluation-calibration`, `evaluation-stability-cost` |
| `redesign-contract-recipes` | Workflow | — |
| `redesign-diagnostic-playbook` | Workflow (committee shadow guidance) | — |
| `planning-with-files` | Workflow (active hooks) | — |
| `doc` | Document tool | — |
| `pdf` | Document tool | — |
| `spreadsheet` | Document tool | — |
| **`part1-evm-pow-calibration`** (**NEW**) | Family reference | `evaluation-part1-evm-pow-calibration` |
| `inclusion-policy-twin` (Phase 8) | Phase 8 inclusion-policy guidance | `evaluation-inclusion-policy`, `capability-inclusion-policy` |
| `adversarial-mempool-modeling` (Phase 9) | Adversarial joint-system modeling | `capability-adversarial-injection`, `evaluation-adversarial-fingerprint` |
| `fingerprint-oracle-authoring` (Phase 9) | Detection-oracle authoring | — |

### 9.9 `planning-with-files` v2.26.1 — the only skill with executable content

Defines 4 hooks in its `SKILL.md` frontmatter:

| Hook | Trigger | Action |
|---|---|---|
| `UserPromptSubmit` | Session start | Echo `task_plan.md` (head -50) and `progress.md` (tail -20) into context |
| `PreToolUse` | Before Write/Edit/Bash/Read/Glob/Grep | Re-read `task_plan.md` head -30 |
| `PostToolUse` | After Write/Edit | Remind to update `progress.md`; mark phases complete |
| `Stop` | Session end | Run `check-complete.sh` / `check-complete.ps1` |

Ships 5 shell/Python scripts (`init-session.{sh,ps1}`, `check-complete.{sh,ps1}`, `session-catchup.py`), 3 markdown templates (`task_plan.md`, `findings.md`, `progress.md`), and `reference.md` + `examples.md`. Hooks fire on a **narrower tool surface** — `PreToolUse` matches `Write|Edit|Bash|Read|Glob|Grep` and `PostToolUse` matches `Write|Edit` (see the SKILL.md YAML frontmatter `matcher` fields), not every tool call. Content injected via these hooks should stay in `findings.md` for untrusted data (not re-injected as `task_plan.md` is), to avoid prompt-injection amplification.

---

## 10. Test suite

### 10.1 Size and composition

**142 `tests/test_*.py` files, 864 top-level AST test functions** in the current tree. Pytest item count is higher because parametrization expands several suites; `pytest --collect-only -q tests` currently collects 934 items in the local dev environment. The Part 1 calibration simulation suite, request-native behavioral suite, Phase 5 archive/three-axis suite, Phase 6 MEV/PBS/agentic-authoring suite, Phase 7 congestion/scaling suite, Phase 8/9/10 inclusion / adversarial / historical-MEV suites, and the backend methodology-runtime suites were the major additions.

### 10.2 Categories and highlights

| Category | Key files | Characteristics |
|---|---|---|
| Deterministic (AST / bundle / schema) | `test_bundle_assets.py`, `test_bundle_sync.py`, `test_catalog_schema_validator.py`, `test_wheel_contents.py`, `test_repo_hygiene_additional.py`, `test_backend_catalog_registries.py` | No live Codex; enforce bundle integrity, catalog snapshots, wheel contents, narrative anchors |
| Unit | `test_app_server.py`, `test_prompts.py`, `test_optimization_nsga2.py`, `test_custom_components.py`, `test_runtime_custom_components.py`, `test_backend_scoring.py`, `test_component_authoring_contract_*`, etc. | Monkeypatched stubs, in-memory objects, validator/scoring/contract-level checks |
| Integration | `test_pipeline.py`, `test_pipeline_phase*`, `test_backend_cli.py`, `test_backend_packages.py`, `test_request_native_*`, `test_blocksim_*`, `test_part1_*`, `test_mev_pbs_*`, `test_runtime_engine.py`, `test_worker_runtime.py`, etc. | Real filesystem, real catalog/registry/compiler/runtime surfaces |
| E2E / packaging | `test_end_to_end_fixture.py`, `test_packaged_install.py`, `test_dt_engine_entry.py`, `test_backend_optimize_e2e.py`, gated live tests | Wheel build/install, fixture-backed full pipeline, packaged CLI, live-resource opt-in checks |

Largest files by function count in the current tree include `test_pipeline.py` (25), `test_experiment_manifest.py` (25), `test_app_server.py` (20), `test_parameter_admission.py` (18), `test_cli.py` (18), `test_stage2_redesign.py` (16), `test_part2_inclusion_harness.py` (14), `test_methodology_runtime.py` (14), `test_manifest_phase10_schema.py` (14), `test_generate_paper_tables.py` (14), and `test_backend_cli.py` (14).

### 10.3 Support modules

- **`conftest.py` — `make_minimal_skeleton_package()`.** A **plain factory function, not a `@pytest.fixture`.** Constructs a minimal `SkeletonPackage` (`RequestEnvelope`, `EvidencePack`, `ProblemFormulation`, `EvaluationContract`, `DesignBrief`, `RuntimeCapabilityContract`, `ScoringSpec`) for direct import. Used by 20+ tests to avoid live agent calls.
- **`fixture_agent_support.py` — `FixtureAgent`.** Deterministic replay dataclass. `from_path(path)` loads `agent_payloads.json`; `run_structured_turn`/`run_raw_structured_turn` pop stage-specific payloads and return `StructuredTurnResult`. Implements the `list_available_skills`, `close`, `start_thread` interface. Used in place of a live `CodexAppServerAgent`.
- **`packaging_support.py`.** Wheel-build + venv helpers: `build_python_executable` (requires Python ≥3.11), `build_wheel(tmp_path)` (runs `pip wheel . --no-deps`), `extract_wheel`, `file_map(root)` for SHA-256 digests, `create_venv(tmp_path)` (with `--system-site-packages`), `venv_python`/`venv_bin` cross-platform, `install_wheel`, `temp_script`.

### 10.4 Fixtures

| Directory | Content | Used by |
|---|---|---|
| `tests/fixtures/end_to_end_fixture/` | `agent_payloads.json` (≈1.5 KB) — stage-by-stage payloads: `request_pack`, `skeleton_draft` | `test_end_to_end_fixture.py` |
| `tests/fixtures/packaged_build_smoke/` | `agent_payloads.json` — minimal payloads for wheel smoke | `test_packaged_install.py` |
| `tests/fixtures/invalid_pdf/` | `sample_review_attachment.not_pdf.txt` — ASCII text masquerading as PDF | `test_repo_hygiene_additional.py` |

### 10.5 AST-based structural tests

Several tests parse source files and assert on AST structure to prevent regression of extracted helpers:

| Test file | Invariant asserted |
|---|---|
| `test_pipeline.py` | `run_build` defined exactly once in `pipeline.py`; `_normalize_request_pack`, `_normalize_skeleton_draft`, `_compile_package_from_skeleton_draft`, `_design_brief_from_skeleton_draft`, `_candidate_skills_v2`, `_select_best_candidate` are **not** defined in `pipeline.py` (must live in the extracted submodules) |
| `test_backend_cli.py` | Command modules share helpers from `_command_common`: `_fit_report_for_package`, `_custom_component_summary`, `_runtime_summary` |
| `test_backend_packages.py` | Package `compiler`, `components`, `evaluation`, `pipeline`, `runtime_capabilities` import extracted helpers from their submodule sources |
| `test_optimization_nsga2.py` | NSGA-II module imports `_set_path, _sbx_crossover, _fast_non_dominated_sort, _simulation_lane, _duration_ticks, _polynomial_mutation, _categorical_indices_from_config, _config_from_mixed_genome, _bounds_from_mapping, _base_configuration, _apply_discrete_choice, _apply_parameter, _get_path, _vector_from_config` from submodules; none are defined in `mixed_nsga2.py` itself |

### 10.6 Live-Codex gates

Live-resource tests are explicit opt-in. Without the relevant env vars, live
tests skip and deterministic tests remain the default evidence path.

| Live surface | Required gates | Covered path |
|---|---|---|
| Stage-2 redesign | `DT_RUN_LIVE_REDESIGN_TESTS=1` | primary live redesign case |
| Phase 6 MEV/PBS | `DT_ENGINE_RUN_REAL_LLM_TESTS=1`, `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`, `DT_ENGINE_RUN_PHASE6_MEV_LIVE_TESTS=1` | MEV/PBS architecture, parameter admission, component compilation, and short Stage-2 smoke through the Codex worker runtime |
| Phase 7 congestion/scaling | `DT_ENGINE_RUN_REAL_LLM_TESTS=1`, `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`, `DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS=1` | congestion-regime architecture and parameter-admission smoke through the Codex worker runtime |
| Phase 8 inclusion policy | `DT_ENGINE_RUN_REAL_LLM_TESTS=1`, `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`, `DT_ENGINE_RUN_PHASE8_LIVE_TESTS=1` | inclusion-policy architecture and parameter-admission smoke through the Codex worker runtime |
| Phase 9 adversarial joint-system | `DT_ENGINE_RUN_REAL_LLM_TESTS=1`, `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`, `DT_ENGINE_RUN_PHASE9_LIVE_TESTS=1` | adversarial architecture and parameter-admission smoke through the Codex worker runtime |
| App-server builder path | `DT_ENGINE_RUN_REAL_LLM_TESTS=1`, `DT_ENGINE_RUN_APP_SERVER_LIVE_TESTS=1` | real `codex app-server` structured-turn smoke plus a minimal full `run_build(...)` flow that authors request + skeleton drafts and reaches compiled-package artifacts |
| Historical Phase 10 MEV-Boost input | `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` plus `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH=<archive>` | optional local historical archive comparison; skips when no archive path is configured |

Default CI includes a `verify-py311-live-codex-contract` job. That job always
runs the non-live gate-contract checks for the live-test files. It runs the
credential-bearing live Codex smoke subset only when the CI environment has both
a `codex` CLI and Codex credentials (`CODEX_API_KEY`,
`DT_ENGINE_CODEX_API_KEY`, or a ChatGPT auth artifact). This keeps public CI
safe while preventing the live-test surface from drifting outside CI coverage.

### 10.7 Pytest configuration

- `pyproject.toml` now has `[tool.pytest.ini_options]` with registered Phase 1 markers.
- No `pytest.ini`, `pytest.cfg`, `tox.ini`, or `.coveragerc`.
- No `[tool.coverage.*]` section in `pyproject.toml`, but CI **does** run coverage on the default Python 3.11 lane (`coverage run` → `coverage report` / `coverage html` / `coverage xml`, see `.github/workflows/repo-hygiene.yml`); coverage thresholds are not enforced.
- Four pytest markers are now registered (`asset_exec`, `phase1_telemetry_flag_on`, `phase1_parallel_genomes`, `dt_live_concurrency`), and CI runs `pytest --strict-markers`.
- Runs with pytest defaults; collection is by convention (`tests/test_*.py`).

### 10.8 CI-selected slice

`.github/workflows/repo-hygiene.yml` runs one default Python 3.11 coverage slice, one Python 3.12 default slice, one live-Codex contract/smoke lane, and three opt-in Python 3.11 marker lanes.

**Default Python 3.11 strict-marker regression slice (14 files, 134 collected tests in the current tree):**
```
pytest --strict-markers -q \
  tests/test_wheel_contents.py \
  tests/test_packaged_install.py \
  tests/test_dt_engine_entry.py \
  tests/test_bundle_assets.py \
  tests/test_end_to_end_fixture.py \
  tests/test_repo_hygiene_additional.py \
  tests/test_pipeline.py \
  tests/test_app_server.py \
  tests/test_backend_packages.py \
  tests/test_backend_cli.py \
  tests/test_backend_optimize_e2e.py \
  tests/test_backend_catalog_registries.py \
  tests/test_telemetry.py \
  tests/test_legacy_lane_parity.py
```

The Python 3.12 default lane runs a similar strict-marker slice without coverage/artifact upload. The live-Codex contract lane first proves default CI does not run credential-bearing live tests, then runs the live smoke subset only when credentials and a Codex CLI are present. Additional Python 3.11 lanes isolate telemetry-flag, parallel-genome, and live-gated concurrency markers.

**CI coverage scope.** The default 3.11 slice currently covers 14 of 142 `tests/test_*.py` files (≈10%) and 134 collected pytest items, against a full-suite collect of 934 items in the current local test environment. That is enough for packaging/bundle/core regression smoke, not whole-repo proof; many deterministic suites remain local-only unless explicitly run.

### 10.9 Design invariants encoded in tests (top-of-mind)

| Invariant | Test |
|---|---|
| `run_build` has a single active definition in `pipeline.py` | `test_pipeline.py` |
| Extracted helper bodies are *not* in `pipeline.py` (refactor is real) | `test_pipeline.py` |
| Run-ID hashes attachment *content*, not paths (determinism under moves) | `test_pipeline.py` |
| Bundle manifest checksums match canonical files | `test_bundle_assets.py` |
| Planning-with-files executable bundle scripts smoke across Python/PowerShell/bash and hook frontmatter is structurally valid | `test_bundle_assets.py` |
| Installed packaging exposes `dt-engine` and the repo-local `.pre-commit-config.yaml` | `test_dt_engine_entry.py` |
| Compile cache stays deterministic, default-off, and reporting-backed | `test_compiler_cache.py` |
| Warm-start stays deterministic, default-off, and reporting-backed | `test_optimization_warmstart.py` |
| Legacy-lane retirement is only partial: migrated callers are clean while remaining blockers stay inventory-backed | `test_legacy_lane_parity.py`, `test_no_legacy_lanes.py` |
| `compile_skeleton_package` builds `runtime_requirements` including schema + family metadata | `test_backend_packages.py` |
| Fixture-backed build produces stable manifests + deliverables | `test_end_to_end_fixture.py` |
| Design brief preserves dynamic scoring surface through normalization | `test_pipeline.py` |
| Normalized request pack reconciles attachment inventory to actual files | `test_pipeline.py` |
| Wheel contains the complete relevant `_bundled_app_bundle` file map, excluding ignored cache/bytecode files | `test_wheel_contents.py` |
| Live Codex tests are explicitly gated | `test_stage2_redesign.py` |
| Package pipeline collects highest revision of revisions produced per loop iter | `test_backend_packages.py` |
| `sync_app_bundle.py` fails on content change (digest-based) | `test_bundle_sync.py` |
| AppServer isolates `CODEX_HOME` and seeds auth; `web_search`/`multi_agent`/`apps` all disabled | `test_app_server.py` |

---

## 11. Engine CLI, experiments, scripts, and CI

### 11.1 `dt-engine` CLI (`src/dt_builder_backend/app/`)

Entry module `app/cli.py` (42 lines). Five subcommands, each a `<name>.py` module under `app/commands/`:

| Subcommand | Parser builder | Run target | Helper modules imported |
|---|---|---|---|
| `build` | `build_build_parser` | `commands/build.py:run` | `_command_common`, `_request_inputs`, `_worker_audit`, `_worker_runtime`, `_stage1_io`, `_stage1_output` |
| `skeleton` | `build_skeleton_parser` | `commands/skeleton.py:run` | `_command_common`, `_request_inputs`, `_worker_runtime`, `_worker_audit` |
| `optimize` | `build_optimize_parser` | `commands/optimize.py:run` | `_command_common`, `_stage1_io` |
| `preflight` | `build_preflight_parser` | `commands/preflight.py:run` | `_command_common` |
| `validate` | `build_validate_parser` | `commands/validate.py:run` | `_command_common` |

**Worker runtime (`commands/_worker_runtime.py`, 704 lines).** Three classes: `WorkerRuntime` (resolved client + bundle paths + manifest + runtime root), `_LocalCodexWorkerConfig` (captures model, reasoning effort, sandbox, settings), and `_LocalCodexWorker` (the concrete `WorkerClient` that shells to `codex`). `create_worker_runtime(...)` resolves auth artifacts from `~/.codex/`, seeds them into an isolated runtime root, instantiates the concrete worker, returns a bound `WorkerRuntime`.

**Entry-point status.** `pyproject.toml` now registers both `dt-builder-research` and `dt-engine` under `[project.scripts]`. Installed wheels expose `dt-engine --help`, while `python -m dt_builder_backend.app.cli` remains the equivalent module-form entrypoint.

### 11.2 Experiments (`experiments/packs/`)

`phase_e/` holds three scenario JSONs — **scenarios 1, 5, 6 only; 2, 3, 4 are absent**:

- `scenario_1_execution_replacement.json` — request text + `component_intents` array. Schema: `{request_text, component_intents: [{name, description, mode, replaces, insert_after}]}`.
- `scenario_5_custom_scoring.json` — exists (content not dumped here).
- `scenario_6_novel_chain.json` — exists.

`request_native_blocksim_components/`:

- `manifest.json` — `{request: str, attachments: [str]}`.
- `benchmark_guidance.json` — `{artifact_kind: "benchmark_guidance", reference_family: "evm_pow", intent, package_first_targets, enabled_modules, canonical_parameter_bounds: {key: [min, max], ...}, canonical_discrete_choices: [{component, parameter, options}], suggested_objectives: [{name, direction, weight}], suggested_scoring_intent: {...}, notes: [...]}`. Consumed by `packages/live_quality_benchmarks.py`.

Paper-experiment collateral under `paper_experiments/` is no longer architecture-irrelevant: `experiments_scope.md`, `experiments_bilevel_transformation.md`, the deterministic MEV/PBS 2.2a harness, and Phase 6 live/deterministic artifacts are the paper-facing evidence layer that constrains §16.6 below.


### 11.3 CI workflow (`.github/workflows/repo-hygiene.yml`)

Triggers: `pull_request` (all) + `push` to `main`/`master`. Jobs run on `ubuntu-latest` across two default Python lanes (`verify-py311-default`, `verify-py312-default`), one live-Codex contract/smoke lane (`verify-py311-live-codex-contract`), plus three Python 3.11 opt-in lanes (`verify-py311-telemetry-flag-on`, `verify-py311-nsga2-flag-on`, `verify-py311-8b-live-gated`).

The default 3.11 lane currently runs, in order:

1. `actions/checkout@v4`
2. `actions/setup-python@v5` for Python 3.11
3. `pip install -e '.[dev]' coverage`
4. bounded `ruff check` / `black --check` over `.github/phase1-lint-files.txt`
5. inline narrative-lint assertions over `README.md`, `architecture.md`, `CONTRIBUTING.md`, and the bundle-manifest notes
6. repo-local entrypoint smoke (`python run_builder.py --help`)
7. bundle-sync verification (`python scripts/sync_app_bundle.py --check`)
8. coverage/artifact directory setup under `build/` and `dist/`
9. a strict-marker default regression slice with coverage across wheel/install, bundle, pipeline, backend CLI, telemetry, and legacy-lane tests
10. coverage report / HTML / XML rendering
11. wheel build (`python -m pip wheel . --no-deps -w dist`)
12. artifact upload for `dist/*.whl`, `build/coverage/`, and `build/pytest/`

The Python 3.12 default lane re-runs the bounded lint/format checks plus the strict-marker default regression slice without the coverage/artifact steps. The three extra Python 3.11 lanes keep the flag-on telemetry, parallel-genome, and live-gated concurrency surfaces isolated from the default path.

**CI gaps.** Phase 4 now includes coverage rendering, wheel artifact upload, packaged `dt-engine` verification, and repo-local `.pre-commit-config.yaml` documentation. Still missing: dependency-cache steps, deployment/publish automation, a direct `pre-commit run` CI step, and repo-wide lint/format graduation beyond the bounded `.github/phase1-lint-files.txt` manifest.

### 11.4 Top-level docs

| File | Status | Role |
|---|---|---|
| `README.md` | Active | Primary navigation; CI-anchored strings |
| `CONTRIBUTING.md` | Active | Contributor workflow; repo-local `run_builder.py` path stays canonical; installed packages expose `dt-builder-research` + `dt-engine`; license deferred; Python >=3.11 |
| `architecture.md` | Active | Maintained implementation reference/commentary and methodology/code crosswalk; code/tests remain behavioral authority |
| `METHODOLOGY.md` | Active | Formal Spec2Twin-Chain methodology reference |
| `docs/maintenance/architecture_audit_archive.md` | Archived audit/provenance | Historical reconciliation notes; moved out of repo root in 2026-04-28 unification |
| `docs/maintenance/high-value-risk-verification.md` (13.3 KB, 2026-04-17) | Audit | 8+ implementation updates, all confirmed or partially confirmed |
| `docs/maintenance/deferred-risk-review.md` (9.5 KB, 2026-04-17) | Audit | 3 deferred-risk verdicts |
| `docs/maintenance/deferred-risk-team-review.md` (10.8 KB, 2026-04-17) | Audit | Team re-verification of deferred-risk-review (same verdicts) |
| `docs/maintenance/large-function-backlog.md` (1.4 KB, 2026-04-16) | Historical audit anchor | Captured the pre-Phase-1 five-function backlog; stale for the Phase 1-owned functions after the 2026-04-22 implementation |
| `docs/maintenance/legacy_lane_retirement_log.md` | Active | Records the partial Phase 4 B7 retirement slice and the blockers that still prevent full legacy-lane deletion |
| `docs/maintenance/phase_4_completion_log.md` | Active | Records the shipped Phase 4 closeout state, proof anchors, and explicit deferrals |

### 11.5 Repo-root miscellanea

- `run_builder.py` — small dev shim. Prepends `./src` to `sys.path`, delegates to `dt_builder_research.cli:main()`.
- `setup.py` — declarative shim plus two custom build hooks: `_IsolatedBuild` builds inside a unique tempdir per invocation (Windows-friendly for repeated wheel builds), and `_CleanBdistWheel` clears the local build tree before each wheel build to keep regression test installs deterministic.
- `scripts/sync_app_bundle.py` — canonical→bundled fallback sync + drift check (see §9.2).
- `scripts/update_prompt_schemas.py` — regenerates the prompt-schema fixtures consumed by `tests/test_prompt_schema_snapshots.py` from the live four-pack prompt registry.
- `.claude/` — `settings.local.json` (small permission allowlist for pytest, sync_app_bundle, python, state-management, planning skills).
- `.omc/` — OMC team orchestration state, currently `project-memory.json`, `sessions/`, and `state/`.
- `.omx/` — OMX team harness state retained from earlier exploration runs (subdirectories include `context/`, `logs/`, `plans/`, `reports/`, `state/`, `team/`, `tmp/`, plus session notepad / tmux-hook artifacts).

### 11.6 Missing conventional config files

Absent at repo root: `.ruff.toml`, `mypy.ini`, `pytest.ini`, `tox.ini`, `setup.cfg`, `Makefile`, `Dockerfile`, `LICENSE`. `.pre-commit-config.yaml` now exists at repo root. `pyproject.toml` now has `[tool.pytest.ini_options]` with registered markers, but still has no `[tool.black]`, `[tool.ruff]`, `[tool.coverage]`, or `[tool.mypy]` sections.

---

## 12. Packaging, entry points, and configuration


### 12.1 `pyproject.toml`

```toml
[project]
name = "dt-builder-research"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["jsonschema", "numpy", "pandas"]

[project.scripts]
dt-builder-research = "dt_builder_research.cli:main"
dt-engine = "dt_builder_backend.app.cli:main"

[project.optional-dependencies]
dev = [
    "black>=25,<26",
    "matplotlib>=3.8",
    "openpyxl>=3.1",
    "pytest>=8,<9",
    "ruff>=0.11,<1",
    "scikit-learn>=1.4",
]
paper-experiments = [
    "matplotlib>=3.8",
    "openpyxl>=3.1",
    "scikit-learn>=1.4",
]

[tool.pytest.ini_options]
addopts = "-p no:asyncio"
markers = [
    "asset_exec: Deterministic executable bundle-asset smoke coverage.",
    "phase1_telemetry_flag_on: Wave 7 opt-in telemetry coverage.",
    "phase1_parallel_genomes: Wave 8a parallel genome coverage.",
    "dt_live_concurrency: Wave 8b live-gated concurrency coverage.",
]

[tool.setuptools]
package-dir = {"" = "src"}

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
dt_builder_backend = [
    "catalog/manifests/*.json",
    "catalog/profiles/*.json",
    "catalog/spec/*.json",
    "catalog/spec/VERSION",
    "_bundled_app_bundle/codex/*.toml",
    "_bundled_app_bundle/codex/agents/*.toml",
    "_bundled_app_bundle/manifests/*",
    "_bundled_app_bundle/policies/*",
    "_bundled_app_bundle/seeds/*.json",
    "_bundled_app_bundle/settings/*.json",
    "_bundled_app_bundle/skills/*/SKILL.md",
    "_bundled_app_bundle/skills/*/*.md",
    "_bundled_app_bundle/skills/*/scripts/*",
    "_bundled_app_bundle/skills/*/templates/*",
]
```

Notable omissions: no `[tool.ruff.*]`, no `[tool.black.*]`, no `[tool.coverage.*]`, and no `[tool.mypy.*]`. The repo root now **does** include `.pre-commit-config.yaml`, `pyproject.toml` registers both console scripts, and CI invokes bounded `ruff check` / `black --check` plus coverage/artifact generation without claiming repo-wide lint graduation.

### 12.2 Entry points

| Entry | Path | How to invoke | Registered? |
|---|---|---|---|
| `dt-builder-research` | `dt_builder_research.cli:main` | `dt-builder-research build --request "..."` | **Yes** |
| `run_builder.py` | repo root | `python run_builder.py build ...` | Dev shim; adds `src/` to sys.path |
| `dt-engine` | `dt_builder_backend.app.cli:main` | `dt-engine --help` or `python -m dt_builder_backend.app.cli` | **Yes** - packaged console script plus module-form entry |
| `python -m dt_builder_research` | `dt_builder_research.__main__` → `cli:main` | `python -m dt_builder_research build ...` | Module-form entry via `src/dt_builder_research/__main__.py` (alternative to the `dt-builder-research` console script) |
| `experiment_runner.run_build_pipeline` | `dt_builder_backend.experiment_runner` | `from ... import run_build_pipeline; run_build_pipeline(RequestBuildInputs(...))` | Programmatic API only |
| `experiment_runner.run_methodology_runtime` | `dt_builder_backend.experiment_runner` | `from ... import run_methodology_runtime; run_methodology_runtime(...)` | Programmatic API only; contract-complete Algorithm-2 facade, consumed by packaged methodology harness adapters, not yet wired into app/CLI production entry points |
| `experiment_runner.run_request_native_methodology_iteration` | `dt_builder_backend.experiment_runner` | `from ... import RequestNativeMethodologyInputs, run_request_native_methodology_iteration` | Programmatic API only; compatibility adapter over `run_methodology_runtime(...)` for callers that already prepared request/evidence/config |
| `FixtureAgent` (tests) | `tests/fixture_agent_support.py` | Injected as `WorkerClient` replacement via direct constructor | Deterministic offline path — used by `test_end_to_end_fixture.py` and `test_packaged_install.py` |

### 12.3 Two-tier bundle resolution

`_paths.app_bundle_root()`:
- Tier 1 (repo mode): `<repo_root>/app_bundle/`
- Tier 2 (packaged mode): `src/dt_builder_backend/_bundled_app_bundle/`
- Prefers Tier 1 when running in-repo.

`_paths.app_bundle_layout(__file__)` returns a dict with keys like `{root, skills, seeds, policies, manifests, codex, settings}`, each absolute path.

---

## 13. Reconciliation summary

This section previously logged a 2026-04-21 verification pass against the now-archived `.omc/research/` notes (`codebase-map.md`, `verification-report.md`, `bugs-to-fix.md`). Those notes are no longer maintained, and every still-current finding has been folded into the live sections of this document: active risks are tracked in §15.1, performance bottlenecks in §15.4, methodology gaps in §15.5, and per-phase implementation evidence in `docs/maintenance/phase_*_completion_log.md`. Earlier verification provenance lives in git history.

---

## 14. Operator quick reference

All commands in this section assume a Python **>=3.11** interpreter, matching `pyproject.toml`. The examples use `python3` only when that executable resolves to Python 3.11 or newer in the operator environment.

### 14.1 Run a build (dev, with live Codex)

```bash
python3 run_builder.py build \
    --request "Design an Ethereum PoW DT with bounded execution replacement" \
    --attachment baseline_kpis.json \
    --attachment trace.jsonl \
    --candidate-budget 3 \
    --repair-attempts 2 \
    --stage2-max-iterations 2 \
    --enable-custom-runtime \
    --auth-mode chatgpt \
    --output-dir runs/my_run
```

### 14.2 Run the deterministic CI-equivalent smoke suite

The 7-test block below is the README's dev-friendly subset (designed to run without live credentials). CI now runs a broader strict-marker default slice plus targeted Phase 1 flag-on jobs; see §11.3 / the current workflow for the exact file lists.

```bash
python3 run_builder.py --help
python3 scripts/sync_app_bundle.py --check
python3 -m pytest -q \
    tests/test_cli.py \
    tests/test_pipeline.py \
    tests/test_app_server.py \
    tests/test_backend_preflight.py \
    tests/test_bundle_sync.py \
    tests/test_worker_runtime.py \
    tests/test_stage2_redesign.py
```

### 14.3 Run the packaging smoke (builds wheel + installs in isolated venv)

```bash
python3 -m pytest -q tests/test_wheel_contents.py tests/test_packaged_install.py
```

### 14.4 Run the offline deterministic end-to-end

```bash
python3 -m pytest -q tests/test_end_to_end_fixture.py
```

(Uses `FixtureAgent` to replay `tests/fixtures/end_to_end_fixture/agent_payloads.json`; no Codex credentials required.)

### 14.5 Environment variables

| Var | Purpose |
|---|---|
| `DT_ENGINE_USE_LLM` | Enable LLM worker enrichment in Stage 1 |
| `DT_ENGINE_LLM_PROVIDER` | Select LLM provider (e.g., `codex`) |
| `DT_ENGINE_STAGE1_WORKER` | Override Stage 1 worker name |
| `DT_ENGINE_CODEX_API_KEY` | Codex API key (takes precedence over `CODEX_API_KEY`) |
| `CODEX_API_KEY` | Codex API key |
| `OPENAI_BASE_URL`, `OPENAI_ORG_ID`, `OPENAI_ORGANIZATION` | OpenAI routing |
| `DT_RUN_LIVE_REDESIGN_TESTS=1` | Enable live-Codex redesign test gating |
| `DT_ENGINE_STAGE2_WORKER` | Override Stage 2 primary-redesign worker name |
| `DT_ENGINE_STAGE2_SAFETY_WORKER` | Override Stage 2 safety-review worker name |
| `DT_ENGINE_CODEX_APPROVAL_MODE` | Codex CLI `approval_mode` override (used by `interfaces/worker_settings.py`) |
| `DT_ENGINE_CODEX_SANDBOX_MODE` | Codex CLI `sandbox_mode` override |
| `DT_ENGINE_CODEX_PROJECT_DOC_MAX_BYTES` | Codex `project_doc_max_bytes` override |
| `DT_ENGINE_CODEX_EFFORT` | Codex `reasoning_effort` override (CLI default is `medium`) |
| `DT_ENGINE_CLAUDE_*` | Claude-CLI settings overrides (`permission_mode`, `setting_sources`, `output_format`, etc. — see `shared/worker_config.py` and `interfaces/worker_settings.py` for the full set) |

### 14.6 Sync the packaged bundle after editing `app_bundle/`

```bash
python3 scripts/sync_app_bundle.py
python3 scripts/sync_app_bundle.py --check   # should exit 0
```

---

## 15. Known issues, open follow-ups, and non-goals

### 15.1 Active issues

| # | Severity | Issue | Status against live tree |
|---|---|---|---|
| H1 | HIGH | Source-checkout assumptions in research layer: `project_root()` walks parents looking for `pyproject.toml` + `src/dt_builder_research` marker, which fails under wheel/site-packages installs. (The earlier "hardcoded `catalog/`/`seeds/`" framing was too broad — resolution of those paths now goes through `app_bundle_layout(__file__)` and `catalog_root` helpers.) | Active — narrow to workspace-root assumptions |
| H2 | HIGH | Normalization contracts user intent (unknown chain → `evm_pos`; empty modules → canonical 6; no numeric target → acceptance rules cleared). Not "silent" — written to `metadata["notes"]` | Confirmed — **by design**, codified in tests |
| H3 | HIGH | `ProfileLoader` stale legacy path | **Refuted** by verification (loader has `parameter_overrides` fallback at `loader.py:184-197`) |
| H6 | HIGH | cwd-sensitive bundle path resolution | **Mitigated** (`_paths.app_bundle_layout(__file__)` uses file-relative resolution) |
| H7 / ISSUE-011 | MED-HIGH | Local validation overrides verifier failure | **Refuted** (2026-04-21 direct read, rechecked against `packages/components.py:1402-1495`) — verifier verdict is authoritative; line 1440 `{"verdict": "PASS"}` is a provisional dry-run placeholder used before the real verifier response is applied at lines 1477-1495, not an override. |
| M1 | MED | Shipped `app_bundle/codex/config.toml` vs. app-server-generated isolated config drift | **Partially mitigated in Phase 1** — research-runtime still uses the generated config for turn behavior, but startup now reads shipped `required_min_version` and enforces app-server version preflight |
| M2 | MED | Custom-component validator is hardened, not a true sandbox | Confirmed — explicit in `README.md` line 85 |
| M3 | MED | Very large core functions (5 over 300 lines): `_register_all_kpis`, `_build_registry`, `optimize.run`, `_build_candidate_v2`, `run_build` | **Closed in Phase 1.** Current AST body-line counts are 28 / 8 / 47 / 20 / 46 respectively, and the limits are guarded by `tests/test_backend_catalog_registries.py` and `tests/test_pipeline.py`. |
| M4 | MED | Asset verification gap is narrower, not closed: the current executable planning-with-files scripts and hook frontmatter are smoke-tested, but broader skill/runtime execution coverage is still incomplete | Open |
| M5 | MED | No public LICENSE | Deferred by owner |
| L1-L13 | LOW | Various historical low-priority cleanup notes (missing seed/skill files, no coverage config, owner-gated license, etc.) | Historical root issue inventories were removed from the repo root; current actionable status is consolidated here and in `docs/maintenance/`. Pytest markers and `.pre-commit-config.yaml` now exist; coverage-config and license follow-ups still remain. |

**Phase 1 as-built status.** For the finalized Phase 1 scope, see `docs/maintenance/revision_plans_4_21_archive.md`, which preserves the normalized as-built source note and the explicit defer of candidate/app-server concurrency from the completed Phase 1 scope.

### 15.2 Remaining follow-ups formerly tracked in the retired design note

1. Add one gated live outer-loop smoke with `candidate_budget=2`.
2. Incremental prompt-pack cleanup — move away from large `"\n\n".join(...)` toward smaller section builders.
3. Richer capability and evaluation seed templates once more real runs are available.

### 15.3 Non-goals for this phase

- No arbitrary / unbounded runtime code generation.
- No removal of the DT compiler / package boundary.
- No replacement of Stage 2 with a differentiable optimizer.
- No provider-SDK transport layer; keep `codex app-server`.
- No unbounded or cross-run archive generalization beyond the current bounded run-scoped implementation.

### 15.4 Known performance bottlenecks

- **Wave 8a / C1 landed in Phase 1.** `_evaluate_genomes` now has a real-process `parallel_genomes` path with deterministic regression coverage. The remaining outer-loop bottleneck is candidate/app-server concurrency, which was deferred beyond Phase 1 and did **not** land in the grounded bounded Phase 3 slice.
- **Custom-component synthesis is no longer fully synchronous.** Initial component-generation requests can fan out via `--component-synthesis-workers`, but verifier/finalization remains serial and authoritative. Total wall-clock still scales with component count and verifier latency, and the repo does not yet pin a benchmark for the bounded parallel path.

### 15.5 Paper-methodology items still simplified or only partially implemented

[`METHODOLOGY.md`](./METHODOLOGY.md) (cross-walked in §16 below) describes several methodological components that the current prototype still simplifies, bounds, or only partially realizes. These are **intentional implementation boundaries**, not bugs, but they remain the main areas where the live code is narrower than the full methodology:

| Methodology concept | Methodology role | Current code | Status |
|---|---|---|---|
| **Global Pareto archive 𝒜_global** | Persists across all upper-level iterations; accumulates non-dominated candidates; drives in-context learning | The live no-flag path now defaults to a **run-scoped, bucketed archive** across outer candidates (`archive_state.json`, `selection_summary.json`, exemplar history, optional hypervolume history), with explicit archive-off rollback | **Implemented (bounded run-scoped default-on form)** |
| **Top-K exemplar selection via scalarized utility `U(d,θ*) = Σ wⱼ·J̃ⱼ`** | Formal mechanism for choosing few-shot exemplars to feed the upper-level LLM | Archive-enabled candidate `n>=2` prompts can inject deterministic top-K exemplars from the current threaded archive bucket; `feedback_history` is preserved additively rather than replaced | **Implemented (bounded archive-enabled path)** |
| **Request-conditioned objectives with recurring `J_fit` / `J_stab` / `J_cost` families** | Fit discrepancy, stability, and resource cost are common objective families, not an exhaustive or mandatory fixed vector | `--three-axis {off,opt_in,always}` plus shipped `evaluation-three-axis` presets inject symbolic `J_fit/J_stab/J_cost` objectives when appropriate; the no-flag path now defaults to `always` while retaining explicit rollback modes, and package/scoring contracts can still carry request-specific objective sets | **Implemented (bounded flag-gated rollout; default-on with explicit rollback)** |
| **Upper-level hypervolume / utility maximization** | `min_{d∈𝒟} 𝒫(J(d, θ*(d)))` — upper level optimizes the induced Pareto frontier | Archive-enabled final winner selection now supports `legacy_rank`, bounded `top_k`, and bounded `hypervolume` at the existing post-build hook, with deterministic fallback outside compatible single-bucket 2D/3D conditions | **Implemented (bounded compatible-bucket path)** |
| **Pre-simulation validity filter `I_ct(d,θ) = 1`** | Reject structurally malformed candidates before expensive simulation | `skeleton_validator.validate_skeleton_contract`, `DTContract.validate_config`, runtime-capability gate (§6.3) | **Implemented** |
| **Dynamic guardrails `g_k(d,θ) ≤ 0`** | Runtime constraints (reorg depth, solvency, resource exhaustion); violations → infinite penalty | `SkeletonContract.constraints`, invariant checks per catalog manifest, `safety_events` during tick loop | **Implemented** (though guardrail coverage is per-component, not yet a uniform formal set) |
| **Constraint-domination (Deb 2002) in lower level** | Three-case feasibility-first dominance | `_fast_non_dominated_sort` + `_environmental_selection` in `_selection.py` | **Implemented** (§8.7) |

The main remaining methodology gap is therefore not the absence of archive/exemplar/frontier-aware scaffolding, nor the absence of default-on objective/scoring scaffolding. The remaining delta is that the shipped implementation is still **bounded and deliberately narrower than the full manuscript program**: archive scope is run-local, winner selection defaults to utility-based `top_k` rather than universal hypervolume, committee graduation stops at `advisory`, and the broader raw Phase 3 committee expansion remains deferred.

---

## 16. Mapping to the Spec2Twin-Chain methodology

The repository is the reference implementation of **Spec2Twin-Chain**, described in [`METHODOLOGY.md`](./METHODOLOGY.md). That document formulates Digital Twin construction as a constrained multi-objective optimization problem solved by a bi-level decomposition: LLM-driven architectural search at the upper level, NSGA-II parameter refinement at the lower level. This section provides a formal crosswalk between the methodology's mathematical notation and the code. Read `METHODOLOGY.md` first for the formal derivation; this section is the implementation-side companion.

### 16.1 Formal problem (Eq. 1 in [`METHODOLOGY.md`](./METHODOLOGY.md) §1.2)

$$
\min_{\substack{d \in \mathcal{D} \\ \theta \in \Theta(d)}} \mathbf{J}_R(d, \theta) = [J_1,\ldots,J_m]^\top
$$

subject to structural validity $\mathbb{I}_\text{ct}(d,\theta) = 1$ and dynamic guardrails $g_k(d,\theta) \le 0$ for all $k \in \mathcal{K}$. In the live code and in [`METHODOLOGY.md`](./METHODOLOGY.md), `J_fit`, `J_stab`, and `J_cost` are recurring objective families; the concrete objective vector is inferred from the request and normalized into the scoring contract rather than being fixed in advance.

### 16.2 Notation ↔ code crosswalk

| Paper symbol | Paper meaning | Code realization | File |
|---|---|---|---|
| $c = (d, \theta)$ | Candidate twin | `(SkeletonDraft/SkeletonContract, Stage-2 configuration dict)` | `dt_builder_research/contracts.py`, `dt_builder_backend/contracts/skeleton_contract.py` |
| $\mathcal{S}$ | Space of all valid twin configurations | Schema-constrained space defined by `skeleton_draft_schema()` + `DTContract.schema` | `dt_builder_research/contracts.py`, `catalog/spec/dt_contract.py` + `catalog/spec/schema.json` |
| $d \in \mathcal{D}$ | Discrete architectural variables | `chain_profile, enabled_modules, discrete_choices, interaction_template` on backend `SkeletonContract`; research-side `SkeletonDraft` / `DesignBrief` additionally carry `component_intents` before compile | `contracts/skeleton_contract.py`, `dt_builder_research/contracts.py`, `packages/contracts.py` |
| $\mathcal{G}$ | Component topology (directed graph of modules) | `enabled_modules` + `timeline` + component bindings + replacement seams | `runtime/component_bindings.py`, `runtime/timeline.py`, `catalog/reference_skills.py` (per-family seams) |
| Interaction Templates | Communication logic (sync vs async, ordering) | `interaction_template` field on `SkeletonContract`; handler ordering in `DEFAULT_RUNTIME_NODE_ORDER` | `component_bindings.py:21-41` |
| $\mathcal{F}$ (fidelity modes) | Execution backend selection per component (paper describes a surrogate→Anvil ladder; **not in scope for this repo**) | Execution profiles (`deterministic_opt`, `production_realistic`) are behavior-flag bundles toggling runtime behavior on the single shipped `"core"` backend (not pluggable backend adapters); custom-component overlay provides bounded per-component variation | `runtime/execution_profiles/`, `runtime/custom_components/` |
| $\theta \in \Theta(d)$ | Continuous parameters **conditioned** on $d$ | `parameter_bounds: Dict[str, Tuple[float,float]]` on `SkeletonContract`; bounds are per-family/per-capability and vary with `enabled_modules`. Wave-1 objective-aware discovery (`off|audit|suggest`) can propose/report relevant surfaces, but compiler/package admission remains the only optimizer-visibility authority. | `catalog/parameter_registry.py`, `catalog/reference_skills.py`, `catalog/capability_skills.py`, `dt_builder_backend.methodology.parameter_surface`, `packages/parameter_admission.py` |
| $\mathbb{I}_\text{ct}(d,\theta)$ | Structural validity indicator | `skeleton_validator.validate_skeleton_contract`, `DTContract.validate_config`, runtime-capability gate (block status), custom-component AST+dry-run | `builder/stage1/compiler/skeleton_validator.py`, `catalog/spec/dt_contract.py`, `packages/runtime_capabilities.py`, `packages/components.py` |
| $g_k(d,\theta) \le 0$ | Dynamic guardrails (runtime) | `SkeletonContract.constraints` + per-component invariants in catalog manifests + `safety_events` / `invariant_violations` per tick | `contracts/skeleton_contract.py`, `catalog/manifests/*.json`, `runtime/handlers/invariants.py` |
| $J_\text{fit}$ | Behavioral divergence vs. ground-truth evidence (KS distance, peg deviation, TPS delta) | Concrete fit metrics such as `blocksim_fit_error`, plus symbolic `J_fit` when the bounded three-axis rollout is active | `evaluation/scoring.py`, `catalog/spec/kpi_calculators.py`, `dt_builder_research/pipeline_skeleton.py` |
| $J_\text{stab}$ | Stability: reorg rate, insolvency, cross-chain timeouts | Catalog KPIs such as `reorg_rate, missed_slots, time_to_finality_p95, bad_debt, peg_error_bps, notional_at_risk`, `validator_participation_avg`, plus symbolic `J_stab` when the three-axis rollout is active | `catalog/spec/kpi_calculators.py`, `catalog/kpi_extractors.py`, `dt_builder_research/pipeline_skeleton.py` |
| $J_\text{cost}$ | Resource cost (wall-clock, compute complexity) | Generic scoring can read raw backend metrics and symbolic `J_cost`; the deterministic MEV/PBS 2.2a harness makes cost first-class via `raw.mev_wall_clock_ms + (raw.mev_timeout_used * 1000)`. Broader backend-metric cost objectives remain bounded to scoring-plan support rather than a universal optimizer axis. | `packages/scoring.py`, `runtime/engine/engine.py`, `paper_experiments/scripts/run_part2_mev_12s.py` |
| $\mathcal{P}(\mathbf{J})$ | Pareto frontier mapping | `select_pareto_front(all_candidates, directions, max_size)` — returns non-dominated set | `optimization/pareto.py`, `optimization/mixed_nsga2.py` |
| $\theta^*(d)$ | Best parameters for fixed architecture | `best_candidate` + `pareto_frontier` returned by `run_mixed_nsga2` | `optimization/mixed_nsga2.py` |
| $\mathcal{P}_d^*$ | Local Pareto frontier for architecture $d$ | Per-call `pareto_frontier` `list[Dict[str, Any]]` from `run_mixed_nsga2` | `optimization/mixed_nsga2.py`, `optimization/pareto.py` |
| $\mathcal{A}_\text{global}$ | **Global Pareto archive** persisted across upper-level iterations | Canonical first-class runtime state is now `ArchiveState` under the backend-owned methodology facade; this contract is complete and can be consumed through the packaged experiment harness, while app/CLI production wiring remains a follow-up and the research wrapper retains its bounded run-scoped archive contract for compatibility | `dt_builder_backend.methodology.archive`, `dt_builder_backend.methodology.runtime`, `dt_builder_backend.methodology.experiment_harness`, `dt_builder_research/pareto_archive.py` |
| $P_\text{LLM}(d \mid \mathfrak{S}, H_{t-1})$ | LLM proposal distribution for candidate architectures | Canonical runtime contract is typed as `ProposalRequest`/`ProposalCandidate`, carrying `methodology_prompt_history`, a `methodology_prompt_history_hash` acknowledgement target, and selected exemplars into the next upper-level proposal surface; the existing research path still uses `agent.run_structured_turn(prompt_pack, ...)` with `RequestPack + seeds + feedback_history + optional bounded archive exemplars` | `dt_builder_backend.methodology.runtime`, `dt_builder_research/app_server.py`, `dt_builder_research/prompts.py`, `dt_builder_research/pipeline.py` |
| $H_t$ | Prompt history / learning trajectory | Canonical backend payload from `build_methodology_prompt_history(...)`, augmented by existing research `feedback_history: list[CandidateFeedbackSummary]` where the research wrapper remains in use | `dt_builder_backend.methodology.context`, `dt_builder_backend.methodology.runtime`, `dt_builder_research/pipeline.py:run_build`, `dt_builder_research/contracts.py:CandidateFeedbackSummary` |
| $\mathcal{E}_t \subset \mathcal{A}_\text{global}$ | Top-K exemplars for in-context learning | Canonical deterministic top-K exemplar payload comes from the backend methodology archive/context facade; research prompts retain bounded archive-enabled exemplar injection for compatibility | `dt_builder_backend.methodology.archive`, `dt_builder_backend.methodology.context`, `dt_builder_research/pipeline.py`, `dt_builder_research/prompts.py` |
| $U(d,\theta^*) = \sum_j w_j \tilde{J}_j$ | Scalarized utility for exemplar ranking | Implemented in bounded archive-enabled form for exemplar ranking and post-build `top_k` selection; the no-flag path now defaults to utility-based `top_k`, while universal hypervolume defaulting remains deferred | `dt_builder_research/pareto_archive.py`, `dt_builder_research/pipeline_ranking.py` |
| $\mathfrak{S}$ | System specification (user request) | `request_text` + attachments → `RequestPack` (`normalized_problem, chain_family_candidates, requested_outcomes, evaluation_signals, ...`) | `dt_builder_research/pipeline_request.py` |
| Schema validation step (Alg. 2, step 6 in [`METHODOLOGY.md`](./METHODOLOGY.md)) | Reject candidates failing $\mathbb{I}_\text{ct}$; feed back errors | Compile-repair loop in `_build_candidate_v2`: compile error → normalized feedback → next prompt attempt (up to `repair_attempts + 1`) | `dt_builder_research/pipeline.py` |
| Alg. 1 (NSGA-II Lower-Level Solver) | Lower-level continuous-parameter solver for fixed architecture $d$ | `run_mixed_nsga2`, including constraint-domination, Pareto frontier selection, and standard generation/evaluation/convergence stopping rather than acceptance-threshold stopping | `optimization/mixed_nsga2.py` |
| Alg. 2 (Spec2Twin-Chain Bi-Level Optimization Loop) | Full nested pipeline: upper-level LLM architecture proposal + lower-level NSGA-II refinement + global Pareto archive update | Canonical first-class backend facade: `run_methodology_runtime(...)` with explicit `algorithm_iterations`, `candidate_budget_per_iteration`, `lower_level_max_iterations`, archive merge, top-K selection, `H_t`, methodology-feedback-context propagation, and optional objective-aware parameter-surface discovery handoff. Discovery is default-off; audit mode is diagnostics-only; suggest mode can expose registry-backed canonical guidance while Stage 2 still optimizes only compiled/admitted `SkeletonContract.parameter_bounds`. Runtime records include prompt/methodology-feedback-context input hashes plus runner ack hashes. `MethodologyExperimentHarness` packages the reusable Stage 1/Stage 2 choreography, canonical `METHODOLOGY_RUNTIME_CONTEXT_JSON` prompt suffix, replay-worker shape, feedback/artifact utilities, and numeric surface projection so paper adapters define only experiment-specific evidence/objectives/hints; it explicitly disables Stage-2 structural feedback so architecture search remains in the outer Algorithm-2 loop. App/CLI production wiring remains a follow-up; existing `run_request_native_methodology_iteration(...)` is a compatibility adapter over the packaged runtime, and `cli.main → run_build` remains the research wrapper path. | `dt_builder_backend.methodology.runtime`, `dt_builder_backend.methodology.experiment_harness`, `dt_builder_backend.methodology.request_context`, `dt_builder_backend.methodology.feedback`, `dt_builder_backend.methodology.artifacts`, `dt_builder_backend.methodology.replay`, `dt_builder_backend.methodology.parameter_surface`, `dt_builder_backend.experiment_runner`, end-to-end flow per §3 |

### 16.3 Objective-axis coverage of shipped evaluation seeds

| Seed | Paper axis emphasized | Notes |
|---|---|---|
| `evaluation-calibration` (priority 9) | $J_\text{fit}$ | Primary: `blocksim_fit_error` — minimizes KPI divergence vs. reference trace |
| `evaluation-part1-evm-pow-calibration` | $J_\text{fit}$ | Part-1 v3 EVM-PoW calibration specifically |
| `evaluation-stability-cost` (priority 5) | $J_\text{stab}$ + $J_\text{cost}$ | Stability metrics + cost-aware constraints |
| `evaluation-three-axis` (priority 7) | $J_\text{fit}$ + $J_\text{stab}$ + $J_\text{cost}$ | Shipped bounded rollout seed; used when `--three-axis` permits symbolic three-axis objectives |
| `evaluation-mev-pbs-12s` (priority 8) | $J_\text{fit}$ + $J_\text{stab}$ + $J_\text{cost}$ | Deterministic 2.2a MEV/PBS seed; pairs validator-side policy architecture with 12-second wall-clock/cost scoring |
| (skeleton-declared objectives) | Any combination | `SkeletonContract.objectives` can declare arbitrary weighted combinations from the 60-KPI registry |

The repo now ships a dedicated three-axis seed and symbolic objective aliases, and the no-flag research path has graduated to **`--three-axis=always`**. Explicit `off` and `opt_in` remain as rollback/compat modes, and seeded calibration/stability-cost paths still use the preset weight semantics rather than fabricating unsupported meaning.


### 16.4 Paper-experiment scope and executable realization

`paper_experiments/experiments_bilevel_transformation.md` gives the broader mathematical reading: Part 1, 2.1a, 2.1b, 2.2a, and 2.2b can all be cast as bi-level instances by defining a target system `𝔖`, evidence `E`, architecture variables `d`, parameter surface `θ`, objectives `J_fit/J_stab/J_cost`, and guardrails `g_k`. The live repo should still be read more narrowly:

- **Part 1** is executable through the BlockSim/EVM-PoW calibration surface. The paper-facing canonical surface is `paper_experiments/part1_calibration/`: it records the validated `<0.05` `blocksim_fit_error` result, KPI comparison, claim boundaries, and legacy inventory. The live runner is `paper_experiments/scripts/run_part1_methodology_runtime_one_run.py`, which prepares BlockSim-specific request/evidence/config adapter inputs and delegates the invariant Algorithm-2 outer-loop mechanics to `run_methodology_runtime(...)` through the packaged `MethodologyExperimentHarness`. BlockSim parsing, evidence-guided bounds, and KPI-specific revision hints remain paper-adapter responsibilities; older v2/v3/sweep outputs are provenance, not canonical paper tables.
- **2.1a congestion/scaling** now has a deterministic executable realization: synthetic high-load fixture pack, congestion evaluator/oracle, optimizer-visible congestion parameters, scoring plan, guardrails, harness, extraction script, deterministic result tree, and reusable congestion bundle assets. Historical gas-spike ingestion remains deferred.
- **2.1b adversarial** now has a deterministic executable realization: adversarial joint-system fixture pack (5 canonical attack scenarios), joint-system evaluator + detection oracle, eight package-scoped adversarial parameters, J_fit/J_stab/J_cost scoring plan + five guardrails, two specialist agents + two phase-agnostic skills, harness emitting an attack-intensity-vs-detectability frontier table and stability-impact table, and a `hybrid_calibration_policy_twin` manifest entry. See the "Grounded Phase 9 adversarial joint-system pack + hybrid template" note in §4.2 and `docs/maintenance/phase_9_completion_log.md`.
- **2.2a MEV/PBS** has a Phase 10 in-tree-complete executable realization: fixture pack, conflict graph, broadened policy family (`PolicyFamily` enum {`conflict_aware_greedy` default, `conflict_aware_exact_subset`, `conflict_aware_beam_search`}), runtime handler (greedy-only by design), scoring plan, 12-second wall-clock/cost objective, harness with `--policy-family` and `--historical-comparison` flags, extraction scripts, one gated live-Codex PASS artifact bundle, the Phase 10 `mev_pbs/dataset/` ingestion module (relay archive loader + historical comparison + schema), committed license-safe deterministic archive-shaped CI fixtures at `paper_experiments/config/part2_mev/historical/default/`, and the Phase 10 cross-experiment paper-table generator (`generate_paper_tables.py`) emitting Tables 1–5 from one command. Real licensed live-archive comparison is the **historical-evidence complete** tier and is achievable when an operator wires their own credentialed source via `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` + `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH`. See the "Grounded Phase 10" note in §4.2 and `docs/maintenance/phase_10_completion_log.md`.
- **2.2b inclusion optimization** now has a deterministic executable realization: synthetic inclusion-scenario fixture pack (low-congestion, high-congestion, fee-spike, replacement, target-horizon), sender-policy evaluator producing an inclusion-probability-over-N-blocks curve, Kolmogorov-Smirnov fee-curve scorer, EIP-1559-compatible replacement model, six package-scoped inclusion-policy parameters, scoring plan with J_fit/J_stab/J_cost and four guardrails, specialist agent + phase-agnostic skill, harness and extraction script, and a deterministic result tree. See the "Grounded Phase 8 sender-policy pack + unified manifest v1" note in §4.2 and `docs/maintenance/phase_8_completion_log.md`. Historical/live inclusion data ingestion remains deferred.

This is why `architecture.md` treats Phases 6-7 as bounded deterministic proof slices, not a claim that every email-derived experiment is fully executable or equally canonical DT construction today.

### 16.5 Bi-level interpretation clarification (from [`METHODOLOGY.md`](./METHODOLOGY.md) §2)

`METHODOLOGY.md` explicitly describes three reasons classical MINLP solvers are inapplicable, motivating the bi-level decomposition:

1. **High-Dimensional Symbolic Space** — $\mathcal{D}$ is combinatorial and non-Euclidean (graphs + interaction logic), not $\mathbb{Z}^n$. Branch-and-bound is inapplicable.
2. **Stochastic & Expensive Black-Box Oracle** — $\mathbf{J}$ evaluated by stochastic simulation; non-differentiable, non-convex, noisy; one evaluation is expensive. Sample-efficient search required.
3. **Hierarchical Conditionality** — $\Theta(d)$ geometry *depends on* $d$, so joint-space sampling is wasteful.

The LLM in the upper level serves as a **heuristic prior / "knowledgeable architect"**: it uses pre-trained blockchain-design knowledge to generate candidates satisfying $\mathbb{I}_\text{ct}$ with high probability, effectively pruning the symbolic search space. Rules like "a sequencer must precede the execution layer" are naturally expressible in natural language but awkward in integer programming constraints.

### 16.6 Paper-vs-code delta summary (cross-reference to §15.5)

The code implements the **structure** of the bi-level program in [`METHODOLOGY.md`](./METHODOLOGY.md) faithfully: (a) LLM-driven architectural candidate generation, (b) schema-validated compilation into an executable contract, (c) NSGA-II with constraint-domination on a conditional parameter space, (d) a backend-owned `dt_builder_backend.methodology` facade for archive / exemplar / `H_t` / methodology-feedback-context propagation plus the older run-scoped research archive wrapper, (e) a default-off objective-aware parameter-surface discovery service that remains advisory until compiler admission, (f) a graduated default-on three-axis rollout with explicit rollback modes, and (g) additive feedback-history-driven in-context learning. The remaining delta is now mostly about **boundedness and rollout scope**, not total absence:

1. **Archive / exemplar / frontier-aware selection are now first-class but still bounded**: the backend methodology facade owns the canonical Algorithm-2 archive/top-K/`H_t` contract, including hash-acknowledged prompt/methodology-feedback-context consumption and stalled-iteration rejection, while the research wrapper remains run-scoped and the utility-based `top_k` default is conservative by design.
2. **Three-axis is now the default no-flag path**, but explicit `off` / `opt_in` rollback modes remain and some profile/module sets still zero unsupported axes rather than fabricating them.
3. **Compatibility gates remain narrow**: hypervolume is intentionally limited to compatible single-bucket 2D/3D cases with deterministic fallback.
4. **Committee graduation stops at advisory**: `full` remains explicit-only, and the broader raw Phase 3 committee expansion is still deferred.
5. **Candidate-set fan-out remains bounded in wave 1**: `candidate_budget_per_iteration=1` is explicitly recorded as bounded, and larger budgets must be implemented or rejected explicitly rather than silently downcast.
6. **Objective-aware parameter-surface discovery is deterministic/advisory in Wave 1**: it can report and suggest registry-backed surfaces, and it can audit package-scoped candidates, but compiler/package admission remains the only path into optimizer-visible `parameter_bounds`.
7. **Feedback-history remains additive** even when exemplar selection is enabled, rather than being replaced by a pure archive-selected memory surface.

The DT compiler/package boundary, the mixed-variable NSGA-II (pop=12, gen=3, sbx_eta=20.0) with budget/convergence stopping, the Deb (2002) constraint-domination rule, and the bounded author/verify loops are all faithful to the methodology's formulation.

---

*End of architecture.md. This file is the maintained implementation reference and crosswalk for the `dt_builder_research` repo; code/tests remain the behavioral authority. [`METHODOLOGY.md`](./METHODOLOGY.md) is the frozen formal methodology target; per-phase implementation evidence lives in `docs/maintenance/`.*
