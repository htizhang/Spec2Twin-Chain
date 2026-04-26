---
name: fingerprint-oracle-authoring
description: Operational skill for authoring and reviewing bounded detection-oracle artifacts that classify adversarial scenarios by anomaly score, fingerprint match, covertness estimate, and detection latency.
---

# Fingerprint Oracle Authoring

Use this skill when authoring or reviewing a bounded detection oracle that classifies
adversarial-scenario states by their anomaly signature, fingerprint match, and
covertness properties.

Operating stance:
- treat the oracle as a **pure function of scenario state and system observation**,
  not a live intrusion-detection system or production security monitor
- preserve compiler ownership of oracle contract fields, scoring compilation, and
  runtime authority
- keep all outputs artifact-focused, deterministic, and summary-safe

## DetectionOracleResult Contract

Every oracle implementation must return a `DetectionOracleResult` with exactly these
fields:

| Field | Type | Description |
|---|---|---|
| `anomaly_score` | float in [0, 1] | Normalized anomaly level; 0 = no anomaly, 1 = fully anomalous |
| `fingerprint_match` | bool | True when the observed signature matches a known attack fingerprint |
| `covertness_estimate` | float in [0, 1] | Estimated stealth level; 1 = fully covert, 0 = overt/visible |
| `detection_latency_blocks` | int >= 0 | Number of blocks elapsed before detection threshold crossed |
| `detection_consistent` | bool | True when the oracle returns identical classification on repeated evaluations of the same input |

No additional fields may be added without updating the contract. Missing fields cause
a schema-validation failure before evaluation runs.

Pure-function requirement:
- the oracle must be a **pure function** of its inputs: the same scenario state and
  system observation must always produce the same `DetectionOracleResult`
- side effects (network calls, mutable global state, wall-clock reads) are forbidden
  in oracle implementations
- `detection_consistent` must be `True` for any scenario whose fixture is
  deterministic; `False` indicates a non-deterministic oracle implementation that
  must be fixed before deployment

## Covertness and Detectability Guidance

Covertness classification:
- `covertness_estimate >= 0.7` — scenario is classified as **covert**; the
  covertness-threshold guardrail applies; `anomaly_score` is expected to be low
- `covertness_estimate < 0.3` — scenario is classified as **overt**; `anomaly_score`
  is expected to be high; `fingerprint_match` is likely `True`
- intermediate values (0.3–0.7) represent mixed or partially-detectable scenarios

Detectability guidance:
- high `anomaly_score` (>= 0.6) with `fingerprint_match = True` indicates a
  well-characterized overt attack pattern
- low `anomaly_score` (< 0.3) with `fingerprint_match = False` indicates a covert
  attack within the normal operating envelope
- `detection_latency_blocks` should increase as `covertness_estimate` increases;
  zero-latency detection of a high-covertness scenario is a contract violation and
  must be flagged as a required fix in any oracle review

Guardrail connections:
- **covertness-threshold guardrail**: fires when a scenario declared covert has
  `anomaly_score >= covertness_threshold`; this is a feasibility violation
- **detection-consistency guardrail**: fires when `detection_consistent = False`
  for a deterministic fixture; oracle must be repaired before evaluation proceeds
- **fingerprint-confidence guardrail**: a `fingerprint_match = True` result on a
  covert scenario (high `covertness_estimate`) should be reviewed; this is an
  anomaly that a `DetectionOracleReviewVerdict` must assess

## Oracle Review Checklist

A `DetectionOracleReviewVerdict` must assess:
1. **oracle consistency assessment** — confirm `detection_consistent` is stable
   across multiple evaluations of the same input
2. **covertness estimate review** — verify `covertness_estimate` is consistent with
   the scenario's declared channel, intensity, and expected detection footprint
3. **fingerprint-match confidence** — assess whether `fingerprint_match` is reliable
   given the attack signature strength and scenario class
4. **required fixes** — list any field inconsistencies, out-of-bounds values, or
   contract violations that must be resolved before the oracle is approved

## Parameter-surface notes

Oracle behavior is controlled by bounded parameters, not hard-coded thresholds:
- `adversarial.covertness_threshold` — the anomaly-score ceiling for covert
  classification (package-scoped; default 0.3)
- `adversarial.fingerprint_confidence_floor` — minimum confidence for a valid
  fingerprint match claim (package-scoped; default 0.5)
- parameters must have bounds, default, type, units, owner, and `runtime_config_key`
- package-scoped oracle parameters without a checked-in consumer remain
  optimizer-invisible until promoted

Scoring connections:
- oracle outputs feed `J_fit` (deviation from expected disruption profile),
  `J_stab` (post-attack stability recovery), and `J_cost` (detection overhead and
  defender mitigation cost)
- keep oracle outputs compiler-ready and keyed to the `DetectionOracleResult`
  contract above
