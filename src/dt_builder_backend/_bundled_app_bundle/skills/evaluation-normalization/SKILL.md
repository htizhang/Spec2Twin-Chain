# Evaluation Normalization

Use this reference when request-native evaluation language needs to be converted into compiler-owned canonical forms.

Focus:
- canonical objective IDs
- KPI name normalization
- primary progress metric normalization
- acceptance-rule phrasing that must become bounded compiler records

Rules:
- prefer existing canonical IDs over inventing new names
- map natural-language objective phrases to the closest canonical metric only when the mapping is already evidenced
- do not preserve free-form wording when a canonical alias exists
- if a concept is unsupported, return a bounded failure reason instead of a speculative rewrite

Seeded examples:
- `Minimize blocksim_fit_error` -> `blocksim_fit_error`
- `tps_tracking` -> `tps`
- `tx_throughput` -> `tps`
- `latency` -> `block_time_avg`
