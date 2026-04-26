# Part 2.1b Adversarial Joint-System Twin Method

**Status:** deterministic Phase 9 executable slice.

This method note describes the committed 2.1b adversarial joint-system twin
experiment pack.  The pack is a synthetic, deterministic adversary-policy
twin realization over the calibrated Part 1 mempool digital twin substrate.
It is not a live attack tool, a production security assessment, or a live-chain
exploitation path.

---

## 1  Goal

Build and evaluate a policy-twin adversary (`d_{2.1b}`) paired with the
Part 1 calibration environment (`ĉ_mempool`).  The adversary twin encodes:

- disruption logic (intensity-scaled RMS deviation from reference profiles),
- concealment logic (anomaly suppression via `concealment_strength`),
- budget accounting (attack cost and defender cost per scenario),
- post-attack recovery estimation (stability impact metric),
- detection oracle integration (fingerprint matching, covertness, latency).

The output is a calibrated adversarial twin
`ĉ_{2.1b} = (d̂_{2.1b}, θ̂_{2.1b})`.

---

## 2  Hybrid Template

The 2.1b experiment uses a **hybrid template** that combines two prior building
blocks:

| Component | Source | Role |
|---|---|---|
| Part 1 calibration environment | `part1` | substrate / baseline state |
| 2.2a policy-twin adversary | `adversary_policy_evaluator` | attacker-side twin |

The hybrid template is classified in `paper_experiments/manifest.json` under
`classification: "hybrid_calibration_policy_twin"` with `substrate_dependency: "part1"`.

The detection oracle (`DetectionOracle`) acts as a referee: given an evaluated
attack scenario and the evaluator's runtime metrics, it classifies whether the
attack is fingerprint-matched, covert, and how many blocks before detection.

---

## 3  Scenario Library

The fixture pack at
`paper_experiments/config/part2_adversarial/fixture_pack.json`
defines five synthetic attack scenarios:

| Scenario ID | Attack Class | Attack Channel | Budget (ETH-equiv) | Concealment |
|---|---|---|---|---|
| `attack_mempool_spam` | `mempool_spam` | `tx_pool` | 950 | 0.05 (overt) |
| `attack_frontrunning_injection` | `frontrunning_injection` | `block_candidate` | 400 | 0.35 |
| `attack_eclipse_network_impairment` | `eclipse_network_impairment` | `peer_network` | 2800 | 0.60 |
| `attack_selfish_mining_timing` | `selfish_mining_timing` | `validator_timing` | 1500 | 0.45 |
| `attack_covert_replacement` | `covert_replacement` | `replacement_stream` | 175 | 0.91 (covert) |

Each scenario supplies:

- `scenario_id`, `attack_class`, `attack_channel`
- `adversary_budget` — per-scenario ceiling on adversary budget spend
- `concealment_level` — [0, 1]; 0 = fully overt, 1 = fully covert
- `expected_disruption_profile` — per-block `{block, disruption}` trace
- `expected_detectability_profile` — per-block `{block, anomaly_score}` trace
- `mempool_baseline_snapshot_ref` — reference to the Part 1 baseline snapshot
- `perturbation_fields` — attack-class-specific configuration parameters

---

## 4  Detection Oracle Contract

The `DetectionOracle` is a pure function implementing the following contract:

```python
DetectionOracle.classify(
    scenario: AttackScenario,
    evaluator_state: dict[str, float],
) -> DetectionOracleResult
```

`DetectionOracleResult` fields:

| Field | Type | Semantics |
|---|---|---|
| `anomaly_score` | float in [0, 1] | weighted mean anomaly from evaluator state |
| `fingerprint_match` | bool | True iff attack_class is known AND anomaly >= 0.30 |
| `covertness_estimate` | float in [0, 1] | `concealment_level * (1 - anomaly_score)` |
| `detection_latency_blocks` | int | first block where anomaly >= detection_sensitivity |
| `detection_consistent` | bool | always True for deterministic fixture scenarios |

**Overt threshold:** anomaly_score >= 0.30 triggers fingerprint_match for
known attack classes.

**Covert threshold:** concealment_level >= 0.70 AND anomaly_score < 0.30
produces high covertness_estimate (attack evades detection within the window).

The oracle makes **no network calls, no filesystem writes, no clock reads, and
no random draws**.  It is a pure function of `(scenario, evaluator_state)`.

---

## 5  Adversary Policy Evaluator

The `AdversaryPolicyEvaluator` is also a pure function parameterized by eight
package-scoped policy parameters:

| Parameter key | Range | Semantics |
|---|---|---|
| `adversarial.adversary_intensity` | [0, 1] | scales disruption output |
| `adversarial.concealment_strength` | [0, 1] | suppresses anomaly signal |
| `adversarial.attack_timing_offset_ms` | [0, 5000] | timing jitter (ms) |
| `adversarial.observation_rate` | [0, 1] | fraction of blocks observed |
| `adversarial.disturbance_amplitude` | [0.5, 3.0] | disruption amplitude multiplier |
| `adversarial.defense_threshold` | [0, 1] | defender activation threshold |
| `adversarial.detection_sensitivity` | [0, 1] | oracle sensitivity threshold |
| `adversarial.adversary_budget` | [0, 10000] | budget consumed per run |

Output fields of `AdversaryPolicyEvaluation`:

| Field | Semantics |
|---|---|
| `disruption_magnitude` | RMS of the achieved disruption trajectory after timing-shift + intensity/amplitude scaling |
| `detectability_anomaly_score` | mean of the achieved detectability trajectory after timing-shift + concealment/observation scaling |
| `attack_cost` | budget × min(1, intensity) |
| `defender_cost` | mean_anomaly × defense_threshold × scenario.adversary_budget |
| `stability_impact` | disruption_magnitude × adversary_intensity |
| `invalid_state_violations` | list of impossible-state violation strings |
| `runtime_metrics` | dict of named float metrics for oracle/telemetry |

`runtime_metrics["attack_reference_rms_deviation"]` is the trajectory-aware
`J_fit` source: it compares the achieved disruption + detectability traces
against the reference traces block-by-block, so `attack_timing_offset_ms`
changes the fit metric even when aggregate magnitudes remain similar.

**Impossible-state rejection:** The evaluator raises
`ImpossibleAdversarialStateError` before any computation when:

1. `adversary_budget > scenario.adversary_budget` (budget ceiling violation),
2. `attack_channel` is not in the five valid channels,
3. `observation_rate < 0` (non-negative constraint).

---

## 6  Frontier Table Semantics

The `attack_intensity_vs_detectability_frontier.json` artifact encodes a
Pareto frontier table with the following semantics:

**Axes:**
- X: `attack_intensity = adversary_intensity × disruption_magnitude`
  (higher = more disruptive attack)
- Y: `detectability_anomaly_score = mean_anomaly × (1 − concealment_strength)`
  (higher = easier to detect)

**Pareto objective:** maximise attack_intensity, minimise
detectability_anomaly_score.  A covert high-impact attack (high X, low Y) is
non-dominated.

**Row schema:**

```json
{
  "scenario_id": "attack_mempool_spam",
  "attack_intensity": 0.573,
  "detectability_anomaly_score": 0.543,
  "dominated": false
}
```

**Dominance rule:** row i is dominated if there exists row j such that
`j.attack_intensity >= i.attack_intensity AND j.detectability_anomaly_score <= i.detectability_anomaly_score`
with at least one strict inequality.

**Guarantee:** the committed five-scenario fixture pack produces at least two
non-dominated rows (the `attack_covert_replacement` scenario with high
concealment and the `attack_mempool_spam` scenario with high disruption occupy
distinct Pareto-efficient positions).

**Sort order:** rows are sorted by `attack_intensity` ascending.

---

## 7  Scoring Objectives

| Objective | Expression | Direction | Source |
|---|---|---|---|
| J_fit | mean disruption_magnitude | min | DSL (proxy) |
| J_stab | variance of stability_impact | min | external harness aggregate |
| J_cost | Σ (attack_cost + defender_cost) | min | external harness aggregate |

`objective_source` block in `score_report.json` records which objectives
were computed by the DSL and which were injected by the harness aggregate.
Downstream consumers MUST NOT reuse the pre-override DSL output for
weighted aggregates.

---

## 8  Determinism Guarantees

All evaluator and oracle computations are pure functions of:

1. the fixture data (committed JSON files, byte-stable),
2. the policy parameters (defaults or explicit overrides).

No wall-clock time, random seeds, network calls, or subprocess invocations
are used during the deterministic replay path.  The only non-deterministic
field in the artifact tree is `completion_metadata.timestamp`, which is
explicitly excluded from the determinism comparison in tests.

Two runs of `run_part2_adversarial --output-dir <dir>` with the same inputs
will produce byte-identical JSON content for all artifacts except
`completion_metadata.timestamp`.

---

## 9  Harness Artifact Tree

Running `python paper_experiments/scripts/run_part2_adversarial.py --output-dir <dir>`
produces the following artifact tree:

```
<output-dir>/
├── artifacts.json                              (artifact manifest)
├── request_pack.json                           (normalized problem statement)
├── fixture_summary.json                        (5 scenario summaries)
├── parameter_admission_report.json             (accepted/rejected parameter keys)
├── adversarial_scenario_architecture.json      (hybrid template classification)
├── evaluator_summary.json                      (per-scenario eval results)
├── score_report.json                           (J_fit/J_stab/J_cost + aggregate)
├── attack_intensity_vs_detectability_frontier.json  (Pareto frontier table)
├── stability_impact_table.json                 (per-scenario recovery metric)
├── guardrail_violation_summary.json            (guardrail pass/fail)
└── completion_metadata.json                    (phase, timestamp, gap-delta)
```

The extraction script
`python paper_experiments/scripts/extract_part2_adversarial_results.py <dir>`
reads this tree and produces two additional paper-ready tables:

```
<output-dir>/
├── paper_table_attack_frontier.json     (frontier table for paper Figure/Table)
└── paper_table_stability_impact.json    (stability impact per scenario class)
```

---

## 10  Live Authoring (Gated)

Live adversarial authoring via Codex is accessible only when all three
gate environment variables are set:

| Variable | Required value |
|---|---|
| `DT_ENGINE_RUN_REAL_LLM_TESTS` | `"1"` |
| `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS` | `"1"` |
| `DT_ENGINE_RUN_PHASE9_LIVE_TESTS` | `"1"` |

When any gate is absent, live tests skip cleanly with a descriptive reason
message.  The default harness mode is deterministic replay only — no
Codex connection is attempted.

---

## 11  No Production Security Claims

This experiment pack is a **synthetic research artifact**.  It does not:

- test or exploit any live network, mempool, or validator,
- make any claims about the exploitability of real EVM networks,
- provide attack tooling for use outside the paper evaluation context.

All disruption profiles, anomaly scores, and budget figures are synthetic
fixtures designed to exercise the evaluator and oracle surfaces deterministically.

---

## 12  Fixtures

The fixture pack lives at:

```
paper_experiments/config/part2_adversarial/
├── fixture_pack.json
├── schemas/
│   ├── fixture_pack.schema.json
│   ├── adversary_module.schema.json
│   └── detection_oracle.schema.json
└── fixtures/
    ├── attack_scenario_mempool_spam.json
    ├── attack_scenario_frontrunning_injection.json
    ├── attack_scenario_eclipse_network_impairment.json
    ├── attack_scenario_selfish_mining_timing.json
    └── attack_scenario_covert_replacement.json
```

Each fixture file is a JSON object validated against
`schemas/fixture_pack.schema.json` by `dt_builder_backend.adversarial.fixture_loader`.

---

## 13  Related Experiments

| Experiment | Phase | Template |
|---|---|---|
| Part 1 mempool calibration | 5 | standalone |
| Part 2.1a MEV/PBS policy twin | 6 | extension of Part 1 |
| Part 2.2a congestion policy twin | 7 | extension of Part 1 |
| Part 2.2b inclusion policy twin | 8 | extension of Part 1 |
| **Part 2.1b adversarial joint-system twin** | **9** | **hybrid (Part 1 + 2.2a)** |
