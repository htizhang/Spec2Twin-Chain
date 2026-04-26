# Part 2.2b Inclusion Policy Method

**Status:** deterministic Phase 8 executable slice.

This method note describes the committed 2.2b sender-side inclusion policy
experiment pack.  The pack is a synthetic, deterministic sender-policy twin
realization over the calibrated mempool substrate.  It is not a live mempool
ingestion or live-chain fee submission path.

## Goal

Build and evaluate a sender-side fee-and-timing policy twin (`d_{2.2b}`) over
the calibrated Part 1 mempool digital twin (`ĉ_mempool`).  The policy twin
encodes:

- fee-bidding logic (base-fee multiplier and urgency-triggered replacement),
- replacement and resubmission logic (EIP-1559-compatible bump rules),
- urgency/target-horizon scheduling (N-block inclusion objective),
- optional congestion-aware response (mempool pressure scaling).

The output is a calibrated sender-policy twin
`ĉ_{2.2b} = (d̂_{2.2b}, θ̂_{2.2b})`.

## Fixtures

The fixture pack lives at:

```
paper_experiments/config/part2_inclusion/
```

It contains:

- `fixture_pack.json` — manifest listing the five scenario fixture files
- `schemas/fixture_pack.schema.json`
- `schemas/inclusion_fixture.schema.json`
- `fixtures/inclusion_scenario_low_congestion.json`
- `fixtures/inclusion_scenario_high_congestion.json`
- `fixtures/inclusion_scenario_fee_spike.json`
- `fixtures/inclusion_scenario_replacement.json`
- `fixtures/inclusion_scenario_target_horizon.json`

Each scenario fixture supplies:

- `scenario_id`, `scenario_class`, `time_horizon_blocks`
- `base_fee_gwei_trace` — per-block base fee sequence
- `mempool_pressure_trace` — per-block mempool-pressure scalar
- `reference_inclusion_curve` — reference `{fee_gwei, inclusion_probability}` curve
- `min_required_inclusion_prob` — hard floor for guardrail evaluation
- `fee_budget_cap_gwei` — hard fee cap (scenario-level constraint)
- `replacement_config` (optional) — bump rules for replacement scenarios

Scenario classes covered: `low_congestion`, `high_congestion`, `fee_spike`,
`replacement`.

## Evaluator

The executable oracle lives under:

```
src/dt_builder_backend/inclusion/
```

Primary APIs consumed by the harness:

- `load_fixture_pack(path=None)` — load all five scenarios
- `SenderPolicyEvaluator` — deterministic sender-policy oracle
- `FeeCurveScorer` — KS-distance scorer between achieved and reference curves

`SenderPolicyEvaluator.evaluate(scenario)` returns `SenderPolicyEvaluation`
with:

- `inclusion_probability_over_n_blocks` — per-block cumulative probabilities
- `total_fee_paid_gwei` — highest submitted fee after replacements
- `overpayment_gwei` — excess over minimum sufficient fee
- `invalid_replacement_count` — EIP-1559 bump-rule violations
- `target_horizon_satisfied` — whether inclusion probability at `target_horizon_blocks` meets the floor
- `runtime_metrics` — named float dict for scoring DSL

## Scoring plan

Three objectives are computed from the per-scenario evaluations:

- **`J_fit`**: average KS distance between achieved and reference
  fee-vs-inclusion curves across all scenarios (lower is better).
- **`J_stab`**: variance of final inclusion probability across scenario
  congestion regimes; penalises policies that are highly regime-sensitive.
- **`J_cost`**: sum of `total_fee_paid_gwei + overpayment_gwei` across all
  scenarios (lower is better).

## Guardrails

The committed deterministic guardrails are:

- `min_inclusion_prob_over_N >= 0.9` — inclusion probability at the target
  horizon must meet the minimum floor; violation produces a feasibility penalty.
- `fee_paid_gwei <= fee_cap` — total fee paid must not exceed the configured
  cap; hard constraint that rejects the candidate.
- `replacement_invalid_count == 0` — replacement attempts violating EIP-1559
  minimum bump rules produce a guardrail violation.
- `target_horizon_blocks >= 1` — N-block target must be a positive integer
  within the fixture range.

## Parameter surface

The six `inclusion_*` policy parameters are **package-scoped by default**:

| Key | Default | Units | Range |
|-----|---------|-------|-------|
| `inclusion_base_fee_multiplier` | 2.0 | dimensionless | [1.0, 10.0] |
| `inclusion_urgency_threshold` | 0.5 | probability | [0.0, 1.0] |
| `inclusion_retry_interval_ms` | 12000 | ms | [1000, 60000] |
| `inclusion_replacement_bump_pct` | 15.0 | percent | [10.0, 100.0] |
| `inclusion_target_horizon_blocks` | 6 | blocks | [1, 32] |
| `inclusion_fee_cap_eth` | 0.05 | eth | [0.001, 1.0] |

None of these keys are promoted to the canonical parameter registry unless a
built-in evaluator consumer, capability seed coverage, positive test, and
negative test are all present.

## Reproducibility command

```
python paper_experiments/scripts/run_part2_inclusion.py \
    --output-dir paper_experiments/results/part2_inclusion/deterministic_smoke

python paper_experiments/scripts/extract_part2_inclusion_results.py \
    paper_experiments/results/part2_inclusion/deterministic_smoke
```

Expected high-level result:

- five scenarios evaluated deterministically,
- `J_fit` close to zero against committed fixture reference curves,
- constraint dominance recorded explicitly under default policy parameters (including targeted guardrail failures when present),
- `paper_table_inclusion_curve.json` written under the output directory.

## Artifact tree layout

The harness writes the following files under `output_dir/`:

| File | Description |
|------|-------------|
| `request_pack.json` | Normalised experiment request and requested outcomes |
| `fixture_summary.json` | Scenario IDs, classes, time horizons, scenario count |
| `parameter_admission_report.json` | Accepted/rejected `inclusion_*` keys with source |
| `component_contract_report.json` | Policy architecture and runtime keys produced |
| `sender_policy_architecture.json` | Which policy (`d_{2.2b}`) was evaluated |
| `optimizer_summary.json` | Per-scenario evaluation results (no NSGA-II in deterministic smoke) |
| `score_report.json` | `J_fit`/`J_stab`/`J_cost` values + guardrail pass/fail |
| `completion_metadata.json` | Timestamp, fixture pack ID, script version |
| `artifacts.json` | Enumeration of all above files |
| `paper_table_inclusion_curve.json` | Paper-grade fee-vs-inclusion table (written by the runner and revalidated by the extraction script) |

## Non-goals

- No live mempool ingestion or live-chain fee submission.
- No adversarial sender-side scenarios beyond what synthetic fixtures represent.
- No canonical parameter registry promotion (package-scoped only until promotion criteria are met).
- No live network dependency in default mode.
