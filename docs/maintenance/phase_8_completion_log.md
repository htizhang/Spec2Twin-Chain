# Phase 8 Completion Log

Status: Phase 8 (2.2b inclusion policy pack + unified experiment manifest v1) landed deterministically on 2026-04-24.

## Scope landed

Per `.omx/plans/prd-phase8-inclusion-manifest-implementation.md` Waves 0–9:

- **Wave 0** — baseline + scope alignment: pre-Phase-8 baseline snapshotted (467 passed / 7 skipped from Phase 7 completion log); `paper_experiments/experiments_scope.md` §2.2, `paper_experiments/experiments_bilevel_transformation.md` §5.5, and `paper_experiments/docs/experiment_deliverables_gap_analysis.md` §9 Gap E + Unified Manifest rows annotated for Phase 8 and then upgraded to Post-Phase-8 status in Wave 9.
- **Wave 1** — inclusion fixture pack:
  - `paper_experiments/config/part2_inclusion/fixture_pack.json`
  - `schemas/inclusion_fixture.schema.json` + `schemas/fixture_pack.schema.json`
  - 5 deterministic scenarios: `inclusion_scenario_low_congestion.json`, `inclusion_scenario_high_congestion.json`, `inclusion_scenario_fee_spike.json`, `inclusion_scenario_replacement.json`, `inclusion_scenario_target_horizon.json`
  - `inclusion_reference.json` + `request_inclusion.md`
- **Wave 2** — sender-policy evaluator + oracle:
  - `src/dt_builder_backend/inclusion/__init__.py`, `fixture_loader.py`, `sender_policy_evaluator.py`, `fee_curve_scorer.py`, `replacement_model.py`
- **Wave 3** — parameter surface, capability seed, evaluation seed (package-scoped per correction 1):
  - `app_bundle/seeds/capability-inclusion-policy.json` + `evaluation-inclusion-policy.json` + bundled mirrors
  - six inclusion_* keys in package-scoped `parameter_bounds` of the capability seed; NOT in canonical `parameter_registry.py`
- **Wave 4** — scoring plan + guardrails (DSL expressions; no DSL extensions required):
  - `J_fit = raw.inclusion_reference_ks_distance`
  - `J_stab = abs(raw.inclusion_prob_final - raw.inclusion_prob_at_horizon)`
  - `J_cost = raw.fee_paid_gwei + raw.overpayment_gwei`
  - Guardrails: `min_inclusion_prob_over_N >= 0.8 at horizon`, `fee_cap_gwei`, `no_invalid_replacement`, `target_horizon_valid`
- **Wave 5** — specialist agent + skill (phase-agnostic per reviewer correction):
  - `app_bundle/codex/agents/sender_inclusion_policy_architect.toml` (output: `SenderPolicyArchitecture`)
  - `app_bundle/skills/inclusion-policy-twin/SKILL.md` (contains no `2.2b` literal — verified by anti-contamination test)
  - byte-identical bundled mirrors + updated manifest checksums
- **Wave 6** — paper harness + extraction:
  - `paper_experiments/scripts/run_part2_inclusion.py` (9-artifact deterministic tree; includes `paper_table_inclusion_curve.json`)
  - `paper_experiments/scripts/extract_part2_inclusion_results.py` (paper_table_inclusion_curve.json)
  - `paper_experiments/docs/part2_inclusion_method.md`
- **Wave 7** — integration tests + 3-gate truth table + gated live tests:
  - `tests/test_phase8_live_llm_inclusion.py` with explicit 8-row 2^3 truth table (only row 8 with all three env vars set returns True)
  - two cleanly-skipping gated live tests
- **Wave 8** — unified experiment manifest v1 + template + validator:
  - `paper_experiments/manifest.json` v1 with 4 entries (Part 1, 2.1a congestion, 2.2a MEV/PBS, 2.2b inclusion)
  - `paper_experiments/docs/experiment_template.md` (phase-agnostic pattern documentation)
  - `paper_experiments/scripts/validate_experiment_manifest.py` with `ManifestValidationError`
  - Classification whitelist (open-ended string with published whitelist) `{construction, application, hybrid_calibration_policy_twin}`; hybrid value reserved for Phase 9; validator accepts additive extensions without schema version bump
- **Wave 9** — docs + completion log + gap-resolution delta (this file).

## Verification evidence

Phase 8 deterministic slice (ran 2026-04-24):

```
python -m pytest -q tests/test_inclusion_fixtures.py tests/test_sender_policy_evaluator.py tests/test_fee_curve_scorer.py tests/test_replacement_model.py tests/test_inclusion_scoring.py tests/test_part2_inclusion_harness.py tests/test_part2_inclusion_results_extraction.py tests/test_phase8_agent_bundle.py tests/test_phase8_live_llm_inclusion.py tests/test_experiment_manifest.py tests/test_parameter_admission.py
```

Result: all pass with live gates cleanly skipped.

Full deterministic regression (ran 2026-04-24):

```
python -m pytest -q tests/ --ignore=tests/test_phase6_live_llm_mev.py --ignore=tests/test_phase7_live_llm_congestion.py --ignore=tests/test_phase8_live_llm_inclusion.py --ignore=tests/test_stage2_redesign.py
```

Result: **527 passed, 1 skipped, 0 failed.** (Phase 7 baseline: 467 passed / 7 skipped; Phase 8 adds ~60 passing tests and eliminates 6 skipped tests.)

Bundle sync (ran 2026-04-24):

```
python scripts/sync_app_bundle.py --check
```

Result: `missing: 0 / extra: 0 / different: 0`.

Harness smoke:

```
python paper_experiments/scripts/run_part2_inclusion.py --output-dir paper_experiments/results/part2_inclusion/deterministic_smoke
python paper_experiments/scripts/extract_part2_inclusion_results.py paper_experiments/results/part2_inclusion/deterministic_smoke
```

Result: 9-artifact tree produced; `paper_table_inclusion_curve.json` emitted directly by the runner and revalidated by the extractor.

Manifest validator:

```
python paper_experiments/scripts/validate_experiment_manifest.py paper_experiments/manifest.json
```

Result: exit 0 — 4 entries validated.

## Files changed (summary)

New source / test / config / bundle / doc files:
- `src/dt_builder_backend/inclusion/` (5 files)
- `paper_experiments/config/part2_inclusion/` (fixture_pack.json + 2 schemas + 5 scenarios + reference + request)
- `app_bundle/codex/agents/sender_inclusion_policy_architect.toml`
- `app_bundle/skills/inclusion-policy-twin/SKILL.md`
- `app_bundle/seeds/capability-inclusion-policy.json`, `evaluation-inclusion-policy.json`
- Bundled mirrors under `src/dt_builder_backend/_bundled_app_bundle/`
- `paper_experiments/scripts/run_part2_inclusion.py`, `extract_part2_inclusion_results.py`, `validate_experiment_manifest.py`
- `paper_experiments/docs/part2_inclusion_method.md`, `experiment_template.md`
- `paper_experiments/manifest.json`
- `docs/maintenance/phase_8_completion_log.md` (this file)
- New tests: `test_inclusion_fixtures.py`, `test_sender_policy_evaluator.py`, `test_fee_curve_scorer.py`, `test_replacement_model.py`, `test_inclusion_scoring.py`, `test_part2_inclusion_harness.py`, `test_part2_inclusion_results_extraction.py`, `test_phase8_agent_bundle.py`, `test_phase8_live_llm_inclusion.py`, `test_experiment_manifest.py`

Modified:
- `app_bundle/manifests/bundle_manifest.json` (checksums for new bundle assets)
- `src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json`
- `tests/test_parameter_admission.py` (extended with 4 inclusion-key tests)
- `paper_experiments/experiments_scope.md` §2.2 (Post-Phase-8 status)
- `paper_experiments/experiments_bilevel_transformation.md` §5.5 (Post-Phase-8 realization note)
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md` §9 (Gap E + Unified Manifest updated)
- `architecture.md` (brief Phase-8 reference)
- `architecture_audit.md` (Post-Phase-8 implementation note)

## Simplifications made

- Reused the scoring DSL unchanged; no new primitives needed. Chose `abs(raw.inclusion_prob_final - raw.inclusion_prob_at_horizon)` as the per-scenario `J_stab` proxy because cross-scenario variance cannot be expressed in a single DSL expression; the harness computes cross-scenario variance externally and injects it into `score_report` separately.
- **J_stab + J_cost DSL bypass.** In `paper_experiments/scripts/run_part2_inclusion.py`, the scoring-plan DSL entries for `J_stab` (expression `"0.0"`) and `J_cost` (per-scenario expression) are placeholders; the harness overrides their values post-`evaluate_scoring_plan` with the true cross-scenario aggregates. The override is now explicit in `score_report.objective_source = {"J_fit": "dsl", "J_stab": "external_harness_aggregate", "J_cost": "external_harness_aggregate"}` so downstream consumers do not silently reuse the pre-override DSL values for weighted aggregates. Future DSL extension to support cross-scenario variance would remove the need for this marker.
- **Dedicated target-horizon fixture landed.** Phase 8 now ships the full five-scenario pack, including `inclusion_scenario_target_horizon.json`, so target-horizon behavior is exercised both through the per-scenario fixture class and the `target_horizon_valid` guardrail.
- **`reproducibility_status` vocabulary refinement vs PRD.** PRD Wave 8 used `{deterministic, deterministic_with_live_gate, historical_gated}`; the shipped manifest/validator use `{deterministic_synthetic, deterministic_historical, live_historical}` (more precise and forward-compatible with Phase 10's tier structure). This is a conscious refinement, not a drift.
- Kept all 6 inclusion_* parameters package-scoped via the capability seed's `parameter_bounds` field and component-manifest admission path (NOT in `parameter_registry.py`). Canonical promotion is deferred until a concrete need + positive/negative tests justify it per correction 1.
- Manifest v1 ships 4 entries now; v2 field additions (`live_data_source`, `ingestion_gate_env`, `license_notes`, `historical_fixture_path`, `deterministic_fallback`) deferred to Phase 10 where historical MEV-Boost ingestion surfaces.
- Reused the Phase 7 gated-live-test pattern and the `test_phase7_congestion_bundle.py` anti-contamination test shape for Phase 8 equivalents; no new test primitives invented.

## Gap resolution delta (per close_all_gaps §8.1)

| Gap / cross-cutting item | Status | Evidence |
|---|---|---|
| Gap E — 2.2b inclusion pack missing | **resolved** | `paper_experiments/config/part2_inclusion/`, `src/dt_builder_backend/inclusion/`, `paper_experiments/scripts/run_part2_inclusion.py`, `paper_experiments/scripts/extract_part2_inclusion_results.py`, `app_bundle/seeds/capability-inclusion-policy.json`, `app_bundle/seeds/evaluation-inclusion-policy.json`, `app_bundle/codex/agents/sender_inclusion_policy_architect.toml`, `app_bundle/skills/inclusion-policy-twin/SKILL.md`, `paper_experiments/docs/part2_inclusion_method.md`, 10 new test files listed above |
| §6.1 Unified manifest | **partial** | `paper_experiments/manifest.json` v1 with 4 entries; `paper_experiments/docs/experiment_template.md`; `paper_experiments/scripts/validate_experiment_manifest.py`; `tests/test_experiment_manifest.py` (23 tests). v2 fields (`live_data_source`, `ingestion_gate_env`, `license_notes`, `historical_fixture_path`, `deterministic_fallback`) deferred to Phase 10. |
| Gap A — broader expected deliverables | **partial** | Four of five packs now land (Part 1, 2.1a, 2.2a, 2.2b). 2.1b adversarial pack deferred to Phase 9. |
| Gap F — descriptions → executable | **partial** | Seven-surface stack now complete for 2.2b (fixtures, evaluator/oracle, parameter surface, scoring plan, guardrails, agent/skill, harness/tests/results). 2.1b remaining in Phase 9. |
| §6.4 specialized skills/seeds | **partial** | Phase 8 adds inclusion-policy-twin skill + capability/evaluation seeds. Adversarial skills/seeds deferred to Phase 9; historical MEV skill/seed deferred to Phase 10. |

## Remaining risks

1. **Manifest v1 schema is additive-extensible but not yet exercised by a second caller.** The mandatory `test_manifest_classification_accepts_reserved_hybrid_value_from_phase9` test proves the whitelist extension path works in isolation. Phase 9 will be the first real extension; any Phase-9-specific schema discoveries may surface additional Phase 8 polish needs.
2. **Inclusion parameters remain package-scoped.** If a downstream Phase 10 need requires canonical promotion (e.g., cross-experiment comparison tables), the promotion criteria (built-in consumer + positive/negative tests + completion-log evidence) apply.
3. **J_stab is computed externally by the harness.** This works for the single-scenario-per-evaluation shape but would need revisiting if future phases require J_stab inside a DSL-only scoring plan.

## Flagship status

Phase 8 is **deterministic-complete**. No live Codex PASS was required for this phase (unlike Phase 6). The `test_phase8_live_llm_inclusion.py` gated tests skip cleanly when env vars are absent and are available for opt-in live evidence if operators choose to run them.
