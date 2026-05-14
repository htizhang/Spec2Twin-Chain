# architecture_audit_archive.md

> **Archived audit/provenance log (reconciled 2026-04-24; moved to `docs/maintenance/` on 2026-04-28).** This file is not the current source of truth for repository architecture. Current implementation architecture lives in [`../../architecture.md`](../../architecture.md); methodology framing lives in [`../../METHODOLOGY.md`](../../METHODOLOGY.md); paper-experiment scope lives in [`../../paper_experiments/experiments_scope.md`](../../paper_experiments/experiments_scope.md) and [`../../paper_experiments/experiments_bilevel_transformation.md`](../../paper_experiments/experiments_bilevel_transformation.md). Per-phase implementation evidence lives in adjacent `phase_*_completion_log.md` files in this directory.
>
> The findings below are retained to preserve review provenance and prevent re-discovery of historical drift. Line numbers and verdicts are snapshot evidence from earlier passes; when this file disagrees with `architecture.md`, `architecture.md` wins.

## 2026-04-24 reconciliation status

- `architecture.md` is the canonical current architecture document.
- This file is archived review evidence; it should not be maintained as a second active source of truth.
- Current bounded gaps live in `architecture.md` §15–§16: bounded run-scoped archive, utility-first `top_k` default, non-universal hypervolume, advisory committee default, generic `J_cost` limitations, and the explicit defer boundary around the strongest 2.2a live historical-evidence tier. Earlier references here to unresolved 2.2b evaluator/harness work are now historical after Phases 8–10 landed.
- Preserve this file for institutional memory; do not paste its full findings into the main doc. Promote only freshly verified, still-current deltas.

## Scope

This file records a comprehensive audit of `architecture.md` against the live repository state as inspected on 2026-04-21.

## Post-Phase-1 implementation note (2026-04-22)

This audit remains the historical correction layer for the 2026-04-21 architecture snapshot. However, several findings below became historical after the Phase 1 implementation landed. In particular:

- the large-function backlog findings tied to `_register_all_kpis`, `_build_registry`, `optimize.run`, `_build_candidate_v2`, and `run_build` are now resolved in code and guarded by AST/body-size tests;
- matrix CI, strict markers, and bounded Ruff/Black checks now exist;
- the app-server boundary now has shipped-config `required_min_version` plus startup version preflight;
- the top-level `bench/` surface now exists (`bench/replay.py`, `bench/schemas.py`);
- Wave 8a (`parallel_genomes`) landed, while candidate/app-server concurrency remains deferred to Phase 3.

## Post-Phase-2 implementation note (2026-04-22)

The 2026-04-21 audit body also predates the bounded Phase 2 methodology landing. As a result, several methodology-gap findings below are now historical when read against the current repo state. In particular:

- archive-enabled runs now maintain a bounded, opt-in run-scoped archive across outer candidates, with explicit archive artifacts and additive run/candidate metadata surfaces;
- top-K exemplar prompt context now exists in the bounded archive-enabled path, while `feedback_history` remains additive supporting context rather than being removed;
- the post-build winner hook now supports bounded archive-aware `top_k` and `hypervolume` strategies with deterministic fallback to `legacy_rank`;
- the research-layer ledger/CLI surfaces now expose archive artifacts and archive summary metadata on the live run path;
- telemetry now records archive bucket/member counts, strategy requested/effective, exemplar-selection count, and hypervolume compute time when the compatible hypervolume path is active.

These changes reduced the strongest Phase 2 methodology drift, but at that point they still did **not** imply full methodology closure: the implementation remained bounded/opt-in, the always-on three-axis rollout was still Phase 3 work, and committee / multi-agent expansion was still future-facing.

## Post-Phase-3 implementation note (2026-04-22)

The live repo now also includes a **grounded bounded Phase 3 slice**, so parts of the audit body and the Phase-2 note above are now historical when read against the current tree. In particular:

- the research CLI now exposes `--three-axis {off,opt_in,always}`, `--committee-mode {off,advisory,full}`, and `--component-synthesis-workers`;
- the bundle now ships a bounded three-axis evaluation seed (`evaluation-three-axis.json`) and symbolic `J_fit/J_stab/J_cost` rollout presets, but the default no-flag behavior remains `--three-axis=off`;
- the shipped Codex agent catalog now includes two additional bounded committee surfaces: `architecture_critic.toml` and `redesign_diagnostician.toml`;
- the shipped skills catalog now includes `redesign-diagnostic-playbook`, used only by the bounded D5 shadow path;
- candidate ledgers can now emit `committee/architecture_critic.json` (advisory) and `committee/redesign_diagnostician.json` (shadow-only legacy-trigger parity artifact), with safe-degrade behavior on turn failure;
- custom-component synthesis is no longer fully synchronous: initial generation can fan out via `--component-synthesis-workers`, while verifier/finalization stays serial and parity-guarded.

These changes **do not** mean the raw 2026-04-21 Phase 3 source plan landed in full. The live repo still reflects a grounded, bounded rollout rather than the complete 5-agent / 10-skill committee expansion preserved historically in `docs/maintenance/revision_plans_4_21_archive.md`. Read the findings below as a 2026-04-21 audit trail unless a later note in this file explicitly narrows or supersedes them.

## Post-Phase-5 implementation note (2026-04-23)

The live repo now also includes a **grounded Phase 5 methodology-graduation slice**, so several remaining “default-conservative” findings are now historical when read against the current tree. In particular:

- the no-flag research path now defaults to the methodology-graduated posture:
  - archive enabled
  - archive-aware `top_k` utility selection as the default winner strategy
  - `three-axis=always`
  - `committee-mode=advisory`
- explicit rollback/compatibility paths remain:
  - `--disable-global-archive`
  - `--archive-strategy=legacy_rank`
  - `--three-axis=opt_in`
  - `--three-axis=off`
  - `--committee-mode=off`
- `inspect-run` and completed-build telemetry now surface the resolved methodology modes and the graduated archive/selection posture;
- Phase 5 added a dedicated multi-candidate integration proof surface in `tests/test_pipeline_phase5.py`, alongside retained conservative rollback proof in `tests/test_end_to_end_fixture.py`.

These changes still do **not** imply the full raw manuscript / raw Phase 3 program landed. The implementation remains bounded:
- hypervolume is still not the universal default
- committee graduation stops at advisory
- raw `D2/D3/D4` and bulk `E`-skill expansion remain deferred
- owner-gated public license and full B7 deletion remain deferred

## Post-Phase-6 implementation note (2026-04-23)

The live repo now also includes a **grounded Phase 6 slice** centered on bounded agentic authoring and deterministic MEV/PBS realization. In particular:

- custom-component authoring now carries richer contract metadata plus package-scoped parameter contracts, while parameter admission stays compiler-owned and mode-gated (`off`, `audit`, `admit`);
- high-level research/backend request-native defaults now enable bounded custom runtime plus `admit`, with `--disable-custom-runtime` / `--agentic-authoring=off` preserving the Phase-5 canonical-only rollback path;
- `admit` is explicitly coupled to the custom-runtime path and does not admit component-owned parameters unless custom runtime is enabled and verifier/validation gates pass;
- deterministic MEV/PBS fixture/schema, conflict-graph, greedy policy evaluation, runtime telemetry, scoring, and harness surfaces now exist under `paper_experiments/config/part2_mev/`, `src/dt_builder_backend/mev_pbs/`, and the new Phase 6 tests;
- the bundle now ships five additional Phase 6 artifact-focused agents plus the `mev-policy-twin` skill and refreshed MEV/PBS guidance;
- `architecture.md` crosswalk drift around `component_intents`, stale KPI naming, and `pareto_frontier` typing has been corrected.

These changes still do **not** imply an unbounded authoring surface or a live-relay / production-validator system. The implementation remains bounded:
- custom-component execution is still in-process hardened validation, not an adversarial sandbox;
- package-scoped parameter admission is default-enabled only at high-level request/build surfaces and remains explicit metadata at the compiler boundary;
- live Codex MEV tests remain gated and are not part of the default regression path.

## Post-Phase-7 implementation note (2026-04-24)

The live repo now also includes a deterministic 2.1a congestion/scaling slice:

- `paper_experiments/config/part2_congestion/` contains synthetic peak-load,
  gas-spike, and throughput-collapse fixtures plus schema snapshots and request
  text;
- `src/dt_builder_backend/congestion/` contains the fixture loader, schema,
  deterministic breakdown evaluator, runtime metrics, and aggregate pack
  evaluator;
- `paper_experiments/scripts/run_part2_congestion.py` and
  `paper_experiments/scripts/extract_part2_congestion_results.py` produce and
  summarize deterministic result artifacts under
  `paper_experiments/results/part2_congestion/deterministic_smoke/`;
- the bundle now ships `congestion_regime_architect`,
  `congestion-regime-modeling`, `capability-congestion`, and
  `evaluation-congestion-breakdown`; these reusable bundle assets intentionally
  avoid hardcoded phase or paper-section labels;
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md` now marks
  Gap B resolved for deterministic executable coverage while keeping 2.1b,
  2.2b, the unified manifest, and historical 2.2a comparison open.

## Post-Phase-9 implementation note (2026-04-24)

The live repo now also includes a deterministic 2.1b adversarial joint-system pack
plus the unified experiment manifest extended to 5 entries:

- `paper_experiments/config/part2_adversarial/` contains five canonical attack
  scenarios (mempool_spam, frontrunning_injection, eclipse_network_impairment,
  selfish_mining_timing, covert_replacement) plus schemas, adversarial reference
  curve, and request text;
- `src/dt_builder_backend/adversarial/` contains the fixture loader, joint-system
  evaluator (`AdversaryPolicyEvaluator` emitting disruption_magnitude,
  detectability_anomaly_score, attack_cost_consumed, and related metrics),
  pure-function detection oracle, and joint-system telemetry support;
- `paper_experiments/scripts/run_part2_adversarial.py` and
  `extract_part2_adversarial_results.py` produce a 10-artifact deterministic
  result tree plus `paper_table_attack_frontier.json` and
  `paper_table_stability_impact.json` (5 non-dominated Pareto frontier rows);
- the bundle now ships `adversarial_scenario_architect`,
  `detection_oracle_reviewer`, `adversarial-mempool-modeling`, and
  `fingerprint-oracle-authoring`; skill bodies are phase-agnostic (no `2.1b`
  literal, verified by anti-contamination tests);
- the eight `adversary_*` parameters remain package-scoped via the capability
  seed's `parameter_bounds`; they are NOT in canonical `parameter_registry.py`,
  honoring the close-all-gaps package-scoped-first rule (correction 1);
- `paper_experiments/manifest.json` v1 is extended from 4 to 5 entries adding
  the `2.1b_adversarial_joint_system_twin` entry with classification
  `hybrid_calibration_policy_twin` and `reproducibility_status:
  deterministic_synthetic`; all 5 entries validated by
  `validate_experiment_manifest.py` (exit 0);
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md` now marks
  Gap C resolved and records that deterministic coverage is complete for all
  five experiment classes (Part 1, 2.1a, 2.1b, 2.2a, 2.2b); Gap A full closure
  and Gap D remain deferred to Phase 10;
- two seed priority values were corrected (capability-adversarial-injection: 9→6,
  evaluation-adversarial-fingerprint: 9→8) to prevent catalog selection
  regression for plain Bitcoin requests; bundle manifest checksums updated
  accordingly;
- full deterministic regression (excluding live-gated suites): 620 passed,
  1 skipped, 0 failed; bundle sync clean.

## Post-Phase-8 implementation note (2026-04-24)

The live repo now also includes a deterministic 2.2b inclusion-policy slice
plus unified experiment manifest v1:

- `paper_experiments/config/part2_inclusion/` contains four synthetic
  scenarios (low-congestion, high-congestion, fee-spike, replacement) plus
  schemas, reference curve, and request text;
- `src/dt_builder_backend/inclusion/` contains the fixture loader, deterministic
  sender-policy evaluator (`SenderPolicyEvaluator` emitting 8 runtime metrics),
  Kolmogorov-Smirnov fee-curve scorer, and EIP-1559-compatible replacement
  model;
- `paper_experiments/scripts/run_part2_inclusion.py` and
  `extract_part2_inclusion_results.py` produce an 8-artifact deterministic
  result tree plus `paper_table_inclusion_curve.json`;
- the bundle now ships `sender_inclusion_policy_architect`,
  `inclusion-policy-twin`, `capability-inclusion-policy`, and
  `evaluation-inclusion-policy`; the skill body is phase-agnostic (no `2.2b`
  literal, verified by anti-contamination test);
- the six `inclusion_*` parameters remain package-scoped via the capability
  seed's `parameter_bounds`; they are NOT in canonical `parameter_registry.py`,
  honoring the close-all-gaps package-scoped-first rule (correction 1);
- `paper_experiments/manifest.json` v1 is extracted from the four landed
  packs (Part 1, 2.1a, 2.2a, 2.2b) with an open-ended classification
  whitelist `{construction, application, hybrid_calibration_policy_twin}`;
  the hybrid value is reserved for Phase 9, and the validator accepts
  additive extensions without schema version bump (verified by
  `test_manifest_classification_accepts_reserved_hybrid_value_from_phase9`);
- `paper_experiments/docs/experiment_template.md` documents the repeatable
  manifest-entry pattern and extension rule;
- `paper_experiments/scripts/validate_experiment_manifest.py` provides a CLI
  + importable validator with `ManifestValidationError`;
- `paper_experiments/docs/experiment_deliverables_gap_analysis.md` now marks
  Gap E resolved and the Unified Manifest row partial (v1 landed; v2 fields
  deferred to Phase 10); Gap A and Gap F are partial (four of five packs
  land; 2.1b adversarial deferred to Phase 9);
- full deterministic regression (excluding live-gated suites): 527 passed,
  1 skipped, 0 failed; bundle sync clean.

## Post-Phase-4 implementation note (2026-04-22)

The live repo now also includes a grounded Phase 4 polish / productionization slice, so several packaging, executable-bundle, performance, and legacy-retirement findings below are now historical or narrower when read against the current tree. In particular:

- prompt-schema snapshot fixtures now cover the live four-pack prompt registry (`request_pack`, `skeleton_draft`, `architecture_critic`, `redesign_diagnostician`) via `tests/fixtures/prompt_schemas/`, `tests/test_prompt_schema_snapshots.py`, and `scripts/update_prompt_schemas.py`;
- the research app-server still writes the authoritative isolated runtime config, but the shipped bundle config now participates in startup policy via `required_min_version`, while `app_bundle/manifests/worker_bundle.md` and `tests/test_app_server.py` pin the authority split;
- executable bundle smoke now runs the current planning-with-files script surface across Python / PowerShell / bash and validates hook frontmatter / command shape in `tests/test_bundle_assets.py`;
- packaging / CI now include packaged `dt-engine` coverage, wheel/coverage artifact generation, and a repo-local `.pre-commit-config.yaml`, with `tests/test_dt_engine_entry.py`, `tests/test_packaged_install.py`, and `.github/workflows/repo-hygiene.yml` as the strongest proof surfaces;
- compile-cache and warm-start are now shipped as default-off, telemetry-backed surfaces with deterministic/reporting coverage in `tests/test_compiler_cache.py`, `tests/test_optimization_warmstart.py`, and `tests/test_backend_cli_telemetry_e2e.py`;
- B7 legacy-lane retirement advanced only to a partial slice: migrated callers are guarded by `tests/test_no_legacy_lanes.py`, remaining blockers are logged in `docs/maintenance/legacy_lane_retirement_log.md`, and full deletion did not land.

These changes do **not** imply that every raw Phase 4 aspiration landed. Owner-gated public license completion remains deferred, full B7 deletion remains deferred, and the broader raw Phase 3 expansion still did not land. Read the findings below as a 2026-04-21 audit trail unless a later note in this file explicitly narrows or supersedes them.

Inputs used:

- `architecture.md`
- live source under `src/`
- tests under `tests/`
- shipped assets under `app_bundle/`
- packaging/config surfaces such as `pyproject.toml` and `.github/workflows/repo-hygiene.yml`
- repo-local review/history docs where `architecture.md` explicitly cites them

Explicit exclusion:

- `paper_experiments/` was intentionally excluded from discrepancy reporting per user instruction.

## Audit method

This audit combines:

- direct code inspection
- direct repo command verification
- multiple parallel read-only sub-audits

Fresh command-backed checks performed during the audit:

- bundle manifest count:
  - `bundle_checksums = 53`
- CI slice collection:
  - with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, the current CI test slice collects `101` pytest items
  - the same 13 files contain `92` top-level `def test_*` functions
- targeted grep/trace checks for:
  - `DTContract.validate_config`
  - `interaction_template`
  - `runtime_cost`
  - objective/scoring propagation

## Executive summary

Historical finding: this audit originally identified drift in four areas:

1. research-layer flow and ownership descriptions
2. backend/runtime/package details
3. bundle/tests/packaging summaries
4. methodology/code crosswalk plus review-reconciliation claims

2026-04-24 reconciliation status: live, still-relevant findings have been folded into `architecture.md` at the summary/authority level and in the highest-impact body sections (current defaults, bundle/test counts, custom-runtime/agentic-authoring gates, runtime/optimizer caveats, `J_cost`, and paper-experiment scope). The bullet inventory below remains useful as provenance, but it should not be read as an active source-of-truth checklist without re-checking the live repo.

## Findings by section

### Sections 1-4

- `architecture.md:33` over-scopes the whole repo as "app-server-first". That is true for `dt_builder_research`, but backend request-native flows use worker runtimes instead of `dt_builder_research.app_server`. Evidence: `src/dt_builder_backend/app/commands/build.py:316`, `src/dt_builder_backend/app/commands/skeleton.py:206`, `src/dt_builder_backend/app/commands/_worker_runtime.py:610`, `tests/test_worker_runtime.py:18`.
- `architecture.md:60` says custom runtime components are gated behind `--enable-custom-runtime`, but that is only true for the research path. Compare `src/dt_builder_research/pipeline_compile.py:257` with `src/dt_builder_backend/packages/pipeline.py:205`.
- `architecture.md:61` overstates the research/backend ownership split. The backend still exposes request-native intake/authoring in `src/dt_builder_backend/builder/stage0/intake.py:1`, `src/dt_builder_backend/packages/pipeline.py:135`, and `src/dt_builder_backend/experiment_runner/pipeline.py:91`.
- `architecture.md:33` treats `interaction_template` as part of the live research-layer searched surface, but `SkeletonDraft` has no such field or schema entry in `src/dt_builder_research/contracts.py:177` and `src/dt_builder_research/contracts.py:629`, and the research compile bridge hardcodes `"interaction_template": None` in `src/dt_builder_research/pipeline_compile.py:133`.
- `architecture.md:157` is self-contradictory: it says `packages/` does not call builder orchestrators, then names `run_stage1_setup` and `run_design_loop`; those imports are live in `src/dt_builder_backend/packages/pipeline.py:19`.
- `architecture.md:73`, `architecture.md:181`, and `architecture.md:272` misassign chain-profile and enabled-module normalization to `pipeline_request.py`. `RequestPack` has no such fields in `src/dt_builder_research/contracts.py:43`, `_normalize_request_pack()` only rebuilds attachment inventory in `src/dt_builder_research/pipeline_request.py:158`, and the actual normalization happens in `src/dt_builder_research/pipeline_skeleton.py:507`. Tests pin that split in `tests/test_pipeline.py:285` and `tests/test_pipeline.py:414`.
- `architecture.md:101` and `architecture.md:210` use the wrong runtime-capability status vocabulary. The doc says `ok/warn/block`; live code emits `ok`, `warning`, or `blocked` in `src/dt_builder_backend/packages/runtime_capabilities.py:513`.
- `architecture.md:172` / `architecture.md:174` describe `CodexAppServerAgent(...).start()`, but the real path constructs the agent and calls `start_thread(...)`. The same block also says `project_doc=0`, while the generated config key is `project_doc_max_bytes = 0`. Evidence: `src/dt_builder_research/pipeline.py:720`, `src/dt_builder_research/pipeline.py:740`, `src/dt_builder_research/app_server.py:123`, `src/dt_builder_research/app_server.py:655`, `tests/test_app_server.py:77`.
- `architecture.md:184` says `_attachment_inventory` adds SHA-256 and media-type metadata, but it only stores `path`, `kind`, `exists`, and `notes`. Evidence: `src/dt_builder_research/pipeline_request.py:20`.
- `architecture.md:189` documents seed selection as `select_seed_bundles(request_pack)[index-1]`, but live code uses `bundle_for_candidate(request_pack, candidate_index=...)` in `src/dt_builder_research/pipeline.py:845` and `src/dt_builder_research/catalog.py:314`, with fallback to the first bundle when the index exceeds bundle count. Tested in `tests/test_catalog.py:21`.
- `architecture.md:227` is too linear about stage-2 redesign. Live code first calls `redesign_skeleton_contract()` in `src/dt_builder_backend/builder/stage2/orchestrator.py:352`, and that path can fall back to rule-based redesign in `src/dt_builder_backend/builder/stage2/loop/redesign.py:739` before request-native reauthoring or `revise_skeleton_package()` is chosen in `src/dt_builder_backend/builder/stage2/orchestrator.py:384`.
- `architecture.md:233` says ranking always uses `-primary_progress`, but live ranking only negates minimization metrics and leaves maximization metrics positive in `src/dt_builder_research/pipeline_ranking.py:186`. Exercised in `tests/test_pipeline.py:1376`.
- `architecture.md:246` says there are "Three nested loops", but the table below lists six distinct control loops, matching live code in `src/dt_builder_research/pipeline.py:303`, `src/dt_builder_research/pipeline.py:845`, `src/dt_builder_backend/builder/stage2/orchestrator.py:234`, `src/dt_builder_backend/optimization/mixed_nsga2.py:711`, and `src/dt_builder_backend/runtime/engine/engine.py:257`.
- `architecture.md:281` names `CandidateRecord`, but the actual dataclass is `SkeletonCandidateRecord` in `src/dt_builder_research/contracts.py:447`.
- `architecture.md:292` misdescribes `builder_instructions.md`. The isolated file contains `_ISOLATED_MODEL_INSTRUCTIONS` in `src/dt_builder_research/app_server.py:118`; the actual builder developer instructions are sent separately in `thread/start` as `developerInstructions` in `src/dt_builder_research/app_server.py:431`.
- `architecture.md:294` has three concrete config/runtime errors:
  - generated TOML key is `model_reasoning_effort`, not `reasoning_effort` in `src/dt_builder_research/app_server.py:127`
  - research path is wired to CLI/runtime arguments, not `DT_ENGINE_CODEX_EFFORT`, in `src/dt_builder_research/cli.py:76` and `src/dt_builder_research/pipeline.py:655`
  - sandbox is applied at both `thread/start` and `turn/start`, not only per turn, in `src/dt_builder_research/app_server.py:431` and `src/dt_builder_research/app_server.py:467`
- `architecture.md:307` / `architecture.md:322` overstate seed-selection inputs. `select_seed_bundles()` consumes `normalized_problem`, `evidence_summary`, `requested_outcomes`, `evaluation_signals`, and `chain_family_candidates`, not the full `RequestPack`. See `src/dt_builder_research/catalog.py:250`.
- `architecture.md:328` is ambiguous for live app-server turns. The normalizer does support alias/unknown `chain_profile` fallback in `src/dt_builder_research/pipeline_skeleton.py:507`, but the app-server validates against `skeleton_draft_schema()` before normalization, and that schema restricts `chain_profile` to canonical supported profiles in `src/dt_builder_research/contracts.py:633` and `src/dt_builder_research/app_server.py:531`.
- `architecture.md:328` also misstates how notes are recorded. The code builds an internal `normalization_notes` list, but it only merges plain strings into `metadata["notes"]`; there is no explicit `normalization_notes` field in the output. Evidence: `src/dt_builder_research/pipeline_skeleton.py:509`, `src/dt_builder_research/pipeline_skeleton.py:663`.
- `architecture.md:332` is too narrow: fallback objectives are not only synthesized when no valid objectives remain. The normalizer always extends surviving objectives with `_fallback_objective_specs()`, which always attempts to add `blocksim_fit_error` first. See `src/dt_builder_research/pipeline_skeleton.py:629`.
- `architecture.md:333` is inaccurate about numeric-target evidence. `_request_has_numeric_target_evidence()` checks `request_pack.metadata["dataset_kinds"]`; attachment presence or suffix alone does not count. See `src/dt_builder_research/pipeline_skeleton.py:160`, `tests/test_pipeline.py:312`.

### Sections 5-8

- `architecture.md:392` says Stage 0 does not compute SHA-256/media-type metadata, but `_parse_attachment_file()` wraps supported attachments with `build_attachment_record()` in `src/dt_builder_backend/builder/stage0/intake.py:686`, which sets both fields in `src/dt_builder_backend/packages/compiler.py:183`.
- `architecture.md:405` says final non-strict verifier failure falls back to deterministic output, but the live path can end in `RuntimeError("stage0_problem_formulation_unresolved")` after retries in `src/dt_builder_backend/builder/stage0/intake.py:1677` and `src/dt_builder_backend/builder/stage0/intake.py:1807`.
- `architecture.md:396` documents Stage-0 verifier verdicts as `APPROVE|MODIFY|REJECT`, but the live verifier contract uses `PASS|FAIL`. See `src/dt_builder_backend/builder/stage0/intake.py:116`, `src/dt_builder_backend/builder/stage0/intake.py:1211`, `src/dt_builder_backend/builder/stage0/intake.py:1457`.
- `architecture.md:408` says perception derives `baseline_tps` from the trace file, but it comes from `baseline_kpis` in `src/dt_builder_backend/builder/stage1/agents/perception/node.py:48`, while trace stats are computed separately in `src/dt_builder_backend/builder/stage1/compiler/context_builder.py:34`.
- `architecture.md:445` says `DesignLoopInputs` / `DesignLoopConfig` eliminated the old call path, but `run_design_loop()` still accepts legacy direct arguments in `src/dt_builder_backend/builder/stage2/orchestrator.py:140`, and tests still use both forms in `tests/test_stage2_redesign.py:296`.
- `architecture.md:471` overstates the redesign-trigger acceptance gate. Live code only skips redesign on acceptance when `require_acceptance_failure` is enabled in `redesign_policy`. See `src/dt_builder_backend/builder/stage2/loop/redesign.py:209`.
- `architecture.md:497` documents the wrong lazy export surface. `_EXPORT_MAP` in `src/dt_builder_backend/packages/__init__.py:13` does not export `compiled_package_from_skeleton_package` or `authored_package_from_stage1`, though the subsection lists them.
- `architecture.md:543` misdescribes capability gating:
  - `component_runtime_coverage` is built from enabled built-in modules in `src/dt_builder_backend/packages/runtime_capabilities.py:454`
  - `unsupported_kpis` become blockers in `src/dt_builder_backend/packages/runtime_capabilities.py:500` and `src/dt_builder_backend/packages/compiler.py:148`
  - the documented `ok` state is effectively unreachable in the current implementation because warnings are appended unconditionally in `src/dt_builder_backend/packages/runtime_capabilities.py:506`
- `architecture.md:548` overstates `runtime_fidelity` range; the authored/report/preflight path emits `coarse_heuristic` in `src/dt_builder_backend/packages/runtime_capabilities.py:521` and `src/dt_builder_backend/packages/preflight.py:295`, with no live path here emitting `full_heuristic`.
- `architecture.md:563` contradicts the live backend pipeline: `run_request_native_stage1_pipeline()` always calls `synthesize_custom_components()` in `src/dt_builder_backend/packages/pipeline.py:205`; the only `enable_custom_runtime` gate is upstream in `src/dt_builder_research/pipeline_compile.py:258`.
- `architecture.md:567` has several stale hardening-layer details:
  - sandbox allowlist does not match the documented module set
  - verifier request uses `writer_task_kind`, not `component_verification`, in `src/dt_builder_backend/packages/components.py:1424`
  - package-synthesis dry-runs are hardcoded to `3` ticks in `src/dt_builder_backend/packages/components.py:1403`
  - final step does not embed `component_spec` JSON as a docstring; it stores `source_code` and `component_spec` separately in `src/dt_builder_backend/runtime/custom_components/validator.py:1142`
- `architecture.md:576` understates scoring-plan shape and DSL surface. `compile_scoring_spec()` returns `objective_specs`, `objective_weights`, and `objective_directions`, not an `objectives` collection, in `src/dt_builder_backend/packages/scoring.py:826`; `_SAFE_FUNCTIONS` in `src/dt_builder_backend/packages/scoring.py:42` also permits `average` and `mean`.
- `architecture.md:590` omits that worker executable/auth checks are advisory unless `require_worker=True`; by default, a missing worker can still produce `ok: true` because failures are only appended under `require_worker` in `src/dt_builder_backend/packages/preflight.py:192`.
- `architecture.md:610` says `runtime_fidelity_pilot.py` is typically called by `--evaluation-pilot`, but no such CLI flag/caller exists in the current backend/app surfaces; only the function export exists in `src/dt_builder_backend/packages/runtime_fidelity_pilot.py:583`.
- `architecture.md:626` omits `catalog.block_schemas` and `catalog.node_contracts`, which are used directly by the runtime/capability gate in `src/dt_builder_backend/runtime/engine/engine.py:9` and `src/dt_builder_backend/packages/runtime_capabilities.py:389`.
- `architecture.md:626` also falsely says no internal imports use the compatibility shim; `tests/test_catalog_loader.py:4` still imports it.
- `architecture.md:642` has incorrect alias counts: `base_tx_per_tick` has 10 aliases in `src/dt_builder_backend/catalog/parameter_registry.py:219`, not 9, and `block_gas_limit` has 5 aliases in `src/dt_builder_backend/catalog/parameter_registry.py:204`, not 4.
- `architecture.md:655` is inaccurate about shipped profile contents. `evm_pow.json` has 12 enabled modules and 5 disabled modules in `src/dt_builder_backend/catalog/profiles/evm_pow.json:5`, and `solana.json` / `tendermint.json` also have populated `disabled_modules` arrays. The subsection also omits that raw profile JSONs still use legacy tokens such as `consensus_pow`, `execution_evm`, `state_storage`, and `l2_rollups`.
- `architecture.md:681` gives the wrong manifest shape. A live manifest like `src/dt_builder_backend/catalog/manifests/network.json:1` has `id, description, category, maturity, version, dependencies, conflicts, kpi_refs, invariant_refs, runtime_binding, config_schema_refs, metadata`; it does not have `enabled_modules` or `disabled_modules`.
- `architecture.md:685` conflates `DTContract`'s hardcoded checks with the separate formal-property system. `DTContract.validate_config()` calls `_validate_formal_properties()` in `src/dt_builder_backend/catalog/spec/dt_contract.py:166`, but it does not use `FormalPropertyRegistry` from `src/dt_builder_backend/catalog/spec/formal.py:402`.
- `architecture.md:700` does not match the KPI implementation:
  - enum in `src/dt_builder_backend/catalog/spec/kpi_calculators.py:18` ends with `OVERALL`, not `telemetry`
  - `telemetry_coverage_ratio` is registered under `OVERALL` in `src/dt_builder_backend/catalog/spec/kpi_calculators.py:593`
  - `calculate_all_kpis()` dispatches only 14 calculator groups in `src/dt_builder_backend/catalog/spec/kpi_calculators.py:1065`
- `architecture.md:709` / `architecture.md:781` misdescribe fit-error evaluation. Live `score_against_baseline()` takes the full simulation result in `src/dt_builder_backend/evaluation/scoring.py:16`, and `src/dt_builder_backend/evaluation/runner.py:57` calls it that way. When no comparable KPIs exist, it returns zeroed fit-error fields rather than skipping the metric.
- `architecture.md:737` overstates the capability-skill surface. `CapabilitySkill` in `src/dt_builder_backend/catalog/capability_skills.py:25` has no standalone `requirements` field, and only 3 of the 6 live skills carry constraints inside `scoring_delta`.
- `architecture.md:743` omits the package-first artifact contract layer the live request-native/compiler path depends on: `RequestEnvelope`, `EvidencePack`, `ProblemFormulation`, `EvaluationContract`, `DesignBrief`, `SkeletonPackage`, `CompiledPackage`, and `RuntimeCapabilityContract` in `src/dt_builder_backend/packages/contracts.py:119`.
- `architecture.md:764` under-documents concrete worker implementations on the backend CLI path. `create_worker_runtime()` can instantiate `module.CodexWorker` or `module.ClaudeWorker` via `dt_workers`; `_LocalCodexWorker` is only the fallback when `dt_workers` is missing and the requested worker is `codex`. See `src/dt_builder_backend/app/commands/_worker_runtime.py:610`.
- `architecture.md:781` says `benchmark_record(...)` is a dataclass, but it is a plain function returning `Dict[str, Any>` in `src/dt_builder_backend/evaluation/benchmarks.py:8`. The subsection also omits the compiler-owned evaluation-normalization layer in `src/dt_builder_backend/packages/evaluation.py:804`.
- `architecture.md:798` / `architecture.md:892` omit the live package-scoped custom-runtime path. When `package_scoped_runtime=True`, the engine first loads compiled component specs in `src/dt_builder_backend/runtime/engine/engine.py:235`, then resolves execution through `build_timeline(include_custom=False)` plus `build_runtime_overlay(...)` in `src/dt_builder_backend/runtime/engine/engine.py:119`.
- `architecture.md:822` still has many handler-summary rows that do not match live mutations under `src/dt_builder_backend/runtime/handlers/`.
- `architecture.md:836` wrongly attributes `state_root` mutation to `execution`; it is introduced by `state_commit` in `src/dt_builder_backend/runtime/handlers/state_commit.py:13`.
- `architecture.md:850` says handler invocation varies by handler, but the engine loop always calls `handler(state, rng=rng, profile=profile)` in `src/dt_builder_backend/runtime/engine/engine.py:278`.
- `architecture.md:852` overclaims that `runtime` is mutated by every handler. At least `decide`, `invariants`, and `telemetry` leave `state.runtime` unchanged.
- `architecture.md:909` overstates provenance and shape of "architecture candidates". The optimizer consumes pre-supplied `llm_architecture_candidates` / `architecture_candidates` from `requirements` or `skeleton.metadata`, and the accepted payload is patch-like, not necessarily a full `SkeletonContract` override dict. See `src/dt_builder_backend/optimization/mixed_nsga2.py:141` and `src/dt_builder_backend/optimization/mixed_nsga2.py:185`.

### Sections 9-12

- `architecture.md:988` is contradictory and stale. It says "Three config authorities" but lists four rows. Its app-server row is also wrong for live defaults: `reasoning_effort="medium"` and `sandbox_mode="workspace-write"` come from `src/dt_builder_research/app_server.py:65`, `src/dt_builder_research/app_server.py:67`, `src/dt_builder_research/cli.py:186`, and `src/dt_builder_research/pipeline.py:656`. The Claude row is inaccurate because `app_bundle/settings/claude.json:1` has no effort field.
- `architecture.md:946` and `architecture.md:1350` oversimplify isolated worker bundle resolution as "Tier 2". The live worker runtime rebuilds bundle paths from the host layout in `src/dt_builder_backend/app/commands/_worker_runtime.py:147` and `src/dt_builder_backend/app/commands/_worker_runtime.py:562`, and settings resolution still prefers repo-bundle paths when available in `src/dt_builder_backend/interfaces/worker_settings.py:91` and `tests/test_worker_runtime.py:205`.
- `architecture.md:1014` and `architecture.md:1036` have table drift around the new Part 1 seed. The `evaluation-part1-evm-pow-calibration` row at `architecture.md:1032` lists only `part1-evm-pow-calibration`, but the live seed declares four recommended skills in `app_bundle/seeds/evaluation-part1-evm-pow-calibration.json:19` through `:23`.
- `architecture.md:1051` says `capability-da-bridge` is "in family seeds", but the shipped seeds only show `capability-program-runtime` indirectly in `app_bundle/seeds/family-solana.json:17`, while `architecture.md:1054` shows `blockchain-mempool-modeling` as `-` even though the Part 1 seed references it.
- `architecture.md:1077` and `architecture.md:1194` are incomplete as live-tree summaries because they only describe tracked `git diff --stat` slices and omit live additions already present in the tree. Bundle omissions include `app_bundle/seeds/evaluation-part1-evm-pow-calibration.json:1` and `app_bundle/skills/part1-evm-pow-calibration/SKILL.md:1`; test omissions include `tests/test_request_native_acceptance_rules.py:1` and `tests/test_research_builder_baseline.py:1`.
- `architecture.md:1099` has a stale request-native inventory. It says `test_request_native_*.py` is "4 files, 14 tests total" at `architecture.md:1105`, but the live tree has five files.
- `architecture.md:1135` is stale. The named "related" test `test_tier7_live_quality_benchmarks_report_codex_performance` does not exist in the live tree; the cited lines now belong to `tests/test_stage2_redesign.py:598`, `test_deterministic_tier7_request_pack_entrypoint_executes_from_committed_fixtures`. The only live `DT_RUN_LIVE_REDESIGN_TESTS` gate is the skip decorator at `tests/test_stage2_redesign.py:614`.
- `architecture.md:1147` has stale CI totals. Direct verification with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` collected `101 tests` for the current CI slice, not `~119`.
- `architecture.md:1176` overstates what the wheel-content invariant proves. `tests/test_wheel_contents.py:8` compares `file_map(...)`, and `tests/packaging_support.py:48` explicitly skips `__pycache__` and `.pyc`, so "byte-identical to source" is too strong.
- `architecture.md:1207` under-describes worker-runtime support. `_LocalCodexWorkerConfig` does not capture worker name, `create_worker_runtime(...)` has a `claude` branch, and `app/cli.py` is 42 lines, not 43.
- `architecture.md:1238` underreports the narrative-lint contract. The workflow requires seven anchors in `.github/workflows/repo-hygiene.yml:54` through `:62`, but the doc lists only three.
- `architecture.md:1253` contradicts its own "Top-level docs" label. It includes nested `docs/maintenance/*` entries but omits actual repo-root docs `architecture.md` and `METHODOLOGY.md`, even though later sections treat `METHODOLOGY.md` as authoritative.
- `architecture.md:1272` has stale repo-root miscellanea details. `.omc/project-memory.json` size is outdated, and `.omx/context/` contains newer context than the date stated there.
- `architecture.md:1297` omits the live `[build-system]` stanza at `pyproject.toml:1` through `:3`.
- `architecture.md:1339` overstates `tests/fixture_agent_support.py` reuse. `tests/test_end_to_end_fixture.py:8` imports it, but `tests/test_packaged_install.py:121` defines an inline `FixtureAgent` instead.

### Sections 13-16 and review/reconciliation material

- `architecture.md:1385` / `architecture.md:1609` still overstate reconciliation. The document says no contradictions remain, but the cited review/history docs still disagree with parts of the body. Examples: `EXTERNAL_REVIEW_VERIFICATION.md:65`, `EXTERNAL_REVIEW_VERIFICATION.md:427`, `DETAILED_IDENTIFIED_ISSUES.md:229`, `DETAILED_IDENTIFIED_ISSUES.md:416`, `DETAILED_IDENTIFIED_ISSUES.md:472`.
- `architecture.md:1479` still overstates H1. The "hardcoded catalog/seeds" framing no longer describes the general installed path accurately; the remaining issue is narrower workspace-root behavior around `src/dt_builder_research/backend.py:8` and `src/dt_builder_research/catalog.py:49`.
- `architecture.md:1487` keeps the asset-verification gap open, but this conflicts with `findings-audit.md:215`, while the live tests still do not execute script-bearing bundle surfaces like `app_bundle/skills/planning-with-files/SKILL.md:40`.
- `architecture.md:1515` overstates the active implementation by crediting `DTContract.validate_config`; the active builder/package path runs through `src/dt_builder_backend/builder/stage1/orchestrator.py:52`, `src/dt_builder_backend/builder/stage1/compiler/skeleton_validator.py:8`, and `src/dt_builder_backend/packages/compiler.py:148`. `DTContract.validate_config` exists and is tested, but I did not find it on the active research/build/package path.
- `architecture.md:1516` says guardrail violations map to "infinite penalty", but the live optimizer uses `constraints_satisfied`, `violations`, and `constraint_ratio` in `src/dt_builder_backend/optimization/constraints.py:48` and `src/dt_builder_backend/optimization/mixed_nsga2.py:282`, then applies feasibility-first dominance with a finite penalty tuple in `src/dt_builder_backend/optimization/_selection.py:17`.
- `architecture.md:1548` has a concrete field-mapping error: it says `component_intents` are on `SkeletonContract`, but the backend `SkeletonContract` has no such field. They live on `src/dt_builder_research/contracts.py:177` and are compiled via `src/dt_builder_research/pipeline_compile.py:83`.
- `architecture.md:1550` overstates the role of `interaction_template`. The live runtime builds timelines from enabled components and custom-component overlays in `src/dt_builder_backend/runtime/timeline.py:61` and `src/dt_builder_backend/runtime/engine/engine.py:126`; I found no runtime branch that changes execution semantics based on `interaction_template`.
- `architecture.md:1560` describes `pareto_frontier` as a tuple, but `src/dt_builder_backend/optimization/pareto.py:53` returns `list[Dict[str, Any]]`, and `src/dt_builder_backend/optimization/mixed_nsga2.py:792` returns that list unchanged.
- `architecture.md:1555` overstates what `score_against_baseline` computes. `src/dt_builder_backend/evaluation/scoring.py:16` computes `blocksim_fit_error`, `fit_error_abs_sum`, `fit_error_rel_mean`, and `fit_error_metrics_compared`; it does not compute all fit KPIs.
- `architecture.md:1556` contains a stale KPI name: `tvl_at_risk` does not appear in the live tree; live surfaces expose `tvl_by_route` and `notional_at_risk`.
- `architecture.md:1557` overstates the current code realization of cost. `backend_metrics` are emitted as nested runtime metadata in `src/dt_builder_backend/runtime/engine/engine.py:291`, but they do not propagate through the optimizer path; direct grep verification still shows the live objective/scoring path is driven by `dt_kpis`, `objective_weights`, `objective_specs`, and `primary_progress_metric`.
- `architecture.md:1578` and `architecture.md:1595` overstate what shipped evaluation seeds currently do. Seeds are loaded with `draft_seed` in `src/dt_builder_research/catalog.py:119`, but the live prompt path only serializes `name`, `description`, `catalog_refs`, and `prompt_notes` in `src/dt_builder_research/prompts.py:150`, and candidate expansion only consumes `recommended_skill_names` in `src/dt_builder_research/pipeline_candidates.py:14`.

## Direct verification notes

### Bundle manifest

Direct command result:

```text
bundle_checksums 53
bundle_paths ['codex', 'manifests', 'policies', 'root', 'seeds', 'settings', 'skills']
```

Source: `app_bundle/manifests/bundle_manifest.json`.

### CI slice test collection

Direct command used:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest --collect-only -q tests/test_wheel_contents.py tests/test_packaged_install.py tests/test_end_to_end_fixture.py tests/test_repo_hygiene_additional.py tests/test_bundle_assets.py tests/test_catalog_loader.py tests/test_cli.py tests/test_pipeline.py tests/test_app_server.py tests/test_backend_preflight.py tests/test_bundle_sync.py tests/test_worker_runtime.py tests/test_stage2_redesign.py
```

Direct result:

```text
101 tests collected in 0.62s
```

This rebuts the stale CI totals in `architecture.md`, but it is important to distinguish:

- `101` collected pytest items
- `92` top-level `def test_*` functions in the same 13 files

The original architecture doc mixes file-level and item-level counting, so both numbers matter.

### DTContract usage

Direct grep found `DTContract.validate_config` references in `dt_contract.py` and validator tests, but not on the active research/package execution path:

- direct references:
  - `src/dt_builder_backend/catalog/spec/dt_contract.py`
  - `tests/test_catalog_schema_validator.py`
- active builder/package path instead goes through:
  - `src/dt_builder_backend/builder/stage1/compiler/skeleton_validator.py`
  - `src/dt_builder_backend/packages/compiler.py`
  - `src/dt_builder_backend/packages/runtime_capabilities.py`

### interaction_template and J_cost

Direct grep confirmed:

- `interaction_template` exists in backend contracts/authoring surfaces and is hardcoded to `None` on the research compile bridge in `src/dt_builder_research/pipeline_compile.py:133`.
- `runtime_cost` appears in shipped seed/config surfaces, but the live optimizer/evaluation path I checked is still driven by `dt_kpis`, `objective_weights`, `objective_specs`, and `primary_progress_metric`, not a propagated `backend_metrics`-based cost objective.

## Net assessment

Archived assessment: this file should now be treated as provenance, not as a parallel architecture document. `architecture.md` is the maintained implementation reference/commentary after the 2026-04-24 reconciliation pass, while code/tests remain the behavioral authority. The detailed bullets below remain intentionally preserved because they explain why specific sections were corrected, narrowed, or demoted, but any future claim should be verified against the live repo before being promoted back into `architecture.md`.

## Second-pass corrections to this audit

The fresh audit of `architecture_audit.md` against `architecture.md` and the live repo found that several bullets above were themselves stale, too broad, or insufficiently scoped. The notes below supersede those earlier bullets where they conflict.

### Scope and evidence corrections

- The CI-slice verification should be read as `101 collected pytest items` and `92 top-level test functions`, not as one interchangeable number.
- The direct `DTContract.validate_config` evidence is `src/dt_builder_backend/catalog/spec/dt_contract.py` plus `tests/test_catalog_schema_validator.py`; `catalog/spec/schema.py` should not have been cited as if it referenced `DTContract.validate_config`.

### Corrections to the Sections 1-4 findings

- The earlier "app-server-first" finding was too strong. `architecture.md:33` is scoped to `dt_builder_research`, not the entire repo. The real issue is the broader document framing plus later ownership claims, not that single line by itself.
- The `interaction_template` finding needed narrowing. The first-pass bullet correctly identified a research-path gap, but it overstated that as a repo-level contradiction. Backend request-native surfaces still carry `interaction_template`.
- The normalization finding was too broad against `architecture.md:272`. `_normalize_request_pack()` does not normalize `RequestPack` chain/module fields, but `pipeline_request.py` still legitimately owns the alias tables and helper functions that `pipeline_skeleton.py` imports.
- Several first-pass bullets became stale because `architecture.md` had already been corrected:
  - the `start_thread(...)` / `project_doc_max_bytes` point
  - the `_attachment_inventory` no-SHA/no-media-type point
  - the `SkeletonCandidateRecord` naming point
  - the `dataset_kinds` target-evidence point
  - the "always extends surviving objective set" fallback-objective point
- The app-server config-key bullet needed nuance. `architecture.md` describes the reasoning-effort concept correctly; the literal TOML key name `model_reasoning_effort` only appears in code, not necessarily as a missing claim in the doc.
- The seed-selection input bullet was overstated. `architecture.md` already enumerates the actual `RequestPack` fields consumed by `select_seed_bundles()`; the more precise criticism is only that the function does not use every `RequestPack` field.
- The normalization-notes bullet misread the current doc. `architecture.md` already says notes are recorded in `metadata["notes"]`; it does not claim a separate `normalization_notes` output field.

### Corrections to the Sections 5-8 findings

- The Stage-0 verifier verdict bullet became stale after `architecture.md` was updated to distinguish Stage-0 `PASS|FAIL` from Stage-1 `APPROVE|MODIFY|REJECT`.
- The Stage-1 `baseline_tps` bullet was too absolute. The live path reads `baseline_tps` from `baseline_kpis`, but those KPIs are trace-derived by default when no explicit baseline file is supplied. That makes the current doc wording imprecise, not flatly wrong.
- The `DesignLoopInputs` / `DesignLoopConfig` bullet was too broad. The active mismatch is the narrower "eliminate the previous keyword-bundle style" wording, not the whole subsection.
- The `catalog.__init__` public-surface bullet was a scope mismatch. The omitted modules (`block_schemas`, `node_contracts`) are internal modules used by runtime/code paths, but `architecture.md:626` explicitly framed that table as the public surface of `catalog/__init__.py`.
- The `DTContract` vs `formal.py` bullet overstated the issue. The document already separates `formal.py` as an implemented module; the real nuance is that `DTContract.validate_config()` uses its own `_validate_formal_properties()` path rather than the `FormalPropertyRegistry`.
- The KPI-system bullet was partly stale because `architecture.md` already reflects `14` calculator groups and `19` categories in its current form. The remaining live mismatch is narrower than the first-pass note suggested.
- The capability-skill bullet used weak evidence for the word "requirements". The stronger supported point is that only some capability skills express scoring constraints, not that the whole descriptive subsection is wrong.
- The package-first artifact-contract bullet was another scope mismatch. `architecture.md:743` is explicitly the backend `contracts/` subsection; the omitted package-contract layer is documented elsewhere in the same file under `packages/`.
- The "many handler-summary rows" bullet was under-evidenced because it did not name specific wrong rows. The more defensible findings are the adjacent specific handler/state bullets.

### Corrections to the Sections 9-16 findings

- The reconciliation bullet mixed real issues with weak examples. Not every cited historical doc still contradicts the current body in the way the first-pass audit claimed.
- The H1 bullet was wrong as written: `architecture.md:1479` already narrows H1 to workspace-root assumptions and explicitly rejects the broader hardcoded `catalog/` / `seeds/` framing.
- The `FixtureAgent` reuse finding had a miscitation. The contrast is real, but the challenged prose lives in the support-modules subsection, not the entry-points table.
- The `component_intents` bullet had bad citations in the first pass; the conclusion was directionally right, but the exact source lines were wrong.
- The `backend_metrics` / `J_cost` bullets were too strong. `backend_metrics` do propagate indirectly through `compute_dt_kpis(...)` into `dt_kpis`; the narrower supported claim is that there is still no first-class `backend_metrics` cost objective on the optimizer/scoring surface.
- The evaluation-seed bullet needed more nuance. `draft_seed` is not serialized on the research prompt path, but shipped seeds still influence behavior through `name`, `description`, `catalog_refs`, `prompt_notes`, and `recommended_skill_names`.
- The earlier blanket statement that sections `13-16` are "the least trustworthy" was broader than the evidence supports. Those sections remain the highest-risk area, but some rows in section `15` are accurate against the live repo and should not be downgraded wholesale.

## Post-Phase-10 implementation note (2026-04-25)

Phase 10 is the close-out phase. The live repo now includes:

- a deterministic Phase 10 historical-comparison module at
  `src/dt_builder_backend/mev_pbs/dataset/`
  (`relay_archive_loader.py`, `historical_comparison.py`, `dataset_schema.py`)
  with `RelayArchiveRecord` schema, `HistoricalDataGateError` /
  `HistoricalDataSchemaError` named exceptions, relay-name aliasing, and
  pure-function `compare_to_historical(synthetic_results, archive_records)`
  returning a deterministic `HistoricalComparisonReport`;
- broadened policy family in
  `src/dt_builder_backend/mev_pbs/policy_evaluator.py`:
  `PolicyFamily` enum {`conflict_aware_greedy` default,
  `conflict_aware_exact_subset`, `conflict_aware_beam_search`} with
  `ExactSubsetBudgetExceeded` budget guard and deterministic value-descending
  tie-breaks;
- three new package-scoped numeric knobs (`mev_beam_search_width`,
  `mev_beam_search_depth`, `mev_exact_subset_max_n`) added additively to
  `app_bundle/seeds/capability-mev-pbs.json` — explicitly NOT promoted to the
  canonical `parameter_registry.py`;
- a new evaluation seed `app_bundle/seeds/evaluation-mev-pbs-historical.json`
  for historical-comparison evaluation seeding (priority 7, lower than the
  default 12s evaluation seed);
- committed license-safe deterministic archive-shaped CI fixtures at
  `paper_experiments/config/part2_mev/historical/default/`
  (`archive_flashbots_shape.jsonl` + `archive_bloxroute_shape.json`) covering
  three slot numbers used by Table 4 alignment;
- the committed deterministic 2.2a result root at
  `paper_experiments/results/part2_mev/deterministic_smoke/` (eight Phase 6
  artifacts plus the new Phase 10 `historical_synthetic_per_slot.json` Table 4
  source);
- the cross-experiment paper-table generator at
  `paper_experiments/scripts/generate_paper_tables.py`, which reads
  `paper_experiments/manifest.json`, normalizes table numbering 1-5 across the
  five experiment classes, emits one JSON + one ASCII text file per table, and
  raises a named `MissingArtifactError` (not bare `FileNotFoundError`) when a
  manifest-declared result artifact is missing;
- `paper_experiments/scripts/run_part2_mev_12s.py` extended additively with
  `--policy-family {greedy,exact_subset,beam_search}` (default `greedy`),
  `--historical-comparison`, `--beam-width`, `--beam-depth`, and
  `--exact-subset-max-n` CLI flags;
- `paper_experiments/manifest.json` evolved additively to schema **1.1.0** with
  per-entry fields `live_data_source`, `license_notes`,
  `historical_fixture_path`, `deterministic_fallback`, `result_root`,
  `paper_table_slot`, and `table_source_artifacts`. Legacy v1.0.0 entries
  continue to validate without the new fields (additive contract);
- new tests `tests/test_relay_archive_loader.py` (6 tests),
  `tests/test_historical_comparison.py` (7 tests),
  `tests/test_broadened_policy_family.py` (13 tests),
  `tests/test_generate_paper_tables.py` (14 tests),
  `tests/test_manifest_phase10_schema.py` (14 tests), and gated
  `tests/test_phase10_live_mev_historical.py` (5 tests, all skip cleanly when
  the gate env is unset).

The runtime handler at `src/dt_builder_backend/runtime/handlers/mev_pbs.py`
remains greedy-only by design (Option A in the PRD); broadened-family dispatch
lives only in the harness/research-runner layer. Live archive ingestion remains
opt-in behind the existing `DT_ENGINE_RUN_HISTORICAL_MEV_BOOST` env gate.

`docs/maintenance/phase_10_completion_log.md` records the Wave 0 data-source
decision (defer; no licensed openly-redistributable archive identified within
the recorded ceilings), the achieved Phase 10 claim tier, the gap-resolution
delta against `paper_experiments/docs/experiment_deliverables_gap_analysis.md`
§9, the deterministic regression evidence, and remaining risks.
