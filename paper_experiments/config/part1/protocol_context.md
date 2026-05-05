# Protocol context for Part 1

## 1. Scope and methodology placement

This document is the **upper-level prompt context** for the Part 1 calibration
experiment of the Spec2Twin-Chain methodology (`METHODOLOGY.md`). It guides the
LLM as the upper-level architect when authoring a `SkeletonContract`. Stage 2
(NSGA-II, lower-level) then refines continuous parameters within the bounds the
LLM declares. The goal is to construct a calibrated **Ethereum-PoW mempool +
consensus + execution digital twin** that minimises behavioural divergence
against the BlockSim discrete-event reference simulator.

The methodology splits the optimisation into:
- Upper level (this prompt's job): propose discrete architecture `d` —
  `chain_profile`, `enabled_modules`, `parameter_bounds`, `objectives`,
  `constraints`, `interaction_template`.
- Lower level (NSGA-II): search the continuous parameter vector
  `θ ∈ Θ(d)` to minimise `J = [J_fit, J_stab, J_cost]` subject to the dynamic
  guardrails `g_k(d, θ) ≤ 0`.

Out of scope: PBS/searcher/builder/MEV-Boost comparison logic, post-Merge proof
of stake, validator-side block construction. Those are downstream applications
discussed elsewhere (Parts 2.2a/2.2b).

## 2. The reference simulator (BlockSim model 2)

BlockSim is a discrete-event Ethereum-PoW simulator. The reference run used as
calibration evidence runs for a fixed simulated wall-clock window with multiple
mining nodes, stochastic block production, propagation delay, transaction
flow, and uncle/stale block accounting under GHOST-style inclusion rules.
The captured artefacts the DT must reproduce include a per-block trace
(`trace.jsonl`), aggregate baseline KPIs (`baseline_kpis.json`), and a
spec snapshot (`blocksim_spec.json`).

The DT does not need to *be* BlockSim. It needs to produce comparable per-KPI
outputs across the 10 KPI dimensions enumerated below.

The resolved requirements include a machine-readable `blocksim_reference`
object plus `component_overrides`, `target_kpis`, and `evaluation_targets`.
These fields are not optional prompt decoration: preserve them as structured
contract context in the authored problem formulation, design brief, skeleton
metadata, and scoring intent wherever the schema allows. In particular,
`reference_tx_rate_tps`, `reference_sim_time_sec`, propagation delays,
hash-power split, and every baseline KPI target name/value should remain
auditable in Stage 1 artifacts rather than appearing only in natural-language
prose.

## 3. Ethereum-PoW domain physics (mechanism, not prescription)

The mechanisms that determine the KPIs the calibration is measured on:

- **Interblock time distribution.** PoW block production is a Poisson process
  driven by hash-rate competition; interblock times are exponentially
  distributed with mean equal to the target block interval. This yields
  characteristic heavy-tailed `block_time_p95` and `block_time_p99` well above
  the mean, even when the average is on target. A DT that produces a constant
  cadence cannot fit a PoW reference's interblock-time tail.

- **Uncle / stale block production.** When two miners find a valid block
  within a propagation-delay window, one becomes the canonical block and the
  other becomes a stale or uncle. The orphan rate rises monotonically with
  the ratio of propagation delay to target interval. A DT with zero
  propagation delay (or zero stochastic mining races) cannot produce uncles.

- **Transaction throughput is gas-limited.** Each block can include up to
  `block_gas_limit / gas_per_tx` transactions. Effective per-block tx count is
  `min(pending_txs, capacity_by_gas, capacity_by_size)`. Authoring
  `gas_per_tx` near the upper end of its range collapses capacity; authoring
  it near the lower end allows hundreds of transactions per block.

- **Mempool feed-in.** The mempool receives a per-tick demand that should
  reflect the offered transaction rate. The realised throughput tracks the
  minimum of mempool feed-in and the per-block capacity above. If
  `base_tx_per_tick` is small relative to `block_gas_limit / gas_per_tx`,
  `tx_avg_per_block` is mempool-limited, not capacity-limited.

- **Hash-power split among miners.** Multiple mining nodes with different
  hash power produce a weighted block-finding distribution. Reorganisation
  patterns and uncle competition depend on the distribution shape, not just
  the aggregate hash rate.

- **Network propagation.** Both transactions and blocks propagate with delay.
  Tx propagation delay influences how quickly the mempool stabilises;
  block propagation delay drives the uncle-rate orphan estimate above.

## 4. KPI dimensions used for fit

The fit metric `blocksim_fit_error` is the per-dimension mean of normalised
relative error across the following KPI families. A DT must avoid leaving
any single dimension with a multi-fold gap, since per-KPI errors enter the
fit metric additively.

- **Block timing**: `block_time_avg`, `block_time_p95`, `block_time_p99`,
  `blocks` (count over the window).
- **Transaction flow**: `tps`, `tx_avg_per_block`, `tx_total`,
  `total_gas_used`.
- **Uncle / stale activity**: `uncle_count_total`, `uncle_rate`.

Concretely, a DT that gets `block_time_avg` perfect but produces zero uncles
and 1/10th the realised TPS will see large per-KPI errors on `uncle_rate`,
`uncle_count_total`, `tps`, `tx_avg_per_block`, and `tx_total`. The fit
metric will reflect that.

## 5. Methodology objective vector

`J = [J_fit, J_stab, J_cost]` decomposes the optimisation goal:

- **`J_fit`**: behavioural divergence from BlockSim KPIs. Minimised primarily
  by NSGA-II's parameter search within `parameter_bounds`. Highest priority
  for Part 1 (`objectives.blocksim_fit_error = 1.0`).
- **`J_stab`**: penalty for unrealistic variance, divergent simulations, or
  pathological per-block behaviour. Implicit in the dynamic guardrails for
  Part 1 rather than a separate axis.
- **`J_cost`**: simulation wall-clock and computational complexity. Loose
  for Part 1; the simulation is intentionally short.

`I_ct` (structural validity) rejects `(d, θ)` candidates that violate the
contract schema (e.g., negative interval bounds, disconnected modules).
`g_k` (dynamic guardrails) here is `block_time_avg ≤ 20.0`. NSGA-II uses
constraint-domination (Deb 2002): feasible candidates strictly dominate
infeasible ones.

## 6. Parameter authoring discipline

NSGA-II searches the bounds the LLM authors. Choosing the bounds well is
itself the methodological contribution of the upper level.

Guidelines:

- **Bounds reflect operationally realistic ranges.** Ethereum-PoW canonical
  parameters live in well-known orders of magnitude (block intervals on the
  order of seconds to tens of seconds, gas limits in the millions, gas-per-tx
  in the tens-of-thousands range, transaction rates in low tens of TPS).
  Authoring bounds far outside operationally realistic ranges either makes
  NSGA-II waste budget on infeasible regions or constrains it from finding
  realistic optima.

- **Don't over-narrow.** If a single value is hard-coded (lower bound equals
  upper bound), NSGA-II has no degree of freedom on that axis. Leave a
  meaningful range so the lower-level can search.

- **Don't over-widen.** Bounds spanning many orders of magnitude on a single
  parameter (e.g., `[1, 1e18]`) make NSGA-II's mutation/crossover ineffective
  because the operator step size is order-of-magnitude wrong relative to
  the realistic regime. Width should reflect epistemic uncertainty, not
  just the schema's accepted range.

- **Cross-parameter coherence.** `gas_per_tx` and `block_gas_limit` together
  determine the per-block capacity ceiling. `base_tx_per_tick` and the
  number of ticks in the window together determine mempool feed-in. These
  are not independent. If the chosen ranges have inconsistent peak-throughput
  implications (e.g., capacity ceiling far below offered demand, or vice
  versa), the calibration will lose KPIs to whichever side is binding.

- **Order-of-magnitude discipline for hash-rate-style parameters.** Some
  schema-accepted bounds are very wide (e.g., the registry's permissive upper
  bound on `pow_hash_rate` or `pow_difficulty`), but authoring `[1, 1e18]`
  spans 18 orders of magnitude on a single axis and makes NSGA-II's
  log-scale mutation step size ineffective. For Ethereum-PoW twins, choose
  bounds consistent with the realistic regime — for example
  `pow_hash_rate ∈ [1e15, 1e19]` and `pow_difficulty ∈ [1e15, 1e19]` cover
  the actual operational range without wasting search budget on numerically
  meaningless tails. The same discipline applies to any parameter whose
  schema-accepted range exceeds 4-5 orders of magnitude: prefer a span of
  2-4 orders of magnitude that reflects epistemic uncertainty about the
  realistic regime, not the schema's full permissiveness.

## 7. Common failure modes (mechanism, not prescription)

Diagnostic patterns observed when `parameter_bounds` are mis-authored:

- **DT under-produces transactions vs. baseline.** Likely cause: either
  `base_tx_per_tick` lower bound is well below offered tx-rate target, OR
  `gas_per_tx` upper bound makes per-block capacity collapse. Check
  cross-parameter coherence (Section 6).

- **DT produces zero uncles when reference has non-zero uncle rate.** Likely
  cause: `network_latency_ms` lower bound is far below the simulated block
  interval, so the orphan-rate estimate is near zero across the searched
  space. Choose a lower bound consistent with realistic propagation delay.

- **DT block-time tail is collapsed (p95 ≈ p99 ≈ mean).** This is a runtime
  property, not a parameter choice — handled by stochastic interblock timing
  in the deterministic-runtime engine. Authoring guidance is just to pick
  realistic `block_interval_sec`.

- **NSGA-II converges quickly and stops improving.** Likely cause: bounds
  are too narrow, so the Pareto frontier within the bounded box is
  exhausted by generation 3-5 of B. Either widen bounds or accept the
  achieved fit.

## 8. Architectural choices for `enabled_modules`

For an Ethereum-PoW mempool calibration, the structural minimum module set
needed to produce all 10 KPIs is: `network`, `mempool`, `consensus`,
`execution`, `state`, `mining`, `telemetry`, `fee_market`. Omitting `mining`
zeroes uncle production. Omitting `mempool` decouples offered tx-rate from
realised throughput. Omitting `network` removes propagation effects.

`chain_profile` should be `evm_pow` to match the BlockSim reference.

## 9. Scope guards (do not violate)

- Do not claim this slice already implements PBS/searcher/builder/MEV-Boost
  comparison logic. Those are downstream applications, not the first
  runnable calibration lane.
- Do not author parameters outside the canonical parameter registry's
  type-specific bounds. The registry (`parameter_registry.py`) is the
  authoritative source for which keys NSGA-II will treat as decision
  variables; unrecognised keys are ignored at compile time.
- Do not add modules outside the registered module family (`enabled_modules`
  values must match a known node-contract `node_name`).
