# Phase 7 Completion Log

Status: deterministic 2.1a congestion/scaling executable slice landed.

## Scope landed

- Congestion fixture pack:
  - `paper_experiments/config/part2_congestion/fixture_pack.json`
  - three synthetic scenarios under `paper_experiments/config/part2_congestion/fixtures/`
  - schema snapshots under `paper_experiments/config/part2_congestion/schemas/`
  - `congestion_reference.json` and `request_congestion.md`
- Backend congestion evaluator/oracle:
  - `src/dt_builder_backend/congestion/schema.py`
  - `src/dt_builder_backend/congestion/load_profile.py`
  - `src/dt_builder_backend/congestion/breakdown_evaluator.py`
  - `src/dt_builder_backend/congestion/congestion_telemetry.py`
- Optimizer-visible parameter surface:
  - `congestion_traffic_rate_multiplier`
  - `congestion_queue_threshold`
  - `congestion_backpressure_coeff`
  - `congestion_elasticity_exponent`
  - `congestion_latency_sensitivity`
- Paper harness:
  - `paper_experiments/scripts/run_part2_congestion.py`
  - `paper_experiments/scripts/extract_part2_congestion_results.py`
  - deterministic smoke artifacts under `paper_experiments/results/part2_congestion/deterministic_smoke/`
- Bundle assets:
  - `app_bundle/codex/agents/congestion_regime_architect.toml`
  - `app_bundle/skills/congestion-regime-modeling/SKILL.md`
  - `app_bundle/seeds/capability-congestion.json`
  - `app_bundle/seeds/evaluation-congestion-breakdown.json`
  - mirrored copies under `src/dt_builder_backend/_bundled_app_bundle/`
- Documentation:
  - `paper_experiments/docs/part2_congestion_method.md`
  - updates to `paper_experiments/docs/experiment_deliverables_gap_analysis.md`
  - updates to `paper_experiments/experiments_scope.md`
  - updates to `paper_experiments/experiments_bilevel_transformation.md`

## Verification evidence

Red/green TDD evidence:

- Initial Phase 7 tests failed before implementation with missing
  `dt_builder_backend.congestion`, missing run/extract scripts, and missing
  bundle assets.
- After implementation, the Phase 7 deterministic slice passed:

```powershell
python -m pytest -q tests/test_parameter_admission.py tests/test_congestion_fixtures.py tests/test_congestion_evaluator.py tests/test_part2_congestion_harness.py tests/test_part2_congestion_results_extraction.py tests/test_phase7_congestion_bundle.py tests/test_phase7_live_llm_congestion.py
```

Result:

```text
29 passed, 1 skipped
```

Full deterministic regression evidence:

```powershell
python -m pytest -q
```

Result:

```text
467 passed, 7 skipped
```

Harness evidence:

```powershell
python paper_experiments/scripts/run_part2_congestion.py --output-dir paper_experiments/results/part2_congestion/deterministic_smoke
python paper_experiments/scripts/extract_part2_congestion_results.py paper_experiments/results/part2_congestion/deterministic_smoke
```

Observed summary:

- `experiment_id`: `2.1a_congestion_scaling`
- `scenario_count`: 3
- `J_fit`: 0.0
- `constraints_satisfied`: true
- `guardrails_satisfied`: true
- `breakdown_threshold_tps`: 76.0

Bundle evidence:

```powershell
python scripts/sync_app_bundle.py --check
python -m pytest -q tests/test_phase7_congestion_bundle.py
```

Result:

```text
6 passed
```

Verifier correction evidence:

- Reusable agent/skill/seed assets were scanned for rollout labels and paper
  section labels; only intentionally experiment-specific docs/harness metadata
  retain them.
- Canonical congestion parameters now have explicit evaluator-consumer mapping
  through `congestion_parameters_from_config()` plus valid/invalid bound tests.
- The evaluator, harness, extractor, and result artifacts now expose
  `breakdown_threshold_tps` and per-scenario threshold rows.
- `congestion_reference.json` is now loaded on the executable path and covered
  by a regression test that proves external references override fixture-local
  fallback curves.

Post-implementation live-Codex coverage addendum:

- `tests/test_phase7_live_llm_congestion.py` now includes real Codex
  worker-runtime tests for congestion-regime architecture authoring and
  congestion parameter-surface admission. The tests are gated by:
  - `DT_ENGINE_RUN_REAL_LLM_TESTS=1`
  - `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`
  - `DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS=1`
- The same file keeps non-live gate-documentation and 2^3 truth-table coverage
  so default deterministic runs still prove that live calls are opt-in.
- Live verification command:
  - `DT_ENGINE_RUN_REAL_LLM_TESTS=1`
  - `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`
  - `DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS=1`
  - `pytest -q -ra tests/test_phase7_live_llm_congestion.py`
- observed result: `11 passed in 27.62s`

## Gap-resolution delta

- Gap B in `paper_experiments/docs/experiment_deliverables_gap_analysis.md` is
  resolved for deterministic executable coverage.
- Gap A is partially advanced: one more missing paper-experiment pack now has a
  committed executable stack, but 2.1b, 2.2b, unified manifest, and 2.2a
  historical comparison remain open.
- Gap F is closed for deterministic 2.1a because the seven surfaces now exist:
  architecture contract, optimizer-visible parameters, scoring plan, guardrails,
  evaluator/oracle, fixtures/data, and reproducible artifacts.

## Remaining risks / deferrals

- Historical gas-spike or live mainnet trace ingestion is not implemented.
- No adversarial congestion scenarios are included; those are reserved for the
  adversarial pack.
- The unified experiment manifest is deferred to the later manifest extraction
  phase.
- The reusable congestion skill/agent/seed surfaces deliberately avoid hardcoded
  phase or paper-section labels; paper-specific labels live only in the
  paper-experiment docs and harness metadata.
