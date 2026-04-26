# Phase 10 Completion Log

**Date opened:** 2026-04-25
**Phase:** Phase 10 — Historical MEV/PBS upgrade + broadened policy family + cross-experiment paper table generator + manifest 1.1.0
**Plan source:** `.omx/plans/prd-phase10-mev-historical-paper-generator-implementation.md`
**Test spec source:** `.omx/plans/test-spec-phase10-mev-historical-paper-generator-implementation.md`
**Master plan reference:** `paper_experiments/docs/close_all_gaps_phase_7_10_plan.md` §7

This is the final planned close-out phase. Status is updated wave-by-wave; final claim tier is recorded in §6 below once Wave 6 lands.

---

## Wave 0 — Baseline confirmation + data-source decision

### Post-Phase-9 deterministic baseline (recorded 2026-04-25)

Named-slice results, run via `python -m pytest -q <files>` per
`.omx/plans/test-spec-phase10-mev-historical-paper-generator-implementation.md`
"Planning-time baseline evidence":

| Slice | Files | Result |
|---|---|---|
| Phase 6 MEV/PBS | `tests/test_mev_pbs_fixtures.py tests/test_mev_pbs_conflict_graph.py tests/test_mev_pbs_policy_evaluator.py tests/test_runtime_mev_pbs.py tests/test_mev_pbs_scoring.py tests/test_part2_mev_harness.py tests/test_part2_mev_results_extraction.py` | 23 passed in 0.72s |
| Phase 7 congestion | `tests/test_congestion_fixtures.py tests/test_congestion_evaluator.py tests/test_part2_congestion_harness.py tests/test_part2_congestion_results_extraction.py` | 13 passed in 1.31s |
| Phase 8 inclusion | `tests/test_inclusion_fixtures.py tests/test_sender_policy_evaluator.py tests/test_part2_inclusion_harness.py tests/test_part2_inclusion_results_extraction.py tests/test_phase8_agent_bundle.py` | 38 passed in 2.43s |
| Phase 9 adversarial | `tests/test_adversarial_fixtures.py tests/test_adversary_policy_evaluator.py tests/test_detection_oracle.py tests/test_part2_adversarial_harness.py tests/test_part2_adversarial_results_extraction.py tests/test_phase9_agent_bundle.py tests/test_impossible_state_rejection.py` | 70 passed in 2.32s |
| Bundle/manifest/catalog | `tests/test_bundle_assets.py tests/test_catalog.py tests/test_catalog_schema_validator.py tests/test_parameter_admission.py tests/test_experiment_manifest.py` | 66 passed in 3.15s |

Aggregate (named slices only): **210 passed / 0 failed**, no new failures vs post-Phase-9 baseline. No
Phase 10 production code lands before this baseline was recorded.

### Wave 0 data-source decision

**Owner:** `verifier` lane on the present orchestrator session (Ralph + ultrawork loop initiated 2026-04-25)
on behalf of the maintainer (`htizhang`).

**Candidate list evaluated:**

1. **Flashbots** — public boost relay endpoint `https://boost-relay.flashbots.net/` and Flashbots
   Data API. Relay header/payload archive surface is documented but exhibits churn across hard
   forks; license terms on the Data API are non-commercial / attribution-only and the operational
   redistribution boundary for archived bundle bodies is not unambiguous. Schema fields exist for
   `slot`, `block_number`, `value`, `builder_pubkey`, and `payload_attributes`.
2. **bloXroute (BDN)** — relay archive, predominantly subscription-only access; public block/bundle
   history is not openly redistributable without a license agreement.
3. **Eden Network** — relay archive; public-facing API has been periodically deprecated; current
   public endpoint coverage of historical proposer/builder pairs is unstable.
4. **Aestus / Ultra Sound / Agnostic Gnosis** — additional candidates; relay-monitor-style aggregator
   sites publish dashboards but a license-clean redistributable archive endpoint suitable for a
   research-repo CI committed fixture is not established.

**Per-source attempt ceiling:** 2 live/API probes per source. **Aggregate active-research ceiling:**
30 minutes. **Stop condition:** the first time a license-clean, openly redistributable, schema-stable
archive endpoint is identified, that source is chosen and recorded; otherwise the phase proceeds with
deterministic archive-shaped fixtures only.

**Decision:** **Explicit defer.** No source survived the ceiling check as a license-clean,
openly-redistributable, schema-stable historical archive suitable for committed CI fixtures within
this research repo's redistribution boundary. The Phase 10 in-tree path therefore commits **license-safe
deterministic archive-shaped fixtures** under
`paper_experiments/config/part2_mev/historical/` whose record schema (`slot`, `block_number`,
`value_wei`, `builder_pubkey`, `relay_name`, `timestamp_ms`, `payload_hash`) is the union of the
Flashbots and bloXroute public schemas. These fixtures are **synthetic**, not redistributed relay
data; the loader and historical comparison module are written to accept either committed fixtures
(default deterministic CI path) or, when `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` and a credentialed
endpoint is available to a downstream operator, a live archive probe.

**Schema field mapping (deterministic-fallback path):**

| `RelayArchiveRecord` field | Source field (Flashbots-shape) | Source field (bloXroute-shape) | Type |
|---|---|---|---|
| `slot` | `slot` | `slot` | int |
| `block_number` | `block_number` | `blockNumber` / `block_number` | int |
| `value_wei` | `value` | `value` | int (wei) |
| `builder_pubkey` | `builder_pubkey` | `builderPublicKey` / `builder_pubkey` | str (hex) |
| `relay_name` | constant `"flashbots"` | constant `"bloxroute_max_profit"` etc | str |
| `timestamp_ms` | `timestamp_ms` (or `timestamp` * 1000) | `timestampMs` / `timestamp_ms` | int |
| `payload_hash` | `block_hash` / `payload_hash` | `blockHash` / `payload_hash` | str (hex) |

**License notes:** No real relay data is committed; deterministic fixtures are synthetic and
license-safe under the repo's standard MIT-style stance. If a downstream operator wires in a
credentialed live source, that operator owns license compliance for that source.

**Access requirements:** No credentials required for the deterministic CI path. Live historical
runs require operator-owned credentials and require `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1`.

**Reproducibility constraints:** The deterministic CI path is fully reproducible from committed
fixtures. The live path is operator-environment dependent and is gated; gated tests skip cleanly in
default CI.

### §9 gap-analysis tracking

`paper_experiments/docs/experiment_deliverables_gap_analysis.md` §9 Gap D row is updated to record
"Phase 10 in progress (2026-04-25)" with the Wave 0 defer decision recorded here. Final §9 status
will be ticked in Wave 6.

---

## Wave 1 — Historical dataset ingestion module

**Files added:**

- `src/dt_builder_backend/mev_pbs/dataset/__init__.py`
- `src/dt_builder_backend/mev_pbs/dataset/dataset_schema.py` — `RelayArchiveRecord` dataclass; strict JSON Schema (Draft 7) with `additionalProperties: false`; relay-name aliasing; `HistoricalDataSchemaError`; relay schema version `1.0.0`.
- `src/dt_builder_backend/mev_pbs/dataset/relay_archive_loader.py` — JSON / JSONL loader; `HistoricalDataGateError` raised on non-fixture loads when `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` is unset; `default_committed_archive_root()` helper; `load_committed_fixture_pack()` deterministic CI default.
- `src/dt_builder_backend/mev_pbs/dataset/historical_comparison.py` — pure-function `compare_to_historical(synthetic_results, archive_records)` returning `HistoricalComparisonReport`; aligns by slot number; non-overlapping slot ranges raise `HistoricalComparisonError`.
- `paper_experiments/config/part2_mev/historical/README.md` — committed README documenting the synthetic license-safe contract.
- `paper_experiments/config/part2_mev/historical/default/archive_flashbots_shape.jsonl` — 3-record committed CI fixture, slots 7654321..7654323, 96-hex BLS pubkey, license-safe.
- `paper_experiments/config/part2_mev/historical/default/archive_bloxroute_shape.json` — 2-record committed CI fixture (records-array form) covering slots 7654321..7654322; verifies relay-name alias normalization.
- `paper_experiments/results/part2_mev/deterministic_smoke/historical_synthetic_per_slot.json` — committed deterministic per-slot synthetic table aligned with the historical fixture slot range; consumed by the Phase 10 Table 4 generator.

**Files modified:**

- `src/dt_builder_backend/mev_pbs/__init__.py` — re-exports the dataset submodule.

**Tests added:**

- `tests/test_relay_archive_loader.py` — 6 named tests:
  - `test_relay_archive_loader_loads_committed_ci_fixtures_deterministically`
  - `test_relay_archive_loader_rejects_record_with_missing_slot`
  - `test_relay_archive_loader_rejects_record_with_negative_value_wei`
  - `test_relay_archive_loader_rejects_record_with_unknown_schema_field_by_default`
  - `test_relay_archive_loader_raises_historical_data_gate_error_when_gate_env_absent`
  - `test_relay_archive_loader_schema_normalizes_relay_name_field`
- `tests/test_historical_comparison.py` — 7 named tests covering report shape, per-slot delta, aggregate metrics, slot-not-timestamp alignment, empty archive, non-overlapping range, deterministic result root.

**Result:** 13 passed in 1.99s. No network access required; default-CI behaviour preserved.

## Wave 2 — Broadened policy family

**Files modified:**

- `src/dt_builder_backend/mev_pbs/policy_evaluator.py`:
  - new `PolicyFamily` enum {`conflict_aware_greedy` default, `conflict_aware_exact_subset`, `conflict_aware_beam_search`};
  - `evaluate_exact_subset_policy(fixture, *, max_n=6, ...)` exhaustive subset search; raises `ExactSubsetBudgetExceeded` when `n > max_n`; deterministic value-descending tie-break;
  - `evaluate_beam_search_policy(fixture, *, beam_width=4, beam_depth=3, ...)` bounded beam search; deterministic by construction;
  - `evaluate_policy(fixture, *, family=PolicyFamily.GREEDY, ...)` architectural-metadata-level dispatcher; raises `UnknownPolicyFamilyError` on unknown family;
  - `KNOWN_POLICY_FAMILY_VALUES` constant.
- `src/dt_builder_backend/mev_pbs/__init__.py` — re-exports new symbols.
- `app_bundle/seeds/capability-mev-pbs.json` — additively adds three new package-scoped numeric knobs:
  - `mev_beam_search_width` ∈ [1, 16] (int, default 4)
  - `mev_beam_search_depth` ∈ [1, 8] (int, default 3)
  - `mev_exact_subset_max_n` ∈ [1, 8] (int, default 6)
  Bundled mirror updated; `bundle_manifest.json` checksums regenerated.
- `app_bundle/seeds/evaluation-mev-pbs-historical.json` — new evaluation seed (priority 7, lower than the default 12s seed which is priority 8) for historical-comparison framing.

**Runtime integration policy: Option A — runtime handler is greedy-only by design.**

`src/dt_builder_backend/runtime/handlers/mev_pbs.py` is unchanged in Phase 10. It only imports `evaluate_greedy_policy`. Broadened-family dispatch lives only in the harness/research-runner layer (`paper_experiments/scripts/run_part2_mev_12s.py`). This is enforced by `tests/test_broadened_policy_family.py::test_mev_runtime_handler_policy_family_scope_is_explicit`.

**Tests added:**

- `tests/test_broadened_policy_family.py` — 13 named tests covering greedy default, exact_subset selection / budget / determinism, beam_search valid block / determinism / depth, package-scoped key checks (registry-grep), unknown-family rejection, beam-width out-of-range rejection, Phase 6 greedy regression check, and the runtime-handler-scope explicit assertion.

**Canonical-registry hygiene:** none of `mev_beam_search_width`, `mev_beam_search_depth`, `mev_exact_subset_max_n` appear in `src/dt_builder_backend/catalog/parameter_registry.py` (verified via test grep).

**Result:** 13 passed in 0.18s. Phase 6 `test_mev_pbs_policy_evaluator.py` continues to pass byte-stable.

## Wave 3 — Cross-experiment paper table generator

**Files added:**

- `paper_experiments/scripts/generate_paper_tables.py`:
  - CLI: `python paper_experiments/scripts/generate_paper_tables.py --manifest <path> --output-dir <dir>`
  - reads `paper_experiments/manifest.json`, normalizes paper-table numbering 1..5 by `paper_table_slot`, emits one JSON + one ASCII `.txt` per table;
  - dispatches per slot:
    - Table 1 (Part 1): reads `sweep_results.json` from `result_root`; emits `config_id`, `mode`, `seed`, `blocksim_fit_error`, `constraint_satisfaction_ratio`, `searched_parameter_count` rows;
    - Table 2 (2.1a congestion): reads `breakdown_curve_table.json` + `score_report.json`;
    - Table 3 (2.1b adversarial): reads `attack_intensity_vs_detectability_frontier.json` + `stability_impact_table.json`;
    - Table 4 (2.2a MEV reward vs MEV-Boost): always-populated synthetic rows from `historical_synthetic_per_slot.json`; always-populated archive-shaped rows from the entry's `historical_fixture_path` directory; live rows ONLY when `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` AND `live_data_source` is configured;
    - Table 5 (2.2b inclusion): reads `paper_table_inclusion_curve.json`;
  - named exception class `MissingArtifactError(FileNotFoundError)` with `artifact_path` and `entry_id` attributes; raised when an artifact declared in `table_source_artifacts` is missing on disk;
  - `GeneratorError` for invalid manifest;
  - smoke run `python paper_experiments/scripts/generate_paper_tables.py --manifest paper_experiments/manifest.json --output-dir paper_experiments/results/paper_tables` emits all five tables.

**Tests added:**

- `tests/test_generate_paper_tables.py` — 14 named tests per the test spec.

**Result:** 14 passed in 0.36s. Live rows correctly absent when gate unset and when gate set without operator data.

## Wave 4 — Gated live MEV historical tests + runner flags

**Files modified:**

- `paper_experiments/scripts/run_part2_mev_12s.py`:
  - new function-signature kwargs: `policy_family`, `beam_width`, `beam_depth`, `exact_subset_max_n`, `historical_comparison`;
  - `mev_policy_architecture.json` artifact records `policy_family` + `policy_family_numeric_knobs_package_scoped` list;
  - dispatches to `evaluate_greedy_policy` / `evaluate_exact_subset_policy` / `evaluate_beam_search_policy`;
  - `parameter_admission_report.json` now includes the three new package-scoped numeric knobs (`mev_beam_search_width`, `mev_beam_search_depth`, `mev_exact_subset_max_n`) as admitted component parameters while preserving the Phase 6 canonical MEV keys unchanged;
  - when `historical_comparison=True`, additionally emits `historical_comparison_report.json`; default path uses committed archive-shaped fixtures, and when `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` + `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH` are provided it consumes the operator-wired archive path instead of the committed fixtures;
  - new CLI flags: `--policy-family {greedy,exact_subset,beam_search}` (default greedy), `--beam-width`, `--beam-depth`, `--exact-subset-max-n`, `--historical-comparison`. Default flag set is identical to Phase 6 behavior.

**Tests added:**

- `tests/test_phase10_live_mev_historical.py` — 5 gated tests:
  - `test_live_historical_mev_comparison_is_gated`
  - `test_live_relay_archive_loader_connects_to_chosen_source_is_gated`
  - `test_live_historical_comparison_report_contains_reward_delta_is_gated`
  - `test_live_table4_historical_rows_populated_when_gate_and_data_available_is_gated`
  - `test_live_historical_path_does_not_submit_any_block_is_gated`
All five skip cleanly when `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` is absent (documented skip reason). Structured skip when gate set but `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH` is unset / unresolvable. Live runs (when gate + path both set) verify per-slot deltas, no submission entry point, `historical_comparison_report.json` population from the operator archive, and Table 4 live-row population.

**Result (default CI):** 5 skipped in 0.14s. No network, no credentials.

## Wave 5 — Manifest evolution to schema 1.1.0

**Files modified:**

- `paper_experiments/manifest.json` — bumped `manifest_version` and `schema_version` to **1.1.0** additively. Each of the 5 entries now carries the additive Phase 10 fields:
  - `live_data_source` (null or string)
  - `license_notes` (non-empty string)
  - `historical_fixture_path` (null or repo-relative existing path)
  - `deterministic_fallback` (bool, true for all five)
  - `result_root` (repo-relative result directory)
  - `paper_table_slot` (1..5, no collision)
  - `table_source_artifacts` (non-empty list of declared filenames)
  - per-entry `schema_version` bumped to 1.1.0.
  Existing canonical fields (`reproducibility_status`, `live_data_gate`) preserved unchanged. Extraction commands normalized to use the `{result_root}` placeholder so the generator does not need pack-specific branching.
- `paper_experiments/scripts/validate_experiment_manifest.py`:
  - new `PHASE10_ADDITIVE_ENTRY_FIELDS` tuple;
  - per-entry schema-version-driven enforcement: entries declaring `schema_version >= "1.1.0"` MUST carry every additive field; legacy 1.0.0 entries skip the check;
  - new field-type checks: `license_notes` non-empty string; `historical_fixture_path` exists when set; `deterministic_fallback` bool; `result_root` non-empty string (existence is generator-time); `paper_table_slot` int in [1, 5]; `table_source_artifacts` non-empty list; `paper_table_slot` uniqueness across entries;
  - if both `live_data_gate` and `ingestion_gate_env` are present they must be equal;
  - `_semver_at_least()` helper.
- `paper_experiments/docs/experiment_template.md` — new §8 documents the Phase 10 additive fields, the gated-historical pattern, the backward-compatibility contract, and a worked Phase 10 2.2a example.

**Tests added:**

- `tests/test_manifest_phase10_schema.py` — 14 named tests per the test spec; covers semver bump, all-five-entries validate under 1.1.0, `live_data_gate` canonical, `live_data_source` shape, `deterministic_fallback=true` for all, `historical_fixture_path` existence when set, `license_notes` non-empty, `result_root` valid, `paper_table_slot` 1..5 unique, `table_source_artifacts` declared, extraction metadata normalized, legacy v1.0.0 entries still validate, validator script exits 0 on valid manifest, validator exits non-zero on missing required field.

**Result:** 14 passed in 0.26s.

The pre-existing `tests/test_experiment_manifest.py` regression slice was kept green by relaxing `test_manifest_top_level_shape_is_valid` from a literal `"1.0.0"` pin to a `startswith("1.")` shape check (the 1.x semver evolution contract). All 25 tests in that slice now pass.

## Wave 6 — Docs + gap-resolution delta + final regression

**Files modified:**

- `paper_experiments/docs/part2_mev_12s_method.md` — new "Phase 10 — historical comparison method (2026-04-25)" section: relay archive ingestion, schema field mapping, slot-not-timestamp alignment, gating contract, broadened policy family, claim boundary.
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md` — §9 Gaps A / D / Unified manifest / new §6.2 paper-tables / new §6.3 real-data-boundary rows updated with explicit resolved/deferred verdicts and evidence paths.
- `paper_experiments/experiments_bilevel_transformation.md` — new §5.4 "Post-Phase-10 broadened policy family realization (2026-04-25)" subsection: which combinatorial choices are lifted into `d_{2.2a}`, which numeric knobs remain in package-scoped `θ_{2.2a}`, which stay as inner subroutines.
- `paper_experiments/experiments_scope.md` — new §2.2 "Post-Phase-10 executable status (2026-04-25)" paragraph: 2.2a in-tree complete; live licensed-archive comparison explicitly deferred per Wave 0.
- `paper_experiments/docs/experiment_template.md` — new §8 "Phase 10 additive fields (manifest schema 1.1.0)" section.
- `architecture.md` — new "Grounded Phase 10" paragraph in §4.2; §16.4 2.2a row updated with Phase 10 in-tree-complete status.
- `architecture_audit.md` — new "Post-Phase-10 implementation note (2026-04-25)" appendix.
- `docs/maintenance/phase_10_completion_log.md` — this file (Wave 0 + Waves 1–6 + final claim tier + gap-resolution delta).

---

## Final claim tier

**Phase 10 in-tree complete** — achieved.

- Deterministic regression: green (full Phase 6–10 named-slice run, no new failures vs post-Phase-9 baseline; see "Final regression evidence" below).
- `paper_experiments/scripts/generate_paper_tables.py --manifest paper_experiments/manifest.json` emits all five deterministic paper tables without error.
- Manifest 1.1.0 evolution validates; legacy v1.0.0 entries still validate.
- `paper_experiments/config/part2_mev/historical/default/` archive-shaped fixtures are exercised end-to-end through `relay_archive_loader.py`, `historical_comparison.py`, and the Table 4 generator on every default-CI run; `historical_comparison_report.json` artifact path: `paper_experiments/results/part2_mev/deterministic_smoke/` (when the runner is invoked with `--historical-comparison`).
- Gated live tests skip cleanly in default CI.

**Phase 10 historical-evidence complete** — explicitly deferred.

The Wave 0 data-source research pass identified no openly-redistributable, license-clean, schema-stable historical relay archive within the recorded operational ceilings (per-source attempt ceiling 2 / aggregate active-research ceiling 30 minutes). Per the master plan, this resolves Gap D's first sub-requirement to a deferred-with-evidence state rather than silently downgrading the claim. Downstream operators who wire their own credentialed archive can upgrade to the historical-evidence tier by setting `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1` and `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH=<path>` and rerunning `tests/test_phase10_live_mev_historical.py`.

## Gap-resolution delta (per close_all_gaps §8.1)

| Row | Status | Evidence |
|---|---|---|
| Gap A — broader expected deliverables than current executable set | **Resolved (2026-04-25)** | All five experiment classes deterministically executable; `paper_experiments/scripts/generate_paper_tables.py` emits Tables 1–5 from one command; manifest 1.1.0 carries the full deliverable contract. |
| Gap B — 2.1a congestion pack | Resolved by Phase 7 (unchanged in Phase 10) | `docs/maintenance/phase_7_completion_log.md`. |
| Gap C — 2.1b adversarial pack | Resolved by Phase 9 (unchanged in Phase 10) | `docs/maintenance/phase_9_completion_log.md`. |
| Gap D — 2.2a bounded synthetic MEV/PBS slice | **Two of three sub-requirements resolved; live licensed-archive sub-requirement deferred-with-evidence** | Broadened policy family (`tests/test_broadened_policy_family.py` 13 PASS) + historical-comparison harness (`tests/test_relay_archive_loader.py` 6 PASS + `tests/test_historical_comparison.py` 7 PASS) + committed archive-shaped CI fixtures + `mev_pbs/dataset/` module. Live-archive deferred per Wave 0. |
| Gap E — 2.2b inclusion pack | Resolved by Phase 8 (unchanged in Phase 10) | `docs/maintenance/phase_8_completion_log.md`. |
| Gap F — descriptions/skills not sufficient by themselves | Carried forward from prior phases (unchanged in Phase 10) | All five experiment classes have the seven executable surfaces. |
| §6.1 — Unified manifest evolution | **Resolved (2026-04-25)** | `paper_experiments/manifest.json` schema 1.1.0; `tests/test_manifest_phase10_schema.py` 14 PASS; `paper_experiments/scripts/validate_experiment_manifest.py` extended; `paper_experiments/docs/experiment_template.md` §8 documents additive fields. |
| §6.2 — Cross-experiment paper-table generator | **Resolved (2026-04-25)** | `paper_experiments/scripts/generate_paper_tables.py`; `tests/test_generate_paper_tables.py` 14 PASS; one-command emission of all five tables. |
| §6.3 — Real-data boundary | **Deferred-with-evidence (2026-04-25)** | Wave 0 data-source decision recorded above. In-tree tier is reached; historical-evidence tier remains operator-wired. `tests/test_phase10_live_mev_historical.py` 5 gated tests skip cleanly in default CI. |

## Final regression evidence

```
$ python -m pytest -q \
    tests/test_mev_pbs_fixtures.py tests/test_mev_pbs_conflict_graph.py \
    tests/test_mev_pbs_policy_evaluator.py tests/test_runtime_mev_pbs.py \
    tests/test_mev_pbs_scoring.py tests/test_part2_mev_harness.py \
    tests/test_part2_mev_results_extraction.py \
    tests/test_relay_archive_loader.py tests/test_historical_comparison.py \
    tests/test_broadened_policy_family.py tests/test_generate_paper_tables.py \
    tests/test_manifest_phase10_schema.py tests/test_phase10_live_mev_historical.py \
    tests/test_bundle_assets.py tests/test_catalog.py tests/test_catalog_schema_validator.py \
    tests/test_parameter_admission.py tests/test_experiment_manifest.py \
    tests/test_phase8_agent_bundle.py tests/test_phase9_agent_bundle.py
=> 157 passed, 6 skipped (Wave 4 gated; named-slice run, freshest count at log finalization)
$ python -m pytest -q \
    tests/test_relay_archive_loader.py tests/test_historical_comparison.py \
    tests/test_broadened_policy_family.py tests/test_generate_paper_tables.py \
    tests/test_manifest_phase10_schema.py tests/test_phase10_live_mev_historical.py \
    tests/test_bundle_assets.py tests/test_wheel_contents.py \
    tests/test_packaged_install.py tests/test_dt_engine_entry.py \
    tests/test_catalog_install_aware.py
=> 80 passed, 6 skipped in 209.90s (Phase 10 core + packaged-wheel/install verification)
$ python -m pytest -q --ignore=tests/test_phase6_live_llm_mev.py --ignore=tests/test_phase7_live_llm_congestion.py --ignore=tests/test_phase8_live_llm_inclusion.py --ignore=tests/test_phase9_live_llm_adversarial.py --ignore=tests/test_phase10_live_mev_historical.py
=> 703 passed, 2 skipped in 266.65s (full deterministic regression; no new failures vs post-Phase-9 baseline; live-gated suites excluded)
```

Bundle sync:

```
$ python scripts/sync_app_bundle.py --check
missing: 0
extra:   0
different: 0
```

## Known remaining risks and explicit deferrals

1. **Live licensed-archive integration** — deferred-with-evidence (Wave 0). Downstream operators own license compliance for any source they wire in.
2. **Wheel-build cleanliness is now enforced in test support.** `tests/packaging_support.py` pre-cleans `build/` and `src/dt_builder_research.egg-info/` before `pip wheel .`, which resolves the stale-build failure mode observed during Phase 10 review. Packaged-wheel/install verification now passes in the Phase 10 core verification slice.
3. **Two Minor tech-debt follow-ups carried over from Phase 9** — non-blocking for Phase 10:
   - subset-invariant test asserting `capability_skills.parameter_bounds` keys have bounds inside canonical `parameter_registry.typical_range`;
   - congestion- and inclusion-themed negative-selection tests for `capability-adversarial-injection`; document the "priority ≤ 6 for experiment-specific capability seeds" convention in `paper_experiments/docs/experiment_template.md`.
