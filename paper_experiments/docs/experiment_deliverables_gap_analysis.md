# Gap Analysis: Paper Experiment Deliverables vs Current Repo

**Date:** 2026-04-24  
**Status:** Evidence-backed gap document.  
**Purpose:** Compare the deliverables implied by the March experiment design/email thread and `paper_experiments/experiments_bilevel_transformation.md` against the current live repo implementation.
**Authority note (2026-05-05):** This is paper-deliverable tracking, not core runtime architecture guidance. Resolved experiment rows mean paper-facing config/runner/evaluator/result/manifest surfaces exist over shared package-first machinery; they do not imply one unified packed runtime or that every paper harness surface is a canonical capability-registry feature.

## 1. Sources read

Primary experiment sources:

- `paper_experiments/docs/experiment_design.pdf`
- `paper_experiments/docs/UC Berkeley Mail - DT experiments.pdf`
- `paper_experiments/experiments_bilevel_transformation.md`

Methodology / architecture sources:

- `METHODOLOGY.md`
- `architecture.md`
- `architecture_audit.md`
- `paper_experiments/experiments_scope.md`
- `paper_experiments/part1-experiment-contract.md`
- `paper_experiments/docs/part2_mev_12s_method.md`
- `docs/maintenance/phase_6_completion_log.md`

Live repo surfaces checked:

- `paper_experiments/config/`
- `paper_experiments/results/`
- `paper_experiments/scripts/`
- `src/dt_builder_backend/mev_pbs/`
- `app_bundle/seeds/`
- `app_bundle/skills/`
- relevant tests under `tests/`

## 2. Source expectation, in one sentence

The expected paper deliverables are not merely a generic builder demo. They are a family of experiment-specific DT or DT-enabled optimization artifacts: a calibrated Ethereum mempool DT, congestion and adversarial variants of that DT, a validator-side MEV/PBS policy experiment under a 12-second constraint, and a sender-side inclusion policy experiment.

`METHODOLOGY.md` defines the common construction loop as constrained bi-level optimization over architecture `d` and conditional parameters `theta`, with objectives `J_fit`, `J_stab`, and `J_cost`, structural validity `I_ct`, and dynamic guardrails `g_k`.

`experiments_bilevel_transformation.md` then makes the broader reading explicit: each email-driven experiment can be transformed into a tuple with target system, substrate, discrete design variables, continuous parameters, evidence, objective vector, structural validity, guardrails, and primary output.

## 3. Current repo capability summary

The current repo is strongest for:

1. **Part 1 calibration / replica construction**
   - There are Part 1 configs, scripts, sweep outputs, Stage 1/Stage 2 artifacts, result drafts, and reproducibility artifacts under `paper_experiments/`.
   - The Part 1 contract correctly narrows the fidelity boundary to an Ethereum PoW-shaped BlockSim baseline, not post-Merge PBS / MEV-Boost fidelity.

2. **An executable deterministic 2.1a congestion/scaling slice**
   - `paper_experiments/config/part2_congestion/` now contains synthetic peak-load, gas-spike, and throughput-collapse fixtures plus schemas and request text.
   - `src/dt_builder_backend/congestion/` now provides the deterministic breakdown evaluator/oracle, runtime-metric surface, and fixture loader.
   - `paper_experiments/scripts/run_part2_congestion.py` and `extract_part2_congestion_results.py` now emit and summarize a reproducible result tree under `paper_experiments/results/part2_congestion/deterministic_smoke/`.
3. **An initial deterministic 2.2a MEV/PBS slice**
   - There is a committed deterministic fixture pack and schema under `paper_experiments/config/part2_mev/`.
   - There is a backend MEV/PBS module under `src/dt_builder_backend/mev_pbs/`.
   - There are MEV/PBS scoring, conflict graph, policy evaluator, runtime, harness, and result-extraction tests.
   - `docs/maintenance/phase_6_completion_log.md` records one gated live Codex Phase 6 PASS artifact bundle.

The current repo is weakest for:

1. **2.1b adversarial/illicit behavior injection as a paper-grade deliverable**
2. **2.2b transaction inclusion optimization**
3. **Real MEV-Boost / live relay comparison for 2.2a**
4. **Unified paper-deliverable manifests tying all experiments to comparable evidence, metrics, tables, and acceptance thresholds**
5. **Phase 7 2.1a historical/live-data upgrades** (optional; the deterministic executable 2.1a slice is now present)

## 4. Experiment-by-experiment gap matrix

| Experiment | Expected deliverable from source docs | Current repo state | Gap severity | Main gap |
|---|---|---|---:|---|
| Part 1 - Ethereum mempool calibration | Calibrated mempool DT `c_hat_mempool = (d_hat, theta_hat)` against BlockSim evidence; provenance/config, trace, baseline KPIs, Stage 1 outputs, Stage 2 optimization outputs, run manifest | Strongest implemented slice. Part 1 configs/results/scripts exist across `part1`, `part1_v2`, and `part1_v3`; Stage 1/2 artifacts exist; Part 1 contract explicitly lists required outputs | Low-Medium | Paper-grade framing must keep the PoW-shaped BlockSim fidelity boundary; do not overclaim post-Merge/PBS realism |
| 2.1a - Congestion / scaling | Congestion-regime DT with peak-load target system, high-load evidence, bottleneck model, breakdown/throughput curves, stress-search outputs | Phase 7 deterministic slice now exists: `part2_congestion` fixtures, `dt_builder_backend.congestion` evaluator/oracle, package-scoped/canonical parameter surface, scoring plan, guardrails, runner/extractor, result tree, skill/agent/seeds, and tests | Low-Medium remaining gap | Deterministic synthetic pack is executable; historical gas-spike/live-trace ingestion remains out of scope |
| 2.1b - Adversarial / illicit behavior injection | Adversarial joint-system DT with adversary modules, attack traces or injected runs, fingerprint/anomaly surfaces, boundary/stability outputs | Generic custom-component and guardrail machinery exists, but no dedicated adversarial fixtures, skill/seed, agent artifact, scorer, or result tree | High deliverable gap; higher scenario/oracle distance | Missing adversarial scenario library, fingerprint oracle, and joint-system evaluation harness |
| 2.2a - MEV in 12 seconds | Validator-side policy twin over mempool substrate; bundle/opportunity extraction, conflict handling, ordering, timing policy, reward comparison to MEV-Boost, 12s guardrail evidence | Partial implementation. Deterministic synthetic fixture, conflict graph, greedy policy evaluator, runtime telemetry, scoring, parameter admission, and live Codex artifact exist | Medium-High | Current slice is synthetic and bounded; no live relay / real MEV-Boost dataset integration; fixed greedy evaluator dominates over broader policy-family search |
| 2.2b - Inclusion optimization | Sender-side inclusion-policy twin; minimum priority fee for target inclusion probability within N blocks, fee-vs-inclusion curves, adversarial/congestion conditions | No dedicated inclusion config/result/script/test directory found; only generic fee/mempool primitives and broad skill text exist | High deliverable gap; medium new-oracle distance | Missing sender-policy harness, inclusion-probability oracle, fee-curve scorer, and result artifacts |

## 5. Detailed gaps

### Gap A - Expected deliverables are broader than the current executable experiment set

**Expected:**

The experiment design PDF describes two major parts:

- Part 1: construct and calibrate the Ethereum mempool DT against BlockSim.
- Part 2: use the calibrated twin for what-if scenarios and downstream optimization, including congestion/scaling, adversarial injection, MEV strategy optimization, and transaction inclusion optimization.

The email thread then sharpens the flagship application: whether AI/LLM can find a profitable block in less than the 12-second interblock window, compared with MEV-Boost-like outcomes, with attention to conflicting profitable bundles.

`experiments_bilevel_transformation.md` goes further and defines expected primary outputs for all five transformed experiments:

- Part 1: calibrated mempool DT.
- 2.1a: calibrated congestion-regime DT.
- 2.1b: calibrated adversarial joint-system DT.
- 2.2a: calibrated validator-policy twin.
- 2.2b: calibrated sender-policy twin.

**Current repo:**

The repo has strong Part 1 artifacts, a deterministic Phase 7 2.1a congestion/scaling slice, and an initial deterministic 2.2a MEV/PBS slice. It does not yet have paper-grade executable deliverables for 2.1b or 2.2b, and 2.2a still lacks the historical MEV-Boost comparison path.

Evidence from live tree:

- `paper_experiments/config/part1/` exists.
- `paper_experiments/config/part1_v3/` exists.
- `paper_experiments/results/part1/` exists with many Stage 1/Stage 2 artifacts.
- `paper_experiments/config/part2_congestion/` exists.
- `paper_experiments/results/part2_congestion/deterministic_smoke/` exists.
- `paper_experiments/config/part2_mev/` exists.
- `paper_experiments/results/phase6_live/` exists.
- No matching directories were found for:
  - `paper_experiments/config/part2_adversarial/`
  - `paper_experiments/config/part2_inclusion/`
  - `paper_experiments/results/part2_adversarial/`
  - `paper_experiments/results/part2_inclusion/`

**Gap:**

The paper-deliverable surface is incomplete. The repo currently supports a subset of the expected experiment family, not the full transformed family.

### Gap B - 2.1a congestion/scaling executable experiment pack

**Phase 7 status (2026-04-24): resolved for deterministic paper-executable coverage.** The live tree now has `paper_experiments/config/part2_congestion/`, `src/dt_builder_backend/congestion/`, `paper_experiments/scripts/run_part2_congestion.py`, `paper_experiments/scripts/extract_part2_congestion_results.py`, `paper_experiments/results/part2_congestion/deterministic_smoke/`, `app_bundle/skills/congestion-regime-modeling/`, `app_bundle/seeds/capability-congestion.json`, `app_bundle/seeds/evaluation-congestion-breakdown.json`, and Phase 7 tests. Remaining 2.1a work is optional historical/live data, not absence of an executable pack.

**Expected deliverables:**

From `experiment_design.pdf` and `experiments_bilevel_transformation.md`, 2.1a needs:

- peak-load / congestion target system;
- congestion-specific architecture choices;
- traffic rates, elasticity parameters, queue thresholds, backpressure coefficients, and latency sensitivities;
- high-load evidence such as synthetic BlockSim stress scenarios or historical gas-spike traces;
- objective values for congestion-curve fit, stability under stress, and simulation/operation cost;
- guardrails for throughput collapse, queue explosion, and computational budget;
- outputs such as breakdown-point curves and maximum-throughput capacity.

**Current repo:**

The repo now has a dedicated deterministic congestion experiment pack, result tree, and acceptance artifact. Historical gas-spike ingestion remains a future upgrade.

The closest existing surfaces are generic:

- mempool-related catalog/skills;
- generic scoring and custom-component machinery;
- Part 1 BlockSim calibration artifacts.

**Gap:**

`dt_builder_backend.congestion.evaluate_fixture_pack` now turns high-load scenarios into measured breakdown curves, explicit breakdown-threshold estimates, runtime metrics, guardrail evidence, and score reports. `congestion_reference.json` is on the executable path as the external reference source. The remaining caveat is that the Phase 7 pack is synthetic/deterministic rather than historical/live.

### Gap C - 2.1b adversarial/illicit behavior lacks scenario library and oracle

**Expected deliverables:**

2.1b requires:

- a joint mempool + adversary target system;
- attack topology, adversary type, attack path, detection/defense architecture, and observation surfaces;
- attack timing, intensity, concealment, disturbance parameters, and defense thresholds;
- attack-regime traces or injected adversarial simulation runs;
- anomaly/fingerprint definitions;
- boundary/stability outputs showing covert or disruptive attack configurations.

**Current repo:**

The repo has useful generic machinery:

- bounded custom components;
- component validation / dry-run / verifier gates;
- dynamic guardrails;
- Phase 6 component/parameter admission machinery.

But those are infrastructure, not an adversarial experiment deliverable. The live tree does not show a dedicated adversarial paper experiment pack or result directory.

**Gap:**

The repo lacks the domain-specific adversarial fixtures, attack modules, fingerprint/scoring oracle, and result artifacts needed to claim 2.1b as executed.

### Gap D - 2.2a MEV/PBS is partially realized but not yet the full email deliverable

**Expected deliverables:**

The email thread emphasizes:

- AI/LLM finds a profitable block in a short time;
- specifically, the relevant window is less than or equal to 12 seconds;
- results should be compared with MEV-Boost-like numbers;
- conflicting profitable bundles are a central difficulty;
- the finding could challenge PBS because a validator may not need the searcher/builder pipeline if it can find a sufficiently good block quickly.

The transformation document reframes this as a validator-side block-construction / MEV-policy twin with:

- bundle-generation family;
- conflict-resolution family;
- scoring architecture;
- ordering / assembly logic family;
- fallback / timeout architecture;
- pruning thresholds, search budgets, surrogate weights, conflict penalties, timeout budgets, admission thresholds, and risk caps;
- `J_fit`, `J_stab`, and `J_cost`, including the 12-second requirement.

**Current repo:**

The repo has a meaningful bounded slice:

- `paper_experiments/config/part2_mev/fixture_pack.json`
- `paper_experiments/config/part2_mev/mev_boost_reference.json`
- `paper_experiments/config/part2_mev/fixtures/slot_2_2a_reference_0001.json`
- `src/dt_builder_backend/mev_pbs/`
- `paper_experiments/scripts/run_part2_mev_12s.py`
- `paper_experiments/docs/part2_mev_12s_method.md`
- `tests/test_mev_pbs_*`
- `tests/test_part2_mev_harness.py`
- `paper_experiments/results/phase6_live/`

The deterministic harness emits:

- request pack;
- fixture summary;
- parameter admission report;
- component contract report;
- MEV policy architecture;
- optimizer summary;
- score report;
- completion metadata.

**Gap:**

The current 2.2a slice is a bounded deterministic research harness, not yet the full paper deliverable implied by the email.

Specific remaining gaps:

1. **MEV-Boost comparison is synthetic / reference-local, not live or historical.**
   - The repo has `mev_boost_reference.json`, but no real relay / Flashbots / MEV-Boost dataset integration was found.

2. **The policy family is narrow.**
   - The deterministic harness uses a greedy conflict-aware evaluator. This is valid as a proof surface, but it is not yet a broad search over block-building algorithm families.

3. **Combinatorial MEV choices are mostly nested inside the evaluator.**
   - `experiments_bilevel_transformation.md` lists three possible treatments: lift combinatorial choices into `d`, expose thresholds in `theta`, or keep them as an evaluator subroutine. The repo currently leans on the third path for the deterministic slice.

4. **The artifact is not a production validator / live relay claim.**
   - `part2_mev_12s_method.md` and `phase_6_completion_log.md` correctly state this non-goal.

5. **Live LLM evidence is gated.**
   - One live PASS bundle is recorded, but live Codex MEV tests are not part of the default regression path.

### Gap E - 2.2b transaction inclusion optimization is essentially unimplemented as a paper experiment

**Expected deliverables:**

2.2b requires:

- sender-side fee-bidding policy architecture;
- transaction replacement / resubmission logic;
- urgency / target-horizon logic;
- congestion-aware or adversary-aware policy choices;
- fee-curve coefficients, minimum bump percentages, retry intervals, urgency thresholds, target inclusion horizon settings;
- evidence such as inclusion timing distributions and fee-vs-inclusion curves;
- objectives for inclusion-probability fit, robustness, and fee/cost;
- guardrails for minimum inclusion probability over `N` blocks, fee caps, and valid replacement behavior.

**Current repo:**

No dedicated inclusion experiment directory, runner, scorer, or result tree was found. General mempool and fee-market primitives exist, but they do not constitute the expected paper deliverable.

**Gap:**

The repo needs a sender-policy harness and inclusion-probability oracle before 2.2b can be claimed as executed.

### Gap F - The repo can accept detailed descriptions/skills, but executable admission still needs evaluator and compiler surfaces

**Expected:**

The high-level agentic expectation is that, given sufficient inputs and context, the LLM agents can formulate the relevant DT architecture, parameters, objectives, and constraints.

**Current repo:**

That expectation is now partially supported by Phase 6:

- richer component authoring contracts;
- package-scoped parameter contracts;
- compiler-owned parameter admission modes `off`, `audit`, `admit`;
- bounded custom-runtime validation and verifier gates;
- MEV/PBS specialist agent and skill surfaces.

**Gap:**

Detailed descriptions or skills are not enough by themselves. For a paper experiment to become an executable deliverable, the repo also needs:

- admissible component contracts;
- optimizer-visible parameter surfaces;
- scoring plans;
- guardrail logic;
- an evaluator/oracle;
- fixtures or real data;
- reproducible result artifacts.

This is already present for Part 1, now present for deterministic 2.1a, and partially present for 2.2a. It is not yet present for 2.1b or 2.2b.

## 6. Cross-cutting deliverable gaps

### 6.1 Missing unified experiment manifest

There is no single manifest that enumerates all expected paper experiments and marks, for each one:

- input files;
- substrate dependency;
- runner command;
- expected outputs;
- objective definitions;
- acceptance thresholds;
- paper table/figure outputs;
- reproducibility status.

Without this, the repo has many useful artifacts but no single paper-deliverable contract.

### 6.2 Missing paper-grade result tables for the full family

Part 1 has result drafts and figures. 2.2a has score reports and deterministic harness artifacts. The rest of the family does not yet have comparable result tables/figures.

Expected paper-grade tables include at least:

- Part 1: calibration error, parameter recovery, stability, runtime.
- 2.1a: throughput/breakdown capacity under stress.
- 2.1b: attack intensity vs stability/detectability frontier.
- 2.2a: reward captured vs MEV-Boost baseline vs wall-clock budget.
- 2.2b: minimum fee vs inclusion probability over `N` blocks.

### 6.3 Missing real-data boundary for flagship 2.2a

The flagship claim depends on comparison to MEV-Boost-like outcomes. The current repo has a deterministic fixture and reference file, but no real relay dataset or live external data ingestion path. This is acceptable for a deterministic proof slice, but not sufficient for the strongest paper claim.

### 6.4 Missing specialized skills/seeds for three experiments

Current Phase 6 added MEV-focused assets. Missing or not yet first-class:

- congestion-analysis seed/skill (**Phase 7 resolved: `congestion-regime-modeling`, `capability-congestion`, `evaluation-congestion-breakdown`**);
- adversarial-injection seed/skill;
- sender-inclusion-policy seed/skill;
- corresponding evaluator/reviewer agent artifacts.

### 6.5 Methodology-vs-deliverable wording gap

`experiments_scope.md` preserves a conservative reading: 2.2a and 2.2b are applications of the mempool DT. `experiments_bilevel_transformation.md` gives the broader operational reading: they can be made explicit bi-level instances by defining validator-policy and sender-policy twins over the mempool substrate.

Both are useful, but a paper deliverable must choose wording carefully:

- If claiming strict `METHODOLOGY.md` DT construction, emphasize Part 1, 2.1a, and 2.1b.
- If claiming the broader operational bi-level family, explicitly define the optimized target system for 2.2a and 2.2b, and show the executable artifacts that realize that target.

The repo currently supports the broader wording conceptually, but only partially executes it.

## 7. Prioritized gap list

| Priority | Gap | Why it matters |
|---:|---|---|
| 1 | Add one more executable missing experiment pack | **Resolved by Phase 7 for deterministic 2.1a.** The next missing pack should be 2.2b or 2.1b depending on whether the next goal is policy-template validation or adversarial coverage |
| 2 | Extract a unified experiment manifest/template from Part 1 + 2.2a + the next landed pack | Still open. Phase 7 now provides the extra implementation needed to begin manifest/template extraction, but the close-all-gaps plan defers full manifest work until the inclusion pack validates the second policy-twin shape |
| 3 | Add the remaining 2.1b / 2.2b packs not covered by Phase 7 | Needed to close the full experiment family from the design PDF and transformation doc |
| 4 | Upgrade 2.2a from deterministic synthetic proof to paper comparison | Needed for the flagship MEV/PBS claim against MEV-Boost-like numbers |
| 5 | Add paper result generation for all experiments | Needed for consistent tables/figures in the manuscript |
| 6 | Keep gap status tied to completion logs | Prevents stale gap text after future phases land |

## 8. Bottom-line assessment

The current repo is a credible substrate for the paper experiments, but it does not yet fully deliver the full experiment suite expected by the PDFs/email thread and the broader transformation document.

Best-supported current claim:

> The repo implements the core bi-level DT builder, has paper-relevant Part 1 calibration artifacts, and has deterministic/live-gated paper experiment layers over shared request-native/package-first machinery. These are paper-facing deliverables, not proof of one unified packed runtime.

Claim that is not yet supported:

> The repo fully executes all five transformed paper experiments with paper-grade deliverables.

Most important gap:

> The repo still needs experiment-specific evaluator/oracle/result surfaces for 2.1b and 2.2b, plus a stronger MEV-Boost comparison path for 2.2a.

## 9. Staleness / resolution checklist

This document is a snapshot. Future phase logs should mark a gap resolved only when the corresponding executable surfaces and artifacts exist in the live tree.

| Gap | Becomes stale / resolved when... |
|---|---|
| Gap A - broader expected deliverables than current executable set | **Resolved by Phase 10 (2026-04-25) at the paper-experiment layer:** all five experiment classes have committed config, runner, evaluator/oracle, result artifacts, and manifest entries; cross-experiment paper-table generator (`paper_experiments/scripts/generate_paper_tables.py`) emits Tables 1–5 from one command; manifest evolved to schema 1.1.0 with additive historical/table-generator metadata. This does not promote every harness surface to core runtime authority. Gap D / §6.3 (real-data boundary) is tracked separately below. |
| Gap B - 2.1a congestion pack missing | **Resolved by Phase 7 (2026-04-24):** `part2_congestion` pack, high-load fixtures, congestion/breakdown scorer, guardrails, runner, tests, deterministic result tree, and table artifacts exist |
| Gap C - 2.1b adversarial pack missing | **Resolved by Phase 9 (2026-04-24):** `paper_experiments/config/part2_adversarial/` (5 scenarios + schemas + reference), `src/dt_builder_backend/adversarial/` (fixture_loader, adversary_policy_evaluator, detection_oracle, joint_system_telemetry), `paper_experiments/scripts/run_part2_adversarial.py` + `extract_part2_adversarial_results.py` with 10-artifact deterministic tree + paper_table_attack_frontier.json + paper_table_stability_impact.json, `app_bundle/seeds/capability-adversarial-injection.json` + `evaluation-adversarial-fingerprint.json`, `app_bundle/codex/agents/adversarial_scenario_architect.toml` + `detection_oracle_reviewer.toml`, `app_bundle/skills/adversarial-mempool-modeling/SKILL.md` + `fingerprint-oracle-authoring/SKILL.md`, `paper_experiments/docs/part2_adversarial_method.md`, 10 new test files. Hybrid template: environment side = Part 1 calibration; adversary side = 2.2a policy-twin. Classification: `hybrid_calibration_policy_twin`. Full detail in `docs/maintenance/phase_9_completion_log.md`. |
| Gap D - 2.2a bounded synthetic MEV/PBS slice | **Phase 10 resolved-with-explicit-deferral (2026-04-25):** Two of the three sub-requirements are fully resolved — broadened policy family (`conflict_aware_exact_subset`, `conflict_aware_beam_search` added to `policy_evaluator.py` with package-scoped numeric knobs `mev_beam_search_width`/`mev_beam_search_depth`/`mev_exact_subset_max_n`; `tests/test_broadened_policy_family.py`), and historical-comparison harness (`src/dt_builder_backend/mev_pbs/dataset/` with `relay_archive_loader.py` + `historical_comparison.py` + `dataset_schema.py`; `tests/test_relay_archive_loader.py` + `tests/test_historical_comparison.py`; committed deterministic archive-shaped CI fixtures at `paper_experiments/config/part2_mev/historical/default/`). The third sub-requirement (real licensed live archive comparison) is **explicitly deferred** because Wave 0's data-source research pass identified no openly-redistributable, license-clean, schema-stable archive endpoint within the recorded ceilings. The **Phase 10 in-tree complete** tier is achieved; **historical-evidence complete** tier is achievable when an operator wires their own credentialed source via `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` + `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH=...`. Wave 0 evidence + per-source attempt log: `docs/maintenance/phase_10_completion_log.md`. |
| Gap E - 2.2b inclusion pack missing | **Resolved by Phase 8 (2026-04-24):** `paper_experiments/config/part2_inclusion/` (5 scenarios + schemas + reference), `src/dt_builder_backend/inclusion/` (fixture_loader, sender_policy_evaluator, fee_curve_scorer, replacement_model), `paper_experiments/scripts/run_part2_inclusion.py` + `extract_part2_inclusion_results.py` with 9-artifact deterministic tree + paper_table_inclusion_curve.json, `app_bundle/codex/agents/sender_inclusion_policy_architect.toml`, `app_bundle/skills/inclusion-policy-twin/SKILL.md` (phase-agnostic), `app_bundle/seeds/capability-inclusion-policy.json` + `evaluation-inclusion-policy.json`, `paper_experiments/docs/part2_inclusion_method.md`, 10 new test files. Full detail in `docs/maintenance/phase_8_completion_log.md`. |
| Gap F - descriptions/skills not sufficient by themselves | For each experiment, the seven executable surfaces exist: component contracts, optimizer-visible parameters, scoring plan, guardrails, evaluator/oracle, fixtures/data, and reproducible artifacts |
| Unified manifest gap (§6.1) | **Resolved by Phase 10 (2026-04-25):** `paper_experiments/manifest.json` evolved additively to schema **1.1.0** with all 5 entries carrying the additive Phase 10 fields (`live_data_source`, `license_notes`, `historical_fixture_path`, `deterministic_fallback`, `result_root`, `paper_table_slot`, `table_source_artifacts`). `paper_experiments/scripts/validate_experiment_manifest.py` extended to enforce additive fields per-entry-schema-version; legacy v1.0.0 entries continue to validate without the new fields. `paper_experiments/docs/experiment_template.md` documents the additive evolution + gated-historical pattern. Covered by `tests/test_manifest_phase10_schema.py` (14 tests) and the existing `tests/test_experiment_manifest.py` (25 tests, all green). |
| Cross-experiment paper-table generator (§6.2) | **Resolved by Phase 10 (2026-04-25):** `paper_experiments/scripts/generate_paper_tables.py` reads `manifest.json` and emits the five paper-grade tables (Table 1 part1 + Table 2 congestion + Table 3 adversarial + Table 4 MEV reward vs MEV-Boost + Table 5 inclusion) from one command. `MissingArtifactError` (named class, not bare `FileNotFoundError`) is raised when a manifest-declared result artifact is missing. Covered by `tests/test_generate_paper_tables.py` (14 tests). |
| Real-data boundary (§6.3) | **Phase 10 deferred-with-evidence (2026-04-25):** Wave 0 data-source decision identified no licensed, openly-redistributable, schema-stable historical relay archive within the recorded operational ceilings. Phase 10 ships the **in-tree complete** tier (committed archive-shaped fixtures + harness + generator); the **historical-evidence complete** tier remains achievable for downstream operators who wire in their own credentialed source via the existing `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` gate. Default-CI tests skip cleanly. See `docs/maintenance/phase_10_completion_log.md` Wave 0 for the data-source decision record. |

## 10. Evidence checklist from this pass

Verified present:

- `paper_experiments/config/part1/`
- `paper_experiments/config/part1_v3/`
- `paper_experiments/results/part1/`
- `paper_experiments/results/part1_v2/`
- `paper_experiments/results/part1_v3/`
- `paper_experiments/part1_calibration/expected_results.json`
- `paper_experiments/paper_drafts/part1_results.md` (legacy redirect)
- `paper_experiments/blocksim-integration-notes.md`
- `paper_experiments/_external/`
- `paper_experiments/config/part2_mev/`
- `paper_experiments/scripts/run_part2_mev_12s.py`
- `src/dt_builder_backend/mev_pbs/`
- `paper_experiments/results/phase6_live/`
- `app_bundle/seeds/evaluation-mev-pbs-12s.json`
- `app_bundle/skills/mev-policy-twin/`
- `paper_experiments/config/part2_congestion/`
- `paper_experiments/results/part2_congestion/deterministic_smoke/`
- `paper_experiments/scripts/run_part2_congestion.py`
- `paper_experiments/scripts/extract_part2_congestion_results.py`
- `src/dt_builder_backend/congestion/`
- `app_bundle/seeds/capability-congestion.json`
- `app_bundle/seeds/evaluation-congestion-breakdown.json`
- `app_bundle/skills/congestion-regime-modeling/`

Verified absent as dedicated paper-experiment surfaces:

- `paper_experiments/config/part2_adversarial/`
- `paper_experiments/config/part2_inclusion/`
- `paper_experiments/results/part2_adversarial/`
- `paper_experiments/results/part2_inclusion/`

Verification commands used in this pass:

- PDF text extraction with `pypdf` into `tmp/pdfs/` for local inspection.
- `rg` over methodology, architecture, experiment docs, paper configs, source, tests, seeds, and skills.
- Python filesystem inventory over `paper_experiments/config`, `paper_experiments/results`, `paper_experiments/scripts`, and `src/dt_builder_backend/mev_pbs`.
- Phase 7 deterministic pytest slice: `python -m pytest -q tests/test_congestion_fixtures.py tests/test_congestion_evaluator.py tests/test_part2_congestion_harness.py tests/test_part2_congestion_results_extraction.py tests/test_phase7_congestion_bundle.py tests/test_phase7_live_llm_congestion.py`.
- Phase 7 harness smoke: `python paper_experiments/scripts/run_part2_congestion.py --output-dir paper_experiments/results/part2_congestion/deterministic_smoke`.
