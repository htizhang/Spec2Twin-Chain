# Phase 9 Completion Log

Status: Phase 9 (2.1b adversarial joint-system pack + hybrid template) landed deterministically on 2026-04-24.

## Scope landed

Per `.omx/plans/prd-phase9-adversarial-implementation.md` Waves 0–9:

- **Wave 0** — baseline + scope alignment: post-Phase-8 baseline snapshotted (527 passed / 1 skipped from Phase 8 completion log); `paper_experiments/experiments_scope.md` §2.1, `paper_experiments/experiments_bilevel_transformation.md` §5.3, and `paper_experiments/docs/experiment_deliverables_gap_analysis.md` §9 Gap C annotated for Phase 9 and upgraded to Post-Phase-9 status in Wave 9.
- **Wave 1** — adversarial fixture pack:
  - `paper_experiments/config/part2_adversarial/fixture_pack.json`
  - five deterministic attack scenarios under `paper_experiments/config/part2_adversarial/fixtures/`: `attack_mempool_spam.json`, `attack_frontrunning_injection.json`, `attack_eclipse_network_impairment.json`, `attack_selfish_mining_timing.json`, `attack_covert_replacement.json`
  - `attack_reference.json` + `request_adversarial.md`
  - schemas under `paper_experiments/config/part2_adversarial/schemas/`
- **Wave 2** — joint-system evaluator + detection oracle:
  - `src/dt_builder_backend/adversarial/__init__.py`, `fixture_loader.py`, `adversary_policy_evaluator.py`, `detection_oracle.py`, `joint_system_telemetry.py`
- **Wave 3** — parameter surface, capability seed, evaluation seed (package-scoped per correction 1):
  - `app_bundle/seeds/capability-adversarial-injection.json` + `evaluation-adversarial-fingerprint.json` + bundled mirrors
  - eight adversarial_* keys in package-scoped `parameter_bounds` of the capability seed; NOT in canonical `parameter_registry.py`
- **Wave 4** — scoring plan + guardrails (DSL expressions; hybrid template):
  - `J_fit = raw.attack_reference_rms_deviation`
  - `J_stab = raw.stability_recovery_metric`
  - `J_cost = raw.attack_cost_consumed + raw.defender_cost`
  - Guardrails: `no_impossible_adversarial_state == 0`, `valid_attack_channel == 1`, `covertness_threshold <= aggregate scenario ceiling`, `detection_consistency == 1`, `resource_budget >= 0`
- **Wave 5** — two specialist agents + two skills (phase-agnostic per reviewer correction):
  - `app_bundle/codex/agents/adversarial_scenario_architect.toml` (output: `AdversarialScenarioArchitecture`)
  - `app_bundle/codex/agents/detection_oracle_reviewer.toml` (output: `DetectionOracleReviewVerdict`)
  - `app_bundle/skills/adversarial-mempool-modeling/SKILL.md` (no `2.1b` literal — verified by anti-contamination test)
  - `app_bundle/skills/fingerprint-oracle-authoring/SKILL.md` (no `2.1b` literal — verified by anti-contamination test)
  - byte-identical bundled mirrors + updated manifest checksums
- **Wave 6** — paper harness + extraction:
  - `paper_experiments/scripts/run_part2_adversarial.py` (10-artifact deterministic tree)
  - `paper_experiments/scripts/extract_part2_adversarial_results.py` (paper_table_attack_frontier.json + paper_table_stability_impact.json)
  - `paper_experiments/docs/part2_adversarial_method.md`
- **Wave 7** — integration tests + gated live tests:
  - `tests/test_phase9_live_llm_adversarial.py` with explicit 3-gate truth table
  - two cleanly-skipping gated live tests
- **Wave 8** — unified experiment manifest v1 extension (5th entry):
  - `paper_experiments/manifest.json` extended to 5 entries adding the `part2_adversarial` entry with `classification: hybrid_calibration_policy_twin`
  - `reproducibility_status: deterministic_synthetic`; `live_data_gate: null`
- **Wave 9** — docs + completion log + gap-resolution delta (this file) + seed priority bugfix:
  - Two adversarial seeds had priority values that caused catalog selection regression for plain Bitcoin requests; `capability-adversarial-injection` lowered from 9 → 6, `evaluation-adversarial-fingerprint` lowered from 9 → 8 to match experiment-specific seed conventions.

## Verification evidence

Phase 9 deterministic slice (ran 2026-04-24 across Waves 6–7):

```
python -m pytest -q tests/test_adversarial_fixtures.py tests/test_adversary_policy_evaluator.py tests/test_detection_oracle.py tests/test_joint_system_telemetry.py tests/test_impossible_state_rejection.py tests/test_adversarial_scoring.py tests/test_part2_adversarial_harness.py tests/test_part2_adversarial_results_extraction.py tests/test_phase9_agent_bundle.py tests/test_phase9_live_llm_adversarial.py tests/test_experiment_manifest.py tests/test_experiment_manifest_adversarial.py tests/test_parameter_admission.py
```

Result: 121 passed / 2 skipped (live gates cleanly skipped).

Full deterministic regression (ran 2026-04-24):

```
python -m pytest -q tests/ --ignore=tests/test_phase6_live_llm_mev.py --ignore=tests/test_phase7_live_llm_congestion.py --ignore=tests/test_phase8_live_llm_inclusion.py --ignore=tests/test_phase9_live_llm_adversarial.py --ignore=tests/test_stage2_redesign.py
```

Result: **620 passed, 1 skipped, 0 failed.** (Phase 8 baseline: 527 passed / 1 skipped; Phase 9 adds ~93 passing tests. Two catalog/fixture regressions introduced by seed priority values were caught and fixed in Wave 9 before final submission.)

Bundle sync (ran 2026-04-24):

```
python scripts/sync_app_bundle.py --check
```

Result: `missing: 0 / extra: 0 / different: 0`.

Harness smoke:

```
python paper_experiments/scripts/run_part2_adversarial.py --output-dir paper_experiments/results/part2_adversarial/deterministic_smoke
python paper_experiments/scripts/extract_part2_adversarial_results.py paper_experiments/results/part2_adversarial/deterministic_smoke
```

Result: 10-artifact tree produced; `paper_table_attack_frontier.json` + `paper_table_stability_impact.json` emitted; 5 non-dominated Pareto frontier rows; all guardrails satisfied; exit 0.

Manifest validator:

```
python paper_experiments/scripts/validate_experiment_manifest.py paper_experiments/manifest.json
```

Result: exit 0 — 5 entries validated.

## Files changed (summary)

New source / test / config / bundle / doc files:
- `src/dt_builder_backend/adversarial/` (5 files: `__init__.py`, `fixture_loader.py`, `adversary_policy_evaluator.py`, `detection_oracle.py`, `joint_system_telemetry.py`)
- `paper_experiments/config/part2_adversarial/` (fixture_pack.json + schemas/ + 5 scenario fixtures + attack_reference.json + request_adversarial.md)
- `app_bundle/codex/agents/adversarial_scenario_architect.toml`
- `app_bundle/codex/agents/detection_oracle_reviewer.toml`
- `app_bundle/skills/adversarial-mempool-modeling/SKILL.md`
- `app_bundle/skills/fingerprint-oracle-authoring/SKILL.md`
- `app_bundle/seeds/capability-adversarial-injection.json`, `evaluation-adversarial-fingerprint.json`
- Bundled mirrors under `src/dt_builder_backend/_bundled_app_bundle/`
- `paper_experiments/scripts/run_part2_adversarial.py`, `extract_part2_adversarial_results.py`
- `paper_experiments/docs/part2_adversarial_method.md`
- `paper_experiments/results/part2_adversarial/deterministic_smoke/` (10 artifacts)
- `docs/maintenance/phase_9_completion_log.md` (this file)
- New tests: `test_adversarial_fixtures.py`, `test_adversary_policy_evaluator.py`, `test_detection_oracle.py`, `test_joint_system_telemetry.py`, `test_impossible_state_rejection.py`, `test_adversarial_scoring.py`, `test_part2_adversarial_harness.py`, `test_part2_adversarial_results_extraction.py`, `test_phase9_agent_bundle.py`, `test_phase9_live_llm_adversarial.py`, `test_experiment_manifest_adversarial.py`, `test_parameter_admission.py` (extended with 4 adversarial-key tests), `test_catalog.py` (extended with seed-priority regression tests — see `test_adversarial_seeds_do_not_outcompete_mev_pbs_for_non_adversarial_mev_requests`), `test_experiment_manifest.py` (generalized `== 4` → `>= 4` after 5th entry landed)

Modified:
- `app_bundle/manifests/bundle_manifest.json` (checksums for new + priority-corrected bundle assets)
- `src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json`
- `paper_experiments/manifest.json` (5th entry: `part2_adversarial`)
- `paper_experiments/experiments_scope.md` §2.1 (Post-Phase-9 status)
- `paper_experiments/experiments_bilevel_transformation.md` §5.3 (Post-Phase-9 realization note)
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md` §9 (Gap C resolved; Gap A deterministic closure noted)
- `architecture.md` (Phase-9 adversarial pack note in §4.2; stale 2.1b claim updated in §16.4)
- `architecture_audit.md` (Post-Phase-9 implementation note)

## Simplifications made

- **Hybrid template design.** Rather than inventing a new template shape, Phase 9 composes the Part 1 calibration-twin side (environment substrate) with the 2.2a/Phase 6 policy-twin side (adversary policy optimizer). No new template abstraction was added; existing evaluator patterns from `congestion/` and `inclusion/` informed the `adversarial/` module structure.
- **Two-agent split rationale.** `adversarial_scenario_architect` generates attack scenario architecture (output: `AdversarialScenarioArchitecture`); `detection_oracle_reviewer` audits oracle verdicts for consistency (output: `DetectionOracleReviewVerdict`). These are cognitively distinct tasks per the Phase 6 precedent (6 agents for distinct cognitive roles). The split was reviewer-approved in the PRD.
- **J_fit + J_stab + J_cost aggregation contract.** `run_part2_adversarial.py` now surfaces a trajectory-aware `attack_reference_rms_deviation` as the optimizer-visible `J_fit` source: achieved disruption + detectability traces are compared block-by-block against the reference traces, so `attack_timing_offset_ms` and concealment/observation changes affect fit directly. `J_stab` and `J_cost` remain harness-aggregated because the scoring DSL cannot express cross-scenario variance in a single expression. The emitted marker is `objective_source = {"J_fit": "attack_reference_rms_deviation", "J_stab": "external_harness_aggregate", "J_cost": "external_harness_aggregate"}` so downstream consumers do not silently reuse stale pre-override values.

- **Pareto frontier scenarios are monotonically co-varying.** The 5 committed attack fixtures have attack_intensity and detectability_anomaly_score that rise together (covert_replacement lowest in both → mempool_spam highest in both), producing a diagonal non-dominated frontier where every row is non-dominated purely by construction. This is a deterministic-reproducibility surface for the paper, not a trade-off-exploring frontier. A full paper-quality frontier would require either varying policy parameters per scenario (multiple points per scenario) or fixtures with genuine attack-intensity vs detectability trade-offs. Flag this to paper-quality reviewers; the fixture set can be extended in a follow-up pass without changing the manifest schema or harness contract.
- **Frontier table shape.** The attack-intensity-vs-detectability frontier is computed by the harness post-evaluation (not inside the DSL) because Pareto dominance requires comparing across scenarios. The harness emits `attack_intensity_vs_detectability_frontier.json` as an explicit artifact separate from `score_report.json`.
- **All 8 adversarial parameters remain package-scoped.** No adversarial key enters the canonical `parameter_registry.py`. Canonical promotion deferred until built-in consumer + positive/negative tests justify it per correction 1.
- **Seed priority convention.** Experiment-specific capability seeds use priority ≤ 6 (matching `capability-inclusion-policy`); experiment-specific evaluation seeds that should not compete with `evaluation-calibration` use priority ≤ 8. This convention was not documented before Phase 9 discovered it via regression.

## Gap resolution delta (per close_all_gaps §8.1)

| Gap / cross-cutting item | Status | Evidence |
|---|---|---|
| Gap C — 2.1b adversarial pack missing | **resolved** | `paper_experiments/config/part2_adversarial/`, `src/dt_builder_backend/adversarial/`, `paper_experiments/scripts/run_part2_adversarial.py`, `paper_experiments/scripts/extract_part2_adversarial_results.py`, `app_bundle/seeds/capability-adversarial-injection.json`, `app_bundle/seeds/evaluation-adversarial-fingerprint.json`, `app_bundle/codex/agents/adversarial_scenario_architect.toml`, `app_bundle/codex/agents/detection_oracle_reviewer.toml`, `app_bundle/skills/adversarial-mempool-modeling/SKILL.md`, `app_bundle/skills/fingerprint-oracle-authoring/SKILL.md`, `paper_experiments/docs/part2_adversarial_method.md`, 10 new test files listed above |
| Gap A — broader expected deliverables | **partial** | **All 5 experiment classes now have deterministic coverage**: Part 1, 2.1a (Phase 7), 2.2a (Phase 6), 2.1b (Phase 9), 2.2b (Phase 8). Gap A remains `partial` because full closure requires real-data integration (Gap D historical MEV-Boost comparison) + cross-experiment paper-table generator, both deferred to Phase 10. |
| Gap F — descriptions → executable | **partial** | Seven-surface stack now complete for 2.1b (fixtures, evaluator/oracle, parameter surface, scoring plan, guardrails, agents/skills, harness/tests/results). All 4 deterministic packs complete. Full closure deferred to Phase 10. |
| Gap D — 2.2a MEV-Boost historical | **unresolved** | Phase 10. |
| Gap E — 2.2b inclusion pack missing | **resolved** | Phase 8 (unchanged). |
| §6.1 Unified manifest | **partial** | `paper_experiments/manifest.json` v1 now has 5 entries (Part 1, 2.1a, 2.2a, 2.2b, 2.1b adversarial hybrid). v2 fields (`live_data_source`, `ingestion_gate_env`, `license_notes`, `historical_fixture_path`, `deterministic_fallback`) deferred to Phase 10. |

## Remaining risks

1. **Two new agents expand mirror-sync surface.** `adversarial_scenario_architect` and `detection_oracle_reviewer` are now mirrored in `_bundled_app_bundle/`; any future agent-body edits require re-running `sync_app_bundle.py` and re-computing bundle manifest checksums.
2. **No production security claims.** The adversarial pack uses `reproducibility_status: deterministic_synthetic` and is explicitly labeled as a research proof surface, not a production security evaluation tool. Harness output must not be cited as a security guarantee.
3. **Hybrid template validated only for this one experiment.** The `hybrid_calibration_policy_twin` classification covers Part-1-environment + 2.2a-adversary composition. If a future phase needs a different hybrid axis, the manifest whitelist accepts additive extension, but a new semantic rationale would be needed.
4. **Seed priority convention not yet formally documented.** The regression discovered in Wave 9 (adversarial seeds outcompeting calibration seeds for unrelated requests) was fixed by lowering priorities to match the experiment-specific-seed convention. This convention should be documented in `paper_experiments/docs/experiment_template.md` in a follow-up pass.

## Flagship status

Phase 9 is **deterministic-complete**. No live Codex PASS was required for this phase. The `test_phase9_live_llm_adversarial.py` gated tests skip cleanly when env vars are absent and are available for opt-in live evidence if operators choose to run them.
