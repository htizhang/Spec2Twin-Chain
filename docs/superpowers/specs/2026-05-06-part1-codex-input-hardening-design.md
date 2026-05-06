# Part 1 Codex Input Hardening Design

Date: 2026-05-06

## Purpose

Improve Part 1 paper-experiment performance by strengthening the Codex-facing experiment inputs, skill guidance, loop budgets, and validation evidence while preserving the unified request-native runtime workflow.

The working hypothesis is that the current poor/stale Part 1 performance is not primarily caused by the core runtime. It is more likely caused by weak worker-facing guidance, shallow generic skills, small outer-loop budgets, limited top-K history, and stale result artifacts. This design tests that hypothesis without changing the core runtime unless a regression test exposes a concrete bug.

## Non-negotiable boundaries

### In scope

- Generic core skill improvements under `app_bundle/skills`.
- Part 1-specific context, diagnostics, configs, and evidence under `paper_experiments/config/part1` and related Part 1 result/reporting surfaces.
- Part 1 harness behavior that selects inputs, loop budgets, skill names, and validations.
- Part 1 tests that protect context placement, exemplar semantics, artifact validity, and result-refresh assumptions.

### Out of scope

- No redesign of `src/dt_builder_backend` request-native runtime workflow.
- No new runtime lane.
- No methodology rewrite.
- No core package-pipeline changes unless a failing test proves a real runtime bug.
- No Part 2/Part 3 paper-experiment changes in this pass.
- No default-CI live Codex tests; live Codex remains opt-in and credential-bearing.

## Architecture separation

The repo should preserve this separation:

- `src/dt_builder_backend`: unified request-native DT-builder runtime and package pipeline.
- `app_bundle`: core reusable worker-facing assets shipped with the app, including generic skills.
- `paper_experiments`: non-core paper experiment harnesses, adapters, configs, context, diagnostics, and results.
- `METHODOLOGY.md`: frozen target methodology for interpreting the paper experiments.

This pass should improve Part 1 by changing the experiment-facing inputs to the existing runtime, not by special-casing the runtime for Part 1.

## Core skill design

`app_bundle/skills` is core product material. It must not contain paper-specific wording such as “Part 1”, `paper_experiments`, paper section labels, stale run IDs, or one-off BlockSim incident notes.

Core skills may contain reusable examples and anti-patterns, but those examples must be phrased generically. For example:

- Good: “Avoid registry-wide `pow_difficulty` bounds such as `[1, 1e18]` when realistic EVM-PoW ranges are known.”
- Good: “Duration-dependent count metrics require the simulation horizon to match the reference evidence.”
- Bad for core skills: “In Part 1, the old run used 100 blocks instead of 33.”

Recommended generic core skill direction:

- Generalize the paper-specific calibration skill into a reusable EVM-PoW or reference-simulator calibration skill, for example `evm-pow-calibration` or `reference-simulator-calibration`.
- Deepen `reference-family-evm-pow` with EVM-PoW mechanism guidance, realistic parameter scales, PoW timing semantics, uncle/stale mechanics, and warnings against PoS/PBS drift.
- Deepen `blockchain-mempool-modeling` with offered demand, block capacity, gas-per-transaction, mempool cap, and uncle-rate coupling guidance.
- Deepen `evaluation-normalization` with canonical KPI names, fit-error interpretation, relative-error sensitivity, and duration-dependent metric warnings.

Core skills should follow Codex skill best practices: focused job, clear activation description, explicit inputs/outputs, imperative guidance, and references/scripts only where they improve reliability.

## Paper-experiment overlay design

Part 1-specific facts belong under `paper_experiments`, not in `app_bundle`.

Part 1 context may include:

- BlockSim as the specific reference simulator.
- BlockSim model/config details.
- Current trace block count and duration target.
- Target KPIs and baseline values.
- Part 1 reporting constraints.
- Known Part 1 failure notes, such as stale 100-tick artifacts, tx underproduction, uncle-rate overshoot, or over-wide bounds.

A Part 1-specific diagnostic note may be added under `paper_experiments/config/part1`, for example `failure_notes.md`, but it must not be treated as a methodology exemplar.

## Exemplar semantics

`METHODOLOGY.md` defines exemplars as top-K high-utility candidates selected from the global Pareto archive:

- `A_global` stores high-performing candidates discovered by the loop.
- `E_t` is selected from `A_global` via top-K by request utility.
- `H_t` formats those exemplars as in-context history for the next upper-level iteration.

This pass must keep that semantics intact.

Allowed changes:

- Increase `top_k_exemplars` as a hyperparameter of the frozen method.
- Improve formatting of top-K archive entries if the selection rule remains top-K high-utility archive candidates.
- Add tests that protect this behavior.

Not allowed without methodology/runtime redesign:

- Mixing manually curated negative examples into `top_k_exemplars`.
- Redefining top-K as “best plus worst plus diverse failures”.
- Treating generic skill anti-patterns as methodology exemplars.

Generic anti-patterns belong in core skills. Part 1-specific failure notes belong in `paper_experiments`. Neither should be labeled as top-K exemplars.

## Loop and budget policy

Two outer iterations is too small to seriously test the bi-level loop in Algorithm 2. This pass should make larger outer loops the serious Part 1 setting.

Recommended evaluation settings:

- Initial serious setting: `outer_iterations=8`.
- Additional settings: `outer_iterations=4`, `outer_iterations=12`.
- Optional stress setting: `outer_iterations=16` after smaller runs are stable.
- Top-K settings: `top_k_exemplars=3`, `5`, and `8`.
- Stage 2 budget settings: `max_iterations=15`, `30`, and `60`.

Recommended focused grid:

- `T=4, K=3` for a moderate sanity run.
- `T=8, K=5` as the first serious run.
- `T=8, K=8` to test richer history.
- `T=12, K=8` if the previous runs are stable.

Avoid starting with very large K values. Too many exemplars can pollute the prompt with mediocre historical candidates and may not help unless the archive is already rich.

## Harness design

The Part 1 harness may change only where it selects or validates inputs to the unified runtime.

Allowed harness changes:

- Update invoked skill names from paper-specific to generic core skills.
- Build richer request text from generic skills plus Part 1-specific context.
- Include experiment-local diagnostic notes separately from methodology exemplars.
- Expose or document larger `outer_iterations`, `top_k_exemplars`, and Stage 2 budgets.
- Add validation checks before accepting Part 1 artifacts.
- Refresh Part 1 summaries after the revised input stack is stable.

Disallowed harness changes:

- A new runtime lane.
- A Part 1-specific compiler.
- Custom Stage 2 optimizer behavior outside the unified methodology shell.
- Any change that makes Part 1 no longer use the request-native workflow.

## Validation and tests

Add or strengthen tests around the experiment layer.

Recommended checks:

1. **Core skill genericity**
   - `app_bundle/skills` must not contain paper-specific terms such as “Part 1” or `paper_experiments`.

2. **Part 1 context placement**
   - BlockSim-specific and paper-section-specific context should live under `paper_experiments/config/part1` or related Part 1 experiment files.

3. **Methodology exemplar semantics**
   - `_format_exemplar_block(...)` should continue to format top-K archive entries.
   - Curated negative examples must not be mixed into methodology top-K exemplars.

4. **Outer-loop configuration evidence**
   - Serious Part 1 run docs/configs should show larger settings such as `T=8`, `K=5` or `K=8`, and Stage 2 `max_iterations >= 30` for evaluation runs.

5. **Artifact validity**
   - Accepted generated artifacts should preserve duration equal to the trace block count.
   - Current BlockSim target should produce 33 blocks when that is the trace block count.
   - Canonical KPI names should be present.
   - EVM-PoW profile should remain active.
   - PoS/PBS drift should be absent.
   - Key EVM-PoW parameter bounds should not be obviously registry-wide.

## Evidence refresh sequence

Do not begin with a full expensive live Codex sweep.

Recommended sequence:

1. Fast replay sanity with current/revised inputs.
2. Serious replay runs for `T=4,K=3`, `T=8,K=5`, and `T=8,K=8`.
3. Optional replay run for `T=12,K=8` if stable.
4. Limited live Codex author runs on the best replay-tested settings.
5. Regenerate Part 1 result summaries and tables only after the revised input stack is stable.

## Success criteria

This design succeeds if:

- Core runtime files remain unchanged except for proven bug fixes.
- Core skills are reusable and not paper-specific.
- Part 1-specific context is isolated under `paper_experiments`.
- Methodology exemplar semantics remain frozen.
- Larger outer-loop and top-K settings are documented and tested.
- Regenerated results either improve Part 1 performance or clearly show the remaining bottleneck.
- The final report can distinguish runtime behavior, skill/input quality, outer-loop budget effects, and simulator-fidelity limitations.

## Known risks

- Richer generic skills may not be sufficient if the runtime simulator lacks mechanisms needed to match BlockSim.
- Larger outer loops increase live Codex cost and failure exposure.
- Larger K may degrade prompt quality if archive candidates are mediocre.
- If performance remains poor after this pass, the next discussion may need to consider a methodology extension such as separate anti-pattern memory, but that is explicitly outside this design.
