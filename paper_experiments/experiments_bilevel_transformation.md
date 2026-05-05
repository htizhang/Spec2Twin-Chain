# Transforming the Email Experiments into the Spec2Twin-Chain Bi-Level Optimization Framework

**Date:** 2026-04-23  
**Status:** Generalized formulation guide.  
**Primary mathematical reference:** `METHODOLOGY.md`  
**Primary motivating sources:** `paper_experiments/docs/experiment_design.pdf`, `paper_experiments/docs/UC Berkeley Mail - DT experiments.pdf`

> **Authority note (2026-05-05):** This document is a paper/math reframing guide. It is not a runtime contract, not an implementation source of truth, and not a methodology extension. `METHODOLOGY.md` remains the frozen formal target; code/tests define current behavior; `architecture.md` is the maintained implementation commentary/crosswalk.

---

## 1. Purpose of this document

This document answers the following question:

> How can every experiment proposed in the March 10-13 email thread be written explicitly as an instance of the Spec2Twin-Chain bi-level optimization framework described in `METHODOLOGY.md`?

It adopts the **broader operational reading** discussed after the conservative scope pass:

- a calibrated digital twin may be treated as a **structured input / substrate** to a later experiment;
- once that substrate is made explicit, later experiments can define a **new target system** with its own components, decision variables, evidence, and guardrails;
- the later experiment can then be written as a **new bi-level optimization instance**, even if the motivating email or draft PDF informally described it as a "downstream application."

This document therefore complements `paper_experiments/experiments_scope.md`, which answers a different question: how the experiments should be **classified for paper-scoping and wording discipline**. Here, the question is not conservative classification, but explicit **mathematical and operational transformation** into the common framework. The transformation is explanatory; it does not by itself assert that the current runtime implements every transformed experiment as core functionality.

**Reader guidance.** Use `paper_experiments/experiments_scope.md` when deciding paper-section placement — methodology-demonstration (Part 1 / 2.1a / 2.1b) vs. applications or case-studies (2.2a / 2.2b) — and when writing the methodology paper's scope claims. Use **this** document when specifying the bi-level transformation for each experiment during implementation, regardless of which paper section the experiment ends up in. Neither doc supersedes the other; they answer complementary questions.

---

## 2. Reference template from `METHODOLOGY.md`

`METHODOLOGY.md` defines Spec2Twin-Chain as a builder for blockchain digital twins. The canonical formulation is:

$$
\begin{aligned}
\min_{\substack{d \in \mathcal{D} \\ \theta \in \Theta(d)}} \quad
  & \mathbf{J}(d, \theta) = \left[\, J_\text{fit},\; J_\text{stab},\; J_\text{cost} \,\right]^{\!\top} \\
\text{s.t.} \quad
  & \mathbb{I}_\text{ct}(d, \theta) = 1 \\
  & g_k(d, \theta) \le 0, \quad \forall\, k \in \mathcal{K}.
\end{aligned}
$$

with:

- **discrete architecture** `d` proposed by the upper level;
- **continuous parameters** `θ` refined by the lower level;
- **structural validity** `I_ct`;
- **dynamic guardrails** `g_k`;
- **objective vector** `J = [J_fit, J_stab, J_cost]`.

The solver decomposition is:

- **Upper level (LLM):** propose / revise architecture `d`;
- **Lower level (NSGA-II or lower-level simulation optimizer):** refine `θ` for fixed `d`;
- **Global archive `A_global`:** store non-dominated candidates across iterations and feed top-`K` exemplars back into the prompt loop.

This document preserves that template and changes only the **problem instance**:

- the target system specification `𝔖`,
- the evidence `E`,
- the candidate architecture class `𝒟`,
- the conditional parameter domain `Θ(d)`,
- and the experiment-specific guardrails `𝒦`.

---

## 3. General transformation rule

### 3.1 Canonical Part 1 instance

For Part 1, the output is a calibrated mempool twin:

$$
\hat{c}_{\text{mempool}} = (\hat{d}_{\text{mempool}}, \hat{\theta}_{\text{mempool}}).
$$

This object is not just a result file. In the broader reading, it becomes an explicit, structured artifact consisting of:

- an executable component topology,
- calibrated parameters,
- scoring/evaluation contracts,
- learned prompt exemplars,
- and a validated simulation oracle for later use.

### 3.2 Reusing a calibrated DT as a substrate

For any later experiment `e`, we define a new problem instance:

$$
\begin{aligned}
\min_{\substack{d_e \in \mathcal{D}_e \\ \theta_e \in \Theta_e(d_e;\,\hat{c}_{\text{mempool}})}} \quad
  & \mathbf{J}_e\!\bigl(d_e, \theta_e;\, E_e, \hat{c}_{\text{mempool}}\bigr) \\
\text{s.t.} \quad
  & \mathbb{I}_{\text{ct},e}\!\bigl(d_e, \theta_e;\, \hat{c}_{\text{mempool}}\bigr) = 1 \\
  & g_{e,k}\!\bigl(d_e, \theta_e;\, \hat{c}_{\text{mempool}}\bigr) \le 0, \quad \forall\, k \in \mathcal{K}_e.
\end{aligned}
$$

The key idea is:

- the previously calibrated mempool DT is treated as an **exogenous structured input**;
- the new experiment defines a **different target system** on top of or around that substrate;
- the optimizer then constructs or calibrates that new system.

In plain language:

> A "downstream application" can be transformed into a new bi-level optimization instance by promoting the calibrated DT from an implicit tool into an explicit subsystem inside a larger target-system specification.

### 3.3 What must be made explicit

To perform the transformation rigorously, each experiment must specify:

1. **Target system `𝔖_e`**  
   What exact system is being modeled as the object of optimization?

2. **Substrate / inherited input**  
   Does the problem depend on `\hat{c}_{mempool}` or some other previously calibrated twin?

3. **Discrete design variables `d_e`**  
   Which architecture, policy, module, topology, or algorithm-family choices are selected by the upper level?

4. **Conditional continuous parameters `θ_e`**  
   Which tunable thresholds, rates, budgets, weights, or coefficients are refined by the lower level?

5. **Evidence `E_e`**  
   Which observed traces, KPI summaries, or benchmark outputs define the reference target?

6. **Objective vector `J_e`**  
   How do `J_fit`, `J_stab`, and `J_cost` specialize for this experiment?

7. **Structural validity `I_ct,e`**  
   Which combinations of modules / policy surfaces are structurally admissible?

8. **Dynamic guardrails `g_{e,k}`**  
   Which runtime safety, validity, or budget constraints must remain satisfied?

9. **Primary output**  
   What is the resulting artifact: a calibrated environment twin, a regime-specific twin, a joint-system twin, a validator-policy twin, or a sender-policy twin?

---

## 4. Summary transformation matrix

| Experiment | New target system `𝔖_e` | Substrate input | Upper-level `d_e` | Lower-level `θ_e` | Primary output |
|---|---|---|---|---|---|
| Part 1 | Ethereum mempool twin | none | mempool architecture | latency / hashrate / fee parameters | calibrated mempool DT |
| 2.1a Congestion | peak-load mempool twin | optional Part 1 twin | congestion-topology / queue policy architecture | traffic / elasticity / threshold parameters | congestion-regime DT |
| 2.1b Adversarial | mempool + adversary joint-system twin | optional Part 1 twin | attack-surface / defense / observation architecture | attack timing / intensity / concealment parameters | adversarial joint DT |
| 2.2a MEV-in-12s | validator-side block-construction twin | calibrated Part 1 mempool DT | policy architecture for bundle selection, conflict handling, ordering, timing | budgets / pruning thresholds / scoring weights / timing parameters | calibrated validator-policy twin |
| 2.2b Inclusion | sender-side inclusion-policy twin | calibrated Part 1 mempool DT | fee-bidding / replacement / timing policy architecture | fee-curve coefficients / urgency thresholds / retry intervals | calibrated sender-policy twin |

The important move is that **2.2a** and **2.2b** are no longer described merely as "using" the Part 1 DT. Instead:

- the Part 1 DT is a **subsystem input**;
- the target of optimization is a new structured system whose behavior depends on that substrate;
- therefore the later experiment is again expressible as a candidate `c_e = (d_e, θ_e)` under the same hierarchical pattern.

---

## 5. Explicit experiment-by-experiment transformations

### 5.1 Part 1 - Ethereum mempool calibration

This is the canonical case and the reference point for all others.

#### Target system `𝔖_1`

The Ethereum mempool as represented by BlockSim transaction propagation, fee competition, and miner / proposer selection dynamics.

#### Candidate twin

$$
c_1 = (d_1, \theta_1)
$$

where:

- `d_1` = component topology for gossip, mempool, consensus, fee market, and network interactions;
- `θ_1` = continuous parameters such as propagation latencies, node rates, and gas / fee regime coefficients.

#### Evidence `E_1`

- BlockSim KPI summaries;
- BlockSim traces;
- protocol documents such as EIP-1559 and Ethereum mempool descriptions.

#### Objective vector

- `J_fit` = discrepancy between DT KPIs and BlockSim KPIs (for example `blocksim_fit_error`);
- `J_stab` = instability penalties such as pathological reorg or unrealistic variance;
- `J_cost` = simulation wall-clock or computational complexity.

#### Structural validity `I_ct,1`

- admissible blockchain component graph;
- valid interaction wiring;
- valid parameter domains for chosen component types.

#### Guardrails `g_{1,k}`

- reorg depth limits;
- resource exhaustion limits;
- impossible or disconnected topologies forbidden.

#### Roles

- **LLM upper level:** infer candidate mempool architecture from protocol descriptions;
- **lower level:** calibrate continuous parameters to match BlockSim evidence.

#### Output

$$
\hat{c}_{\text{mempool}} = (\hat{d}_{\text{mempool}}, \hat{\theta}_{\text{mempool}})
$$

This artifact becomes the reusable substrate for later experiments.

---

### 5.2 Part 2.1a - Congestion / scaling analysis

#### Transformation stance

Under the generalized reading, congestion analysis is not merely "probing" the Part 1 DT. It can be elevated into a new bi-level instance by defining a **peak-load regime-specific mempool twin** as the new target system.

#### Target system `𝔖_{2.1a}`

Ethereum mempool behavior under a congestion regime characterized by:

- elevated arrival rates,
- more aggressive fee competition,
- altered queueing / eviction dynamics,
- potential throughput collapse regions.

#### Substrate input

Optionally inherit:

$$
\hat{c}_{\text{mempool}}
$$

as the baseline structural prior and simulator substrate.

#### Candidate twin

$$
c_{2.1a} = (d_{2.1a}, \theta_{2.1a})
$$

with:

- `d_{2.1a}` = congestion-specific architecture choices such as queue discipline, fee-bidding composition, congestion-control policy family, and bottleneck-localization structure;
- `θ_{2.1a}` = continuous traffic rates, elasticity parameters, queue thresholds, backpressure coefficients, and latency sensitivities.

#### Evidence `E_{2.1a}`

- synthetic BlockSim high-load scenarios;
- historical gas-spike traces;
- regime-specific KPI summaries such as pending pool growth, throughput collapse curves, and latency explosion profiles.

#### Objective vector

- `J_fit` = mismatch to observed congestion curves and peak-load KPI trajectories;
- `J_stab` = instability under stress, such as oscillatory or unrealistic collapse modes;
- `J_cost` = computational cost of operating / simulating the twin under peak load.

#### Structural validity `I_ct,2.1a`

- the congestion-handling modules must remain consistent with the base mempool / fee-market architecture;
- queue and policy modules must compose validly with the inherited substrate;
- no impossible path from transactions to inclusion.

#### Guardrails `g_{2.1a,k}`

- throughput cannot collapse below defined safe threshold unless explicitly modeling failure onset;
- queue explosion cannot exceed computational budget;
- invalid pathological states remain excluded.

#### Roles

- **LLM upper level:** define candidate congestion-regime architecture and bottleneck model family;
- **lower level:** calibrate regime parameters to reproduce peak-load evidence and identify breakdown regions.

#### Output

A calibrated congestion-regime DT:

$$
\hat{c}_{2.1a} = (\hat{d}_{2.1a}, \hat{\theta}_{2.1a})
$$

#### Post-Phase-7 executable realization (2026-04-24)

The repo now implements a deterministic synthetic realization of this
transformation:

- `paper_experiments/config/part2_congestion/` contains three committed
  high-load fixture scenarios: peak-load TPS spike, gas-spike trace, and
  throughput collapse.
- `src/dt_builder_backend/congestion/` provides the fixture loader,
  congestion schema, deterministic breakdown evaluator, runtime-metric
  surface, and aggregate pack evaluator.
- The live optimizer-visible parameter surface is:
  `congestion_traffic_rate_multiplier`, `congestion_queue_threshold`,
  `congestion_backpressure_coeff`, `congestion_elasticity_exponent`, and
  `congestion_latency_sensitivity`.
- `paper_experiments/scripts/run_part2_congestion.py` emits request,
  fixture-summary, parameter-admission, component-contract, architecture,
  optimizer-summary, score-report, breakdown-table, and completion-metadata
  artifacts.
- `paper_experiments/scripts/extract_part2_congestion_results.py` summarizes
  the deterministic result tree at
  `paper_experiments/results/part2_congestion/deterministic_smoke/`.

This realizes the seven executable surfaces for the deterministic 2.1a slice:
architecture contract, parameter surface, scoring plan, guardrails,
evaluator/oracle, fixtures/data, and reproducible artifacts. Historical
gas-spike ingestion remains a future upgrade, not part of this deterministic
closure.

---

### 5.3 Part 2.1b - Adversarial / illicit behavior injection

#### Transformation stance

Adversarial injection becomes a new instance by expanding the target system from "mempool only" to a **joint system**:

$$
\text{mempool} + \text{adversary} + \text{interaction channels}.
$$

#### Target system `𝔖_{2.1b}`

A joint-system twin containing:

- normal mempool dynamics,
- one or more adversarial agents,
- attack channels,
- observation and response structure,
- resulting disruption or concealment dynamics.

#### Substrate input

Use the calibrated mempool DT as the environment baseline:

$$
\hat{c}_{\text{mempool}}
$$

#### Candidate twin

$$
c_{2.1b} = (d_{2.1b}, \theta_{2.1b})
$$

with:

- `d_{2.1b}` = attack-topology choices, adversary type, attack-path architecture, detection / defense architecture, and observation surfaces;
- `θ_{2.1b}` = attack intensity, timing, concealment strength, disturbance parameters, and defense thresholds.

#### Evidence `E_{2.1b}`

- historical attack-regime traces;
- injected adversarial simulation runs;
- anomaly signatures and disruption metrics.

#### Objective vector

- `J_fit` = match to attack-regime behavior or target anomaly profiles;
- `J_stab` = system robustness, solvency, and disruption containment;
- `J_cost` = cost of simulating / operating the joint model, or cost induced by defenses.

#### Structural validity `I_ct,2.1b`

- adversary modules must connect through admissible channels;
- attack vectors must target valid components;
- observation and defense surfaces must respect architecture rules.

#### Guardrails `g_{2.1b,k}`

- reorg / solvency / resource exhaustion limits;
- explicit safety constraints against impossible adversarial states;
- optional covertness or detectability thresholds.

#### Roles

- **LLM upper level:** define the joint architecture linking environment and adversary;
- **lower level:** calibrate attack / defense parameters and discover boundary behaviors.

#### Output

A calibrated adversarial joint-system DT:

$$
\hat{c}_{2.1b} = (\hat{d}_{2.1b}, \hat{\theta}_{2.1b})
$$

#### Post-Phase-9 executable realization (2026-04-24)

The repo now has a full executable 2.1b pack using the HYBRID template (environment side follows the Part 1 calibration-twin pattern; adversary side follows the 2.2a/Phase 6 policy-twin pattern). The seven-surface stack is complete: deterministic adversarial fixture pack at `paper_experiments/config/part2_adversarial/` with five canonical attack scenarios (mempool_spam, frontrunning_injection, eclipse_network_impairment, selfish_mining_timing, covert_replacement); joint-system evaluator and pure-function detection oracle at `src/dt_builder_backend/adversarial/`; eight package-scoped adversarial parameters via `app_bundle/seeds/capability-adversarial-injection.json`; J_fit/J_stab/J_cost scoring specializations and impossible-state / channel / covertness / detection-consistency / budget guardrails; two specialist agents (`adversarial_scenario_architect` + `detection_oracle_reviewer`) and two phase-agnostic skills (`adversarial-mempool-modeling` + `fingerprint-oracle-authoring`); paper harness (`run_part2_adversarial.py` + `extract_part2_adversarial_results.py`) emitting an attack-intensity-vs-detectability frontier table and stability-impact table; and a manifest entry with `classification: hybrid_calibration_policy_twin` and `reproducibility_status: deterministic_synthetic`. All five attack scenarios produce non-dominated Pareto frontier rows; all guardrails satisfied; harness exits 0. Full detail: `docs/maintenance/phase_9_completion_log.md`.

---

### 5.4 Part 2.2a - MEV in 12 seconds

#### Transformation stance

This is the key broader-reading move.

Instead of describing 2.2a only as "an application that uses the mempool DT," we define a new target system:

> a validator-side block-construction twin that operates over the mempool substrate and must produce a profitable valid block under a 12-second wall-clock constraint.

The calibrated mempool DT is therefore not the final optimized object; it is the **environmental substrate** inside a higher-order target system.

#### Target system `𝔖_{2.2a}`

A validator-side block-construction system containing:

- a view of the mempool state,
- bundle / candidate-opportunity extraction logic,
- conflict-resolution logic for overlapping profitable bundles,
- transaction / bundle ordering policy,
- timing and stopping policy,
- optional surrogate scoring components for fast pruning.

#### Substrate input

Use:

$$
\hat{c}_{\text{mempool}}
$$

as the simulation oracle for mempool state evolution, congestion conditions, and transaction / bundle interactions.

#### Candidate twin

$$
c_{2.2a} = (d_{2.2a}, \theta_{2.2a})
$$

where:

- `d_{2.2a}` = the **policy architecture** of the validator twin:
  - bundle-generation family,
  - conflict-resolution family,
  - scoring architecture,
  - ordering / assembly logic family,
  - fallback / timeout architecture,
  - optional learned surrogate modules;
- `θ_{2.2a}` = continuous control variables:
  - pruning thresholds,
  - search-budget allocations,
  - surrogate weights,
  - conflict-resolution penalties,
  - latency / timeout budgets,
  - admission thresholds,
  - risk caps.

#### Evidence `E_{2.2a}`

- MEV-Boost or comparable block-reward outcomes;
- captured bundle / fee outcome distributions;
- observed wall-clock constraints from proposer / validator operation;
- valid-block construction rules.

#### Objective vector

- `J_fit` = discrepancy between achieved fee-capture / reward outcomes and the target benchmark distribution;
- `J_stab` = validity, robustness, and conflict-consistency of proposed blocks under realistic mempool conditions;
- `J_cost` = wall-clock execution time and computational budget, explicitly including the 12-second requirement.

#### Structural validity `I_ct,2.2a`

- selected policy modules must compose into a valid validator-side block-construction pipeline;
- bundle conflict handling must be well-defined;
- ordering logic must produce structurally valid blocks;
- the candidate cannot depend on unavailable information channels.

#### Guardrails `g_{2.2a,k}`

- wall-clock `<= 12 s`;
- produced block must be valid;
- conflicting bundles cannot both be included if mutually incompatible;
- optional proposer-safety / no-slash risk conditions;
- computational budget limits.

#### Roles

- **LLM upper level:** propose the architecture class of the validator-side policy twin;
- **lower level:** refine timing, pruning, and scoring parameters to satisfy validity and 12-second constraints while maximizing fit to profitable outcomes.

#### Output

Under this generalized formulation, the primary output is not merely "a best block." It is:

$$
\hat{c}_{2.2a} = (\hat{d}_{2.2a}, \hat{\theta}_{2.2a}),
$$

a calibrated validator-policy twin whose behavior is evaluated over the mempool substrate.

#### Important implementation note

Some internal choices in MEV optimization are naturally combinatorial (bundle subsets, orderings, conflicts). In this framework they can be handled in one of three ways:

1. **Lifted into `d_{2.2a}`** as discrete policy / algorithm-family structure;
2. **Exposed through custom parameter surfaces** whose thresholds and coefficients live in `θ_{2.2a}`;
3. **Implemented as an inner subroutine** inside the simulator/evaluator for a fixed `(d_{2.2a}, θ_{2.2a})`.

All three remain consistent with the hierarchical bi-level pattern, though they differ in implementation difficulty.

#### Post-Phase-10 broadened policy family realization (2026-04-25)

Phase 10 lifts part of the previously inner-subroutine combinatorial choice
(bundle-subset selection) **into `d_{2.2a}` via the `PolicyFamily` enum**, while
keeping the remainder either as inner subroutines or as package-scoped numeric
knobs in `θ_{2.2a}`:

- **Lifted into `d_{2.2a}` (architecture / request-metadata level):**
  the `PolicyFamily` choice — `conflict_aware_greedy` (default, Phase 6
  legacy), `conflict_aware_exact_subset` (small-N exhaustive), or
  `conflict_aware_beam_search` (bounded beam). The selector is a string-valued
  architectural choice carried through harness CLI flags
  (`run_part2_mev_12s.py --policy-family ...`), `mev_policy_architecture.json`
  metadata, and the manifest entry's `paper_table_outputs` description. It is
  not a numeric package-scoped parameter, and the canonical
  `parameter_registry.py` is unchanged.
- **In package-scoped `θ_{2.2a}` (numeric, package-scoped, not canonical):**
  `mev_beam_search_width`, `mev_beam_search_depth`, and
  `mev_exact_subset_max_n`. These admit only when the corresponding
  `PolicyFamily` is selected; they are advertised through
  `app_bundle/seeds/capability-mev-pbs.json` and explicitly absent from
  `parameter_registry.py` per the close-all-gaps correction 1 (new parameters
  start package-scoped).
- **Still implemented as inner subroutines inside the evaluator:** the actual
  conflict-graph construction, value-descending tie-breaks, and budget
  bookkeeping for each family. Promoting any of these to architecture or to
  `θ` without strong justification would inflate the search surface needlessly.

The runtime handler at
`src/dt_builder_backend/runtime/handlers/mev_pbs.py` remains greedy-only by
design (Option A in the Phase 10 PRD): broadened-family dispatch lives only
in the harness/research-runner layer, not in the runtime path. This is the
safer of the two choices because it keeps Phase 6 production-style runtime
behavior unchanged while still delivering the broader bi-level realization
in research-facing surfaces. The deterministic regression for
`tests/test_mev_pbs_policy_evaluator.py` and `tests/test_runtime_mev_pbs.py`
must continue to pass byte-stable across the Phase 10 broadening.

Detailed implementation evidence: `docs/maintenance/phase_10_completion_log.md`
and the "Grounded Phase 10" paragraph in `architecture.md` §4.2.

---

### 5.5 Part 2.2b - Inclusion optimization

#### Transformation stance

In the broader reading, this is transformed into a new target twin:

> a sender-side fee and timing policy twin that interacts with the calibrated mempool environment to achieve desired inclusion outcomes.

#### Target system `𝔖_{2.2b}`

A sender-policy system containing:

- fee-bidding logic,
- transaction replacement / resubmission logic,
- urgency / target-horizon logic,
- optional adaptive response to congestion or adversarial conditions.

#### Substrate input

Again use:

$$
\hat{c}_{\text{mempool}}
$$

as the explicit environment model for inclusion dynamics.

#### Candidate twin

$$
c_{2.2b} = (d_{2.2b}, \theta_{2.2b})
$$

where:

- `d_{2.2b}` = policy architecture:
  - static fee rule vs adaptive rule,
  - single-shot vs replacement strategy,
  - urgency-tier architecture,
  - congestion-aware or adversary-aware policy family;
- `θ_{2.2b}` = fee-curve coefficients, minimum bump percentages, retry intervals, urgency thresholds, and target inclusion horizon settings.

#### Evidence `E_{2.2b}`

- observed inclusion timing distributions;
- fee vs inclusion curves;
- adversarial-condition traces when applicable.

#### Objective vector

- `J_fit` = mismatch to target or benchmark inclusion-probability curves;
- `J_stab` = robustness across congestion / adversarial regimes and low variance in failure behavior;
- `J_cost` = fees paid, overpayment, and computational overhead.

#### Structural validity `I_ct,2.2b`

- sender policy modules must compose validly with the mempool substrate;
- replacement logic must respect admissible transaction lifecycle semantics;
- policy must remain well-defined over target horizons.

#### Guardrails `g_{2.2b,k}`

- minimum required inclusion probability over `N` blocks;
- fee caps or user budget bounds;
- no invalid replacement behavior;
- optional latency / success-rate bounds.

#### Roles

- **LLM upper level:** select the sender-policy architecture;
- **lower level:** tune fee and timing coefficients to satisfy inclusion and budget constraints.

#### Output

$$
\hat{c}_{2.2b} = (\hat{d}_{2.2b}, \hat{\theta}_{2.2b})
$$

a calibrated sender-policy twin defined over the mempool substrate.

#### Post-Phase-8 executable realization (2026-04-24)

The repo now realizes 2.2b deterministically as a sender-policy twin over the mempool substrate. Phase 8 landed the full seven-surface stack: deterministic fixture pack at `paper_experiments/config/part2_inclusion/` (5 scenarios: low-congestion, high-congestion, fee-spike, replacement, target-horizon); sender-policy evaluator and oracle at `src/dt_builder_backend/inclusion/` (`fixture_loader`, `sender_policy_evaluator`, `fee_curve_scorer`, `replacement_model`); six package-scoped inclusion-policy parameters admitted via the capability-seed + component-manifest admission path rooted at `app_bundle/seeds/capability-inclusion-policy.json`; scoring plan with `J_fit = raw.inclusion_reference_ks_distance`, `J_stab = abs(raw.inclusion_prob_final - raw.inclusion_prob_at_horizon)`, `J_cost = raw.fee_paid_gwei + raw.overpayment_gwei` in `app_bundle/seeds/evaluation-inclusion-policy.json`; guardrails (`min_inclusion_prob_over_N >= 0.8`, fee cap, no invalid replacement, target horizon valid); specialist agent `sender_inclusion_policy_architect.toml` + phase-agnostic `inclusion-policy-twin/SKILL.md`; paper harness (`run_part2_inclusion.py` + `extract_part2_inclusion_results.py`) producing a 9-artifact deterministic tree including `paper_table_inclusion_curve.json`; and unified experiment manifest v1 at `paper_experiments/manifest.json` with 4 entries and a published classification whitelist reserving `hybrid_calibration_policy_twin` for Phase 9. Full details in `docs/maintenance/phase_8_completion_log.md`.

---

## 6. What changes and what does not

### 6.1 What changes

Across experiments, the following change:

- target system `𝔖_e`;
- evidence `E_e`;
- candidate architecture family `𝒟_e`;
- conditional parameter domain `Θ_e(d_e; \cdot)`;
- specialized `J_fit`, `J_stab`, `J_cost`;
- guardrail set `𝒦_e`.

### 6.2 What does not change

The generalized formulation keeps all experiments inside the same **hierarchical pattern**:

- upper-level semantic / architectural proposal by LLMs;
- lower-level parameter refinement by a simulation optimizer;
- structural validity and dynamic guardrails;
- archive-based iterative learning.

Thus, under the broader reading, **all five experiments belong to the same general bi-level optimization family**, even when the email or draft PDF described some of them informally as downstream applications.

---

## 7. Relationship to current repo implementation

This document is a **framework transformation**, not an implementation-completeness claim.

### 7.1 The current repo already matches the framework most directly for

- Part 1;
- large parts of 2.1a;
- large parts of 2.1b.

These already align closely with the current `METHODOLOGY.md` interpretation and shipped Phase 1-5 bilevel machinery.

### 7.2 The current repo needs additional realization work for 2.2a / 2.2b

In the repo today, the lower-level decision space `θ` is not unconstrained. A candidate parameter becomes visible to the lower level only if it survives one of the following paths:

1. it matches a canonical or aliased entry in the parameter registry; or
2. it is introduced through custom runtime components that declare parameters explicitly.

Therefore, transforming 2.2a / 2.2b into explicit bi-level instances requires not only conceptual mapping, but also concrete realization of the corresponding:

- policy architectures,
- parameter surfaces,
- scoring plans,
- guardrail logic,
- and evaluation oracles.

This does **not** invalidate the generalized formulation. It only means that some transformed instances are more demanding to realize in code than others.

Post-Phase-6 note:

- the repo now has an initial deterministic realization slice for 2.2a:
  - committed synthetic slot fixtures and schema
  - bounded package-scoped parameter admission
  - deterministic conflict-graph / greedy policy evaluation
  - explicit score-report and harness artifacts
- this is still a bounded research realization, not live relay / MEV-Boost integration

### 7.3 How to keep the transformation honest

For each future implementation, we should explicitly state:

- what `d_e` is,
- what `θ_e` is,
- which parts are substrate vs optimized object,
- which guardrails are hard constraints,
- whether any combinatorial subroutine is nested inside evaluation rather than exposed directly as `θ_e`.

That keeps the generalized framing rigorous rather than rhetorical.

---

## 8. Recommended wording for the paper or internal planning

When we want the broadest accurate statement, the safest wording is:

> All experiments in the email thread can be written as instances of a common hierarchical bi-level optimization pattern. Part 1 directly calibrates an Ethereum mempool DT. Subsequent experiments promote that calibrated DT to an explicit substrate and define new target systems on top of it — congestion-regime twins, adversarial joint-system twins, validator-policy twins, and sender-policy twins. In each case, the upper level chooses structured architecture or policy variables, while the lower level refines conditional parameters subject to validity and guardrail constraints.

This wording:

- stays faithful to `METHODOLOGY.md` as the reference template;
- makes the broader reading explicit;
- and avoids pretending that later experiments are merely ad hoc uses of the DT.

---

## 9. Summary

Using `METHODOLOGY.md` as the reference, every experiment in the March email thread can be transformed explicitly into a bi-level optimization instance by:

1. defining a precise target system `𝔖_e`,
2. treating prior calibrated DTs as explicit structured inputs where needed,
3. specifying discrete design variables `d_e`,
4. specifying conditional continuous parameters `θ_e`,
5. defining experiment-specific evidence `E_e`,
6. instantiating `J = [J_fit, J_stab, J_cost]`,
7. declaring structural validity `I_ct,e`,
8. and declaring dynamic guardrails `g_{e,k}`.

Under this generalized operational reading:

- **Part 1** constructs the base mempool DT;
- **2.1a** constructs a congestion-regime twin;
- **2.1b** constructs an adversarial joint-system twin;
- **2.2a** constructs a validator-side block-construction / MEV-policy twin over the mempool substrate;
- **2.2b** constructs a sender-side inclusion-policy twin over the mempool substrate.

So yes: in the broader sense, all of the email-driven experiments can be made explicit members of the same bi-level optimization family.
