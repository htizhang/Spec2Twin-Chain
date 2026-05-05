# Repo Capability Assessment for the Paper Experiments

> **Classification pointer (2026-04-23):** See [`experiments_scope.md`](./experiments_scope.md) for the current experiment classification. That document groups the paper experiments into (1) **direct DT construction** (Part 1, 2.1a, 2.1b) and (2) **DT-enabled applications** (2.2a MEV-in-12s, 2.2b inclusion optimization) — aligned with Prof. Tang's Mar 13 framing that MEV-finding is *"an application of the DT of ETH mempool"* rather than a new DT-construction instance. The percentage estimates in §0 and the "role-shifted LLM/NSGA-II" framing in §3 below predate this classification; the `file:line` technical content and the BlockSim-adapter recommendation in §2.2 remain accurate. Readers should treat §3's MEV analysis as scoping the application-group technical gaps, not as positioning MEV-in-12s as a DT-construction instance.
>
> **Historical-currentness note (2026-05-05):** This is a pre-request-native capability assessment, not current runtime architecture guidance. For current behavior, prefer code/tests, `architecture.md` as implementation commentary, `src/dt_builder_backend/packages/pipeline.py` for the request-native/package facade, `src/dt_builder_backend/experiment_runner/pipeline.py` for the shared methodology shell, and `docs/agent_toml_runtime_audit.md` for Codex agent TOML behavior. In particular, shipped agent TOMLs are deployed persona assets, not proven load-bearing runtime dispatch for Part 1 fit results.

**Date:** 2026-04-17
**Author:** verification pass (Claude Opus 4.7, 1M context)
**Inputs:**
- `paper_experiments/docs/experiment_design.pdf` (Haoxian Chen, 2026-03-07) — 2-part experimental design
- `paper_experiments/docs/UC Berkeley Mail - DT experiments.pdf` — 6-message thread (2026-03-10 → 2026-03-13) between Haoxian Chen, Prof. Wenpin Tang, Prof. David Yao, Jiayuan Sheng, Haoting Zhang sharpening scope
- `dt_builder_research` repo at HEAD (branch `main`), plus internal context notes from `findings.md` Phase 1–11 synthesis, `.omc/research/codebase-map.md`, and `.omc/research/bugs-to-fix.md`
**Method:** direct `Read` / `Grep` / `Glob` over source; every capability/gap claim is cited to `file:line`.
**Source authority:** primary citations are `file:line` references into the live source tree. Secondary references to `.omc/research/*.md`, `findings.md`, and the maintenance audit docs are internal context only — they should support, but never override, a direct source or test citation.

---

## 0. Executive summary

| Experiment scope | Repo support level (heuristic) | Critical missing piece(s) |
|---|---|---|
| Part 1 — DT construction + BlockSim calibration | **~80% structural fit** | BlockSim adapter/driver (no code today); mempool parameter surface is thin |
| Part 2.1a — Gas Wars / stress search | ~70% | New scoring plan (breakdown points); bottleneck-analyst agent prompt pack |
| Part 2.1b — Adversarial / illicit behavior injection | ~60% | Adversarial seed templates; Fingerprint-Detective agent; prompt packs |
| Part 2.2a — **MEV optimization within 12s (Prof. Tang's flagship question)** | **~25%** | Permutation genome; wall-clock budget; parallel evaluation; MEV-boost baseline; conflict-resolution layer |
| Part 2.2b — Tx inclusion min-priority-fee | ~75% | Constrained scoring plan |

> **About the percentages:** these are qualitative heuristic estimates expressing my rough confidence that the repo's existing primitives cover what each experiment slot needs. They are not measured against any benchmark, coverage number, or weighted feature checklist. Treat them as "what I would tell a collaborator over coffee," not as metrics.

**Punch line:** The current bilevel architecture (LLM-Architect + NSGA-II-Calibrator) is an excellent substrate for the entire paper. Part 1 needs one adapter + a catalog-surface expansion. Part 2's flagship MEV-in-12s experiment is the hardest lift — four substantive additions, each individually small-to-medium but collectively material. Parts 2.1a/2.1b/2.2b are mostly new prompt packs + scoring plans on top of existing scaffolding.

---

## 1. What the paper experiments require (extracted from the PDFs)

### 1.1 From `experiment_design.pdf`

**Part 1 — Permissionless Calibration & Replica Construction**
- Build a high-fidelity DT of the **Ethereum mempool**, calibrated against **BlockSim** as the simulated baseline
- BlockSim provides: transaction lifecycle (pool → gossip → gasPrice selection), granular control (topology, node hashrate, latencies), economic simulation (miner incentives, block rewards)
- Builder process is a **bilevel optimization**:
  - Upper level — *LLM as Architect*: analyzes protocol specs (e.g., EIP-1559) to define DT structural components, ensuring architectural compliance
  - Lower level — *NSGA-II as Calibrator*: multi-objective optimization over continuous params (latency, hashrate) to match the BlockSim benchmark with minimal discrepancy

**Part 2 — "What-If" Scenarios & Downstream Optimization**
Treat calibrated DT as a parametric function `f(limit, t)`. Four application slots:

1. **2.1a Congestion & Scaling (Gas Wars)**
   - LLM as Bottleneck Analyst — summarize nature of bottlenecks (volume spikes vs. contract complexity)
   - NSGA-II as Stress Searcher — find "breakdown points" and max throughput under varying mempool constraints

2. **2.1b Adversarial & Illicit Behavior Injection**
   - LLM as Fingerprint Detective — identify micro-anomalies, define them as "illicit fingerprints"
   - NSGA-II as Boundary Explorer — find covert/disruptive attack configs → critical stability thresholds

3. **2.2a MEV Strategy Optimization**
   - LLM as Strategy Explainer — tx-ordering semantics, slippage exploitation
   - NSGA-II as Value Maximizer — optimal tx sequence → highest extractable value

4. **2.2b Transaction Inclusion Optimization**
   - Find minimum priority fees that guarantee inclusion within N blocks even under adversarial Phase 2.1 conditions

### 1.2 From the email thread (Mar 10–13)

Prof. Tang's sharpening across three replies:

- **Mar 11** — post-PBS searchers build bundles; builders include tx+bundles → relays → proposers. Suggests "DT can serve for searcher/builder (these two roles can be merged)."
- **Mar 12** — raises the flagship research question: *can LLM find high-MEV blocks in <12s (interblock slot time)?* The 12s constraint matters because a proposer who rejects the builder's block must find a better one themselves without exceeding 12s (else risk being slashed). If yes, "would trigger further research beyond PBS to deal with MEV."
- **Mar 13** (clarification) — "Currently you can forget about searcher/builder." Narrow scope to:
  1. DT for the Ethereum mempool
  2. MEV-finding in <12s as the application, benchmarked against MEV-boost
  3. Bonus: conflict resolution among multiple profitable bundles — AI may solve quickly

**Net scope for the paper:** (a) calibrated DT of ETH mempool against BlockSim; (b) MEV optimization in <12s as the primary application that would challenge PBS design.

---

## 2. Part 1 detailed analysis — DT + BlockSim calibration

### 2.1 What the repo already provides

| Capability | Location | Notes |
|---|---|---|
| **Bilevel builder pattern** | `DESIGN.md` §"Bilevel Interpretation And Boundaries" + `src/dt_builder_backend/builder/stage2/orchestrator.py:140` (`run_design_loop`) | Exactly matches the doc's "LLM Architect + NSGA-II Calibrator" split. |
| LLM as Architect (upper) | `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py` + shipped codex persona assets (`app_bundle/codex/agents/request_planner.toml`, `component_author.toml`) | Codex workers author skeleton components under compiler-owned contracts; the TOMLs are deployed assets, not empirical proof of runtime sub-agent dispatch. |
| NSGA-II as Calibrator (lower) | `src/dt_builder_backend/optimization/mixed_nsga2.py:653` (`run_mixed_nsga2`) | Mixed-variable NSGA-II, SBX crossover, polynomial mutation, feasibility-first dominance, Latin Hypercube seeding. |
| Mempool handler | `src/dt_builder_backend/runtime/handlers/mempool.py` | Registered in `BASE_NODE_HANDLERS` at `runtime/handlers/__init__.py:32-52` (19 handlers total in canonical timeline order). |
| Transaction-lifecycle handlers | `runtime/handlers/{network,oracles,market_participants,mempool,mev_pbs,consensus,execution,state_commit,...}.py` | The 19-handler timeline covers the flow described in the doc. |
| Fee market / gas dynamics | `runtime/handlers/` — fee_market referenced in family seeds; `component:fee_market` is a required component in `family-bitcoin` and optional in `family-evm-*` | Present but needs per-family activation. |
| EVM family scaffolding | `app_bundle/seeds/family-evm-pos.json` (priority 10), `family-evm-pow.json` (priority 8), plus `reference-family-evm-pos/SKILL.md` and `reference-family-evm-pow/SKILL.md` | Both PoW and PoS archetypes are already seeded with canonical/required component lists and allowed replacement seams. |
| Calibration metric | `src/dt_builder_backend/evaluation/scoring.py:16` (`score_against_baseline`) → computes `blocksim_fit_error` (mean relative error) | **The metric's name is literally `blocksim_fit_error`** — the design doc and the code are aligned on terminology. |
| Baseline-matching eval loop | `src/dt_builder_backend/evaluation/runner.py:57` (`evaluate_configuration`) wraps sim result + baseline KPIs | Called per genome inside NSGA-II. |
| Baseline KPI ingestion | `src/dt_builder_backend/builder/stage1/input_preparation/connectors/baseline.py`, `trace.py` | Already parses baseline KPI JSON + trace data. |

### 2.2 What's missing for Part 1

1. **BlockSim adapter / driver — the critical gap.** Nothing in the repo imports, shells out to, or parses output from BlockSim (github.com/maher243/BlockSim or any other). Current calibration uses a pre-captured `baseline_kpis.json` delivered via `InputBundle.baseline_kpis_path`. To execute Part 1's calibration loop you need one of:
   - **Option A (offline):** run BlockSim separately, capture trace + KPIs in the expected JSON shape, feed via `InputBundle.baseline_kpis_path` and `InputBundle.trace_path`. Simplest, most decoupled. Requires a trace-format adapter.
   - **Option B (in-process):** add a `runtime/backend_registry.py` backend entry `"blocksim"` that wraps BlockSim as an alternative to the default `"core"` backend. The scaffolding is at `runtime/backend_registry.py:9` (`REGISTERED_BACKENDS = (CORE_BACKEND,)`) — only one backend is currently shipped.
   - **Option C (as-baseline):** keep `"core"` as the DT runtime but call BlockSim inside `packages/preflight.py` or a new `packages/baseline_blocksim.py` to produce fresh baseline KPIs per experiment.
   Recommended: **Option A for the paper** (cleaner separation; BlockSim stays upstream; avoids intertwining Python dependencies).

2. **Mempool-specific parameter surface is thin.** `src/dt_builder_backend/catalog/defaults.py:15-17` has only:
   ```python
   DEFAULT_STAGE1_PARAMETER_BOUNDS = {"consensus.slot_duration_sec": (8, 16)}
   ```
   For mempool calibration the paper needs (at minimum) gossip fan-out, propagation latency percentiles, per-node hashrate, mempool capacity, gasPrice distribution, eviction/replacement thresholds. These must be added to:
   - `catalog/parameter_registry.py` (registry entries)
   - The relevant chain profile JSONs under `catalog/profiles/`
   - `family-evm-pos.json` / `family-evm-pow.json` seeds' `draft_seed.parameter_bounds`
   Effort: ~1 day of additive edits + 1 test.

3. **EIP-1559 spec input path.** The doc's upper-level LLM "analyzes protocol specifications (e.g., EIP-1559)." The research CLI accepts `--attachment` (see `src/dt_builder_research/cli.py:191` → `run_build`) and `experiments/packs/phase_e/scenario_1_execution_replacement.json` demonstrates the schema. Pointing the codex `request_planner` at an EIP-1559 markdown attachment is within scope — no new code required, just an experiment pack. Effort: trivial.

### 2.3 Part 1 effort estimate

| Task | Effort |
|---|---|
| BlockSim trace ingester (Option A): one Python file that converts BlockSim CSV/JSON output → `baseline_kpis.json` + `trace.json` matching the `InputBundle` schemas | 1–2 days |
| Mempool parameter surface expansion | 1 day |
| EIP-1559 attachment + experiment pack | 0.5 day |
| End-to-end smoke test: run BlockSim → capture → feed into `run_build` → verify `blocksim_fit_error` converges | 1 day |
| **Total** | **~4–5 days** |

---

## 3. Part 2 detailed analysis

### 3.1 Part 2.1a — Gas Wars (congestion & scaling stress search)

**What the paper needs**
- LLM Bottleneck Analyst role — takes sim logs, summarizes bottleneck nature
- NSGA-II Stress Searcher — finds breakdown points / max throughput under mempool constraints

**Repo support**
- NSGA-II can target any scoring objective declared in a `scoring_plan`. Current objectives are all fit-metric-oriented. Adding `maximize_throughput_until_degradation` is a new scoring plan plus a new constraint (`output_quality ≥ threshold`).
- `packages/scoring.py` already supports DSL-compiled scoring plans and `evaluate_scoring_plan` (used in `mixed_nsga2.py:254-321`).
- No pre-built "bottleneck analyst" prompt pack — would reuse codex `evaluation_reviewer` agent with a new skill (e.g., `capability-congestion-analysis`).

**Missing**
- One new scoring plan (stress-search objective)
- One new skill SKILL.md + seed (`capability-congestion-analysis.json`)
- An attachment/experiment-pack template for gas-war scenarios

**Effort:** ~2 days

### 3.2 Part 2.1b — Adversarial & illicit behavior

**What the paper needs**
- LLM Fingerprint Detective — identify micro-anomalies, define "illicit fingerprints" in natural language
- NSGA-II Boundary Explorer — find covert/disruptive attack configs

**Repo support**
- `src/dt_builder_backend/runtime/custom_components/` is the perfect injection seam for adversarial handlers — it supports LLM-authored handler code with AST safety checks, restricted builtins, signature validation, dry-run, verifier gating (`validator.py:330-331` is where the in-process `exec` lives).
- Current validator explicitly hardens against mis-authored components — this is the same machinery needed to host adversarial injections safely.

**Missing**
- `capability-adversarial-injection` skill + seed
- Fingerprint-Detective agent prompt pack (can reuse `evaluation_reviewer` codex agent)
- Adversarial scoring plan (e.g., maximize deviation from baseline while remaining detection-silent below a threshold)
- Baseline "normal behavior" fingerprints to compare against

**Effort:** ~4 days (more prompt engineering than code)

### 3.3 Part 2.2a — MEV optimization within 12 seconds

**This is the flagship research question (Prof. Tang, Mar 12/13).**

**What the paper needs**
- LLM Strategy Explainer — semantic insights on transaction ordering / slippage
- NSGA-II Value Maximizer — rapidly converge on optimal tx sequence
- **12-second wall-clock budget** (interblock slot time)
- **Comparison against MEV-boost numbers** (the current PBS-era optimization tool)
- Bonus: resolve conflicts among multiple profitable bundles

**Repo support (partial)**
- Bilevel pattern fits conceptually
- NSGA-II supports discrete-choice variables (`mixed_nsga2.py:54` `DiscreteChoice` dataclass)
- `runtime/handlers/mev_pbs.py` models MEV/PBS dynamics (exists but behavior not independently verified in this pass)
- Codex orchestrator agents can play the "Strategy Explainer" role with a new skill

**Missing — four distinct gaps**

#### Gap 3.3.1 — Permutation genome

Transaction ordering is a **permutation problem** (pick K ordered txs from N candidates). Current `optimization/_genome.py` operates on:
- Continuous parameter bounds (`parameter_bounds` dict)
- Discrete choices (one option per `DiscreteChoice` entry)

It does **not** support permutations. Options:
- Add a `PermutationChoice` type alongside `DiscreteChoice`, with PMX/OX crossover and swap mutation in `_operators.py`
- Encode as index vector + penalty for duplicates (easier to bolt on but wastes search effort)

The cleaner path is a new genome slot. Existing plumbing to touch:
- `optimization/_types.py` (new class)
- `optimization/_genome.py` (new encode/decode methods)
- `optimization/_operators.py` (new crossover/mutation)
- `optimization/_selection.py` (no change — permutations are handled as ordered tuples)
- `optimization/mixed_nsga2.py` (integration point around `_evaluate_genomes`)

**Effort:** ~3 days including tests.

#### Gap 3.3.2 — Wall-clock budget enforcement

Current optimizer is budget-free in wall-clock terms. It iterates `max_generations × population_size` regardless of time (`mixed_nsga2.py:704-712` default = 12 pop × 3 gen = 36 evaluations).

For the 12s constraint we need:
- A `max_wall_clock_seconds` knob in `DesignLoopConfig` and `run_mixed_nsga2`
- Early termination check after each generation (or each genome) that preserves the best-so-far
- A `time.monotonic()` clock passed into the optimizer (so tests can mock it)

Where to add it:
- `optimization/mixed_nsga2.py:653` `run_mixed_nsga2` signature
- `builder/stage2/orchestrator.py` `DesignLoopConfig` (already at line 111)
- New test: `test_optimization_nsga2.py::test_max_wall_clock_terminates_early`

**Effort:** ~1 day.

#### Gap 3.3.3 — Parallel genome evaluation

Confirmed during verification pass: `mixed_nsga2._evaluate_genomes` at `optimization/mixed_nsga2.py:462` uses a plain Python `for` loop. worker-2 flagged this; I verified.

For 12-second MEV experiments this is fatal: each genome evaluation triggers (a) simulation run (tens to hundreds of ms) and (b) potentially a codex worker turn (seconds). Sequentially, population=12 × gen=3 × 1s per eval ≈ 36 seconds — already 3× over budget.

Options:
- **ProcessPoolExecutor** over sim-only genome batches. Simulation is deterministic and pure; embarrassingly parallel. Codex calls stay on the main thread.
- **Async subprocess for codex workers** — but this requires rewriting `src/dt_builder_research/app_server.py` (currently blocking JSON-RPC). Big change.
- **Pre-computed LLM guidance** — run codex once at the start of the 12s window to rank/shortlist candidate tx subsets, then pure NSGA-II over the shortlist with parallel sim eval. This is likely the right architecture for the paper.

Where to add it:
- `optimization/mixed_nsga2.py` `_evaluate_genomes` — introduce an optional `executor: concurrent.futures.Executor | None`
- `builder/stage2/orchestrator.py` — wire a pool in `DesignLoopConfig` with sensible default

**Effort:** ~2–3 days including serialization boundary work (genomes must be pickleable through process boundaries) and a test that verifies determinism under parallel eval.

#### Gap 3.3.4 — MEV-boost baseline + conflict resolution

Two sub-gaps under one heading:

- **MEV-boost baseline data.** No MEV-boost dataset is bundled. Need either (a) a captured dataset of MEV-boost-produced blocks + their extractable value per slot (from mev-boost-relay logs or flashbots data API), or (b) a synthetic generator. The paper's claim is "compare with MEV-boost numbers" — this needs a concrete comparison table in the results.
- **Conflict resolution.** Prof. Tang's bonus point. Bundles can conflict (same state access, same nonce, same UTXO). NSGA-II with pure permutation encoding doesn't natively handle conflict graphs. Options:
  - Pre-filter conflicting bundles into non-conflicting subsets via a greedy or SAT pass, then let NSGA-II search ordering within a subset
  - Use an LLM pass to propose conflict-free merged bundles, then NSGA-II over the merged set (matches Prof. Tang's "AI may solve quickly" hint)

**Effort:** ~4–6 days depending on whether the dataset comes from a live service or a file capture, and whether conflict resolution is greedy or LLM-mediated.

#### 3.3 MEV total effort

| Gap | Effort |
|---|---|
| 3.3.1 Permutation genome | 3 days |
| 3.3.2 Wall-clock budget | 1 day |
| 3.3.3 Parallel evaluation | 2–3 days |
| 3.3.4 MEV-boost baseline + conflict layer | 4–6 days |
| End-to-end 12s MEV experiment pack + scoring plan | 1 day |
| Benchmark notebook / results harness | 2 days |
| **Total** | **~13–16 days** |

### 3.4 Part 2.2b — Transaction inclusion minimum fee

**What the paper needs**
- Find min priority fee that guarantees inclusion within N blocks under adversarial conditions

**Repo support**
- This is a constrained minimization. Current `optimization/constraints.py:48` (`evaluate_constraints`) supports hard constraints.
- Objective: minimize `priority_fee`; constraint: `inclusion_probability ≥ 1 - epsilon` over N blocks.

**Missing**
- A scoring plan that exposes `inclusion_probability_within_N_blocks` as a measurable metric — requires either a new KPI extractor (in `catalog/kpi_extractors.py`) or a simulation post-processor
- An adversarial-conditions fixture (reuses Part 2.1b output)

**Effort:** ~2 days (after 2.1b is done)

---

## 4. Cross-cutting gaps / engineering concerns

### 4.1 Sequential evaluation is the primary perf bottleneck

`optimization/mixed_nsga2._evaluate_genomes:462` is sequential. This is already documented in:
- `docs/maintenance/large-function-backlog.md` (indirectly)
- `DESIGN.md` §"Remaining Follow-Ups"
- `findings.md` Phase 6 (by worker-2)

The 12-second MEV experiment makes this a hard blocker. Every other experiment can live with sequential evaluation; the MEV experiment cannot.

### 4.2 Large core functions are deferred refactor targets

Per `docs/maintenance/large-function-backlog.md`:
- `_register_all_kpis` 645 lines
- `_build_registry` 465 lines
- `optimize.run` 419 lines
- `_build_candidate_v2` 386 lines
- `run_build` 333 lines

These don't block the paper experiments directly but raise the risk that research-driven edits (new KPIs, new scoring plans) will be harder than they need to be. Recommend doing targeted small refactors only on the functions you need to change for the paper.

### 4.3 Installed-package path: research-checkout-oriented, not hard-broken

`src/dt_builder_research/backend.py:8-23` — `project_root()` walks up looking for a `pyproject.toml` plus `src/dt_builder_research` sibling; if nothing is found it **falls back to `Path.cwd().resolve()`**. In parallel, `pyproject.toml` `[tool.setuptools.package-data]` ships the bundled app_bundle, catalog manifests, and chain profiles as installed data (`pyproject.toml:32-48`), and `tests/test_packaged_install.py` + `tests/test_wheel_contents.py` exercise the wheel path.

So the installed path is **not hard-blocked** — earlier summaries that framed it that way were too absolute. What remains is a **research-checkout-oriented design choice**: `src/dt_builder_research/catalog.py` still builds paths like `project_root / "app_bundle" / "seeds"` (per `EXTERNAL_REVIEW_VERIFICATION.md` claim 2, which was partially confirmed), which means without a source tree the research layer's catalog relies on the cwd fallback rather than `importlib.resources`. For the paper this means: wheel-only reproduction works for the backend engine path but is more brittle for the research CLI path. Not a research blocker. Worth a cleanup if the paper's artifact-evaluation step asks for a clean `pip install` reproduction.

### 4.4 Latent `optimization/` import bugs (maintenance snapshot, 2026-04-17)

Per `.omc/research/bugs-to-fix.md` §1 (ISSUE-001/002/003): on an earlier working tree, `_genome.py`, `_operators.py`, `_evaluation.py` referenced `SkeletonContract`/`DiscreteChoice` without imports — a latent `NameError` under runtime annotation introspection. As of **2026-04-17** these were fixed via a new `src/dt_builder_backend/optimization/_types.py` that hosts `DiscreteChoice` as the single source of truth, with `_genome.py:8-9`, `_operators.py:8`, `_evaluation.py:7`, and `mixed_nsga2.py:42` all importing from it. ✅ **Current at 2026-04-17; treat as a maintenance-state observation, not a stable architectural property** — re-verify if the file layout shifts.

### 4.5 Only one runtime backend shipped

`src/dt_builder_backend/runtime/backend_registry.py:9` — `REGISTERED_BACKENDS = (CORE_BACKEND,)`. No `"blocksim"` backend. If the paper prefers Option B from §2.2 item 1, this is the extension point.

### 4.6 No pytest markers, no coverage config, no linter in CI

`pyproject.toml` has no `[tool.pytest.ini_options]`, `[tool.coverage.*]`, `[tool.ruff]`. Only `black` is in dev deps (installed but not invoked). `pytest --strict-markers` would fail because `DT_RUN_LIVE_REDESIGN_TESTS` uses `@pytest.mark.skipif` without a declared marker.

For a paper repo, I'd strengthen CI before public release but it is not a research blocker.

---

## 5. Recommended work plan

Two feasible paper scopes; pick one:

### 5.1 Scope A — Tight paper (Part 1 + 2.1a + 2.1b + 2.2b, **defer 12s MEV**)

Total effort: **~12–15 days** of focused engineering.

Dependency order:

```
[ 1. BlockSim adapter + mempool param surface ]      (4-5 days)
             │
             ▼
[ 2. EVM-PoS family smoke-test end-to-end ]          (1 day)
             │
             ├───> [ 3a. 2.1a Gas Wars ]              (2 days)
             │
             ├───> [ 3b. 2.1b Adversarial ]           (4 days)
             │
             └───> [ 3c. 2.2b Inclusion min-fee ]     (2 days)
                           │
                           ▼
                   [ 4. Paper figures + tables ]      (2 days)
```

### 5.2 Scope B — Flagship paper (Scope A + **12s MEV as the headline experiment**)

Total effort: **~25–30 days**. Adds §3.3 work (13–16 days).

Parallelizable phases:

```
[ 1. BlockSim adapter + mempool surface ]     ─┐
                                                │
[ 2. Permutation genome (§3.3.1)         ]     │  These three
                                                │  can run in
[ 3. Wall-clock budget (§3.3.2)          ]     │  parallel with
                                                │  different
[ 4. Parallel evaluation (§3.3.3)        ]     ─┘  engineers
                        │
                        ▼
                [ 5. Integrated 12s MEV smoke test + MEV-boost baseline (§3.3.4) ]  (4-6 days)
                        │
                        ▼
                [ 6. Scope A experiments on top of new optimizer capabilities ]     (as §5.1)
                        │
                        ▼
                [ 7. Paper figures + tables ]                                        (3 days)
```

### 5.3 Recommendation

Given Prof. Tang's explicit framing of MEV-in-12s as the research lever that "would challenge PBS design," **Scope B** is the impactful choice. If timeline pressure forces a cut, Scope A still produces a publishable paper on "LLM-driven DT calibration for blockchain mempool dynamics" using the bilevel architecture that already exists.

---

## 6. Risks & open questions

1. **12s budget feasibility.** Even with parallel eval, whether NSGA-II can find near-optimal MEV blocks from realistic Ethereum mempool sizes (thousands of pending txs) within 12s is genuinely unknown. The paper is an empirical study of this question — the engineering above provides the platform, but the result could be negative. That would still be a publishable finding (i.e., "why PBS exists as an engineering necessity").

2. **MEV-boost comparison dataset.** Live Flashbots data access may require coordination. Suggest starting data-capture work early.

3. **LLM latency in the inner loop.** Codex calls at `xhigh` effort can take 10–60 seconds. Putting LLM on the inner loop of the 12s window is likely infeasible — the design must use LLM for pre-flight shortlisting, not per-iteration guidance.

4. **BlockSim fidelity to 2026 Ethereum.** BlockSim is community-maintained. Its model of post-Merge Ethereum (PoS, EIP-1559, etc.) may or may not be current. Verify before committing to Option A.

5. **Reproducibility for reviewers.** Per §4.3, a wheel install doesn't currently suffice. Consider a Docker image bundling everything (repo + BlockSim + MEV-boost replay data) for the paper artifact.

6. **Contradictions between audit docs.** Per `.omc/research/bugs-to-fix.md` §4, two audit-doc disagreements were traced to stale claims and are not real bugs. Not a research blocker.

---

## 7. Summary table — what to touch per part

| File / area | Part 1 | 2.1a | 2.1b | 2.2a (MEV) | 2.2b |
|---|---|---|---|---|---|
| `runtime/handlers/` | — | — | — | — (maybe) | — |
| `runtime/custom_components/` | — | — | ✏ add adversarial injection patterns | — | — |
| `runtime/backend_registry.py` | ✏ (Option B only) | — | — | — | — |
| `catalog/parameter_registry.py` | ✏ expand surface | — | — | ✏ tx-ordering keys | — |
| `catalog/profiles/evm-pos.json` (+ evm-pow) | ✏ | — | — | ✏ | — |
| `catalog/kpi_extractors.py` | — | ✏ breakdown-point KPI | — | ✏ extractable-value KPI | ✏ inclusion-prob KPI |
| `catalog/governance/` | — | — | — | — | — |
| `builder/stage2/orchestrator.py` | — | — | — | ✏ wall-clock config | — |
| `optimization/_types.py` | — | — | — | ✏ PermutationChoice | — |
| `optimization/_genome.py` | — | — | — | ✏ permutation encode/decode | — |
| `optimization/_operators.py` | — | — | — | ✏ PMX/OX + swap mutation | — |
| `optimization/mixed_nsga2.py` | — | — | — | ✏ wall-clock + parallel eval | — |
| `packages/scoring.py` | — | ✏ stress-search plan | ✏ covert-attack plan | ✏ MEV maximization plan | ✏ min-fee plan |
| `app_bundle/seeds/` | — | ✏ capability-congestion | ✏ capability-adversarial | ✏ capability-mev (expand) | — |
| `app_bundle/skills/` | — | ✏ bottleneck-analyst | ✏ fingerprint-detective | ✏ strategy-explainer | — |
| `experiments/packs/` | ✏ paper_part1_blocksim_calibration | ✏ paper_part2_gas_wars | ✏ paper_part2_adversarial | ✏ paper_part2_mev_12s | ✏ paper_part2_inclusion |
| NEW `paper_experiments/scripts/blocksim_adapter.py` | ✏ create | — | — | — | — |
| NEW `paper_experiments/scripts/mev_boost_baseline.py` | — | — | — | ✏ create | — |
| NEW tests under `tests/` | ✏ | ✏ | ✏ | ✏ | ✏ |

---

## 8. Next actions

If the user agrees with Scope A or Scope B, the immediate next step is to:
1. Create a phase plan as a new section in `task_plan.md` (the planning-with-files harness will track progress).
2. Draft the `blocksim_adapter.py` skeleton first — it unblocks everything else and requires no changes to the engine.
3. Add one experiment pack (`experiments/packs/paper_part1_blocksim_calibration/`) as the end-to-end target for the adapter.

This document is the current capability assessment baseline for the paper experiments. Any subsequent engineering plan should cite sections here rather than re-analyzing the scope from scratch.

---

## Review Comments (2026-04-18)

I checked this document carefully against the current working tree.

### Overall verdict
This is a **strong capability/gap memo** and is materially more accurate than `findings.md` as a statement about whether the repo can support the paper experiments. I agree with its **high-level conclusion**: the repo is a good substrate for the DT/calibration part of the work, but only a **partial** substrate for the full ETH-mempool + MEV-in-12s research program.

### What looks solid
- The bilevel framing is well-supported by the codebase:
  - LLM-driven upper layer in `dt_builder_research` / Stage 0/1 orchestration
  - NSGA-II lower layer in `src/dt_builder_backend/optimization/mixed_nsga2.py`
- The repo does clearly expose a `blocksim_fit_error`-centered optimization vocabulary.
- The statement that only one shipped runtime backend exists is correct (`runtime/backend_registry.py`).
- The statement that `_evaluate_genomes` is sequential is correct.
- The statement that a real BlockSim adapter/driver is missing is correct.
- The statement that the email thread narrows the original proposal toward a mempool-DT + MEV-under-12s application is correct.

### Important caveats / corrections
1. **The percentage support estimates are judgment calls, not measured metrics.**  
   Values like "~80% structural fit" and "~25%" are reasonable qualitative estimates, but they should be read as editorial judgments, not benchmarked measurements.

2. **Section 4.3 should be softened.**  
   Saying the installed-package path is still "source-checkout preferred" is directionally fair, but the current code is less brittle than that wording suggests. `project_root()` in `src/dt_builder_research/backend.py` prefers a source checkout when present, but falls back to `cwd`; package-data shipping and install tests also exist. So this is better described as a **research-checkout-oriented design choice**, not a clean proof that installed-package reproducibility is blocked.

3. **Section 4.4 is time-sensitive.**  
   The note about three latent optimization bugs being fixed is fine as a snapshot of the current working tree, but it is a maintenance-state observation, not a stable architectural fact. It should stay clearly time-scoped.

4. **The document relies on `.omc/*` and `findings.md` artifacts as inputs.**  
   Those can be useful context, but they are not as authoritative as direct source citations. For long-term maintainability, direct code/test references should remain primary and research-note artifacts should remain secondary.

5. **Some viewers may still render punctuation poorly.**  
   The source file is UTF-8, but if this document is going to be shared externally or reused in tooling with inconsistent encoding defaults, an ASCII-clean export may still be useful for readability.

### Bottom-line comment
I would keep this document as a **paper-experiment capability assessment**, not as a bug tracker. As a capability memo, it is broadly sound and useful. Before using it as a formal engineering plan, I would:
- consider an ASCII-clean export for tools with weak UTF-8 rendering,
- soften the installed-package wording,
- mark the percentage estimates as qualitative,
- and keep any current-working-tree fixes explicitly time-scoped.

---

## Response to Review Comments (2026-04-18)

Each reviewer point was checked against source before the doc was revised.

1. **Percentages marked as qualitative** — accepted. Added a disclaimer directly under the Section 0 table and labeled the support column as heuristic.
2. **Section 4.3 softened** — accepted and verified. Confirmed `src/dt_builder_research/backend.py:23` falls back to `Path.cwd().resolve()` when no repo root is found, and `pyproject.toml:32-48` ships installed package-data. Section 4.3 was rewritten to describe the actual current behavior (research-checkout-oriented, not hard-broken).
3. **Section 4.4 time-scoped** — accepted. Section 4.4 now explicitly dates the fix to 2026-04-17 and labels it a maintenance-state observation.
4. **Source authority clarified** — accepted. A `Source authority:` line was added to the header making primary `file:line` citations authoritative and `.omc/*` + `findings.md` secondary internal context.
5. **Encoding/readability note** — partially accepted. No source-file Unicode rewrite was applied, because the document is already UTF-8 on disk and the body is readable in UTF-8-aware tools. However, the review concern is fair for downstream tooling with weak encoding defaults, so an ASCII-only export remains a reasonable optional deliverable if this memo is circulated in a more fragile environment.
