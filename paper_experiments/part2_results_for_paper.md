# Part 2 results to present in the paper

This file is the paper-facing source of truth for the current Part 2 results. It summarizes which runs should be presented, what each result means, and what we should **not** overclaim.

Generated from the current repository artifacts on **2026-05-18**.

## Claim boundary

Part 2 results are controlled downstream applications of a calibrated digital twin using prepared experiment packs. They demonstrate request-native packaged-methodology workflow, Codex-authored upper-level candidate proposals, and lower-level NSGA-II optimization on synthetic/fixture objectives. They are not claims of live Ethereum deployment, real-world attack validation, or MEV-Boost superiority.

## What counts as a Codex proposal?

A Codex proposal is one upper-level LLM-authored candidate architecture/policy/skeleton within Algorithm-2-style search. In these Part 2 runs, proposal_count = algorithm_iterations * candidate_budget_per_iteration. It does not include raw user-request processing calls because the Part 2 experiment packs are prepared by the harness.

In other words, when the table says “24 Codex proposals,” it means 24 upper-level candidate designs/policies were authored by the worker and then evaluated with the lower-level optimizer. It does **not** count every possible LLM interaction in a raw end-to-end user-request pipeline.

## Main results table

| Part | Reported artifact | Codex proposals | Fallbacks | Main objective values | Key result | Paper claim |
|---|---|---:|---:|---|---|---|
| 2.1a | `paper_experiments/part2_1a_congestion/results/live_codex_high_budget_v2` | 32 | 0 | J_fit=0, J_stab=1254.43, J_cost=84.4565 | threshold=76.0 TPS; throughput_err=0.0; divergence=0.0 | The workflow finds a guardrail-satisfying congestion policy that exactly meets the throughput target in the fixture and keeps divergence/eviction at zero. |
| 2.1b | `paper_experiments/part2_1b_adversarial/results/live_codex_resolved_timeout_latest` | 6 | 0 | J_fit=0, J_stab=0.331803, J_cost=169.192 | profile_fit=0.0; fingerprint=0.4; guardrails=0.0 | The workflow produces a controlled adversarial-DT configuration with exact profile fit and no guardrail violations, while partially matching strict class fingerprints. |
| 2.2a | `paper_experiments/part2_2a_mev_12s/results/live_codex_high_budget_objective_fixed` | 24 | 0 | J_fit=0, J_stab=0, J_cost=4200 | capture=1.0; reward_delta=1.6575 ETH; wall=4200.0 ms | After correcting the objective direction, the workflow reaches the fixture optimum: full MEV capture, valid block construction, zero instability, and sub-12s wall time. |
| 2.2b | `paper_experiments/part2_2b_inclusion/results/live_codex_high_budget` | 24 | 0 | J_fit=0.00664031, J_stab=0.00533907, J_cost=159.888 | min_inclusion=0.8016; fee=159.3803 gwei | The workflow finds a fee policy that crosses the target minimum inclusion probability while paying far less than the conservative baseline and adding only small overpayment. |

## 2.1a — Congestion-control policy twin

**Purpose.** Show that the packaged methodology runtime can use Codex-authored upper-level policy candidates plus lower-level NSGA-II search to tune a congestion-control digital-twin policy under explicit throughput, latency, queue, and guardrail objectives.

**What the harness fixes/prepares.** The fixture supplies the congestion scenario, target throughput regime, metric definitions, and admissible parameter surface.

**What Codex authors.** Codex proposes upper-level candidate policy/skeleton designs. In the reported high-budget run, the runtime evaluated **32** upper-level proposals with **0** worker fallbacks.

**What NSGA-II optimizes.** The lower-level optimizer tunes the candidate’s numeric policy parameters against the compiled objective surface.

**Reported result.** `J_fit=0.0`, `J_stab=1254.4252680588122`, `J_cost=84.456491`; selected threshold is **76 TPS**, throughput error is **0**, divergence count is **0**, eviction rate is **0**, and guardrails are satisfied.

**Paper wording.** This supports the claim that the workflow can construct and tune a congestion-policy DT that meets the target throughput exactly in the controlled fixture while preserving guardrails. Do not describe this as a production-chain throughput guarantee.

## 2.1b — Adversarial stress / attack-class policy twin

**Purpose.** Demonstrate a controlled adversarial-DT workflow: Codex proposes attack/stress-response candidate structures, and the optimizer tunes parameters to match a target profile while respecting guardrails.

**Reported result.** The reported artifact is `paper_experiments/part2_1b_adversarial/results/live_codex_resolved_timeout_latest`: `J_fit=0.0`, `J_stab=0.33180336389755805`, `J_cost=169.19183206904623`, strict fingerprint match rate **0.4**, and guardrail violations **0**. This run used **6** upper-level proposals with **0** fallbacks.

**High-budget plateau checks.** `live_codex_high_budget_v2` used **16** proposals and did not improve the strict fingerprint/stability values; it increased cost. `live_codex_high_budget_v2_seed251_probe` used **8** proposals and reproduced the reported objective values. These are useful appendix evidence that the fixture/objective appears to plateau rather than simply being under-budgeted.

**Paper wording.** Present this as a successful controlled workflow and adversarial-DT demonstration with exact profile fit and no guardrail violations. Do **not** claim final real-world attack-class validation, because the strict binary fingerprint match is partial rather than complete.

## 2.2a — 12-second MEV-style block-building policy twin

**Purpose.** Show a bilevel downstream optimization where Codex proposes block-building policy candidates and the lower-level optimizer tunes the candidate to maximize fixture reward subject to validity and 12-second slot constraints.

**Important fix.** The current reported result uses the corrected minimization objective directions in the runtime optimizer summary. This matters because the paper-facing objective values now align with the compiled scoring plan.

**Reported result.** `paper_experiments/part2_2a_mev_12s/results/live_codex_high_budget_objective_fixed` reaches `J_fit=0.0`, `J_stab=0.0`, `J_cost=4200.0`, MEV capture rate **1.0**, reward delta **1.6575 ETH**, valid block `true`, invalid conflicts **0**, and wall time **4200 ms** under the **12000 ms** slot budget. The run used **24** upper-level Codex proposals with **0** fallbacks.

**Plateau interpretation.** The 4200 ms latency is the fixture’s reference-outcome plateau. More runtime budget is not expected to reduce it unless the fixture/model is changed.

**Paper wording.** This supports a controlled MEV-style DT construction claim: the runtime finds a valid sub-slot policy that reaches the fixture optimum. Do **not** claim live MEV-Boost superiority; that would require substantially more expert knowledge, real data, and computation.

## 2.2b — Transaction-inclusion fee policy twin

**Purpose.** Show that the methodology runtime can construct and optimize a transaction-inclusion policy twin: Codex proposes candidate fee policies, and the lower-level optimizer tunes fee/urgency parameters to satisfy inclusion-probability targets while controlling overpayment.

**Reported result.** `paper_experiments/part2_2b_inclusion/results/live_codex_high_budget` reaches `J_fit=0.006640311199757158`, `J_stab=0.005339071627713565`, and `J_cost=159.8877595252549`. The optimized minimum inclusion probability at the horizon is **0.8015797298480881**, compared with the naive baseline **0.740373314844831**. The optimized fee is **159.38027647426355 gwei**, far below the conservative baseline **392.12 gwei**, with only **0.5074830509913468 gwei** overpayment. The run used **24** upper-level proposals with **0** fallbacks.

**Paper wording.** This supports the claim that the workflow can search for a fee policy that crosses the desired inclusion threshold while avoiding the high cost of a conservative baseline. Do not present it as a live fee-market guarantee.

## What to present in the paper

Use the four reported rows in the main table as the primary Part 2 result table. The paper can then add a short ablation/appendix note:

- 2.1a improved slightly with the high-budget run and is the reported congestion result.
- 2.1b did not improve under extra budgets; the high-budget and seed probes support a plateau diagnosis.
- 2.2a improved after objective-direction correction and reaches the fixture optimum.
- 2.2b already has the strongest high-budget result and shows the clearest baseline comparison.

## What not to claim

- Do not claim live Ethereum deployment.
- Do not claim real-world adversarial attack validation for 2.1b.
- Do not claim MEV-Boost superiority for 2.2a.
- Do not describe Codex proposal counts as all LLM calls in the end-to-end request pipeline.

## Machine-readable companion files

- `paper_experiments/tables/part2_summary_results.json` — structured version of this summary.
- `paper_experiments/tables/part2_summary_results.txt` — plain-text table for quick copying into notes or drafts.
