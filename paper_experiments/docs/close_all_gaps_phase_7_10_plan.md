# Close-All-Gaps Implementation Plan: Phases 7-10

**Date:** 2026-04-24
**Status:** Historical RALPLAN-DR implementation plan; not current runtime-simplification authority.
**Primary basis:** `paper_experiments/docs/experiment_deliverables_gap_analysis.md` plus `architecture.md`, `architecture_audit.md`, `METHODOLOGY.md`, and `paper_experiments/experiments_bilevel_transformation.md`.

> **Currentness note (2026-05-05):** Use this document as historical planning context for Phases 7-10. For current runtime behavior, prefer code/tests and `architecture.md` as implementation commentary; for current runtime-simplification execution, prefer `.omx/plans/prd-clean-runtime-simplification.md` and `.omx/plans/test-spec-clean-runtime-simplification.md`.

## 0. Agreement verdict

I mostly agree with the proposed Phase 7-10 plan and with **Option A** as the preferred order:

1. Phase 7: 2.1a congestion / scaling pack
2. Phase 8: 2.2b inclusion policy pack + manifest/template extraction
3. Phase 9: 2.1b adversarial joint-system pack
4. Phase 10: 2.2a historical MEV-Boost comparison upgrade + cross-experiment paper generator

The ordering matches the updated gap document:

- It lands one more executable missing pack before template extraction.
- It keeps deterministic fixture-backed execution ahead of historical/live data.
- It isolates the external-data MEV-Boost upgrade until the final phase.
- It treats every missing experiment as a full seven-surface executable stack, not just a prompt/skill addition.

I would adopt the plan with four corrections:

1. **Registry promotion must be stricter than the draft wording.** New parameters should start package-scoped/custom-admitted unless there is an implemented built-in consumer, capability metadata, and positive/negative tests. Canonical registry promotion should follow the Phase 6 promotion rule.
2. **Acceptance should not depend on brittle absolute pytest counts.** Use `baseline pass count + no new failures + named required test slices` instead of exact `>= 430` style gates, because the working tree test count changes frequently.
3. **Rollback flags should be experiment-runner scoped unless a public CLI integration exists.** Avoid adding global CLI flags such as `--disable-congestion-evaluator` before there is a real public surface that needs them.
4. **Gap A is not fully closed until Phase 10.** Phase 9 closes the missing deterministic pack set, but Gap D and the cross-experiment generator remain open until Phase 10.

## 1. RALPLAN-DR summary

### Principles

1. **Executable surfaces over prose.** A phase is complete only when it ships fixtures/data, evaluator/oracle, scoring, guardrails, parameter surfaces, harness/results, and tests.
2. **Template extraction after repeated implementation.** Do not freeze a unified manifest before at least one more missing pack has landed. Prefer extracting manifest conventions from Part 1 + deterministic 2.2a + Phase 7 + Phase 8.
3. **Deterministic first, real-data second.** New experiment packs first land deterministic fixture-backed proof surfaces. Historical/live data remains opt-in and gated.
4. **Methodology math remains frozen.** `METHODOLOGY.md` can receive terminology narrowings, but not new mathematical scope unless explicitly reviewed.
5. **Gap lifecycle is explicit.** Every phase updates the gap-analysis staleness checklist and its own completion log with evidence paths.

### Decision drivers

1. `experiment_deliverables_gap_analysis.md` ranks one more executable pack before unified manifest extraction.
2. 2.1a has the lowest implementation distance because it is closest to the Part 1 calibration template.
3. 2.2b is the cleanest second policy-twin test of the Phase 6 / 2.2a blueprint.
4. 2.1b has the highest scenario/oracle complexity and should land after two additional packs establish conventions.
5. Historical MEV-Boost comparison introduces external-data volatility and should be isolated in a capstone phase.

### ADR

**Decision:** Execute the close-all-gaps program in four phases: 2.1a -> 2.2b -> 2.1b -> 2.2a historical upgrade.

**Accepted alternative:** Option A from the proposal, with the four corrections listed above.

**Rejected alternatives:**

- **2.2b first:** Valid, but slower first deterministic win than 2.1a.
- **2.2a historical upgrade first:** Over-prioritizes external data before the internal pack/manifest pattern is stable.
- **Parallel three-pack execution:** Fast in theory, but likely to produce divergent conventions before the template is known.

**Consequences:**

- The paper gets one new deliverable per phase.
- Manifest/template extraction becomes evidence-driven rather than speculative.
- The flagship MEV/PBS result is delayed until Phase 10, but its blast radius is isolated.

## 2. Scope closure map

| Gap / cross-cutting item | Closure point | Completion evidence |
|---|---|---|
| Gap A - expected deliverables broader than executable set | Cumulative; deterministic pack set closed in Phase 9, full close-out in Phase 10 | 2.1a, 2.1b, 2.2b packs + upgraded 2.2a + manifest |
| Gap B - 2.1a congestion missing | Phase 7 | `part2_congestion` config, evaluator, harness, tests, result table |
| Gap C - 2.1b adversarial missing | Phase 9 | `part2_adversarial` scenario library, oracle, harness, tests, frontier table |
| Gap D - 2.2a partial / no historical MEV-Boost comparison | Phase 10 | historical or replay MEV-Boost comparison artifacts, gated live pass |
| Gap E - 2.2b inclusion missing | Phase 8 | `part2_inclusion` config, sender-policy evaluator, harness, tests, fee/inclusion table |
| Gap F - descriptions are not enough | Phases 7-9 | each new pack ships the seven executable surfaces |
| Unified manifest | Phase 8 v1; Phase 10 v2 | `paper_experiments/manifest.json` validates against live tree |
| Paper-grade result tables | Each phase emits local table; Phase 10 emits all tables | `generate_paper_tables.py` outputs five deterministic tables |
| Specialized skills/seeds | Phases 7-10 | new seeds/skills mirrored into bundled app bundle and tested |
| Methodology/scope wording | Every phase | `experiments_scope.md` and transformation doc updated with post-phase notes |

## 3. Shared seven-surface stack

Every experiment pack must ship all seven surfaces:

1. **Component / policy contract** - explicit architecture artifact for the target system.
2. **Optimizer-visible parameter surface** - package-scoped first; canonical only after promotion criteria are met.
3. **Scoring plan** - concrete `J_fit`, `J_stab`, `J_cost` specializations.
4. **Guardrail logic** - pass/fail and penalty-producing constraints.
5. **Evaluator/oracle** - deterministic function from candidate + fixture to metrics.
6. **Fixtures/data** - committed synthetic fixtures; optional gated historical/live data.
7. **Reproducible artifacts** - runner, extraction script, result files, tests, completion log.

No phase is complete if it only adds a skill, prompt, seed, or documentation without the evaluator/oracle and result artifacts.

## 4. Phase 7 - 2.1a Congestion / Scaling Pack

### Goal

Land the first missing paper-grade experiment pack beyond Part 1 and deterministic 2.2a. This phase builds a congestion-regime mempool DT using the Part 1 calibration-twin template.

### Parent template

Part 1 calibration. 2.1a is still direct DT construction / regime-specific twin work, not a policy-twin application.

### Work waves

#### Wave 0 - baseline and scope alignment

- Record current deterministic baseline tests.
- Update `paper_experiments/experiments_scope.md` to describe the executable 2.1a interpretation.
- Add a post-Phase-7 note to `paper_experiments/experiments_bilevel_transformation.md` Section 5.2.
- Add a pending/resolved marker for Gap B in `experiment_deliverables_gap_analysis.md` Section 9.

#### Wave 1 - congestion fixture pack

Create `paper_experiments/config/part2_congestion/`:

- `fixture_pack.json`
- `schemas/congestion_fixture.schema.json`
- `fixtures/peak_load_*.json` with at least three deterministic scenarios:
  - peak TPS pressure
  - gas-spike / fee-competition pressure
  - throughput-collapse / queue-explosion pressure
- `congestion_reference.json`
- `request_congestion.md`

#### Wave 2 - congestion evaluator/oracle

Create `src/dt_builder_backend/congestion/`:

- `fixture_loader.py`
- `breakdown_evaluator.py`
- `congestion_telemetry.py`
- `__init__.py`

Evaluator outputs should include:

- throughput curve
- queue-depth curve
- latency-explosion curve
- breakdown threshold estimate
- wall-clock / sweep cost
- guardrail violations

#### Wave 3 - parameter surface, capability, and seeds

Initial parameter keys should be package-scoped unless built-in consumers are implemented in the evaluator/runtime:

- `congestion_traffic_rate_multiplier`
- `congestion_queue_threshold`
- `congestion_backpressure_coeff`
- `congestion_elasticity_exponent`
- `congestion_latency_sensitivity`

Add:

- `app_bundle/seeds/capability-congestion.json`
- `app_bundle/seeds/evaluation-congestion-breakdown.json`
- mirrored bundled copies
- tests proving seeds/skills sync and parameter admission behavior

Canonical registry promotion is allowed only if the evaluator consumes the key and tests cover both valid and invalid bounds.

#### Wave 4 - scoring and guardrails

Use the existing scoring DSL where possible:

- `J_fit`: RMS or area deviation from `congestion_reference.json` breakdown curve
- `J_stab`: post-threshold oscillation / divergence penalty
- `J_cost`: full breakdown-sweep wall-clock or evaluation cost

Guardrails:

- minimum throughput floor
- maximum queue depth / computational budget
- no simulation divergence
- deterministic fixture validity

#### Wave 5 - specialist agent and skill

Add:

- `app_bundle/codex/agents/congestion_regime_architect.toml`
- `app_bundle/skills/congestion-regime-modeling/SKILL.md`

The agent should emit a `CongestionRegimeArchitecture` artifact with target regime, chosen queue/bottleneck model, parameter candidates, scoring plan, and guardrail candidates.

#### Wave 6 - harness and extraction

Add:

- `paper_experiments/scripts/run_part2_congestion.py`
- `paper_experiments/scripts/extract_part2_congestion_results.py`
- `paper_experiments/docs/part2_congestion_method.md`

Harness output should mirror Phase 6 shape:

- request pack
- fixture summary
- parameter admission report
- architecture / component contract report
- evaluator summary
- score report
- completion metadata
- artifacts manifest

#### Wave 7 - tests

Add tests for:

- fixture schema validation
- deterministic evaluator output
- scoring/guardrail pass-fail cases
- harness artifact tree
- result extraction
- seed/skill/bundle sync
- optional gated live LLM test

#### Wave 8 - docs and completion log

Update:

- `architecture.md`
- `architecture_audit.md` archival notes, if useful
- `experiment_deliverables_gap_analysis.md` Section 9
- `docs/maintenance/phase_7_completion_log.md`

### Acceptance

- Required deterministic test slice passes with no failures.
- No default-regression failures in the selected CI-equivalent slice.
- `run_part2_congestion.py` produces the complete artifact tree.
- Extraction emits a paper-ready congestion breakdown table.
- Gap B is marked resolved with evidence paths.

### Non-goals

- No live mainnet gas-spike ingestion.
- No adversarial conditions.
- No broad policy-twin template extraction yet.

## 5. Phase 8 - 2.2b Inclusion Pack + Manifest v1

### Goal

Land the second policy-twin implementation and then extract a unified experiment manifest/template from repeated artifact shapes.

### Parent template

Phase 6 / 2.2a policy twin. 2.2b validates that the policy-twin blueprint generalizes from validator-side block construction to sender-side fee/inclusion policy.

### Work waves

#### Wave 0 - baseline and scope alignment

- Confirm post-Phase-7 deterministic regression baseline.
- Update `experiments_scope.md` and `experiments_bilevel_transformation.md` Section 5.5 with executable 2.2b interpretation.

#### Wave 1 - inclusion fixture pack

Create `paper_experiments/config/part2_inclusion/`:

- `fixture_pack.json`
- `schemas/inclusion_fixture.schema.json`
- `fixtures/inclusion_scenario_*.json`
- `inclusion_reference.json`
- `request_inclusion.md`

Fixtures should cover:

- low congestion baseline
- high congestion
- fee spike
- replacement/resubmission scenario
- target horizon `N` blocks

#### Wave 2 - sender-policy evaluator/oracle

Create `src/dt_builder_backend/inclusion/`:

- `fixture_loader.py`
- `sender_policy_evaluator.py`
- `fee_curve_scorer.py`
- `replacement_model.py`
- `__init__.py`

Outputs:

- inclusion probability over N blocks
- total fee paid
- overpayment metric
- invalid replacement count
- target-horizon satisfaction

#### Wave 3 - parameter surface, capability, and seeds

Package-scoped first unless built-in consumer tests justify canonical promotion:

- `inclusion_base_fee_multiplier`
- `inclusion_urgency_threshold`
- `inclusion_retry_interval_ms`
- `inclusion_replacement_bump_pct`
- `inclusion_target_horizon_blocks`
- `inclusion_fee_cap_eth`

Add:

- `app_bundle/seeds/capability-inclusion-policy.json`
- `app_bundle/seeds/evaluation-inclusion-policy.json`

#### Wave 4 - scoring and guardrails

- `J_fit`: distance between achieved and reference inclusion-probability curves
- `J_stab`: variance across congestion regimes
- `J_cost`: fee paid + overpayment + computational cost

Guardrails:

- minimum inclusion probability over N blocks
- fee cap
- no invalid replacement behavior
- target horizon valid

#### Wave 5 - specialist agent and skill

Add:

- `app_bundle/codex/agents/sender_inclusion_policy_architect.toml`
- `app_bundle/skills/inclusion-policy-twin/SKILL.md`

Artifact: `SenderPolicyArchitecture`.

#### Wave 6 - harness and extraction

Add:

- `paper_experiments/scripts/run_part2_inclusion.py`
- `paper_experiments/scripts/extract_part2_inclusion_results.py`
- `paper_experiments/docs/part2_inclusion_method.md`

#### Wave 7 - tests

Add tests for:

- fixture validation
- deterministic inclusion curve
- fee cap enforcement
- N-block guardrail pass/fail
- replacement semantics
- harness artifact tree
- result extraction
- gated live LLM test

#### Wave 8 - manifest/template extraction

Create:

- `paper_experiments/manifest.json`
- `paper_experiments/docs/experiment_template.md`
- validator script, e.g. `paper_experiments/scripts/validate_experiment_manifest.py`

Manifest entries should include:

- experiment id
- classification: construction vs application
- substrate dependency
- input/config files
- runner command
- extraction command
- expected artifacts
- objective definitions
- guardrails
- acceptance thresholds
- paper table/figure outputs
- reproducibility status
- optional live-data gates

Validate manifest entries for:

- Part 1
- deterministic 2.2a
- 2.1a
- 2.2b

#### Wave 9 - docs and completion log

Update:

- `experiment_deliverables_gap_analysis.md` Section 9
- `architecture.md`
- `docs/maintenance/phase_8_completion_log.md`

### Acceptance

- Required deterministic regression slices pass with no failures.
- Inclusion harness emits a fee-vs-inclusion result table.
- Manifest validates against all landed entries.
- Gap E and unified-manifest rows are marked resolved/partially resolved with evidence.

### Non-goals

- No live mempool ingestion.
- No adversarial-aware inclusion policy unless using synthetic Phase 8 fixtures only.
- No forced retroactive refactor of 2.2a unless required by manifest validation.

## 6. Phase 9 - 2.1b Adversarial Joint-System Pack

### Goal

Land the hardest missing deterministic pack: a mempool + adversary joint-system twin with scenario library, detection/fingerprint oracle, scoring, and frontier outputs.

### Parent template

Hybrid:

- Part 1 calibration template for the environment side.
- 2.2a/2.2b policy-twin template for the adversary-policy side.

### Work waves

#### Wave 0 - baseline and scope alignment

- Confirm post-Phase-8 deterministic baseline.
- Record the hybrid-template decision in `experiments_bilevel_transformation.md` Section 5.3.

#### Wave 1 - adversarial scenario library

Create `paper_experiments/config/part2_adversarial/`:

- `fixture_pack.json`
- `schemas/adversary_module.schema.json`
- `schemas/detection_oracle.schema.json`
- `fixtures/attack_scenario_*.json`
- `attack_reference.json`
- `request_adversarial.md`

Minimum deterministic scenarios:

- mempool spam
- frontrunning injection
- eclipse-style network impairment
- selfish-mining-adjacent timing pressure
- covert replacement / resubmission manipulation

#### Wave 2 - joint-system evaluator/oracle

Create `src/dt_builder_backend/adversarial/`:

- `fixture_loader.py`
- `adversary_policy_evaluator.py`
- `detection_oracle.py`
- `joint_system_telemetry.py`
- `__init__.py`

Outputs:

- disruption magnitude
- detectability / anomaly score
- attack cost
- defender cost
- stability impact
- invalid-state violations

#### Wave 3 - parameter surface, capability, and seeds

Package-scoped first; canonical only with consumer/tests:

- adversary intensity
- concealment strength
- attack timing
- observation rate
- disturbance amplitude
- defense threshold
- detection sensitivity
- adversary budget

Add:

- `app_bundle/seeds/capability-adversarial-injection.json`
- `app_bundle/seeds/evaluation-adversarial-fingerprint.json`

#### Wave 4 - scoring and guardrails

- `J_fit`: distance to target anomaly/disruption profile
- `J_stab`: robustness under attack
- `J_cost`: adversary budget + defender budget + compute cost

Guardrails:

- no impossible adversarial state
- valid attack channel
- optional covertness threshold
- detection consistency
- resource budget

#### Wave 5 - specialist agents and skills

Add:

- `app_bundle/codex/agents/adversarial_scenario_architect.toml`
- `app_bundle/codex/agents/detection_oracle_reviewer.toml`
- `app_bundle/skills/adversarial-mempool-modeling/SKILL.md`
- `app_bundle/skills/fingerprint-oracle-authoring/SKILL.md`

#### Wave 6 - harness and extraction

Add:

- `paper_experiments/scripts/run_part2_adversarial.py`
- `paper_experiments/scripts/extract_part2_adversarial_results.py`
- `paper_experiments/docs/part2_adversarial_method.md`

Result output:

- attack-intensity-vs-detectability frontier
- stability impact table
- guardrail violation summary

#### Wave 7 - tests

Add tests for:

- scenario schema validation
- deterministic adversary evaluator
- detection oracle pass/fail cases
- impossible-state rejection
- scoring/guardrails
- harness artifact tree
- result extraction
- manifest update
- gated live LLM test

#### Wave 8 - manifest update and template validation

Regenerate `paper_experiments/manifest.json` with adversarial entry.

Validate that the Phase 8 template supports the hybrid pattern. If not, revise the template and validator without breaking earlier entries.

#### Wave 9 - docs and completion log

Update:

- `experiment_deliverables_gap_analysis.md` Section 9
- `architecture.md`
- `architecture_audit.md` archival note, if useful
- `docs/maintenance/phase_9_completion_log.md`

### Acceptance

- Deterministic tests pass with no new failures.
- Attack-intensity-vs-detectability table is emitted.
- Manifest validates all deterministic experiment entries.
- Gap C is resolved; Gap A deterministic pack coverage is complete, while Gap D remains open until Phase 10.

### Non-goals

- No real attack-regime data.
- No production security claims.
- No adversarial sandbox claim beyond existing custom-component validator boundaries.

## 7. Phase 10 - Historical MEV/PBS Upgrade + Paper Table Generator

### Goal

Upgrade the flagship 2.2a claim from deterministic synthetic proof to historical/replay comparison, then generate all paper-grade result tables from a unified manifest.

### Required precondition

Before choosing a historical data source, run a short current-source research pass. The availability, API, license, and stability of Flashbots / relay / bloXroute / other archives may change and must not be assumed from local docs.

### Work waves

#### Wave 0 - baseline and data-source decision

- Confirm post-Phase-9 deterministic baseline.
- Decide the historical MEV comparison source.
- Record source terms, license/usage assumptions, access requirements, and reproducibility constraints.
- Keep historical data ingestion opt-in.

#### Wave 1 - historical dataset ingestion

Create `src/dt_builder_backend/mev_pbs/dataset/`:

- `relay_archive_loader.py`
- `historical_comparison.py`
- `dataset_schema.py`
- `__init__.py`

Create deterministic fixture mirror:

- `paper_experiments/config/part2_mev/historical/`

Committed historical fixtures must be small, license-safe, and deterministic. Larger data is gated by environment variables.

#### Wave 2 - broadened policy family

Extend `src/dt_builder_backend/mev_pbs/policy_evaluator.py` with explicit policy-family selection:

- existing conflict-aware greedy
- small-N exact subset search
- bounded beam search

This lifts part of the combinatorial policy choice into `d_{2.2a}` as anticipated by `experiments_bilevel_transformation.md` Section 5.4, while retaining deterministic fallback to the Phase 6 greedy evaluator.

#### Wave 3 - cross-experiment paper result generator

Create `paper_experiments/scripts/generate_paper_tables.py`.

It should read `paper_experiments/manifest.json` and emit:

1. Part 1 calibration table
2. 2.1a congestion breakdown table
3. 2.1b attack intensity vs detectability table
4. 2.2a reward vs MEV-Boost comparison table
5. 2.2b fee vs inclusion table

Historical 2.2a rows should populate only when gated data is available; deterministic synthetic rows should always populate.

#### Wave 4 - live/historical gates

Add gated tests such as:

- `tests/test_phase10_live_mev_historical.py`

Required environment should be explicit, e.g.:

- `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1`
- optional data path / credential variables, depending on selected source

Default regression must not require network or credentials.

#### Wave 5 - manifest v2 and template update

Add manifest fields:

- `live_data_source`
- `ingestion_gate_env`
- `license_notes`
- `historical_fixture_path`
- `deterministic_fallback`

Update `paper_experiments/docs/experiment_template.md`.

#### Wave 6 - docs and completion log

Update:

- `experiment_deliverables_gap_analysis.md` Section 9
- `architecture.md`
- `paper_experiments/docs/part2_mev_12s_method.md`
- `docs/maintenance/phase_10_completion_log.md`

### Acceptance

- Deterministic regression passes with no new failures.
- `generate_paper_tables.py` emits all five deterministic paper tables.
- Historical 2.2a comparison emits when gates are enabled.
- At least one gated historical MEV/PBS comparison PASS is recorded if credentials/data access are available.
- Gap D, paper-table, and manifest v2 rows are resolved with evidence paths.

### Non-goals

- No live mainnet block submission.
- No production validator claim.
- No real-time relay integration.
- No default network dependency in CI.

## 8. Cross-cutting requirements

### 8.1 Gap-resolution delta

Each phase completion log must include:

- gap rows targeted
- status: unresolved / partial / resolved
- evidence paths
- verification commands
- remaining risks

### 8.2 Documentation discipline

Each phase updates:

- `paper_experiments/experiments_scope.md`
- `paper_experiments/experiments_bilevel_transformation.md`
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md`
- `architecture.md`
- `docs/maintenance/phase_N_completion_log.md`

`METHODOLOGY.md` stays mathematically frozen unless a terminology-only clarification is needed.

### 8.3 Bundle discipline

Any new seed, skill, or Codex agent must update both:

- `app_bundle/`
- `src/dt_builder_backend/_bundled_app_bundle/`

Verification:

- `python scripts/sync_app_bundle.py --check`
- bundle asset tests

### 8.4 Parameter admission discipline

Default rule:

- new experiment parameters start package-scoped through Phase 6 admission machinery.

Canonical registry promotion requires:

- built-in runtime/evaluator consumer
- capability/seed metadata
- bounds and units
- positive test
- negative/rejection test
- evidence in completion log

### 8.5 Verification discipline

Use named test suites, not exact global pass counts.

Minimum per phase:

- new fixture tests
- new evaluator/oracle tests
- scoring/guardrail tests
- harness artifact-tree tests
- extraction tests
- manifest tests after Phase 8
- bundle sync tests for new seeds/skills/agents
- selected default regression slice
- gated live test only when phase acceptance explicitly requires it

Post-implementation live-Codex addendum:

- Phase 7 now includes real, gated Codex worker-runtime coverage rather than
  only a gate-documentation smoke. `tests/test_phase7_live_llm_congestion.py`
  mirrors the Phase 8/9 pattern with the master gate
  `DT_ENGINE_RUN_REAL_LLM_TESTS=1`, the tier gate
  `DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS=1`, and the phase gate
  `DT_ENGINE_RUN_PHASE7_CONGESTION_LIVE_TESTS=1`.
- The added Phase 7 live tests ask Codex for a congestion-regime architecture
  artifact and a congestion parameter surface, then run parameter admission in
  audit mode. They do not change the default deterministic evidence path.
- `tests/test_app_server_live.py` adds a separate real `codex app-server`
  structured-turn smoke under `DT_ENGINE_RUN_REAL_LLM_TESTS=1` and
  `DT_ENGINE_RUN_APP_SERVER_LIVE_TESTS=1`. It also runs a minimal full
  `run_build(...)` path with the real app-server authoring request and skeleton
  drafts before deterministic compilation/runtime evaluation. Phase 6-9 live
  tests continue to cover the Codex worker-runtime path.
- The Phase 6 live component-generation smoke now constrains Codex output to
  one exact minimal raw-Python `def run(...)` overlay and forbids Markdown
  fences, prose wrapping, helper functions, and state/profile-reading
  complexity in `source_code`, reducing the observed live flake where
  schema-valid but validator-invalid component payloads reached compilation.
- Default CI now includes a live-Codex contract job: it always runs the non-live
  gate checks, and it runs the live smoke subset only when the runner has both
  `codex` and Codex credentials. Deterministic suites remain the release-gating
  path for public/no-secret CI.

## 9. Rollback matrix

| Surface | Rollback / compatibility path |
|---|---|
| Phase 7 congestion | experiment-runner option disables congestion evaluator and falls back to Part 1 baseline comparison |
| Phase 8 inclusion | experiment-runner option disables sender-policy scoring; manifest entry can remain marked deterministic-incomplete |
| Phase 9 adversarial | experiment-runner option disables adversarial evaluator; no joint-system telemetry emitted |
| Phase 10 historical MEV | `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=0` preserves Phase 6 deterministic path |
| Unified manifest | generated/validated entries can be removed or marked incomplete without refactoring runner code |
| New parameters | package-scoped by default; canonical registry promotion is reversible only before public docs declare stable status |

## 10. Final close-out criteria

The close-all-gaps program is complete when:

1. `part2_congestion`, `part2_inclusion`, and `part2_adversarial` packs exist with full seven-surface stacks.
2. Deterministic 2.2a remains intact and has an optional historical comparison upgrade.
3. `paper_experiments/manifest.json` enumerates all five experiments and validates against the live tree.
4. `paper_experiments/scripts/generate_paper_tables.py` emits all five deterministic paper tables from one command.
5. Historical 2.2a comparison emits when gated data is available.
6. Every row in `experiment_deliverables_gap_analysis.md` Section 9 is marked resolved or explicitly deferred with evidence.
7. Phase completion logs exist for Phases 7-10.
8. `architecture.md` is updated as the canonical current architecture; `architecture_audit.md` remains provenance only.
9. `METHODOLOGY.md` has no substantive mathematical expansion.

## 11. Execution staffing guidance

### Sequential Ralph lane

Use Ralph when the phase is implemented by one owner:

```text
$ralph Implement Phase N from paper_experiments/docs/close_all_gaps_phase_7_10_plan.md with deterministic tests and completion log.
```

### Team lane

Use Team when the phase is split across independent workstreams. Suggested lanes:

1. fixture/oracle implementation
2. parameter/scoring/guardrail implementation
3. agents/skills/seeds/bundle sync
4. harness/extraction/tests
5. docs/completion log/manifest verification
6. verifier lane

Suggested launch shape:

```text
omx team 5:executor "Implement Phase N from close_all_gaps_phase_7_10_plan.md; split lanes: fixture/oracle, parameter/scoring, bundle assets, harness/tests, docs/verification."
```

Do not launch Team until a phase-specific task brief and context snapshot exist.

## 12. Plan-review conclusion

The proposed plan is directionally correct and should be accepted after applying the corrections above. The most important corrections are to avoid premature canonical registry promotion, avoid brittle pass-count gates, and defer manifest formalization until at least one more missing experiment pack has landed.
