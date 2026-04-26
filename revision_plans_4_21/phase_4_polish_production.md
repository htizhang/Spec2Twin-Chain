# Phase 4 — Polish & Productionization (detailed plan)

> Planning only — no production code. See [`00_META_PLAN.md`](./00_META_PLAN.md) for cross-cutting rules, source-of-truth docs, and locked-in decisions.

Phase 4 lands the remaining quality and operational work: consolidated config authority (B2), asset-execution tests for all bundle skills (B4), a public LICENSE (B5), compile-cache keyed by skeleton content hash (C4), Stage-2 warm-start (C5), full CI matrix + linting + coverage + pre-commit parity (F), **legacy-lane retirement (B7 — new)**, and **boundary regression gates (F-strict — new)**. Much of this can run in parallel with Phase 3 since the surfaces don't collide. B7 and F-strict close two risks surfaced by the 2026-04-21 external review that earlier phases touch but do not explicitly schedule.

---

## 1. Goal

This phase should now be read as the **final retirement** half of B7. Inventory, deprecation warnings, caller mapping, and early parity scaffolding should already have started in Phase 1; Phase 4 finishes the deletion/invariant/enforcement half once the methodology phases are stable.

Eliminate operational friction that prevents the repo from being ship-ready: unify the three config authorities documented in [`architecture.md`](../architecture.md) §9.4; execute-test every bundle skill (today tests only validate frontmatter + checksums); add a public LICENSE; add a compile cache so redesign iterations with unchanged structure skip recompile; warm-start NSGA-II from prior Pareto fronts (cross-links to Phase 2's `𝒜_global`); and tighten CI to Python 3.11/3.12 matrix with ruff/black/coverage enforcement.

---

## 2. Scope

| Axis | Item | Subsection |
|---|---|---|
| B | B2 config consolidation | §4.1 |
| B | B4 asset-execution tests | §4.2 |
| B | B5 public LICENSE | §4.3 |
| C | C4 compile cache (content-hash keyed) | §4.4 |
| C | C5 Stage-2 warm-start (cross-references Phase 2) | §4.5 |
| F | F-full CI matrix + linters + coverage + pre-commit + `dt-engine` registration + artifact upload | §4.6 |
| **B** | **B7 legacy-lane retirement (NEW — closes dual-lane drift risk)** | **§4.7** |
| **F** | **F-strict boundary regression gates (NEW — closes app-server schema drift risk)** | **§4.8** |

---

## 3. Dependencies

- **Upstream (blocking):** Phase 2 (`ParetoArchive` API) for C4 (cache key includes compiled-skeleton structure) and C5 (warm-start source). Phase 1 (bench harness) for validating C4/C5 cost savings.
- **Upstream (none):** B2, B4, B5, F are independent of Phase 2/3 and can land first.
- **Downstream:** none — Phase 4 is the capstone.

**Internal sequencing.** First batch (immediate): B2, B5, F. Concurrent: B4 (build harness now; extend parametrize when E1–E10 skills land in Phase 3). Last batch: C4, C5 (after Phase 2's `ParetoArchive` stable).

---

## 4. Concrete work items

For B7 specifically, read this phase as the **final retirement** phase, not the place where unification first begins. Earlier phases should already have produced caller inventory, warnings, and parity scaffolding.

### 4.1 B2 — config-authority consolidation

**Current state** (architecture.md §9.4, corrected against 2026-04-21 external audit): four authoritative surfaces exist and diverge silently — not three:

1. Shipped `app_bundle/codex/config.toml` declares `reasoning_effort=xhigh` with no `sandbox_mode` key.
2. CLI settings `app_bundle/settings/codex.json` declares `approval_mode=never`, `sandbox_mode=read-only`, `model_reasoning_effort=xhigh`, `project_doc_max_bytes=0`.
3. CLI settings `app_bundle/settings/claude.json` declares `permission_mode=acceptEdits`, `setting_sources=local`, `output_format=json` — **no effort field** (external audit §988 correction).
4. Generated runtime config (`app_server.py:109-142`): live defaults are `reasoning_effort="medium"` and `sandbox_mode="workspace-write"` (from `app_server.py:65, 67`; CLI default at `cli.py:186`; pipeline call site at `pipeline.py:656`). This differs sharply from the shipped `xhigh` / unset sandbox, and the divergence is silent.

Developers editing the shipped config are surprised when the research-builder path ignores their edits.

**Solution.** Make `app_bundle/codex/config.toml` the **authoritative source**. The app-server generator reads it and overlays **only isolation-specific keys** (`project_doc_max_bytes=0`, `web_search=disabled`, auth artifact paths, minimal model instructions).

**API sketch (`app_server.py`):**

```python
def _read_shipped_config(self) -> dict[str, Any]:
    """Read app_bundle/codex/config.toml via tomllib."""
    path = self._bundle_root() / "codex" / "config.toml"
    import tomllib
    with open(path, "rb") as f:
        return tomllib.load(f)

def _isolated_codex_home(self) -> Path:
    target = self._runtime_dir() / "codex-home"
    target.mkdir(parents=True, exist_ok=True)
    # Auth (unchanged)
    if self.config.auth_mode in {"chatgpt", "auto"}:
        self._copy_auth_artifacts(target)
    # Read shipped config as base
    try:
        merged = self._read_shipped_config()
    except (FileNotFoundError, ValueError):
        merged = {"model": "gpt-5.4", "model_reasoning_effort": "medium"}
    # CLI overrides (only when explicitly set)
    if self.config.model:
        merged["model"] = self.config.model
    if self.config.reasoning_effort:
        merged["model_reasoning_effort"] = self.config.reasoning_effort
    # Enforce research isolation
    merged["project_doc_max_bytes"] = 0
    merged["web_search"] = "disabled"
    merged["model_instructions_file"] = str(target / "builder_instructions.md")
    # Serialize back to TOML
    (target / "config.toml").write_text(_serialize_toml(merged), encoding="utf-8")
    (target / "builder_instructions.md").write_text(_ISOLATED_MODEL_INSTRUCTIONS)
    return target
```

**Precedence** (explicit): CLI flag > env var > shipped config > hardcoded default. `project_doc_max_bytes` and `web_search` are **always** forced to isolation values regardless of upstream.

**Tests (`tests/test_app_server.py` extension):**
- Modify shipped `config.toml` with a marker line; assert marker survives in generated `codex-home/config.toml`.
- Assert `project_doc_max_bytes=0` and `web_search=disabled` regardless of shipped values.
- Assert CLI override wins when `--reasoning-effort=xhigh` is set.

**Documentation.** Update architecture.md §9.4 to note consolidated model: shipped `config.toml` is authoritative; generator overlays only isolation-specific keys; CLI flags override shipped values.

**Back-compat.** Existing `codex.json` / `claude.json` CLI settings still work; they describe how the Codex/Claude *CLI worker* is invoked, not the app-server runtime config.

**Success criteria.** Shipped-config edits reflected in generated config. Isolation keys always enforced. CLI override test passes.

---

### 4.2 B4 — asset-execution tests for bundle skills

**Current state** (`tests/test_bundle_assets.py`): validates SKILL.md frontmatter presence and bundle-manifest checksums. Does **not** execute skill scripts.

**Goal.** Extend to execute a deterministic smoke test of each skill's scripts / hooks / templates. Catch runtime errors (missing deps, syntax, broken shebangs) before bundle delivery.

**Test mechanics per skill** (21 shipped + 10 from Phase 3 E1–E10):

1. Parse `SKILL.md` YAML frontmatter; record `name`, `description`, `hooks`, `allowed-tools`.
2. For each `scripts/*.sh` / `scripts/*.py` / `scripts/*.ps1`: run with a safe smoke arg (e.g., `--help` or `--dry-run`) in a temp working dir; assert exit code 0 or documented skip reason.
3. For each `templates/*.md` (Jinja-like): render with a dummy context; assert no unresolved `{{ variable }}`.
4. For skills with `hooks:` frontmatter: simulate hook invocation with synthetic event payload; assert no crash.

**Parametrized test harness:**

```python
@pytest.mark.asset_exec
@pytest.mark.parametrize("skill_name", _all_skill_names())
def test_skill_execution_smoke(skill_name: str) -> None:
    skill_path = BUNDLE_ROOT / "skills" / skill_name
    fm = _load_frontmatter(skill_path / "SKILL.md")
    with tempfile.TemporaryDirectory() as tmp:
        _smoke_scripts(skill_path, tmp)
        _smoke_templates(skill_path, tmp)
        _smoke_hooks(skill_path, fm, tmp)
```

**Fixtures.** Per-skill `smoke_fixture.json` (optional) defines deterministic inputs; default is `--help` / empty context. The canonical example is `planning-with-files` (4 hooks, 5 scripts, 3 templates — architecture.md §9.9).

**Coverage.** 21 shipped skills at Phase 4 start; parametrize list expanded to 31 once Phase 3's E1–E10 land.

**CI integration.** New `asset_exec` pytest marker; CI runs the asset-execution slice on every PR. Failures blocking merge.

**Success criteria.** All 31 skills pass `test_skill_execution_smoke`. Every shipped hook/script/template runs without crashing in a clean temp dir.

---

### 4.3 B5 — public LICENSE

**Current state:** no `LICENSE` file at repo root (architecture.md §15.1 M5).

**Options.**

| License | Patent grant | Attribution | Research fit |
|---|---|---|---|
| **Apache-2.0** | Explicit | Required (NOTICE) | **Recommended** |
| MIT | Implicit | Minimal | Alternative |
| BSD-3-Clause | None | Required | Alternative |
| Proprietary | N/A | N/A | If closed-source needed |

**Recommendation: Apache-2.0.** Explicit patent grant matters for research that may produce patentable constructs (bi-level optimization combinations, novel scoring functions). Widely used in blockchain research (Ethereum, Polkadot). Compatible with both open-source and commercial downstream use.

**Deliverables.**
- `LICENSE` (root) — Apache-2.0 standard text.
- `NOTICE` (root) — copyright holder + any third-party attributions.
- `pyproject.toml` — add `license = {text = "Apache-2.0"}`.
- `README.md` — add "License" section linking to `LICENSE`.

**Owner decision gate.** Phase 4 proposes Apache-2.0 with rationale; the owner must explicitly approve (email or issue) before the `LICENSE` file is committed. If another license is chosen, the deliverables above are updated accordingly.

**Test (`tests/test_license.py`, new):** assert `LICENSE` exists at repo root, size > 500 bytes, contains expected license header.

**Success criteria.** `LICENSE` committed; pyproject.toml updated; README links to it; owner approval recorded.

---

### 4.4 C4 — compile cache keyed by skeleton content hash

**Current state** (`src/dt_builder_backend/packages/compiler.py:compile_skeleton_package`): always recompiles from scratch. Redesign iterations that leave structure unchanged still pay full compile cost.

**Goal.** Cache compiled artifacts keyed by `(skeleton_id, catalog_version, custom_components_hash)`. Skip recompile when all three match.

**Cache key:**

```python
def _compute_compile_cache_key(package: SkeletonPackage, catalog_version: str) -> str:
    custom_hash = ""
    if package.custom_components:
        custom_hash = hashlib.sha256(
            json.dumps(package.custom_components, sort_keys=True).encode()
        ).hexdigest()
    key_input = f"{package.skeleton_id}::{catalog_version}::{custom_hash}"
    return hashlib.sha256(key_input.encode()).hexdigest()[:16]
```

**Storage layout:**

- **Per-run (default):** `<run_dir>/.compile-cache/<cache_key>/{compiled_skeleton.pkl.gz, compile_report.json, metadata.json}`.
- **Cross-run (opt-in via `DT_COMPILE_CACHE_DIR`):** `~/.cache/dt-builder-research/compile/<cache_key>/...` (XDG).

**Invalidation rules (answers META_PLAN §6 Q5):**
1. Skeleton-ID change → key mismatch → miss.
2. `catalog_version` bump → all entries invalidated (key mismatch).
3. `custom_components_hash` change → miss.
4. Age > 60 days → delete on load; 30–60 days → warn.
5. Explicit `--clear-compile-cache`.

**CLI flag.** `--enable-compile-cache` (default off during Phase 4 rollout; graduates to default-on post-stabilization).

**API surface (in `compiler.py`):**
- `_compute_compile_cache_key(package, catalog_version) -> str`
- `_load_from_cache(cache_key, cache_dir) -> CompileArtifacts | None`
- `_save_to_cache(cache_key, artifacts, metadata, cache_dir) -> None`
- `compile_skeleton_package(package, cache_dir=None, use_cache=False) -> CompileArtifacts` — extended signature.

**Tests (`tests/test_compiler_cache.py`, new, ~250 L):**
- Determinism: two `_compute_compile_cache_key` calls on same input return identical key.
- Cache parity: cached result byte-identical to fresh recompute.
- Invalidation on catalog version change.
- Invalidation on custom-component hash change.
- TTL handling: ages >60 days removed; 30–60 days warned.

**Artifact schema.** `run.json.run_metadata.compile_cache_stats = {enabled, cache_hits, cache_misses, cache_dir}`. Per-iteration `compile_cache = {hit: bool, cache_key}` in `score_report.json`.

**Success criteria.** Second redesign iteration with unchanged skeleton hits cache. Parity test green. Phase 1 bench harness records the skipped-compile savings.

---

### 4.5 C5 — Stage-2 warm-start NSGA-II population

**Current state** (`src/dt_builder_backend/optimization/mixed_nsga2.py:340-376`): population initialized via Latin Hypercube + row-0 base-config seeding (per Phase 1 / §8.7 in architecture.md). No carryover across iterations.

**Goal.** Seed initial NSGA-II population with top-K from previous iteration's Pareto front (via Phase 2's `ParetoArchive`); fill remaining rows via LHS as today.

**API sketch:**

```python
def _warm_start_population(
    prior_frontier: list[ArchiveCandidate] | None,
    warm_start_fraction: float,
    population_size: int,
    discrete_choices, continuous_bounds, rng,
) -> tuple[list[list[int]], list[list[float]]]:
    if not prior_frontier or warm_start_fraction <= 0.0:
        return _lhs_init(population_size, ...)
    k = max(1, int(population_size * warm_start_fraction))
    # Rows 0..k-1: from prior frontier (top-K by utility)
    cat_warm = [c.discrete_vars for c in prior_frontier[:k]]
    cont_warm = [c.continuous_vars for c in prior_frontier[:k]]
    # Rows k..N-1: LHS fill
    cat_lhs, cont_lhs = _lhs_init(population_size - k, ...)
    return cat_warm + cat_lhs, cont_warm + cont_lhs
```

**CLI flag.** `--warm-start-fraction N` (default 0.25). `0.0` disables. Answers META_PLAN §6 Q6.

**Determinism.** Given a fixed `--seed`, warm-start is deterministic because (a) Phase 2's `𝒜_global.top_k()` is deterministic in the utility weights, (b) LHS uses the same seed stream. Same-seed runs produce byte-identical populations.

**Tests (`tests/test_optimization_warmstart.py`, new, ~150 L):**
- Determinism: same-seed warm-start produces identical population across runs.
- `warm_start_fraction=0.0` equivalent to no-warm-start (regressions to LHS-only behavior).
- `warm_start_fraction=0.25` places top-25 of population from the frontier.
- No hypervolume regression: warm-started NSGA-II run converges at least as well as cold-start on a fixture problem.

**Artifact schema.** Per-iteration `score_report.json.warm_start = {enabled, fraction, seeds_count, source_prior_iteration}`.

**Cross-candidate option (deferred).** Reading from `𝒜_global` across candidates (not just across Stage-2 iterations within one candidate) is a natural extension. Phase 4 implements within-candidate warm-start; cross-candidate version documented as a follow-up.

**Success criteria.** Phase 1 bench harness records ≥20% convergence speedup on a reference fixture when warm-start is on vs off. No-warm-start path byte-identical to Phase 3 output.

---

### 4.6 F — full CI matrix + linters + coverage + pre-commit + `dt-engine` + artifacts

**Today's CI** (`.github/workflows/repo-hygiene.yml`): single Python 3.11 runner, narrative lint + bundle sync check + two pytest slices. No lint/coverage/matrix/artifacts.

**Phase 4 CI:**

```yaml
strategy:
  matrix:
    python-version: ["3.11", "3.12"]
  fail-fast: false

steps:
  - uses: actions/checkout@v4
  - uses: actions/setup-python@v5
    with:
      python-version: ${{ matrix.python-version }}
  - run: pip install -e '.[dev]' ruff black coverage
  - run: ruff check src/ tests/
  - run: ruff format --check src/ tests/
  - run: black --check src/ tests/
  - run: python scripts/sync_app_bundle.py --check
  - run: pytest --strict-markers -v tests/
  - run: coverage run -m pytest tests/
  - run: coverage report --fail-under=80 --skip-covered
  - run: coverage html
  - run: python -m build   # wheel artifact
  - uses: actions/upload-artifact@v4
    with:
      name: wheel-py${{ matrix.python-version }}
      path: dist/*.whl
  - uses: actions/upload-artifact@v4
    if: always()
    with:
      name: coverage-py${{ matrix.python-version }}
      path: htmlcov/
```

Optional third matrix job for Python 3.13 with `continue-on-error: true`.

**Pytest markers** (register in `pyproject.toml`):

```toml
[tool.pytest.ini_options]
strict_markers = true
markers = [
    "dt_live_redesign: opt-in via DT_RUN_LIVE_REDESIGN_TESTS=1",
    "slow: long-running test",
    "e2e: end-to-end FixtureAgent test",
    "asset_exec: bundle-skill asset-execution smoke (Phase 4 B4)",
    "part1: Phase 1 foundations fixture",
    "deterministic: no flakiness; safe to rerun",
]
```

**`.pre-commit-config.yaml` (new):**

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.6.0
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
  - repo: https://github.com/psf/black
    rev: 25.1.0
    hooks:
      - id: black
        language_version: python3.11
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.7.1
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-json
      - id: check-added-large-files
        args: ["--maxkb=1000"]
```

**`dt-engine` console-script registration.** Today architecture.md §11.1 documents that `dt-engine` is **not** in `[project.scripts]`. Phase 4 registers it:

```toml
[project.scripts]
dt-builder-research = "dt_builder_research.cli:main"
dt-engine = "dt_builder_backend.app.cli:main"
```

After install, both `dt-builder-research` and `dt-engine` are first-class commands.

**Test (`tests/test_dt_engine_entry.py`, new):** `subprocess.run(["dt-engine", "--help"])` exits 0 after wheel install.

**Artifact uploads per CI run:**
- `dist/*.whl` — installable wheel per Python version.
- `htmlcov/` — coverage HTML.
- `build/pytest-html/` — pytest HTML report.
- `bench/*.jsonl` (if present) — Phase 1 telemetry.
- Pareto-archive snapshot (if `--enable-global-archive` was used in CI test).

**CONTRIBUTING.md** updated with pre-commit install instructions.

**Success criteria.** Green on both 3.11 and 3.12. `ruff check` + `ruff format --check` + `black --check` pass. Coverage ≥80%. `pytest --strict-markers` green (no unregistered markers). `dt-engine --help` works after wheel install. Artifacts uploaded and downloadable.

---

### 4.7 B7 — legacy-lane retirement (closes dual-lane drift risk)

**Motivation.** `packages/pipeline.py:1-9` explicitly documents that "Legacy structured Stage-1 helpers may still exist in this module for narrow internal maintenance work, but they are no longer part of any supported command, benchmark, or public package workflow." The 2026-04-21 external review flagged this as the biggest architectural-drift risk. Earlier phases should already have started draining callers away from the legacy surfaces; Phase 4 is where the remaining drift surfaces are actually retired. Three specific drift surfaces still need final consolidation:

**Updated framing.** B7 is now split across the plan set:
- **Phase 1 / early track:** inventory, deprecation warnings, caller mapping, parity scaffolding, and canonical-path groundwork.
- **Phase 4 / final track:** delete the remaining helpers/branches, enforce invariants, and close the documentation loop.

1. **Legacy structured Stage-1 helpers** in `packages/pipeline.py` (the `run_structured_stage1_pipeline` family and its dependencies).
2. **Multiple `authored_package_*` constructors** in `packages/compiler.py`: `authored_package_from_request_intake` (current), `authored_package_from_skeleton_payload` (legacy), `authored_package_from_stage1` (legacy).
3. **`compatibility_lane` branch** in `packages/compiler.py:857` (`bool(package.metadata.get("compatibility_lane", False))`) — forks compile behavior.

**Sequencing.** B7 must land **last** within Phase 4 — after Phase 2/3 are stable and every caller has migrated to the request-native + archive-aware path.

**Three-step retirement cycle** (staged across two releases):

Interpret the three steps below as the **final half** of B7. The corresponding inventory, warnings, and parity groundwork should already have started earlier in the plan set.

So step 1 below should be read primarily as validation/refresh of the earlier inventory and warning surface, not as the first point where that work appears.

1. **Inventory + deprecation-warning (release N, early Phase 4):**
   - Grep every caller of the legacy helpers across `src/`, `tests/`, `experiments/packs/`, `bench/`, `run_builder.py`.
   - Produce `docs/maintenance/legacy_lane_inventory.md` listing each legacy symbol, its callers, and whether any are production.
   - Add `DeprecationWarning` to each legacy helper citing the inventory doc.
   - Existing FixtureAgent replay tests continue to pass; deprecation warnings are captured but non-fatal.

2. **Shadow-mode validation (release N, mid-Phase 4):**
   - For any production caller still found, implement a side-by-side shim that calls both legacy and request-native paths and asserts identical `CompileArtifacts` output (byte-compatible). Run in CI for one release window.
   - If any mismatch surfaces, that's a real behavioral gap that must be fixed before deletion.

3. **Deletion + AST invariant (release N+1, late Phase 4):**
   - Delete the three drift surfaces:
     - `run_structured_stage1_pipeline` + its helpers in `packages/pipeline.py`.
     - `authored_package_from_skeleton_payload` and `authored_package_from_stage1` in `packages/compiler.py` (keep only `authored_package_from_request_intake`).
     - `compatibility_lane` branch and its metadata key.
   - AST regression test: `tests/test_no_legacy_lanes.py` asserts:
     - No module under `src/dt_builder_backend/app/commands/` or `src/dt_builder_research/` imports a retired symbol.
     - `packages/compiler.py` contains exactly one `authored_package_*` constructor.
     - `compile_skeleton_package` has no `compatibility_lane` branch.
   - Bundle tests re-run; no regression.

**Deferred-warning exception.** If the shadow-mode pass (step 2) surfaces a production caller that cannot be migrated without larger architectural work, B7 is split: landing the inventory and deprecation warnings in Phase 4, deferring deletion to a post-Phase-4 follow-up (documented in `docs/maintenance/legacy_lane_deferred.md`). This prevents a blocked Phase 4 from stalling the other work items.

Under the split-B7 framing, this means keeping the earlier inventory/warning surface live and deferring only the final deletion half.

**Feature flag / emergency rollback.** None — this is a deletion, not a behavioral change. If deletion breaks a downstream consumer, the rollback is a revert-commit. The shadow-mode window in step 2 is the forward-looking safety net.

**Tests.**
- `tests/test_no_legacy_lanes.py` — AST invariants (no retired symbols referenced).
- Shadow-mode test in step 2 (deleted after step 3 lands).
- Existing `tests/test_backend_packages.py` must stay green through all three steps.
- `tests/test_compiler_cache.py` (from C4) must stay green — the cache key policy is unaffected by retirement since the legacy path's key inputs overlap the request-native path's.

**Documentation impact.**
- `architecture.md` §6.1 (lazy re-export hub) — remove retired symbols from the exported list.
- `architecture.md` §6.2 (two orchestration pipelines) — simplify to one.
- `architecture.md` §6.3 / §6.7 — remove `compatibility_lane` references.
- `architecture.md` §15.1 — close the dual-lane drift row.
- `docs/maintenance/legacy_lane_inventory.md` (new) — initial inventory.
- `docs/maintenance/legacy_lane_retirement_log.md` (new, step 3) — record what was deleted.

**Success criteria.**
- [ ] Inventory document committed; all legacy call sites enumerated.
- [ ] Deprecation warnings live for ≥1 release cycle with no user-visible regression.
- [ ] Shadow-mode parity test green across the release window.
- [ ] Legacy helpers deleted; `tests/test_no_legacy_lanes.py` enforces no reintroduction.
- [ ] `packages/pipeline.py` docstring updated to reflect single-path reality (remove the "Legacy structured Stage-1 helpers may still exist" caveat).

**Risk register entry** (see §10):

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Undiscovered production caller breaks on deletion | L | H | Inventory pass + shadow-mode window + CI bundle tests |
| Paper-experiments suite (`paper_experiments/`) depends on legacy path | L | M | Excluded from audit scope per author intent, but B7 step 1 greps the folder and flags callers; owner decides whether to migrate or exempt |

---

### 4.8 F-strict — boundary regression gates (closes app-server protocol drift risk)

**Motivation.** The 2026-04-21 external review flagged: *"prompt/schema/app-server protocol drift can break builds early"* at the app-server boundary. Today, the boundary is protected by strict runtime validation (`jsonschema.Draft202012Validator` on every structured turn, per `architecture.md` §4.2) — failures raise `AppServerError` at execution time. What's **not** protected is:

1. **Schema evolution without intention.** A `PromptPack.schema` dict edit in a refactor can silently change what outputs are accepted; no test catches unintended schema churn.
2. **Codex app-server protocol drift.** The `turn/start` → `turn/completed` envelope is assumed stable; upstream Codex releases that rename fields or tighten validation break us without warning.
3. **LLM output-format drift.** Subtle shifts in how Codex serializes structured outputs (whitespace, JSON-encoding of nested dicts, nullable handling) can break our parsers even when the schema is unchanged.

Phase 4 F-strict adds the full regression-gate set targeting each. The earlier F0 track should already have landed the first boundary protections for the currently shipped prompts and transport behavior.

#### 4.8.1 Prompt-schema snapshot regression

**New fixture directory:** `tests/fixtures/prompt_schemas/`

Each `PromptPack.schema` dict serialized to a JSON fixture:

```
tests/fixtures/prompt_schemas/
  request_pack.json
  skeleton_draft.json
  component_generation.json
  component_verdict.json
  architecture_critic.json         # Phase 3 D1
  pareto_analyst.json              # Phase 3 D2
  stability_cost_proposer.json     # Phase 3 D3
  constraint_domination_explainer.json   # Phase 3 D4
  redesign_diagnostician.json      # Phase 3 D5
  skill_drafter.json               # Phase 3 E-bootstrap
  skill_reviewer.json              # Phase 3 E-bootstrap
  (any others added by Phase 2/3)
```

**New test:** `tests/test_prompt_schema_snapshots.py`

```python
@pytest.mark.deterministic
@pytest.mark.parametrize("prompt_name", _all_prompt_pack_names())
def test_prompt_schema_unchanged_since_snapshot(prompt_name: str) -> None:
    """Fails if a prompt's output schema changes without updating the fixture."""
    live_schema = prompt_manager.get_schema(prompt_name)
    snap_path = FIXTURE_DIR / f"{prompt_name}.json"
    if not snap_path.exists():
        pytest.fail(
            f"New prompt '{prompt_name}' missing schema snapshot. "
            f"If intentional, run `python scripts/update_prompt_schemas.py`."
        )
    snap_schema = json.loads(snap_path.read_text())
    assert live_schema == snap_schema, (
        f"Schema for '{prompt_name}' changed. If intentional, run "
        f"`python scripts/update_prompt_schemas.py` and explain the change "
        f"in the PR description."
    )
```

**New helper:** `scripts/update_prompt_schemas.py` — regenerates the fixtures. Running it is an explicit, PR-reviewable act. CI does NOT run this; it only runs the test.

**New helper in `prompts.py`:** `PromptManager.get_schema(prompt_name) -> dict` — returns the schema for any registered prompt by name.

**Rollout.**
- Initial fixture capture happens once (PR that lands F-strict).
- After that, any PR that changes a prompt schema must also update the fixture and justify in the PR body.

#### 4.8.2 Codex app-server version pin

**New declaration:** `app_bundle/codex/config.toml` gains a top-level `required_min_version` key:

```toml
model = "gpt-5.4"
model_reasoning_effort = "medium"
required_min_version = "0.47.0"   # minimum Codex CLI version known to work
```

**New preflight check.** `app_server.py:CodexAppServerClient.start()` (today at `app_server.py:186-212` per architecture.md §4.2) gains a subprocess call:

```python
def _verify_codex_version(self) -> None:
    """Run `codex --version` and assert >= required_min_version."""
    result = subprocess.run(
        [self._resolved_executable(), "--version"],
        capture_output=True, text=True, timeout=5,
    )
    if result.returncode != 0:
        raise AppServerError(f"codex --version failed: {result.stderr}")
    version_str = _parse_codex_version(result.stdout)  # "codex 0.47.3" -> "0.47.3"
    min_version = self._shipped_config().get("required_min_version")
    if min_version and not _version_meets_min(version_str, min_version):
        raise AppServerError(
            f"codex version {version_str} is older than required {min_version}. "
            f"Upgrade via `codex --update` or pin a compatible version in "
            f"app_bundle/codex/config.toml."
        )
```

**CLI flag** `--skip-codex-version-check` for dev-time override (not recommended in CI).

**CI step** (in `.github/workflows/repo-hygiene.yml`, preflight):

```yaml
- name: Check Codex version compatibility (if installed)
  run: |
    if command -v codex &> /dev/null; then
      python -c "from dt_builder_research.app_server import _verify_codex_bootstrap; _verify_codex_bootstrap()"
    else
      echo "codex not installed in CI; version-pin check skipped"
    fi
```

#### 4.8.3 Fuzzed-output turn parser test

**Motivation.** Even with a frozen schema, the Codex output format can drift in ways that pass schema validation but break downstream consumers (e.g., nested dict that is now a JSON-encoded string; optional field that is now always present). F-strict adds a deterministic fuzz test that injects common perturbations and asserts graceful handling.

**New test:** `tests/test_turn_parser_robustness.py`

```python
@pytest.mark.deterministic
@pytest.mark.parametrize("perturbation,expected", [
    ("extra_whitespace", "parses_correctly"),
    ("json_in_string",   "parses_correctly"),  # stringified nested JSON
    ("trailing_comma",   "graceful_error"),    # non-standard JSON
    ("utf8_bom",         "parses_correctly"),
    ("null_for_empty",   "parses_correctly"),
    ("array_for_scalar", "graceful_error"),
])
def test_structured_turn_parser_handles_perturbation(perturbation, expected):
    """Assert the turn parser either accepts common drift or fails gracefully."""
    base_payload = json.dumps(_MINIMAL_SKELETON_DRAFT_PAYLOAD)
    perturbed = _apply_perturbation(base_payload, perturbation)
    if expected == "parses_correctly":
        result = _parse_turn_output(perturbed, schema=SKELETON_DRAFT_SCHEMA)
        assert result is not None
    elif expected == "graceful_error":
        with pytest.raises(AppServerError) as exc:
            _parse_turn_output(perturbed, schema=SKELETON_DRAFT_SCHEMA)
        # Graceful = error message is actionable, not a KeyError / AttributeError leak
        assert "extract_json" in str(exc.value) or "schema" in str(exc.value)
```

**No extra runtime cost** — test runs purely on synthetic strings, no Codex subprocess.

#### 4.8.4 Deliverables

**New files:**
- `tests/fixtures/prompt_schemas/*.json` — one per registered prompt (populated in the landing PR).
- `tests/test_prompt_schema_snapshots.py` (~80 L).
- `tests/test_turn_parser_robustness.py` (~150 L).
- `scripts/update_prompt_schemas.py` (~50 L).

**Modified files:**
- `src/dt_builder_research/prompts.py` (+~30 L) — add `get_schema(name)` registry method.
- `src/dt_builder_research/app_server.py` (+~40 L) — `_verify_codex_version` preflight.
- `app_bundle/codex/config.toml` — add `required_min_version` line.
- `.github/workflows/repo-hygiene.yml` (+~10 L) — version-check preflight step.
- `architecture.md` §4.2 / §15 — document regression-gate contract.

#### 4.8.5 Tests

- `tests/test_prompt_schema_snapshots.py` — one parametrized case per prompt.
- `tests/test_turn_parser_robustness.py` — parametrized over perturbation types.
- Existing `tests/test_app_server.py` extended: version-preflight test with a mocked `codex --version` stdout.

#### 4.8.6 Success criteria

- [ ] All registered prompts have a schema snapshot under `tests/fixtures/prompt_schemas/`.
- [ ] Changing a prompt schema without updating the snapshot fails CI.
- [ ] `codex --version` preflight runs on every `AppServerClient.start()`; mismatched version produces a clear `AppServerError`.
- [ ] Fuzz test covers ≥6 perturbation types; all produce either a correct parse or a graceful `AppServerError` (never a raw `KeyError` / `AttributeError`).
- [ ] `architecture.md` §4.2 records the new contract.

#### 4.8.7 Risk register entry (see §10)

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Snapshot churn blocks routine prompt edits | M | L | `scripts/update_prompt_schemas.py` makes updates a one-command action; policy: snapshot update is an expected part of prompt PRs |
| Codex version pin too strict (blocks users on slightly older releases) | M | M | Pin the MINIMUM, not an exact version; document how to bump |
| Fuzz-test perturbations miss the real drift we'd hit | M | M | Seed the perturbation list from post-incident learnings; review quarterly |

---

## 5. Artifact schema v4

Version bump to `v4`. Added fields:

- `run.json.artifact_schema_version = 4`.
- `run.json.run_metadata.compile_cache_stats = {enabled, cache_hits, cache_misses, cache_dir}`.
- `run.json.run_metadata.warm_start_config = {enabled, fraction}`.
- `run.json.run_metadata.committee_cost_summary` (Phase 3 added; Phase 4 rolls up across iterations).
- Per-iteration `score_report.json.compile_cache = {hit, cache_key, cache_dir}`.
- Per-iteration `score_report.json.warm_start = {enabled, fraction, seeds_count, source_prior_iteration}`.
- `bench/` telemetry (Phase 1) extended with cache-hit/miss events.

Migration shim in `contracts.py` handles v1→v4 transparently.

---

## 6. Answers to deferred META_PLAN §6 questions

**Q5 (compile-cache invalidation):** content-hash keyed by `(skeleton_id, catalog_version, custom_components_hash)`. Schema bumps invalidate all entries automatically via key mismatch. Age-based soft TTL (30 day warn / 60 day delete). Explicit `--clear-compile-cache` for manual eviction.

**Q6 (warm-start fraction default):** `0.25`. Balances exploration (LHS 75%) vs exploitation (warm-start 25%). Tunable via CLI; `0.0` disables.

---

## 7. New open questions

1. **Cross-run cache directory standard.** XDG (`~/.cache/dt-builder-research/compile/`) vs project-specific (`~/.dt-builder-research/cache/`). Recommend XDG; default behavior documented in README.
2. **Pre-commit enforcement in CI.** Should CI run pre-commit, or only the underlying linters? Recommend: CI runs the linters directly (`ruff`, `black`); `.pre-commit-config.yaml` is an optional developer convenience for local runs.
3. **Cross-candidate warm-start.** Phase 4 implements within-candidate warm-start (previous Stage-2 iteration → next). Cross-candidate (previous candidate's final front → next candidate's first Stage-2 iteration) is a natural extension; defer to post-Phase-4 after live data.
4. **Python 3.13 status.** Allow-fail matrix entry in Phase 4, or drop entirely until upstream deps ready? Recommend allow-fail; remove once all deps (jsonschema, numpy, pandas) publish 3.13 wheels.
5. **Pre-commit on shipped app_bundle/.** Should asset-execution smoke tests run in pre-commit (slow) or only in CI (fast local feedback)? Recommend CI-only; local pre-commit stays fast.

---

## 8. Estimated deliverables

**New files:**
- `LICENSE`, `NOTICE` (root)
- `.pre-commit-config.yaml` (root)
- `tests/test_compiler_cache.py` (~250 L)
- `tests/test_optimization_warmstart.py` (~150 L)
- `tests/test_license.py` (~20 L)
- `tests/test_dt_engine_entry.py` (~30 L)
- `tests/test_no_legacy_lanes.py` (~120 L — B7)
- `tests/test_prompt_schema_snapshots.py` (~80 L — F-strict)
- `tests/test_turn_parser_robustness.py` (~150 L — F-strict)
- `tests/fixtures/prompt_schemas/*.json` (one per prompt — F-strict)
- `scripts/update_prompt_schemas.py` (~50 L — F-strict dev tool)
- `docs/maintenance/legacy_lane_inventory.md` (B7 step 1)
- `docs/maintenance/legacy_lane_retirement_log.md` (B7 step 3)
- `docs/maintenance/phase_4_completion_log.md` (post-landing)

**Modified files:**
- `src/dt_builder_research/app_server.py` (+~100 L — config consolidation + F-strict version preflight)
- `src/dt_builder_research/prompts.py` (+~30 L — F-strict `get_schema(name)` registry)
- `src/dt_builder_backend/packages/compiler.py` (+~150 L — cache functions + integration; later −~200 L when B7 deletes legacy helpers)
- `src/dt_builder_backend/packages/pipeline.py` (−~300 L when B7 deletes legacy helpers in step 3)
- `src/dt_builder_backend/optimization/mixed_nsga2.py` (+~70 L — warm-start init)
- `src/dt_builder_research/cli.py` (+~25 L — `--enable-compile-cache`, `--warm-start-fraction`, `--clear-compile-cache`, `--skip-codex-version-check`)
- `src/dt_builder_research/contracts.py` / `run_ledger.py` (+~40 L — v4 migration)
- `pyproject.toml` (+~30 L — markers, scripts, license, ruff/black config)
- `app_bundle/codex/config.toml` (+1 L — `required_min_version`)
- `.github/workflows/repo-hygiene.yml` (expanded — matrix, linters, coverage, artifacts, Codex version preflight)
- `tests/test_bundle_assets.py` (+~120 L — asset-execution smoke)
- `tests/test_app_server.py` (+~60 L — config-authority test + version preflight test)
- `tests/test_backend_packages.py` (minor — callers that used retired helpers migrate to request-native)
- `CONTRIBUTING.md` (+~15 L — pre-commit instructions)
- `README.md` (+~15 L — License section)
- `architecture.md` (§4.2 F-strict contract; §6.1/§6.2/§6.3/§6.7 legacy-lane closure; §9.4 consolidated config; §9.6 new compile-cache section; §11.3 CI steps; §15.1 close dual-lane drift + config drift rows; §16 crosswalk additions)

---

## 9. Success criteria for Phase 4 exit

For B7, read the checklist below as the **completion criteria for the final retirement half** of the workstream. The earlier inventory, warning, and parity groundwork should already be in place by the time Phase 4 reaches these checks.

For F-strict, read the checklist below as the **completion criteria for the full boundary-regression program**. The earlier F0 track should already have landed the first app-server boundary protections for the currently shipped prompts and transport surface.

- [ ] **B2:** shipped-config edits reflected in generated config; isolation keys always enforced; CLI overrides honored.
- [ ] **B4:** all 31 bundle skills (21 shipped + E1–E10 from Phase 3) pass asset-execution smoke tests deterministically.
- [ ] **B5:** `LICENSE` + `NOTICE` committed; `pyproject.toml` updated; README linked; owner approval recorded.
- [ ] **C4:** cache parity test green; redesign iteration with unchanged skeleton skips recompile; bench harness records savings.
- [ ] **C5:** warm-start determinism test green; `--warm-start-fraction=0.0` equivalent to Phase 3 behavior; ≥20% convergence speedup on reference fixture.
- [ ] **F:** matrix 3.11/3.12 green; `ruff check`, `ruff format --check`, `black --check`, `pytest --strict-markers`, `coverage --fail-under=80` all pass; pre-commit installable; `dt-engine --help` works after wheel install; artifacts (wheel, coverage, pytest) upload.
- [ ] **B7:** `docs/maintenance/legacy_lane_inventory.md` committed; deprecation warnings live for ≥1 release cycle; shadow-mode parity test green; legacy helpers deleted; `tests/test_no_legacy_lanes.py` enforces no reintroduction; `packages/pipeline.py` single-path docstring updated.
- [ ] **F-strict:** all registered prompts have schema snapshots under `tests/fixtures/prompt_schemas/`; snapshot-drift test fails CI on unintended changes; Codex version preflight runs on `AppServerClient.start()`; fuzz parser covers ≥6 perturbation types.
- [ ] **Back-compat:** no-flag `dt-builder-research build` produces v4 artifacts backward-readable by v3 consumers.
- [ ] **Docs:** architecture.md §9.4 / §9.6 / §11.3 / §16 updated; dual-lane drift row closed in §15.1; F-strict contract recorded in §4.2; `docs/maintenance/phase_4_completion_log.md` written; close the remaining `architecture.md` §15.1 rows (H1 fixed by Phase 1; M1 by Phase 4 B2; M3 by Phase 1 B3; M4 by Phase 4 B4; M5 by Phase 4 B5; dual-lane drift by Phase 4 B7; schema regression by Phase 4 F-strict).

---

## 10. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Compile-cache staleness (wrong result returned) | L | C | Explicit invalidation rules; hash includes catalog version; parity test blocks rollout |
| Warm-start leads to local minima | L | M | Tunable default 0.25; `0.0` disables; bench-harness comparison in CI |
| Config consolidation breaks a caller relying on divergence | L | H | Dedicated test with marker; CLI overrides path preserved; emergency `DT_ENGINE_LEGACY_APP_SERVER_CONFIG=1` |
| CI pipeline time growth (matrix + lint + coverage) | M | M | Parallel matrix; pip cache; optional 3.13 job allow-fail |
| Asset-execution test flakiness (filesystem / network) | L | M | Temp dirs; deterministic fixtures; no network; skip policy for documented limitations |
| License choice misalignment with owner intent | L | H | Owner approval gate before merge; alternative license options pre-documented |
| `dt-engine` console-script name conflict with other installed packages | VL | L | Name is specific; no known conflicts; documented |

---

## 11. Cross-references + doc updates

- **architecture.md §9.4:** rewrite to note consolidated authoritative model.
- **architecture.md §9.6 (new):** compile-cache section (key policy, storage layout, invalidation).
- **architecture.md §11.3:** CI steps expanded.
- **architecture.md §15.1:** close M1 (config drift), M3 (large functions → covered by Phase 1 B3), M4 (asset tests), M5 (LICENSE) rows.
- **architecture.md §16:** new crosswalk rows for `_compute_compile_cache_key`, `_load_from_cache`, `_save_to_cache`, `_warm_start_population`.
- **docs/maintenance/phase_4_completion_log.md:** dated closure log.
- **DESIGN.md §Remaining Follow-Ups:** remove items closed by Phase 4; `METHODOLOGY.md` untouched (frozen).
- **`CUSTOM_RUNTIME_COMPONENTS_PLAN.md`, `DT_ENGINE_INDEPENDENCE_PLAN.md`:** confirm historical-artifact banners; link to `revision_plans_4_21/` as the current planning workspace.

---

## 12. Next steps after Phase 4

1. **Retrospective.** Measure cache hit rate, warm-start gain, CI turnaround from Phase 1 bench harness + Phase 4 coverage numbers. Compare with Phase 3 pre-state.
2. **Flag graduation.** `--enable-compile-cache` → default on. `--archive-strategy` default graduates from `auto` to `hypervolume`. `--committee-mode` default graduates from `legacy` to `full` (pending cost review).
3. **Feedback loop.** If bench data shows warm-start hurts on novel-chain runs, tune default fraction per seed type.
4. **Doc archive.** Mark `revision_plans_4_21/` as executed; new planning rounds get new folders.

---

*End Phase 4 plan. At exit, the repo is ship-ready: config unified, skills asset-execution-tested, licensed, caching + warm-starting, full CI discipline. Phase 2 + Phase 3 methodology work is preserved; Phase 4 operationalizes it.*
