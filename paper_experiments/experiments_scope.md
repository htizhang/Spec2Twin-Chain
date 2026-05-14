# Paper Experiments Relative to METHODOLOGY.md

**Date:** 2026-04-23
**Status:** Interpretive scope guide.
**Primary authorities:** `METHODOLOGY.md` + `paper_experiments/docs/UC Berkeley Mail - DT experiments.pdf`. This document is interpretive, not authoritative, and defers to those sources when they disagree.
**Paired methodology edit:** this revision pass lands three small boundary-clarification edits in `METHODOLOGY.md` (scope-boundary note at intro; LLM-role tightening in §2.1; archive adjacent/distinct note in §2.3). No math or algorithm changes. The mathematical core (`J = [J_fit, J_stab, J_cost]`, `I_ct`, `g_k`, bi-level decomposition, `A_global` + top-K exemplars) remains frozen.
**Supersedes (interpretive only):** the earlier draft of this same file that classified every experiment as DT construction. That reading was too absolute; the classification below is the corrected reading.

---

## 1. Repo capability observation (narrow)

The repo operationally helps instantiate experiment-specific specifications, evidence bindings, and guardrails — via `RequestPack` intake, `objective_specs` / `objective_weights` / `objective_directions` in compiled scoring plans, runtime-capability gates, evaluation seed templates (`evaluation-*.json`), and capability skills. This is a useful operational capability: the same bi-level machinery can be pointed at different `(𝔖, E, 𝐉, 𝒦)` tuples by configuring these surfaces.

**Caveat — the continuous decision space `θ` is compiler-gated, not prose-gated.** `SkeletonContract.parameter_bounds` is open-typed at the contract level, and `run_mixed_nsga2` → `_bounds_from_mapping` accepts any key, but the compile path still decides which keys become optimizer-visible. Canonical `parameter_bounds` keys are normalized through `compile_parameter_surface(...)` against `src/dt_builder_backend/catalog/parameter_registry.py`. Post-Phase-6, component-owned parameters may also become optimizer-visible through the bounded custom-runtime path when all of the following are true: (a) a package-scoped custom component declares the parameter with complete metadata, (b) the component passes AST / state-contract / dry-run validation, (c) the verifier returns `PASS`, and (d) the active admission mode allows those component-owned parameters into the effective search surface. The LLM can *propose* arbitrary parameters in a `SkeletonDraft`, but they become NSGA-II decision variables only through one of those compiler-owned extension paths. This is a concrete realization of METHODOLOGY.md §1.1's requirement that `Θ(d)` be "the parameter domain defined by type-specific bounds"; the registry is one instantiation of those type-specific bounds, and admitted package-scoped component parameters are the bounded extension path.

**However, operational capability is not the same as methodological scope.** `METHODOLOGY.md` normatively formalizes **DT construction** specifically — minimizing the discrepancy between a constructed twin and a target system's behavioral evidence, subject to structural validity and dynamic guardrails. The repo's ability to instantiate different `(𝔖, E, 𝐉, 𝒦)` tuples does not by itself imply that every such tuple produces a new DT-construction instance. Some tuples describe construction of a new twin; others describe *applications* that use an already-constructed twin as an instrument.

The distinction matters because conflating "repo can express problem X" with "METHODOLOGY.md formally covers problem X" would (a) over-claim the methodology paper's contribution, and (b) misread the source materials — the original `experiment_design.pdf` titles Section 2 "What-If Scenarios & **Downstream Optimization**," and Prof. Tang's Mar 13 email explicitly calls MEV-finding "an **application** of the DT of ETH mempool."

---

## 2. Experiment classification

The paper experiments split into two groups:

1. **Direct DT construction** — the target system is being modeled as a twin under `METHODOLOGY.md`'s structural and objective assumptions. The experiment minimizes `J = [J_fit, J_stab, J_cost]` over `(d, θ)` against evidence `E`, producing a calibrated `(d*, θ*)`.
2. **DT-enabled applications** — a calibrated twin is used as an instrument for downstream analysis, policy, or strategy optimization. The bi-level machinery is still used operationally, but the object being optimized is a strategy/policy for using a DT, not a DT itself.

| # | Experiment | Classification | Relation to METHODOLOGY.md | Depends on Part 1 DT? | Notes |
|---|---|---|---|---|---|
| 1 | Part 1 calibration | Direct DT construction | Canonical instance | No | Primary methodology demonstration against BlockSim evidence |
| 2 | 2.1a Congestion | Direct DT construction / regime-specific twin [†] | Strongly aligned | Usually yes | Same mempool DT target under peak-load regime |
| 3 | 2.1b Adversarial | Direct DT construction / joint-system twin [†] | Strongly aligned | Usually yes | Mempool + adversary modeled as one joint target system |
| 4 | 2.2a MEV-in-12s | **DT-enabled application** | Adjacent; not a canonical instance | Yes | Prof. Tang explicitly frames this as an application of the mempool DT |
| 5 | 2.2b Inclusion | **DT-enabled application** | Adjacent | Yes | Policy/strategy optimization using the mempool DT |

[†] 2.1a and 2.1b can be realized either as a new regime-specific twin calibration (**construction**) or as a targeted what-if probe on the Part 1 twin (**application**). The "Direct DT construction" classification applies to the former realization; if the experiment is implemented as a probe of the Part 1 DT rather than as a new calibration, it falls into the DT-enabled application group.

### 2.1 Direct DT construction group (Part 1, 2.1a, 2.1b)

These experiments minimize `J = [J_fit, J_stab, J_cost]` over `(d, θ)` subject to `I_ct(d, θ) = 1` and `g_k(d, θ) ≤ 0`. The LLM is architect over the symbolic partition `d`; NSGA-II is calibrator over the continuous partition `θ`. Output is a calibrated `(d*, θ*)` — a constructed DT.

What changes per experiment is the **target-system specification `𝔖`** and the **evidence `E`** the LLM agents instantiate from attachments and seed templates:

- **Part 1** — `𝔖` = current Ethereum mempool as modeled by BlockSim; `E` = BlockSim KPI summaries + traces.
- **2.1a** — `𝔖` = Ethereum mempool under peak-load regime; `E` = high-load traces (BlockSim peak-load scenarios, historical gas spikes).
- **2.1b** — `𝔖` = Ethereum mempool + an adversary as one joint system; `E` = attack-regime traces (historical + injected).

**Post-Phase-7 executable status (2026-04-24).** The repo now realizes the
2.1a construction reading as a deterministic synthetic congestion-regime pack:
`paper_experiments/config/part2_congestion/` provides peak-load, gas-spike, and
throughput-collapse fixtures; `src/dt_builder_backend/congestion/` provides the
breakdown evaluator/oracle; `paper_experiments/scripts/run_part2_congestion.py`
and `extract_part2_congestion_results.py` emit throughput/latency/queue
tables under `paper_experiments/results/part2_congestion/deterministic_smoke/`.
This closes the "no executable 2.1a pack" gap for deterministic paper evidence,
while historical gas-spike ingestion remains outside Phase 7.

**Post-Phase-9 executable status (2026-04-24).** The repo now realizes the 2.1b construction reading as a deterministic synthetic adversarial joint-system pack with a HYBRID template (environment side = Part 1 calibration; adversary side = 2.2a policy-twin): `paper_experiments/config/part2_adversarial/` provides five canonical attack scenarios (mempool_spam, frontrunning_injection, eclipse_network_impairment, selfish_mining_timing, covert_replacement); `src/dt_builder_backend/adversarial/` provides the joint-system evaluator and pure-function detection oracle; `paper_experiments/scripts/run_part2_adversarial.py` and `extract_part2_adversarial_results.py` emit an attack-intensity-vs-detectability frontier table and stability-impact table under `paper_experiments/results/part2_adversarial/deterministic_smoke/`. Two specialist agents (`adversarial_scenario_architect`, `detection_oracle_reviewer`) and two phase-agnostic skills (`adversarial-mempool-modeling`, `fingerprint-oracle-authoring`) are bundled. The manifest entry uses the `hybrid_calibration_policy_twin` classification. This closes Gap C for deterministic paper evidence; historical attack-trace ingestion remains outside Phase 9.

### 2.2 DT-enabled applications group (2.2a, 2.2b)

These experiments use an already-constructed mempool DT (from Part 1) as a simulation oracle for a separate optimization problem. The bi-level machinery (LLM + NSGA-II) is used operationally, but the object being optimized is a strategy for **using** a DT, not a DT itself.

- **2.2a MEV-in-12s** — find a block ordering / bundle subset that maximizes extractable value within a 12-second wall-clock budget, matched against MEV-Boost outcomes. The object being optimized is a validator-side block-building strategy. This is the flagship research question from Prof. Tang's Mar 12/13 emails.
- **2.2b Inclusion optimization** — find minimum priority fee yielding target inclusion probability over N blocks. The object being optimized is a sender-side fee strategy.

Both applications consume the Part 1 mempool DT. Neither produces a new calibrated `(d*, θ*)` as its primary output; both produce a strategy/policy as their primary output.

**Post-Phase-8 executable status (2026-04-24).** 2.2b remains classified as a DT-enabled application; Phase 8 landed its deterministic executable pack: `paper_experiments/config/part2_inclusion/` (5 scenarios), `src/dt_builder_backend/inclusion/` (sender-policy evaluator + fee-curve scorer + replacement model), package-scoped inclusion-policy parameters (via `app_bundle/seeds/capability-inclusion-policy.json`, NOT in canonical registry), paper harness at `paper_experiments/scripts/run_part2_inclusion.py`, and unified experiment manifest v1 at `paper_experiments/manifest.json` covering the then-landed packs (Part 1, 2.1a, 2.2a, 2.2b). The executable realization used the 2.2a policy-twin blueprint as parent template; the application classification above does NOT change. See `docs/maintenance/phase_8_completion_log.md` for the gap-resolution delta (Gap E resolved; Unified manifest §6.1 partial pending later manifest evolution).

**Post-Phase-10 executable status (2026-04-25).** Phase 10 is the close-out phase. 2.2a remains classified as a DT-enabled application; Phase 10 promoted its executable realization from "deterministic synthetic only" to **in-tree complete** by adding: a relay-archive ingestion module at `src/dt_builder_backend/mev_pbs/dataset/` (loader + schema + historical comparison); a broadened policy family in `policy_evaluator.py` (`PolicyFamily` enum lifting bundle-subset combinatorics partially into `d_{2.2a}`; new package-scoped numeric knobs `mev_beam_search_width` / `mev_beam_search_depth` / `mev_exact_subset_max_n` — explicitly NOT in canonical `parameter_registry.py`); committed license-safe deterministic archive-shaped CI fixtures at `paper_experiments/config/part2_mev/historical/default/`; a new evaluation seed `evaluation-mev-pbs-historical.json`; the cross-experiment paper-table generator `paper_experiments/scripts/generate_paper_tables.py` emitting Tables 1–5 from one command; and an additive manifest evolution to schema **1.1.0** with new fields per entry (`live_data_source`, `license_notes`, `historical_fixture_path`, `deterministic_fallback`, `result_root`, `paper_table_slot`, `table_source_artifacts`). The runtime handler at `src/dt_builder_backend/runtime/handlers/mev_pbs.py` remains greedy-only by design (Option A); broadened-family dispatch lives only in the harness/research-runner layer. Live licensed-archive comparison (the **historical-evidence complete** tier) is **explicitly deferred** because Wave 0's data-source research pass identified no openly-redistributable, license-clean, schema-stable archive within the recorded operational ceilings; downstream operators wire their own credentialed source via `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` + `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH=...`. The 2.2a application classification above does NOT change. See `docs/maintenance/phase_10_completion_log.md` for the Wave 0 data-source decision, the achieved claim tier, and the §9 gap-resolution delta (Gap A resolved; §6.1 manifest evolution resolved; §6.2 paper tables resolved; Gap D / §6.3 deferred-with-evidence).

---

## 3. Prof. Tang's Mar 13 framing — taken literally

Prof. Tang (2026-03-13):

> *"My initial thought is about the DT for mempool (transactions) ... finding MEV is an application of the DT of ETH mempool."*

This scope statement is taken at face value:

- The **primary research instrument** is the Ethereum mempool DT (Part 1).
- **MEV-finding is an application** of that DT — not a construction of a different twin.
- If later work explicitly formalizes a validator (or any other policy-making agent) as its own target twin under `METHODOLOGY.md`'s structural and objective assumptions, that would be a further interpretive extension, not the default reading of the current email thread. The baseline reading of the email is: mempool DT construction (Part 1) + downstream applications (2.2a, 2.2b).

---

## 4. Non-goals

- **No methodology extension.** `METHODOLOGY.md` §1–§2 remains frozen aside from the three small boundary clarifications landed in this revision pass (scope-boundary note at intro; LLM-role tightening near §2.1; archive adjacent/distinct note near §2.3). Those clarifications narrow and precise existing claims; they do not extend the mathematical formulation.
- **No new optimizer machinery beyond Phase 1–5 deliverables.** Parts 1, 2.1a, 2.1b proceed with existing bi-level solver capabilities. 2.2a and 2.2b may require application-layer additions (permutation genome / wall-clock-bounded search / MEV-scoring surfaces / conflict handling) — see `paper_experiments/repo-capability-assessment.md` §3.3 for the technical gap analysis. Those additions belong in the application layer, not in the methodology.
- **No forced role-shift rhetoric.** For direct DT construction (Part 1, 2.1a, 2.1b), LLM = architect + formulator and NSGA-II = calibrator throughout. For DT-enabled applications (2.2a, 2.2b), the LLM and NSGA-II are used operationally as search/optimization tools, but the methodology paper should describe them as application-layer uses of the bi-level machinery, not as re-instantiations of the DT-construction methodology.
- **Do not force downstream applications into DT-construction language.** When source materials (`experiment_design.pdf` Section 2 "What-If Scenarios & Downstream Optimization"; Prof. Tang Mar 13 "application of the DT") frame an experiment as an application, the paper should preserve that framing. Parts 2.2a and 2.2b are applications.
- **No methodological claim that Parts 2.2a / 2.2b are equally canonical DT-construction cases.** Their status in the paper is: bi-level-machinery users, DT consumers, application-layer research contributions. That does not diminish their research value — 2.2a is the flagship thesis question — but it does locate their contribution in a different section than the methodology-demonstration experiments.

---

## 5. What each group implies for the paper structure

### Methodology-demonstration experiments (direct DT construction)

Part 1, 2.1a, and 2.1b belong in the methodology-validation / experimental-demonstration section of the paper:

- **Part 1** validates the methodology on a canonical instance by recovering BlockSim's configuration.
- **2.1a and 2.1b** extend the demonstration to regime-specific and joint-system target specifications, still within `METHODOLOGY.md` scope. They show the methodology generalizes across mempool regimes without requiring any methodology change.

### Applications / case-studies experiments (DT-enabled applications)

Parts 2.2a and 2.2b belong in a separate applications or case-studies section:

- **2.2a MEV-in-12s** is the paper's high-impact application. The research question ("can AI-driven DT-based block building find MEV within the 12 s PBS window, challenging the architectural necessity of PBS?") is Prof. Tang's flagship direction. The methodology paper's role is to enable this question; the answer itself is application-layer.
- **2.2b Inclusion optimization** demonstrates a second class of DT use (sender-side fee-strategy optimization) and may share substrate with 2.1b's adversarial conditions.

Both applications use the Part 1 mempool DT as their substrate, and both are valid `METHODOLOGY.md`-adjacent research contributions that do not require re-defining the methodology.

---

## 6. Authority and reading order

- **Primary authority:** `METHODOLOGY.md` §1–§2 (frozen core mathematics + bi-level solver structure; the three boundary clarifications landed in this revision pass are narrowing/precising edits, not extensions).
- **Primary source evidence:** `paper_experiments/docs/UC Berkeley Mail - DT experiments.pdf` (Prof. Tang's Mar 13 message is the tiebreaker within the email thread).
- **Historical context (pre-Mar-13 sharpening):** `paper_experiments/docs/experiment_design.pdf`.
- **Interpretive scope guide (this doc):** `paper_experiments/experiments_scope.md`. When this document and other `paper_experiments/` docs disagree on scope interpretation, this document expresses the current reading, but `METHODOLOGY.md` and the email thread remain higher authority.
- **Pre-reframing narrative (technical `file:line` content still useful, percentage estimates heuristic):** `paper_experiments/repo-capability-assessment.md` §0 / §3 / §5.
- **Stable technical notes:** `paper_experiments/blocksim-integration-notes.md`.
- **Run evidence:** `paper_experiments/part1_calibration/expected_results.json` and `paper_experiments/results/paper_tables/table_1_part1.json`.

---

## 7. Summary

`METHODOLOGY.md` directly governs DT construction. The paper experiments split:

- **Part 1 / 2.1a / 2.1b** are direct DT-construction experiments under `METHODOLOGY.md` (with 2.1a and 2.1b carrying the hedge that they may alternatively be realized as DT-enabled what-if probes depending on implementation). Phase 7 now realizes 2.1a as a deterministic construction-style congestion-regime pack. These belong in the methodology-validation section of the paper.
- **2.2a (MEV-in-12s) / 2.2b (inclusion optimization)** are DT-enabled applications, not DT-construction instances. Prof. Tang's Mar 13 email is taken literally: the mempool DT is the instrument; MEV-finding is the application. These belong in a separate applications or case-studies section.

The repo's operational capability to instantiate different `(𝔖, E, 𝐉, 𝒦)` tuples remains useful for all five experiments, but does not by itself broaden `METHODOLOGY.md`'s normative scope. The methodology paper's canonical experiments are Parts 1 / 2.1a / 2.1b; the applications-oriented experiments (2.2a, 2.2b) — including the flagship MEV-in-12s thesis question — are adjacent research contributions located in the applications section.
