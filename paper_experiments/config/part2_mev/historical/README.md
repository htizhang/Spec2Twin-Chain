# Phase 10 historical archive-shaped fixtures

This directory contains **synthetic, license-safe, deterministic** archive-shaped
fixtures used by the Phase 10 historical-comparison default-CI path. **No real
relay data is committed in this repo.**

## Schema

Each record matches `RelayArchiveRecord` (see
`src/dt_builder_backend/mev_pbs/dataset/dataset_schema.py`):

```json
{
  "slot": 7654321,
  "block_number": 18000001,
  "value_wei": 100000000000000000,
  "builder_pubkey": "0x...",
  "relay_name": "flashbots",
  "timestamp_ms": 1700000000000,
  "payload_hash": "0x..."
}
```

The schema is the union of the public Flashbots and bloXroute relay-archive
record shapes; field aliases are normalized at load time by
`relay_archive_record_from_payload`.

## Subdirectories

- `default/` — committed CI fixture pack consumed by
  `tests/test_relay_archive_loader.py` and `tests/test_historical_comparison.py`.
  Records are aligned with the slot range produced by
  `paper_experiments/results/part2_mev/deterministic_smoke/` so Table 4 has a
  deterministic in-tree alignment target.

## License

Synthetic. All record fields are deterministically generated from a fixed seed.
No real relay data is redistributed in this repo. Downstream operators who want
to compare against live archives must wire their own credentialed source behind
`DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1`. License responsibility for any live
source lies with that operator.

See `docs/maintenance/phase_10_completion_log.md` Wave 0 for the data-source
decision rationale.
