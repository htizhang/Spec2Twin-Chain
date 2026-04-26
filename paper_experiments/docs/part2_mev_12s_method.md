# Part 2 MEV/PBS 12s Deterministic Harness

This document describes the repo-local deterministic replay harness for the Phase 6 MEV/PBS flagship slice.

## Scope

- uses committed synthetic slot fixtures under `paper_experiments/config/part2_mev/`
- evaluates a validator-side MEV/PBS policy twin over the mempool substrate
- emits explicit artifacts for:
  - request pack
  - fixture summary
  - parameter admission report
  - component contract report
  - MEV policy architecture
  - optimizer summary
  - score report

## Non-goals

- no live relay / MEV-Boost integration
- no production validator claim
- no adversarial sandbox claim for custom components

## Current deterministic policy

The Phase 6 harness currently uses a greedy conflict-aware policy evaluator over the synthetic bundle set:

- value-first ordering
- optional latency and conflict penalties
- strict slot-budget checks
- explicit invalid-conflict reporting

## Intended use

This harness is the deterministic proof surface for Phase 6. Gated live Codex tests are separate and should be recorded in `docs/maintenance/phase_6_completion_log.md`.

## Phase 10 — historical comparison method (2026-04-25)

Phase 10 extends 2.2a from "deterministic synthetic only" to "deterministic synthetic
+ archive-shaped historical comparison + opt-in live archive". The flagship runtime
contract — runtime handler is greedy-only — is preserved; broadened policy families
and historical comparison are harness-scope.

### Relay archive ingestion

`src/dt_builder_backend/mev_pbs/dataset/relay_archive_loader.py` accepts JSON or JSONL
relay-archive files. Records are normalized into `RelayArchiveRecord` (fields
`slot`, `block_number`, `value_wei`, `builder_pubkey`, `relay_name`, `timestamp_ms`,
`payload_hash`) by `dataset_schema.py`, which enforces:

- strict additionalProperties: false by default (unknown upstream fields raise
  `HistoricalDataSchemaError`); `allow_unknown_fields=True` enables forward-compat
  drop;
- `value_wei >= 0`, `slot >= 0`, `block_number >= 0`;
- 96-hex-char (with 0x prefix) BLS `builder_pubkey`;
- 64-hex-char (with 0x prefix) `payload_hash`;
- relay-name aliasing (e.g. `bloxroute-max-profit` → `bloxroute_max_profit`,
  `boost-relay.flashbots.net` → `flashbots`).

### Schema field mapping

| `RelayArchiveRecord` | Flashbots-shape | bloXroute-shape |
|---|---|---|
| `slot` | `slot` | `slot` |
| `block_number` | `block_number` | `block_number` / `blockNumber` |
| `value_wei` | `value` | `value` |
| `builder_pubkey` | `builder_pubkey` | `builderPublicKey` |
| `relay_name` | constant | constant |
| `timestamp_ms` | `timestamp_ms` | `timestamp_ms` / `timestampMs` |
| `payload_hash` | `block_hash` | `blockHash` |

Concrete schema details and Wave 0 data-source decision (defer with explicit
evidence) are recorded in `docs/maintenance/phase_10_completion_log.md`.

### Historical comparison alignment

`compare_to_historical(synthetic_results, archive_records)` aligns by **slot
number**, not timestamp. Per-slot rows are emitted with `synthetic_value_eth`,
`archive_value_eth`, and `reward_delta_eth = synthetic - archive`. Aggregate
metrics (mean / median / max / min / stdev / synthetic-total / archive-total /
slot-count) round out the report. Non-overlapping slot ranges raise
`HistoricalComparisonError` rather than silently emitting an empty report.

### Gating contract

- `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` is the canonical gate env-var (continued
  from Phase 6).
- Default-CI behavior — gate unset, deterministic-fallback path active —
  consumes only committed archive-shaped fixtures from
  `paper_experiments/config/part2_mev/historical/` and never contacts a network.
- Operator-wired live-archive paths set the gate to `1` and additionally point
  `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH` at a local archive file or directory; tests
  in `tests/test_phase10_live_mev_historical.py` then exercise the live tier.
  Both `run_part2_mev_12s(..., historical_comparison=True)` and
  `generate_paper_tables.py` consume that operator path when present.
- The loader has **no submission entry point**; even with the gate set, no live
  block submission is possible from this harness. The live tier is read-only.

### Broadened policy family

Phase 10 also adds two new policy families to `policy_evaluator.py`:
`conflict_aware_exact_subset` and `conflict_aware_beam_search`. Selection is an
architecture / request-metadata choice (`PolicyFamily` enum / `--policy-family`
CLI flag). Numeric knobs `mev_beam_search_width`, `mev_beam_search_depth`, and
`mev_exact_subset_max_n` start **package-scoped** per the close-all-gaps
correction 1; they are not in the canonical parameter registry. The runtime
handler at `src/dt_builder_backend/runtime/handlers/mev_pbs.py` is **greedy-only
by design** in Phase 10 (Option A in the PRD): broadened-family dispatch lives
only in the harness/research-runner layer, not in the runtime path.

### Claim boundary

Phase 10 does not make a production validator or proposer-slot claim, does not
submit blocks, and does not redistribute relay data. The committed
archive-shaped fixtures are synthetic and license-safe; license responsibility
for any operator-wired live source lies with that operator. See
`docs/maintenance/phase_10_completion_log.md` for the achieved claim tier.
