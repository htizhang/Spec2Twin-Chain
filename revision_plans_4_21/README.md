# Revision Plans - 2026-04-21

This folder is the planning workspace for the next major revision of `dt_builder_research`. Its purpose is to reduce the paper-to-code delta against [`METHODOLOGY.md`](../METHODOLOGY.md), address the live issues and follow-ups captured in [`architecture.md`](../architecture.md) and [`architecture_audit.md`](../architecture_audit.md), and sequence the resulting work into bounded phases.

**Planning only - no production code lives here.** These documents are phase plans, not implementation diffs.

## Contents

| File | Purpose |
|---|---|
| [`00_META_PLAN.md`](./00_META_PLAN.md) | Overarching scope, source docs, locked decisions, improvement axes, phase sequencing, and cross-cutting concerns. **Start here.** |
| [`phase_1_foundations.md`](./phase_1_foundations.md) | Parallelism, large-function refactor, install-aware paths, measured benchmark harness, baseline CI, early legacy-lane migration groundwork, and app-server boundary hardening groundwork. |
| [`phase_2_methodology_core.md`](./phase_2_methodology_core.md) | Repo-grounded archive/exemplar/hypervolume plan on top of the current research-layer run/result surfaces. **Largest methodology delta.** |
| [`phase_3_three_axis_codex_expansion.md`](./phase_3_three_axis_codex_expansion.md) | Three-axis rollout, five new Codex agents, ten new skills, and committee orchestration on top of the Phase 2 substrate. |
| [`phase_4_polish_production.md`](./phase_4_polish_production.md) | Config consolidation, asset-execution tests, LICENSE, compile cache, warm-start, CI/lint/coverage, `dt-engine` entry point, final legacy-lane retirement, and full boundary regression gates. |

## Source-of-truth docs the plans reference

- [`../METHODOLOGY.md`](../METHODOLOGY.md) - frozen methodology reference.
- [`../architecture.md`](../architecture.md) - implementation reference.
- [`../architecture_audit.md`](../architecture_audit.md) - correction layer for remaining architecture drift.
- [`../DESIGN.md`](../DESIGN.md) - design intent.
- [`../README.md`](../README.md) - primary repo navigation.
- [`../DETAILED_IDENTIFIED_ISSUES.md`](../DETAILED_IDENTIFIED_ISSUES.md), [`../EXTERNAL_REVIEW_VERIFICATION.md`](../EXTERNAL_REVIEW_VERIFICATION.md), [`../docs/maintenance/`](../docs/maintenance/) - audit and maintenance context.

## Locked-in decisions

See [`00_META_PLAN.md`](./00_META_PLAN.md) Section 2.

In short:

1. three-axis `J = [J_fit, J_stab, J_cost]` is the eventual target policy
2. new skills are Codex-bootstrapped
3. the committee pattern is fixed at a high level
4. multi-fidelity is out of scope
5. cost is not the limiting factor

## Phase sequencing at a glance

```text
Phase 1 ---- Phase 2 ---- Phase 3
                 ^
                 |
               Phase 4  (may overlap where surfaces do not collide)
```

- Phase 1 is still the first code phase. It clears foundational refactor, measurement, and concurrency work.
- Phase 1 should also start the legacy-lane unification track with inventory, warnings, caller mapping, and parity scaffolding.
- Phase 1 should also start the app-server boundary-hardening track for the currently shipped prompts and transport surface.
- Phase 2 lands the archive/exemplar/selection substrate on the current research-layer contracts.
- Phase 3 rolls out three-axis objectives and the larger Codex committee on top of that substrate.
- Phase 4 is cleanup and productionization; some of it can overlap, but the actual deletion half of legacy-lane retirement and the full F-strict completion should wait until the earlier groundwork and the Phase 2/3 methodology changes are stable.

## How to use these plans

- To review overall scope and sequencing: read [`00_META_PLAN.md`](./00_META_PLAN.md).
- To understand a specific phase: open that phase's file and verify its assumptions against the source-of-truth docs above.
- To prepare implementation work: turn the phase into a file-based implementation plan with the repo's planning workflow (currently `planning-with-files`) before touching production code.

## Conventions used throughout

- Load-bearing code claims should cite `file:line`.
- Methodology claims should cite the relevant `METHODOLOGY.md` section.
- New behavior should land behind explicit feature flags during rollout.
- Phase plans must state clearly how new artifacts surface through the current `run.json`, candidate JSON, `score_report.json`, and deliverables-manifest shapes.
- Formal schema-version fields or migration shims are future work, not an assumed current capability.
- No replacement of the compiler/package boundary or NSGA-II optimizer family is in scope.

## Important reading note

Do not read this folder as if it already closes every item in `architecture.md` Section 15. It is a planning surface. Some active issues and follow-ups remain outside the current plan set, and several phase docs are intentionally narrower than the manuscript language because they must fit the live repository contracts first.
