# Revision Meta Plan - 2026-04-21

> Comprehensive improvement plan for `dt_builder_research` that (a) reduces the paper-to-code delta against [`METHODOLOGY.md`](../METHODOLOGY.md), (b) addresses live issues and follow-ups documented in [`architecture.md`](../architecture.md) and [`architecture_audit.md`](../architecture_audit.md), and (c) expands Codex utilization per the repo owner's "cost is fine" guidance. Planning only - no implementation in this folder.

---

## 1. Source-of-truth documents

All phase plans should cross-reference these before making design claims:

| Document | Role | Key sections to consult |
|---|---|---|
| [`METHODOLOGY.md`](../METHODOLOGY.md) | Bi-level methodology reference (Spec2Twin-Chain) | Section 1.1 decision variables, Section 1.2 objective vector `[J_fit, J_stab, J_cost]`, Section 1.3 constraints, Section 2 bi-level loop, Section 2.3 `A_global` + top-K exemplars |
| [`architecture.md`](../architecture.md) | Live-code implementation reference | Sections 3-8, Section 15.1 active issues, Section 15.5 paper-methodology gaps, Section 16 crosswalk |
| [`architecture_audit.md`](../architecture_audit.md) | Code-checked correction layer for architecture.md | Executive summary, findings by section, direct verification notes |
| [`DESIGN.md`](../DESIGN.md) | Design-intent deep dive | Target workflow, remaining follow-ups, non-goals |
| [`README.md`](../README.md) | Primary navigation | repo framing, entry points, workflow |
| `DETAILED_IDENTIFIED_ISSUES.md` | historical issue inventory | use only after checking the current live status in architecture docs |
| `EXTERNAL_REVIEW_VERIFICATION.md` | external-review context | compare against the architecture docs cautiously |
| `docs/maintenance/*.md` | maintenance/audit context | deferred-risk and follow-up context |
| `findings.md`, `findings-audit.md` | prior exploration artifacts | reference only; do not treat as higher authority than live code plus the architecture docs |

**Rule:** load-bearing code claims in phase plans should cite `file:line`, not only high-level section labels.

**Conflict-resolution rule:** when `architecture.md` and `architecture_audit.md` disagree on a code-level fact, trust the audit, then verify against live source before propagating the claim into a phase plan.

---

## 2. Locked-in decisions

These decisions are already made and should not be re-litigated inside phase plans.

1. **Three-axis `J = [J_fit, J_stab, J_cost]` is the eventual target policy.**
   Every compiled skeleton should eventually declare all three axes, with `weight=0.0` as the opt-out mechanism. Phase 3 owns the user-facing rollout of that policy.

2. **New Codex skills (E1-E10) are Codex-bootstrapped.**
   A `skill_drafter` agent produces initial `SKILL.md` text and a `skill_reviewer` agent refines it against `METHODOLOGY.md` plus example trajectories. Human review remains the final gate.

3. **Committee parallelism pattern** (target design):
   - pre-compile blocking critic
   - existing compile + Stage 2 path
   - post-Stage-2 parallel triad
   - redesign-triggered parallel pair
   - across candidates, eventual isolated Codex app-server subprocesses with separate `CODEX_HOME`

   That last point is a planned execution surface, not the current default research-path behavior.

4. **Multi-fidelity remains out of scope.**
   Execution profiles stay at the current deterministic and production-realistic family; no paper-side fidelity ladder is introduced here.

5. **Cost is not a constraint.**
   Plans should choose the option that best expresses the methodology and preserves correctness, not the cheapest one.

6. **This folder is planning only.**
   No production code lives in `revision_plans_4_21/`.

---

## 3. Improvement axes

### A. Methodology alignment - [Phase 2 + Phase 3]

| # | Gap | Target | Primary phase |
|---|---|---|---|
| A1 | No `A_global` | Introduce a run-scoped archive grounded in current research-layer outputs and merge local frontiers into it after each evaluated candidate | 2 |
| A2 | Scalarized winner | Add optional archive-aware upper-level selection at the existing post-build winner hook | 2 |
| A3 | Feedback list != `E_t` top-K | Add top-K exemplars to the current prompt path without removing `feedback_history` in the first landing | 2 |
| A4 | Three-axis `J` not default-active | Always-on `[J_fit, J_stab, J_cost]`; `weight=0.0` opt-out | 3 |
| A5 | No hypervolume metric | Add hypervolume helpers over compatible objective-space signatures with bounded exact support | 2 |

### B. Bugs, gaps, hygiene - [Phase 1 + Phase 4]

| # | Item | Phase |
|---|---|---|
| B1 | H1: workspace-root assumptions break installed-wheel behavior | 1 |
| B2 | Config-authority drift (shipped vs generated) | 4 |
| B3 | Five very large core functions | 1 |
| B4 | Asset-execution tests for bundle skills | 4 |
| B5 | Public LICENSE | 4 |
| B6 | Measured benchmark harness replacing inference-only timing notes | 1 |
| B7 | Legacy-lane unification and retirement: Phase 1 inventory/deprecation/parity groundwork, Phase 4 final deletion | 1 + 4 |

### C. Performance - [Phase 1 + Phase 3 + Phase 4]

| # | Item | Phase |
|---|---|---|
| C1 | Parallelize `_evaluate_genomes` | 1 |
| C2 | Parallelize candidate loop | 1 |
| C3 | Parallelize custom-component synthesis | 3 |
| C4 | Compile cache keyed by skeleton content hash | 4 |
| C5 | Stage-2 warm-start from prior frontier/archive data | 4 |

### D. Codex utilization expansion - [Phase 3]

| # | Agent | Role |
|---|---|---|
| D1 | `architecture_critic` | Pre-compile structural review against archive exemplars and methodology invariants |
| D2 | `pareto_analyst` | Post-Stage-2 frontier analyst proposing unexplored structural moves |
| D3 | `stability_cost_proposer` | Proposes missing stability/cost objective surfaces |
| D4 | `constraint_domination_explainer` | Explains why a candidate was dominated or rejected |
| D5 | `redesign_diagnostician` | Structured root-cause analysis for Stage-2 stalls |

### E. New skills for Codex workers - [Phase 3]

| # | Skill | What it teaches |
|---|---|---|
| E1 | `pareto-frontier-reasoning` | How to read and propose against the run archive |
| E2 | `metrics-j-stab-catalog` | Stability-metric menu with per-family applicability |
| E3 | `metrics-j-cost-guidance` | Which KPIs proxy resource cost |
| E4 | `three-axis-skeleton-authoring` | Authoring balanced objective surfaces |
| E5 | `novel-capability-composition` | Combining capability overlays in new ways |
| E6 | `calibration-without-trace` | Bootstrapping baseline KPIs from domain knowledge |
| E7 | `redesign-diagnostic-playbook` | Decision tree for Stage-2 stall diagnosis |
| E8 | `constraint-domination-authoring` | Proposing feasibility-first dominant candidates |
| E9 | `hypervolume-intuition` | What moves hypervolume and why |
| E10 | `top-k-exemplar-reading` | Reading exemplar pairs without copy behavior |

### F. Infrastructure and ops polish - [Phase 4, some in Phase 1]

- CI matrix Python 3.11/3.12
- `ruff`, `black --check`, `coverage --fail-under=80`, `pytest --strict-markers`
- `.pre-commit-config.yaml`
- `dt-engine` console-script registration (or explicit non-goal if not shipped)
- proper pytest marker/config handling for live tests
- artifact uploads for bench JSONL, wheels, and archive outputs
- early app-server boundary hardening in Phase 1 for the currently shipped prompts and transport surface
- full boundary regression gates in Phase 4 for prompt/schema/version/turn-parser drift across the expanded prompt surface

---

## 4. Phasing

| Phase | Theme | Enables | Plan file |
|---|---|---|---|
| **1. Foundations** | Parallelism, large-function refactor, bench harness, install-aware paths, baseline CI, early legacy-lane migration groundwork, app-server boundary hardening groundwork | Measurable turnaround; stable substrate for methodology work, transport stability, and later lane retirement | [`phase_1_foundations.md`](./phase_1_foundations.md) |
| **2. Methodology core** | `A_global`, top-K utility, hypervolume, archive-aware selection | Repo-grounded archive/exemplar substrate on current run/result surfaces | [`phase_2_methodology_core.md`](./phase_2_methodology_core.md) |
| **3. Three-axis + Codex expansion** | Always-on three-axis `J`, five new agents, ten new skills, parallel custom synthesis | Full committee and three-axis rollout on top of the Phase 2 substrate | [`phase_3_three_axis_codex_expansion.md`](./phase_3_three_axis_codex_expansion.md) |
| **4. Polish and productionization** | Config consolidation, asset execution tests, LICENSE, cache, warm-start, full CI, final legacy-lane retirement, full boundary regression gates | Ship-ready and auditable repo state | [`phase_4_polish_production.md`](./phase_4_polish_production.md) |

Interpretation:

- Phase 1 is still the first code phase.
- Phase 1 should also start B7 as migration work: inventory, warnings, caller mapping, and parity scaffolding so later phases stop building on the old path.
- Phase 1 should also start the app-server boundary hardening track for the already-shipped prompts and transport behavior, because that boundary is used by the main research path now.
- Phase 2 is the first methodology-heavy phase, but it must respect current research-layer contracts rather than replace them by assumption.
- Phase 3 consumes the stable Phase 2 archive/exemplar surface.
- Phase 4 finishes B7 as deletion/retirement work after Phase 2 and Phase 3 stop deepening dependence on the legacy surfaces, and expands the app-server boundary-hardening program to the broader prompt/committee surface.

---

## 5. Cross-cutting concerns

### 5.1 Testing discipline

- Deterministic tests first.
- Every new public CLI flag needs `tests/test_cli.py` coverage.
- Every archive/reporting change must update the deterministic ledger/end-to-end tests that already pin those surfaces.
- Live-gated tests are confidence checks, not the primary correctness proof.

### 5.2 Back-compat contract

- `dt-builder-research build --request "..."` with no new flags must keep working.
- New behavior is additive and gated during rollout.
- The Phase 3 three-axis rollout is the only planned exception to "unchanged default objective surface," and that exception still requires explicit compatibility tests.

### 5.3 Artifact and reporting evolution

- Phase plans must describe how new artifacts surface through the current `run.json`, candidate JSON, `score_report.json`, and deliverables-manifest shapes.
- Formal schema-version fields or migration shims are future work, not assumed current infrastructure.
- Do not claim versioned research-layer schema support unless the plan also lands the code and tests for it.

### 5.4 Rollback approach

- Every phase lands behind at least one explicit feature flag, for example:
  - `--enable-global-archive`
  - `--archive-strategy=hypervolume`
  - `--committee-mode=full`
- Plans must state clearly when a flag is default-off, legacy-default, or eligible for graduation.
- Flag graduation should be explicit and phase-scoped, not implied by README prose.

### 5.5 Observability

- Phase 1 owns the bench harness.
- Later phases extend that telemetry or archive reporting only in ways that the current run/result surfaces can actually carry.

### 5.6 Documentation flow

- `METHODOLOGY.md` stays frozen unless a methodology error is discovered.
- `architecture.md` and `architecture_audit.md` should be updated only with evidence-backed wording after implementation lands.
- Plans should avoid writing future documentation claims as if they were already true.

---

## 6. Open questions deferred to phase plans

1. Exact feature-flag names and invalid-combination rules.
2. Hypervolume reference-point policy.
3. Worker concurrency ceiling for Phase 1 and Phase 3.
4. Skill-bootstrap review-loop depth.
5. Compile-cache invalidation policy.
6. Warm-start carryover fraction.
7. When, if ever, archive paths should be promoted into typed `RunManifest` / `BuildResult` fields.

---

## 7. What this folder contains

```text
revision_plans_4_21/
  00_META_PLAN.md
  README.md
  phase_1_foundations.md
  phase_2_methodology_core.md
  phase_3_three_axis_codex_expansion.md
  phase_4_polish_production.md
```

Each phase plan should stay self-contained: scope, dependencies, file-level work items, tests, success criteria, rollback notes, and open questions.

---

## 8. Immediate non-goals

- No edits to `paper_experiments/`.
- No replacement of the compiler/package boundary.
- No replacement of NSGA-II with a different optimizer family.
- No replacement of `codex app-server` transport.
- No pretending that already-audited drift is resolved before the code actually changes.

---

## 9. Sign-off

This meta plan locks scope, sequencing, and cross-cutting concerns. When a phase is ready for implementation, convert it into a file-based implementation plan using the repo's planning workflow (currently `planning-with-files`) before touching production code.
