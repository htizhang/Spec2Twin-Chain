---
name: evaluation-normalization
description: Reference for converting request-native evaluation language into compiler-owned canonical forms and metric aliases.
---

# Evaluation Normalization

Use this reference when request-native evaluation language needs to be converted into compiler-owned canonical forms.

Focus:
- canonical objective IDs
- canonical KPI vocabulary for calibration requests
- primary progress metric normalization
- acceptance-rule phrasing that must become bounded compiler records

Rules:
- prefer existing canonical IDs over inventing new names
- for EVM PoW calibration against BlockSim-style evidence, keep `primary_progress_metric` literal `blocksim_fit_error`
- use canonical KPI names exactly when the backend already supports them: `blocksim_fit_error`, `block_time_avg`, `uncle_rate`, `tx_avg_per_block`, `total_gas_used`, `tps`, `hash_rate_avg`, `hash_rate_stability`, `stale_probability_avg`
- keep mempool-only heuristics such as queue pressure or `raw.mempool_utilization` in `derived_metrics`, parameter rationales, or notes unless the backend already exposes a canonical KPI
- keep `acceptance_rules` structured as `{ "all_of": [...], "any_of": [...], "notes": [...] }`
- each `all_of` / `any_of` item should be one bounded threshold sentence using a canonical KPI name and a literal numeric threshold; keep narrative caveats in `notes`
- if a concept is unsupported, return a bounded failure reason instead of a speculative rewrite

Seeded examples:
- `Minimize blocksim_fit_error` -> `blocksim_fit_error`
- `fit_error` -> `blocksim_fit_error`
- `tps_tracking` -> `tps`
- `tx_throughput` -> `tps`
- `latency` -> `block_time_avg`
- `uncle probability` -> `uncle_rate`
- `queue pressure` -> keep as a derived metric or note, not a fake canonical KPI
- `block_time_avg must stay below 20` -> valid `acceptance_rules.all_of` item
- `uncle_rate must stay below 0.2` -> valid `acceptance_rules.all_of` item
