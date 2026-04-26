---
name: part1-evm-pow-calibration
description: Request-native Part 1 v3 guidance for Ethereum PoW mempool calibration against BlockSim-era evidence.
---

# Part 1 EVM PoW Calibration

Use this skill when authoring or reviewing a request-native Part 1 Ethereum PoW mempool calibration draft.

Request-intake rules:
- treat attached BlockSim artifacts as primary evidence, not optional decoration
- preserve Ethereum PoW framing when the evidence points to `evm_pow`
- extract the canonical KPI vocabulary exactly from the evidence when available
- record quantitative anchors explicitly when present, including BlockSim timing, gas limits, uncle settings, and miner/hash-power distribution
- when BlockSim propagation delay is given in seconds (`Bdelay`), map it to `network_latency_ms` in milliseconds

Required evaluation contract shape:
- set `primary_progress_metric` to literal `blocksim_fit_error`
- keep `acceptance_rules` shaped as `{ "all_of": [...], "any_of": [...], "notes": [...] }`
- populate `all_of` / `any_of` with one bounded threshold sentence per item using canonical KPI identifiers and literal numeric thresholds derived from the attached baseline artifacts
- keep narrative caveats, provenance notes, and unresolved fidelity concerns in `acceptance_rules.notes`

Canonical KPI vocabulary:
- `blocksim_fit_error`
- `blocks`
- `block_time_avg`
- `block_time_p95`
- `block_time_p99`
- `tx_total`
- `uncle_rate`
- `tx_avg_per_block`
- `total_gas_used`
- `tps`
- `uncle_count_total`

Canonical parameter keys:
- `block_interval_sec`
- `pow_hash_rate`
- `pow_difficulty`
- `block_gas_limit`
- `base_tx_per_tick`
- `mempool_max_size`
- `network_latency_ms`
- `fee_per_tx`
- `gas_per_tx`

Vocabulary guardrails:
- do not swap in aliases like `fit_error`, `latency`, `throughput`, `uncle_probability`, or `queue_pressure_kpi`
- if mempool pressure matters, keep it as `raw.mempool_utilization`, a derived metric, or a note unless the backend already exposes a canonical KPI

Calibration priorities:
- couple `base_tx_per_tick`, `mempool_max_size`, `network_latency_ms`, `fee_per_tx`, `gas_per_tx`, and `block_gas_limit`
- preserve PoW-era mining / uncle behavior; do not drift into PoS, PBS, or builder-relay assumptions unless the request explicitly demands them
- prefer attachment-grounded thresholds for `block_time_avg` and `uncle_rate` before introducing custom components

Acceptance-rule contract:
- `acceptance_rules` must use the structured object shape `{ "all_of": [...], "any_of": [...], "notes": [...] }`
- populate `all_of` / `any_of` with bounded threshold rule objects or compiler-normalizable threshold sentences using canonical KPI identifiers and literal numeric thresholds derived from attached evidence
- do not emit plain-string algebra like `blocks >= 25` unless it is known to be compiler-normalizable for the current lane

Acceptance-rule examples:
- `{ "name": "enough_blocks_sampled", "metric": "blocks", "op": ">=", "value": 25 }`
- `{ "name": "bounded_block_time", "metric": "block_time_avg", "op": "<=", "value": 20 }`
- `{ "name": "bounded_uncle_rate", "metric": "uncle_rate", "op": "<=", "value": 0.2 }`

Evidence discipline:
- inspect the attached BlockSim-era artifacts before choosing thresholds or narrative notes
- keep optional MEV/PBS, bridge, and oracle surfaces disabled unless the evidence requires them
