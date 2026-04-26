# Phase 1 — Foundations (detailed plan)

> Planning only — no production code. See [`00_META_PLAN.md`](./00_META_PLAN.md) for cross-cutting rules, source-of-truth docs, and locked-in decisions.

## 0. Implementation status note

**Status (2026-04-22):** Phase 1 was implemented through the normalized execution artifact at [`.omx/plans/prd-phase1-foundations-implementation.md`](../.omx/plans/prd-phase1-foundations-implementation.md), not by following every detailed sketch in this source plan literally.

Use this file as:

- the original Phase 1 planning rationale,
- a record of intended scope and sequencing,
- historical context for why the normalized Phase 1 PRD exists.

Use the normalized PRD plus the landed code/tests as the **authoritative as-built source** for implementation details.

Important clarifications:

1. The detailed code sketches below are historical planning sketches, not guaranteed as-built code shapes.
2. The delivered Phase 1 scope includes B1, B3, B6, C1, F-lite, B7a, and F0.
3. **C2 / Wave 8b candidate-app-server concurrency was explicitly deferred to Phase 3** during implementation normalization and is not part of the completed Phase 1 scope.

## 1. Goal

Phase 1 establishes the performance, maintainability, and installation baseline for `dt_builder_research`. Three foundation gaps close here: (1) wheel-install path brittleness due to hardcoded `src/` layout assumptions (B1 — [`architecture.md`](../architecture.md) §15.1 H1); (2) five large functions (each ≥300 lines) that block refactoring (B3 — architecture.md §15.1 M3); and (3) absence of measured performance telemetry (B6 — architecture.md §15.4). Alongside, Phase 1 adds process parallelism to the two most expensive inner loops — NSGA-II genome evaluation (C1 — architecture.md §8.7) and outer-candidate iteration (C2 — architecture.md §4) — and installs deterministic CI discipline (F-lite). All changes land behind feature flags; no-flag builds continue to work (per [`META_PLAN §5.2`](./00_META_PLAN.md#52-back-compat-contract)). Phase 1 unblocks Phase 2 by (a) providing the instrumentation needed to validate that `𝒜_global` and hypervolume actually improve runs, and (b) making the codebase small-enough-chunked that the Phase 2 refactors don't collide with unrelated giant functions.

**Implementation note.** In the delivered Phase 1 scope, C1 landed and C2 was deferred to Phase 3.

Phase 1 should also start the B7 unification work as migration groundwork, not deletion: inventory the legacy structured/compatibility-lane callers, add warnings on the old helper surfaces, and establish one canonical package-authoring path so Phase 2 and Phase 3 stop deepening dependence on duplicate backend lanes.

Phase 1 should also start the app-server boundary-hardening work for the current research path: add baseline protocol/startup regression coverage around `app_server.py`, freeze the currently shipped prompt schemas, add parser-robustness tests, and introduce an initial Codex-version preflight so prompt/schema/protocol drift is not left entirely to a late Phase 4 hardening pass.

## 2. Scope

| Axis | Item | Phase 1 subsection |
|---|---|---|
| B | B1 install-aware paths | §4.1 |
| B | B3 large-function refactors | §4.2 – §4.6 |
| B | B6 measured benchmark harness | §4.7 |
| C | C1 parallel `_evaluate_genomes` | §4.8 |
| C | C2 parallel candidate loop | §4.9 *(deferred to Phase 3 in implemented scope; see status note above)* |
| F | F-lite CI matrix + markers + linters | §4.10 |

| B | B7a legacy-lane migration groundwork | Â§4.11 |

Additional Phase 1 scope note: this phase also includes F0 app-server boundary hardening groundwork, covered in Section 4.12.

## 3. Dependencies

- **Upstream:** None. Phase 1 is self-contained.
- **Downstream:** Phase 2 (methodology core) and Phase 3 (three-axis + Codex) depend on Phase 1's bench harness, parallelism, and refactors. Phase 4 consumes Phase 1's install-aware paths for wheel/pre-commit work.

Phase 4 still owns final legacy-lane deletion, but Phase 1 should own the caller inventory, warning scaffolding, and canonical-path groundwork so later phases do not keep layering features onto the wrong surfaces.

Phase 4 still owns the *full* F-strict completion, but Phase 1 should own the first hardening pass on the app-server boundary so later phases do not deepen dependence on an unguarded orchestration edge.

## 4. Concrete work items

### 4.1 B1 — install-aware paths

**Affected code:**
- `src/dt_builder_research/backend.py:8-23` (`project_root` fallback)
- `src/dt_builder_research/catalog.py:45-56` (hardcoded `src/` fallback for profiles/components)
- Reference: `src/dt_builder_backend/_paths.py:65-76` already install-aware via `app_bundle_layout(__file__)`

**Design intent.** Current implementation assumes a repo checkout is the deployment unit. When installed as a wheel, both `backend.py` and `catalog.py` fail because they hardcode `src/` paths that don't exist in site-packages. Replace hardcoded fallbacks with `importlib.resources` (Python 3.11+) while preserving repo-mode behavior.

**API sketch:**

```python
# backend.py:project_root()
def project_root(start: str | Path | None = None) -> Path:
    """Return repo root when available, else installed-package root."""
    current = Path(start or __file__).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file() and (
            candidate / "src" / "dt_builder_research"
        ).exists():
            return candidate
    # Installed mode fallback
    try:
        from importlib.resources import files
        pkg_files = files("dt_builder_research")
        return Path(str(pkg_files)).parent.parent
    except (ImportError, AttributeError):
        return Path.cwd().resolve()

# catalog.py:_load_profiles_install_aware
def _load_profiles_install_aware(self) -> tuple[ProfileReference, ...]:
    try:
        from importlib.resources import files
        profiles_root = Path(str(files("dt_builder_backend.catalog") / "profiles"))
    except (ImportError, AttributeError):
        profiles_root = self.catalog_root / "profiles"
    # ... load from profiles_root ...
```

**Test strategy.**
- Unit: `tests/test_backend_paths.py` — asserts `project_root()` returns correct location in repo and installed modes.
- Unit: `tests/test_catalog_install_aware.py` — asserts profiles/components load in both modes.
- Integration: extend `tests/test_packaged_install.py` to install the wheel, `cd /tmp`, run `dt-builder-research build ...`, assert success.

**Feature flag.** None (back-compat bug fix).

**Success criteria.**
- Wheel install + run from alternate cwd succeeds.
- No hardcoded `src/` paths remain in either module.
- CI matrix in F-lite exercises both modes.

**Rollback.** If install-aware path misbehaves in CI, the old hardcoded path stays reachable via `DT_ENGINE_LEGACY_PATHS=1` for one release cycle.

---

### 4.2 B3.1 — `_register_all_kpis` refactor (645 L → ≤150 L)

**Affected code:** `src/dt_builder_backend/catalog/spec/kpi_calculators.py:67` (start of `_register_all_kpis`).

**Design intent.** Split the monolith into family-based helpers. The `KPICategory` enum in `kpi_calculators.py:18` has **19** values (the registration taxonomy), but `calculate_all_kpis()` at `kpi_calculators.py:1065` only dispatches **14** calculator groups (per 2026-04-21 external audit §700). The refactor has two defensible targets:

- **Option A (taxonomy-aligned):** 19 `_register_*_kpis` helpers, one per `KPICategory` enum value; some helpers would be very small (1-3 registrations).
- **Option B (dispatch-aligned):** 14 helpers, one per dispatched calculator group; 5 enum values (whichever are unused in `calculate_all_kpis`) fold into the nearest related helper or into `_register_overall_kpis`.

**Recommendation:** Option A (taxonomy-aligned). Matches the registration tag space exactly, preserves discoverability for new KPIs, and accepts some small helpers as the cost of 1:1 enum correspondence. Option B is valid but creates a second taxonomy that must be kept in sync with the enum; the duplication is worse than a few short helpers.

Given Option A, each helper registers ~3 KPIs on average (60 registrations ÷ 19 categories).

```python
def _register_all_kpis(self) -> None:
    """Thin dispatch: ~30 lines. One call per KPICategory enum value (19 total)."""
    self._register_network_kpis()
    self._register_mempool_kpis()
    self._register_fee_market_kpis()
    self._register_mev_pbs_kpis()
    self._register_consensus_kpis()
    self._register_evm_kpis()
    self._register_state_kpis()
    self._register_da_kpis()
    self._register_staking_kpis()
    self._register_oracles_kpis()
    self._register_bridges_kpis()
    self._register_l2_kpis()
    self._register_ibc_kpis()
    self._register_protocols_kpis()
    self._register_programs_kpis()
    self._register_governance_kpis()
    self._register_mining_kpis()
    self._register_agents_kpis()
    self._register_overall_kpis()  # catches OVERALL per enum ordering; telemetry_coverage_ratio registers here (kpi_calculators.py:593 per audit §700)
```

*Note:* `calculate_all_kpis()` today dispatches only 14 of these 19 categories (audit §700 / `kpi_calculators.py:1065`). After Phase 1's refactor, a follow-up task in Phase 4 or later may consolidate the 5 enum values not currently dispatched — or extend `calculate_all_kpis` to dispatch all 19. That consolidation is **out of scope for B3.1**; the refactor only moves lines, not behavior.

**Test strategy.**
- Equivalence: before/after snapshot of registry `KPIDefinition` list must match byte-for-byte.
- AST invariant: new test asserts `_register_all_kpis` body is ≤30 lines and each `_register_*_kpis` ≤50 lines.
- Existing tests in `tests/test_catalog.py` must stay green.

**Feature flag.** None.

**Success criteria.** Dispatch ≤30 lines; each helper ≤50 lines; registry output unchanged.

---

### 4.3 B3.2 — `_build_registry` refactor (471 L → ≤150 L)

**Affected code:** `src/dt_builder_backend/catalog/reference_skills.py:180-650`.

**Design intent.** Split by chain family (5 families: bitcoin, evm_pos, evm_pow, solana, tendermint per architecture.md §7.8) — one builder per family, returning the family's `ReferenceSkill`. Dispatch tops a shallow composition that inserts each into the shared registry.

```python
def _build_registry() -> Dict[str, ReferenceSkill]:
    """Dispatch: ~20 lines."""
    registry: Dict[str, ReferenceSkill] = {}
    for builder in (
        _build_bitcoin_family,
        _build_evm_pos_family,
        _build_evm_pow_family,
        _build_solana_family,
        _build_tendermint_family,
    ):
        skill = builder()
        registry[skill.name] = skill
    return registry
```

**Test strategy.** Same pattern as B3.1: registry snapshot equivalence + AST ≤50 L per family builder.

**Success criteria.** Dispatch ≤20 lines; each family helper ≤100 lines.

---

### 4.4 B3.3 — `optimize.run` refactor (419 L → ≤150 L)

**Affected code:** `src/dt_builder_backend/app/commands/optimize.py:78-496`.

**Design intent.** Step-based split: input loading, config assembly, loop execution, output writing.

```python
def run(args: argparse.Namespace) -> int:
    """~40 lines dispatching the four steps."""
    skeleton, package = _load_inputs(args)
    config = _build_config(args, package)
    loop_result = _run_design_loop(skeleton, config)
    _write_outputs(args, loop_result)
    return 0
```

**Test strategy.** Existing `tests/test_backend_cli.py` exercises `optimize.run` end-to-end; add unit tests per helper; equivalence snapshot.

**Success criteria.** Dispatch ≤40 L; each step helper ≤150 L; all `test_backend_cli.py` tests pass.

---

### 4.5 B3.4 — `_build_candidate_v2` refactor (386 L → ≤150 L)

**Affected code:** `src/dt_builder_research/pipeline.py:257-643`.

**Design intent.** Split by candidate lifecycle: skill merge → prompt build → compile-repair loop → Stage-2 execution → record assembly.

```python
def _build_candidate_v2(...) -> SkeletonCandidateRecord:
    skills = _candidate_skills_v2(...)
    prompt = _candidate_prompt(...)
    compile_result = _candidate_compile_repair_loop(...)
    if compile_result.failed:
        return _failed_candidate_record(compile_result)
    stage2_result = _candidate_stage2_run(...)
    return _candidate_record(compile_result, stage2_result)
```

**Test strategy.** Existing `tests/test_pipeline.py` AST-based tests already assert `_build_candidate_v2` uses extracted helpers — tighten their bounds. Add unit tests per helper. FixtureAgent replay for end-to-end equivalence.

**Success criteria.** Dispatch ≤40 L; each helper ≤120 L; FixtureAgent-backed test produces byte-identical `candidate.json`.

---

### 4.6 B3.5 — `run_build` refactor (346 L → ≤150 L)

**Affected code:** `src/dt_builder_research/pipeline.py:645-990`.

**Design intent.** Split by phase (per architecture.md §3): init → intake → candidate loop → rank → mirror → deliverables write.

```python
def run_build(args) -> BuildResult:
    """~50 lines dispatching the six phases."""
    context = _run_build_init(args)
    request_pack = _run_build_intake(context)
    candidates = _run_build_candidate_loop(context, request_pack)
    winner = _run_build_rank(candidates)
    mirrored = _run_build_mirror(context, winner)
    return _run_build_deliverables(context, mirrored)
```

**Test strategy.** `tests/test_pipeline.py` AST-based invariants already exist — tighten their bounds. FixtureAgent replay for equivalence. Keep the 24 top-level test functions in `test_pipeline.py` all green.

**Success criteria.** Dispatch ≤50 L; each phase helper ≤120 L; FixtureAgent run produces byte-identical `run.json` + deliverables.

---

### 4.7 B6 — measured benchmark harness

**Affected code:**
- NEW: `bench/` directory (`__init__.py`, `replay.py`, `schemas.py`).
- NEW: `src/dt_builder_backend/optimization/_telemetry.py`.
- Instrumentation in `mixed_nsga2.py`, `pipeline.py`, `builder/stage2/loop/iteration.py`.

**Design intent.** Replace architecture.md §15.4 inference estimates with measured JSONL telemetry. Four granularities:

1. **Per-candidate:** `candidate_id, status, compile_time_ms, stage2_time_ms, total_time_ms`.
2. **Per-Stage-2 iteration:** `iteration_id, generation_count, pareto_size, time_ms`.
3. **Per-NSGA-II generation:** `generation_id, evaluation_count, crossover_time_ms, mutation_time_ms, selection_time_ms, feasible_count, hypervolume` (hypervolume becomes populated in Phase 2).
4. **Per-tick handler:** `handler_name, duration_ns` aggregated per simulation.

**API sketch:**

```python
# src/dt_builder_backend/optimization/_telemetry.py
@dataclass(frozen=True)
class GenerationTelemetry:
    kind: str = "nsga2_generation"
    generation_id: int
    timestamp_iso: str
    evaluation_count: int
    crossover_time_ms: float
    mutation_time_ms: float
    selection_time_ms: float
    constraint_violations: int
    feasible_solutions: int

def emit(path: Path | None, record: Any) -> None:
    if path is None:
        return
    with path.open("a") as f:
        f.write(json.dumps(asdict(record), default=str) + "\n")
```

**CLI / env:**
- `--bench-output DIR` on `dt-builder-research build` and `dt-engine optimize` (default off).
- `DT_BENCH_OUTPUT` env fallback.

**Replay tool:** `bench/replay.py <jsonl_dir>` computes summary statistics (median/p50/p95 per kind, wall-clock rollup per candidate).

**Test strategy.** Unit test `tests/test_telemetry.py` — round-trip JSONL write/read; determinism of timestamps under fixture clock. Integration test extends `tests/test_end_to_end_fixture.py` to assert `telemetry.jsonl` is produced and parseable.

**Success criteria.**
- `--bench-output DIR` produces valid JSONL.
- Replay tool summarises correctly.
- Overhead <1% when flag off (no-op paths).
- architecture.md §15.4 updated with measured timings from a reference run.

---

### 4.8 C1 — parallel `_evaluate_genomes`

**Affected code:** `src/dt_builder_backend/optimization/mixed_nsga2.py:471-511` (`_evaluate_genomes`).

**Design intent.** Replace the sequential `for continuous, categorical in genomes:` loop with a `ProcessPoolExecutor` fan-out. Each worker evaluates one genome with a deterministic seed derived as `seed + generation * population_size + genome_index`. The simulation lane inside each worker is deterministic given the seed.

**API sketch:**

```python
def _evaluate_genomes(
    skeleton,
    population,
    *,
    parallel_genomes: int = 1,  # NEW
    seed: int,
    generation: int,
    ...,
) -> List[EvaluationResult]:
    if parallel_genomes <= 1:
        return [_evaluate_one(g, seed=seed + i, ...)
                for i, g in enumerate(population)]
    with ProcessPoolExecutor(max_workers=parallel_genomes) as ex:
        futures = [
            ex.submit(_evaluate_one, g,
                      seed=seed + generation * len(population) + i, ...)
            for i, g in enumerate(population)
        ]
        return [f.result(timeout=EVAL_TIMEOUT) for f in futures]
```

**Test strategy.**
- Unit: `_evaluate_one` is picklable.
- Determinism: same seed + same population → same results regardless of `parallel_genomes`.
- Parity: serial and parallel produce byte-identical objective vectors (assert via existing `tests/test_optimization_nsga2.py`).
- Stress: 50-genome population, 4 workers, 3 generations — finishes in wall-clock ≤0.35× serial (target ≥80% of linear speedup).

**CLI / env:**
- `--parallel-genomes N` on build / optimize (default 1).
- `DT_PARALLEL_GENOMES` env fallback.

**Success criteria.**
- Parity test passes (serial == parallel for N=1).
- Determinism test passes (same seed, different N).
- Speedup ≥80% of linear on 4-core CI.

**Rollback.** Default remains serial; the feature flag gates the entire parallel path.

---

### 4.9 C2 — parallel candidate loop *(deferred to Phase 3 in implemented scope)*

**Implementation-status note.** This section records the original Phase 1 plan for candidate/app-server concurrency, but it was **not** landed as part of the completed Phase 1 implementation. During execution normalization, this work was moved out of Phase 1 and explicitly deferred to Phase 3. Keep this section as historical planning context, not as an implemented Phase 1 surface.

**Affected code:** `src/dt_builder_research/pipeline.py:run_build` candidate loop (architecture.md §3 step 3).

**Design intent.** Run up to `max_workers` candidates concurrently on separate Codex app-server subprocesses. The isolated `CODEX_HOME` machinery (`src/dt_builder_research/app_server.py:109-142`) already supports this; we just haven't exercised concurrent use. Each concurrent candidate gets its own `runtime_root` → own `CODEX_HOME` dir → own subprocess.

Because Codex app-server work is I/O-bound (network + subprocess waits), `ThreadPoolExecutor` is appropriate (simpler than processes).

**API sketch:**

```python
def _run_build_candidate_loop(context, request_pack, *, max_workers: int = 1):
    if max_workers <= 1:
        return [_build_candidate_v2(i, ...) for i in range(context.candidate_budget)]
    with ThreadPoolExecutor(max_workers=min(max_workers, context.candidate_budget)) as ex:
        futures = [
            ex.submit(_build_candidate_v2, i,
                      runtime_root=context.run_dir / f".codex-home-{i}",
                      ...)
            for i in range(context.candidate_budget)
        ]
        return [f.result(timeout=CANDIDATE_TIMEOUT) for f in as_completed(futures)]
```

**Test strategy.**
- FixtureAgent replay with N=1 (serial) → unchanged output.
- FixtureAgent-backed concurrent N=2 run → both candidates complete, artefact layout under `candidates/candidate_XX/` unchanged.
- Live-gated test under `DT_RUN_LIVE_REDESIGN_TESTS=1` runs 2 candidates concurrently.

**CLI / env:**
- `--max-workers N` on build (default 1).
- `DT_MAX_WORKERS` env fallback.

**Success criteria.**
- Serial and N=1 produce byte-identical outputs.
- Concurrent N=2 finishes in ≤0.6× serial wall-clock on the fixture suite.
- Each concurrent candidate gets its own isolated `CODEX_HOME`.

**Open sub-question (answered below in §6):** worker-concurrency ceiling.

---

### 4.10 F-lite — CI matrix + markers + linters

**Affected files:**
- `.github/workflows/repo-hygiene.yml`
- `pyproject.toml` (add `[tool.pytest.ini_options]`, `[tool.ruff]`, `[tool.black]`)
- New: `.pre-commit-config.yaml` (full F lands in Phase 4; Phase 1 adds a minimal one)

**Changes.**

```toml
# pyproject.toml additions
[tool.pytest.ini_options]
strict_markers = true
markers = [
    "dt_live_redesign: opt-in via DT_RUN_LIVE_REDESIGN_TESTS=1",
    "slow: long-running test",
    "e2e: end-to-end test with FixtureAgent",
]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.black]
line-length = 100
target-version = ["py311", "py312"]
```

```yaml
# .github/workflows/repo-hygiene.yml (sketch)
strategy:
  matrix:
    python-version: ["3.11", "3.12"]
steps:
  - uses: actions/setup-python@v5
    with:
      python-version: ${{ matrix.python-version }}
  - run: pip install -e '.[dev]'
  - run: ruff check src/ tests/
  - run: black --check src/ tests/
  - run: pytest --strict-markers ...  # existing slice
```

**Success criteria.**
- CI matrix runs on 3.11 and 3.12.
- `ruff check` and `black --check` pass on main.
- `pytest --strict-markers` passes (no unregistered markers).

---

### 4.11 B7a â€” legacy-lane migration groundwork

**Affected code / caller surface:**
- `src/dt_builder_backend/packages/pipeline.py`
- `src/dt_builder_backend/packages/compiler.py`
- `src/dt_builder_backend/app/commands/optimize.py`
- `src/dt_builder_backend/packages/quality_benchmarks.py`
- `src/dt_builder_backend/experiment_runner/pipeline.py`
- `tests/test_blocksim_part1_wrapper.py`, `tests/test_backend_packages.py`, `tests/test_pipeline.py`

**Design intent.** Start the B7 unification work early without deleting legacy helpers yet. Phase 1 should identify every caller, mark the legacy helper surfaces as deprecated, and establish one canonical package-authoring path so Phase 2 and Phase 3 stop layering new behavior onto `run_structured_stage1_pipeline`, `authored_package_from_stage1`, `authored_package_from_skeleton_payload`, and the `compatibility_lane` compile branch.

**Concrete outcomes.**
1. **Caller inventory.** Produce and maintain `docs/maintenance/legacy_lane_inventory.md` listing:
   - every in-repo caller of `run_structured_stage1_pipeline`
   - every in-repo caller of `authored_package_from_stage1` / `authored_package_from_skeleton_payload`
   - every code path that still depends on `compatibility_lane`
2. **Deprecation warnings.** Add `DeprecationWarning` to the legacy helper surfaces with references to the inventory doc.
3. **Canonical faÃ§ade.** Introduce one canonical package-authoring entry surface that later Phase 2/3 work must call, even if legacy helper bodies still exist behind it temporarily.
4. **Parity scaffolding.** Add at least one deterministic parity/shadow test over representative fixtures showing legacy and canonical authoring produce equivalent package/compile outputs for the covered cases.

**Why this belongs in Phase 1.**
- Phase 1 already touches `pipeline.py`, `optimize.py`, and the large-function refactors that otherwise keep duplicate authoring paths alive.
- Leaving all B7 work until Phase 4 means Phase 2/3 methodology work risks landing on top of duplicate backend lanes.
- Phase 4 should finish B7 as deletion; Phase 1 should start it as migration.

**Success criteria.**
- Inventory committed and reviewed.
- Deprecation warnings live on the legacy helper surfaces.
- At least one parity test green.
- No Phase 1 edit adds a new caller of the legacy authoring/structured-lane surfaces.

**Rollback.** Warnings can be muted or temporarily reverted if they create noise; deletion remains deferred to Phase 4.

---

### 4.12 F0 â€” app-server boundary hardening groundwork

**Affected code / caller surface:**
- `src/dt_builder_research/app_server.py`
- `src/dt_builder_research/prompts.py`
- `tests/test_app_server.py`
- NEW `tests/test_turn_parser_robustness.py`
- NEW `tests/fixtures/prompt_schemas/`

**Design intent.** Harden the orchestration boundary used by the main research path before later phases expand the prompt surface. Phase 1 should not wait until Phase 4 to begin protecting:
- current `thread/start` / `turn/start` behavior
- current JSON extraction and schema validation behavior
- current prompt schemas for the prompts that already exist today
- baseline version compatibility of the Codex app-server executable

**Concrete outcomes.**
1. **Prompt-schema snapshots for existing prompts only.**
   - Capture snapshots for the currently shipped prompt packs (`request_pack`, `skeleton_draft`).
   - Add a minimal schema-registry helper so tests can compare live schema to fixture.
2. **Parser robustness tests.**
   - Add deterministic tests covering fenced JSON, malformed JSON, BOM/whitespace, and common drift cases for current structured-output parsing.
3. **App-server startup / protocol tests.**
   - Extend `tests/test_app_server.py` around startup invalid JSON, missing IDs, unsupported server requests, and strict failure modes.
4. **Initial version preflight.**
   - Add a minimal Codex-version compatibility guard in `app_server.py`.
   - Phase 4 can later consolidate the source of truth for the minimum version into the shipped config and CI policy.

**Why this belongs in Phase 1.**
- The app-server boundary is already used by the main research path.
- Phase 2 and Phase 3 will expand prompt/orchestration usage; they should build on a guarded boundary, not an unguarded one.
- This is the boundary equivalent of Phase 1’s other foundational refactors and test hardening work.

**Success criteria.**
- Baseline schema snapshots exist for the currently shipped prompts.
- Parser-robustness tests exist and cover current known drift/failure cases.
- `tests/test_app_server.py` explicitly covers startup/protocol failure paths beyond the current minimal surface.
- A minimal version-preflight path exists and is regression-tested.

**Rollback.** Snapshot updates are explicit and reviewable; version-preflight can remain overrideable during rollout if it proves too strict.

---

## 5. Artifact schema changes

Phase 1 bumps artifact schema to `v2`:

- `run.json` gains `run_metadata.phase_1_telemetry` — `{bench_output_dir | null, parallel_genomes, max_workers}`.
- NEW `<run_dir>/bench/telemetry.jsonl` (one JSON object per line). See §4.7 for schema.
- Migration shim: loaders accept `v1` and `v2` inputs; writers emit `v2` when `phase_1_telemetry` present.

## 6. Answers to deferred META_PLAN §6 questions (Phase 1 scope)

**Q3 — worker-concurrency ceiling (C2):** Default `--max-workers 1` (back-compat). Empirically, Codex app-server tolerates ≥4 concurrent subprocesses on a 4-core machine; recommend the ceiling `min(candidate_budget, cpu_count() // 2, 4)`. Expose as `DT_MAX_WORKERS_CEILING` env (hard cap).

**Q1 — feature-flag names for Phase 1:**
- `--parallel-genomes N` (default 1)
- `--max-workers N` (default 1)
- `--bench-output DIR` (default off)
- `DT_ENGINE_LEGACY_PATHS=1` (emergency rollback for B1)

## 7. New open questions surfaced by Phase 1

1. Should `--bench-output` default to `<run_dir>/bench/` (always-on) rather than opt-in? (Recommend: opt-in in Phase 1, default-on in Phase 4 after overhead measured.)
2. Should `ProcessPoolExecutor` workers share a warm Python interpreter (via `concurrent.futures.ProcessPoolExecutor(mp_context="spawn")`) or use `fork` for faster startup? (Recommend `"spawn"` for Windows support; document trade-off.)
3. Should C2's `ThreadPoolExecutor` per-worker `CODEX_HOME` live under `<run_dir>/.codex-home-N/` (preserved) or under `tmp/` (auto-cleaned)? (Recommend preserve for forensic auditing; Phase 4 can add a cleanup flag.)
4. Should the initial app-server version-preflight source of truth live in code or a shipped config file? (Recommend: code-level minimum in Phase 1, shipped-config source of truth consolidated in Phase 4.)

## 8. Estimated deliverables

**New files (12):**
- `bench/__init__.py`
- `bench/replay.py`
- `bench/schemas.py`
- `src/dt_builder_backend/optimization/_telemetry.py`
- `tests/test_backend_paths.py`
- `tests/test_catalog_install_aware.py`
- `tests/test_telemetry.py`
- `docs/maintenance/legacy_lane_inventory.md`
- `tests/test_legacy_lane_parity.py`
- `tests/test_turn_parser_robustness.py`
- `tests/fixtures/prompt_schemas/request_pack.json`
- `tests/fixtures/prompt_schemas/skeleton_draft.json`

**Modified files (~20):**
- `src/dt_builder_research/backend.py`, `catalog.py`, `pipeline.py`, `cli.py`
- `src/dt_builder_backend/catalog/spec/kpi_calculators.py`
- `src/dt_builder_backend/catalog/reference_skills.py`
- `src/dt_builder_backend/app/commands/optimize.py`
- `src/dt_builder_backend/packages/pipeline.py`, `compiler.py`
- `src/dt_builder_backend/optimization/mixed_nsga2.py`
- `src/dt_builder_research/app_server.py`, `prompts.py`
- `.github/workflows/repo-hygiene.yml`, `pyproject.toml`
- `CONTRIBUTING.md`, `architecture.md` (§15.4 measured update)
- `tests/test_pipeline.py`, `tests/test_optimization_nsga2.py`, `tests/test_backend_packages.py`, `tests/test_app_server.py` (tightened AST / parity / boundary invariants)

## 9. Success criteria for Phase 1 exit

**Implementation-status note.** Treat the checklist below as the original planning checklist. Final Phase 1 completion was judged against the normalized execution PRD and the landed verification evidence, not against every unchecked historical item here.

- [ ] B1: `pytest tests/test_packaged_install.py` + new path tests pass on both 3.11 and 3.12.
- [ ] B3: all five refactored functions have dispatch ≤50 L, helpers ≤150 L; AST invariants pass.
- [ ] B3: FixtureAgent replay produces byte-identical `run.json` + `candidate.json` + deliverables.
- [ ] B6: `telemetry.jsonl` emitted by a fixture run; `bench/replay.py` produces a summary; architecture.md §15.4 updated with a measured timing row.
- [ ] C1: serial–parallel parity test passes; determinism test passes; ≥80% linear speedup on 4-core CI.
- [ ] C2 *(historical plan item only; superseded in implementation)*: candidate/app-server concurrency was deferred to Phase 3 and is not a completed-Phase-1 exit gate.
- [ ] F-lite: CI matrix green on 3.11 and 3.12; `pytest --strict-markers`, `ruff check`, `black --check` all green.
- [ ] B7a: inventory committed; deprecation warnings live; at least one legacy-vs-canonical parity test green; no new legacy callers introduced by Phase 1 work.
- [ ] F0: baseline app-server prompt snapshots exist for current prompts; parser-robustness tests and expanded app-server failure-mode tests are green; minimal version preflight path is in place and tested.
- [ ] Back-compat: `dt-builder-research build --request "..."` (no new flags) produces artifacts matching prior schema plus `v2` additive fields.

## 10. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Install-aware paths break in edge cases (e.g., namespace packages) | M | H | Test matrix includes repo mode + wheel-install mode; `DT_ENGINE_LEGACY_PATHS=1` emergency override |
| Refactors introduce subtle registry-order differences | M | M | Snapshot equivalence tests at byte level for KPI registry and reference-skill registry |
| Parallel `_evaluate_genomes` non-determinism | L | C (critical) | Per-genome RNG seeding; parity test gate; `spawn` context on Windows |
| Codex concurrent subprocess limits | M | M | Default `--max-workers 1`; ceiling derived from `cpu_count()//2`; warn on >4 |
| Bench overhead degrades perf | L | M | Telemetry off-by-default; measure overhead in CI when on |
| Windows-specific `ProcessPoolExecutor` startup cost | M | L | Use `spawn` everywhere for consistency; document 1-time startup cost |
| Legacy-lane parity surprises | M | M | Inventory first; warnings before deletion; keep final removal deferred to Phase 4 |
| App-server hardening too strict too early | M | M | Keep the Phase 1 boundary protections narrow to the currently shipped prompts and transport surface; reserve full F-strict expansion for Phase 4 |

---

*End Phase 1 plan. Success at exit hands off a measured, parallelizable, install-aware, small-function substrate to Phase 2.*
