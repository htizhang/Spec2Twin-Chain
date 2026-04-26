# revision_plans_4_21 plan-doc audit

## Scope

This document audits the planning documents under `revision_plans_4_21/` against:

- `architecture.md`
- `architecture_audit.md`
- `METHODOLOGY.md`
- the live repository state under `src/`, `tests/`, `app_bundle/`, `pyproject.toml`, and `.github/workflows/`

Explicit exclusion:

- `paper_experiments/` was excluded unless directly required by a plan claim.

Audited files:

- `00_META_PLAN.md`
- `README.md`
- `phase_1_foundations.md`
- `phase_2_methodology_core.md`
- `phase_3_three_axis_codex_expansion.md`
- `phase_4_polish_production.md`

## Method

This audit used:

- direct file-by-file local reading
- four parallel read-only `gpt-5.4` / `xhigh` review lanes
- direct repo verification commands for the most important disputed claims

## Executive summary

The `revision_plans_4_21/` plan set is ambitious and generally aligned with the repo owner’s goals, but it is not yet grounded tightly enough in the live codebase. The main recurring problems are:

1. **meta-level overclaiming**: the folder says it will close `architecture.md §15`, but multiple active items and follow-ups remain unplanned or misreferenced
2. **phase-to-phase inconsistency**: several decisions, defaults, flags, and schema-version stories disagree across files
3. **current-state drift**: some plans assume capabilities or artifacts that do not yet exist in the repo
4. **scope mismatches**: several plan items target the wrong defect because `architecture.md` has already been corrected by `architecture_audit.md`

The most problematic file is `phase_2_methodology_core.md`, because it makes mathematically strong claims about `𝒜_global`, top-K exemplars, hypervolume, and upper-level selection that are not yet adequately mapped to the live artifact model or optimizer interfaces.

## Findings by file

### README.md

- Broken internal references: the “See `00_META_PLAN.md §2.1-§2.5`” pointers at `README.md:27-31` do not match the target file, which has only `## 2. Decisions locked in` at `00_META_PLAN.md:28`.
- The source-of-truth contract is incomplete. `README.md:17` omits `architecture_audit.md`, while `00_META_PLAN.md:24` says to trust it over `architecture.md`.
- `README.md:3` overclaims that this folder fixes `architecture.md §15`. The plan set does not cover every active issue or follow-up; e.g. active issue `M2` remains open in `architecture.md:1485`, and `§15.2` / `§15.4` are not systematically covered.
- `README.md:44` overstates Phase 4 independence. Phase 4’s prompt/schema regression work depends on prompt surfaces that do not yet exist in the live repo.
- `README.md:49` and `00_META_PLAN.md:198` tell readers to hand plans to a `writing-plans` skill, but the repo-local bundle skill surface contains `planning-with-files`, not `writing-plans`.
- `README.md:50` falsely says each phase plan cross-references the exact `architecture.md §15` issue it closes. Multiple plans cite the wrong subsection or non-existent rows.
- `README.md:56` and `00_META_PLAN.md:146` say flags graduate only in or after Phase 4, but `phase_2_methodology_core.md:101` and `phase_3_three_axis_codex_expansion.md:120` make Phase 2/3 defaults flip earlier.
- `README.md:57` claims artifact schema versioning / migration, but the live research-layer artifact model does not yet have schema-version fields or migration support.
- `README.md:58` says there will be no changes to the NSGA-II kernel, but `phase_1_foundations.md:285` explicitly plans to edit `_evaluate_genomes` in `mixed_nsga2.py`.

### 00_META_PLAN.md

- `00_META_PLAN.md:24` overstates the audit relationship by saying `architecture_audit.md` confirmed “~60 drift points”; that is not what `architecture_audit.md` itself says, and it conflicts with `architecture.md:1609`.
- `00_META_PLAN.md:39` makes a false current-state claim: per-candidate isolated `codex app-server` subprocesses are not “already supported.” Live `run_build` creates one `CodexAppServerAgent`, one `thread_id`, and reuses them across the candidate loop.
- `00_META_PLAN.md:50` is internally contradictory about A4: it places always-on three-axis `J` under Phase 2 methodology alignment, but the phasing table moves it to Phase 3.
- `00_META_PLAN.md:109` assumes shipped `app_bundle/codex/config.toml` governs the research app-server path, but the live research runtime writes its own isolated config in `app_server.py`.
- `00_META_PLAN.md:141` and `README.md:57` claim run-level schema evolution / migration shims, but the live research-layer artifacts (`RunManifest`, `SkeletonCandidateRecord`) have no schema-version field.
- `00_META_PLAN.md:144` uses `--archive-selection=hypervolume`, while Phase 2 defines `--archive-strategy`.
- `00_META_PLAN.md:149` references `bench/replay.py`, but no `bench/` directory exists in the live repo.
- `00_META_PLAN.md:177` / `README.md:44` overstate phase independence; Phase 4’s F-strict plan depends on prompt infrastructure not yet present in the repo.

### phase_1_foundations.md

- `phase_1_foundations.md:7` overclaims Phase 1 telemetry: it says telemetry will validate whether `𝒜_global` and hypervolume improve runs, but those are upper-level mechanisms introduced later.
- `phase_1_foundations.md:29` scopes B1 against the wrong defect. The audited source of truth already narrows H1 to workspace-root assumptions, while the phase plan still frames it as broad installed-wheel `src/` brittleness.
- The `project_root()` sketch at `phase_1_foundations.md:40-45` changes installed-mode semantics incorrectly and contradicts its own “No hardcoded `src/` paths remain” success criterion.
- The packaged-install proof for B1 at `phase_1_foundations.md:68` is largely redundant with an existing test and still would not hit the narrowed workspace-root defect because it passes `--output-dir`.
- `phase_1_foundations.md:123` cites the wrong regression surface for B3.1: `tests/test_catalog.py` exercises the research catalog, not backend KPI registration.
- The `_build_registry()` sketch at `phase_1_foundations.md:141` is API-wrong: `ReferenceSkill` has no `.name` field, and the live registry is keyed by canonical family.
- The optimize refactor sketch at `phase_1_foundations.md:166` materially understates live `optimize.run` output/reporting surfaces.
- `phase_1_foundations.md:178` falsely says `tests/test_backend_cli.py` already exercises `optimize.run` end-to-end.
- The `_build_candidate_v2` sketch at `phase_1_foundations.md:191` drops the live `stage2_failed` branch.
- The `run_build(args)` sketch at `phase_1_foundations.md:213` changes the live public API contract; the real `run_build` is keyword-oriented and called that way from `cli.py`.
- The telemetry section points at the wrong execution file (`builder/stage2/loop/iteration.py`) and omits the real Stage 2 and runtime-engine execution files.
- The telemetry test plan assumes a nonexistent “fixture clock” and is incomplete because telemetry is opt-in while the referenced fixture path does not pass the flag.
- The proposed top-level `bench/` package is a packaging gap because current setuptools discovery only packages modules under `src/`.
- The Phase 1 artifact-schema section uses the wrong field path (`run.json.run_metadata...` vs top-level `metadata`) and documents only `run.json` + `telemetry.jsonl`, not the broader artifact surfaces the meta plan says must be versioned.
- The Phase 1 CI sketch omits the dual flag-on / flag-off rollout coverage the meta plan requires.
- The file inventory is inconsistent: it adds `.pre-commit-config.yaml` but omits it from “New files,” and says it will extend `tests/test_packaged_install.py` and `tests/test_end_to_end_fixture.py` but omits both from the modified-files list.

### phase_2_methodology_core.md

- `phase_2_methodology_core.md:5-16` and `:462-470` overclaim that Phase 2 directly implements the paper’s bi-level program. The repo’s own crosswalk still says `𝒜_global` is not implemented, top-K exemplars are simplified, upper-level selection is simplified, and three-axis coverage is only partial.
- The methodology/core math is mismatched to the live repo:
  - it assumes a three-axis hypervolume surface by default
  - it models utility over fixed axis names `J_fit/J_stab/J_cost` even though live objective IDs are arbitrary per draft
  - it derives HV reference points from `parameter_bounds`, which is the wrong domain for objective-space hypervolume
- The proposed `hypervolume` winner rule is both methodologically wrong and operationally circular: it scores a single candidate instead of a local frontier `P*_d`, and it assumes archive-aware winner choice during a live loop that only selects a winner after all candidates are built.
- The archive/test semantics are inconsistent with non-dominated merge. The plan says the archive should grow monotonically, but both the methodology and the plan’s own schema allow dominated members to be removed.
- The archive persistence model is not grounded in the live repo. The plan assumes `optimize/pareto_frontier.json` and a run-root `archive/`, but the live research path writes neither.
- The `ArchiveCandidate` shape and provenance story do not match the live Stage 2 result payloads or artifact persistence.
- The prompt integration plan would regress the current learning loop: it proposes replacing `_feedback_section()` with exemplars even though the live prompt stack and Phase 3 plan still depend on `feedback_history`.
- The code sketches are not aligned with live control flow:
  - `_build_candidate_v2` has no `archive` or `args`
  - the prompt is built before any `SkeletonDraft` exists
  - `_select_best_candidate_legacy` does not exist in live code
- The CLI/config surface is internally inconsistent:
  - `--archive-strategy` doc conflicts with later `auto` default wording
  - no semantics are defined when archive flags are passed while the archive is disabled
  - `DT_EXEMPLAR_TOP_K` is introduced with no live wiring
- The schema / rollout story is contradictory:
  - Phase 1 already claims artifact schema `v2`
  - Phase 2 also claims `v2`
  - Phase 3 bumps to `v3`
  - the live research layer still has no schema-version / migration support
- The plan adds run-level archive artifacts but never says how they surface through `BuildResult` or the deliverables manifest, even though the live repo has explicit fixed deliverables and tests that assert them.
- The test strategy is incomplete:
  - no explicit `tests/test_cli.py` or `tests/test_run_ledger.py` updates despite adding public flags and archive surfaces
  - several named future test files do not exist
  - the FixtureAgent-based prompt-stability claim is overstated because FixtureAgent does not validate prompt text, only stage-based payload order
- `phase_2_methodology_core.md:464` misreferences `architecture.md`: the methodology-gap rows live in `§15.5`, not `§15.1`.

### phase_3_three_axis_codex_expansion.md

- No strong file-local contradictions surfaced that were isolated to `phase_3_three_axis_codex_expansion.md` alone, but it is implicated by cross-file inconsistencies:
  - it makes `--three-axis` default `always` at Phase 3 exit, which conflicts with the meta/README flag-graduation rule
  - it still assumes the Phase 2 archive/exemplar substrate will be available as described, which the Phase 2 audit found to be under-specified against the live artifact model
  - it depends on `feedback_history`-based prompt integration that the Phase 2 plan would replace

### phase_4_polish_production.md

- `phase_4_polish_production.md:684` understates the B7 test fallout by limiting it to minor updates in `tests/test_backend_packages.py`. Fresh verification found other live tests still tied to the legacy lane and `compatibility_lane` surfaces B7 wants to delete, including `tests/test_blocksim_part1_wrapper.py`, `tests/test_blocksim_parameter_surface.py`, and `tests/test_pipeline.py`.
- Phase 4’s F-strict prompt/schema regression work depends on prompt surfaces and helper scripts that do not yet exist in the live repo:
  - no `get_schema`-style prompt registry
  - no `scripts/update_prompt_schemas.py`
  - no `tests/test_prompt_schema_snapshots.py`
- The “Phase 4 is largely independent” framing in README/meta is therefore not supported by the live prompt infrastructure Phase 4 itself assumes.

## Cross-file consistency issues

- The plan set is inconsistent about when flags graduate to default-on.
- It is inconsistent about which phase owns always-on three-axis `J`.
- It is inconsistent about the archive flag name (`archive-selection` vs `archive-strategy`).
- It overclaims exact mapping to `architecture.md §15` even when the referenced issues live in `§15.5` or outside `§15`.
- It uses `architecture_audit.md` as a higher-order source of truth in one place but omits it from the source tables elsewhere.

## Direct verification notes

Directly verified during this audit:

- `revision_plans_4_21/README.md` references `00_META_PLAN.md §2.1-§2.5`, but `00_META_PLAN.md` does not expose numbered subsections under section 2.
- Live `run_build` uses one `CodexAppServerAgent`, one `thread_id`, and a sequential candidate loop.
- No repo-local `writing-plans` skill exists under `app_bundle/skills/`.
- No `bench/` directory exists in the live repo.
- Existing tests already pin multiple artifact/CLI/runtime surfaces that the plans undercount.

## Net assessment

The plan set is useful as a strategic brainstorming artifact, but it is not yet implementation-ready. The main reasons are:

- it is not consistently synchronized with the corrected `architecture.md` / `architecture_audit.md` state
- Phase 2 is under-specified against the live artifact model and overclaims methodological fidelity
- Phase 1 and Phase 4 undercount downstream test and packaging fallout
- several cross-file defaults, flag names, and sequencing rules disagree

Before implementation planning, the folder should first be normalized so that:

1. every source-of-truth table includes `architecture_audit.md`
2. every claimed `architecture.md §15` closure points to the right section
3. flag names/defaults are made consistent across all files
4. Phase 2 is rewritten around the live Stage-2/result/artifact surfaces rather than idealized archive objects
5. Phase 1 and Phase 4 expand their test/package impact inventories to match the current repo.

## Second-pass corrections to this audit

This section records the fresh re-audit of `plan_docs_audit.md` itself. The purpose is to preserve the first-pass trail while narrowing or correcting claims that were too broad, weakly evidenced, or miscited.

### Top-level framing corrections

- The `README.md §2.1-§2.5` point was overstated. The references are informally labeled rather than literally broken: `README.md:27-31` does map to the five numbered decisions under `00_META_PLAN.md:32-41`.
- The “one `CodexAppServerAgent`, one `thread_id`, sequential candidate loop” point needs nuance. That is the main live path, but `run_build` also accepts an injected `AgentSession`, and worker/redesign flows can open additional sessions. The stronger claim is that the meta plan overstates **already-supported per-candidate isolation** in the current default pipeline.
- The `writing-plans` point needs to be read as a **skill-name / alias mismatch**, not as absence of any planning workflow. The repo-local bundle does contain `planning-with-files`.
- The source-of-truth inconsistency is real, but only `00_META_PLAN.md:11-20` is a true source-of-truth table. `README.md:17-23` is a bullet list, not another formal table.

### README.md / 00_META_PLAN.md corrections

- The `§15.4` example under the broad overclaim bullet was weak. The stronger support is still `architecture.md:1485` (`M2`) plus the `§15.2` follow-up items at `architecture.md:1491-1495`.
- The “Phase 4 is largely independent” criticism was too absolute. The plan set does contain an explicit qualifier that only some Phase 4 work is blocked on Phase 2; the stronger claim is that Phase 4’s prompt-schema and boundary-regression work still assumes infrastructure not yet implemented.
- The schema-version bullets should be read as **forward-looking planning claims** that are not yet grounded in the live research-layer artifact model, not as false statements about current code.
- The NSGA-II kernel bullet overread the non-goal text. The stronger supported point is that the plans do propose edits inside `mixed_nsga2.py`, even though the meta plan only forbids replacing NSGA-II with a different optimizer.
- The `bench/replay.py` absence is a valid live-state gap, but it is best framed as an ungrounded planned surface rather than a flaw in the existence of the planning item itself.

### phase_1_foundations.md corrections

- The Phase 1 telemetry bullet was too strong. The file says Phase 1 provides instrumentation needed to validate later Phase 2 mechanisms; it does not literally claim Phase 1 telemetry already measures `𝒜_global` or hypervolume.
- The `optimize.run` and `_build_candidate_v2` sketch criticisms should be read as **under-specification / risk** rather than hard contradictions. Those sketches are schematic, so the more defensible point is that they omit important live branches and outputs that any implementation will need to preserve.
- The artifact-schema field-path issue also needs nuance: `run.json.run_metadata` is a proposed migrated target within the plan set, not merely a mistaken reading of the current live schema. The stronger criticism is that the migration path is under-explained and incompletely scoped relative to the meta plan’s broader schema-evolution contract.

### phase_2_methodology_core.md corrections

- Several Phase 2 criticisms remain strong:
  - the live repo still lacks the archive/artifact/provenance surfaces the plan assumes
  - the plan’s hypervolume / winner-selection story is still under-specified against the live loop
  - the test and rollout plans still undercount the real integration surface
- But some first-pass bullets were too absolute:
  - the three-axis HV critique should be read as **three-axis-biased and under-specified for subset/1D cases**, not as fully hardcoded to three-axis only
  - the “operationally circular” critique of the hypervolume winner rule outran the text; the stronger criticism is that the rule is mathematically underspecified and not clearly reconciled with the live post-build winner-selection point
  - the archive-candidate mismatch is narrower than first stated because live Stage 2 already carries several of the fields the plan wants; the real gap is persistence/provenance across the research-layer archive design
  - the `DT_EXEMPLAR_TOP_K` bullet should be read as under-wired and under-specified, not simply invalid because the current repo has not implemented it yet
  - the “extra archive artifacts must become deliverables” bullet was too strong; the more defensible point is that the plan never explains how new archive artifacts relate to the current fixed deliverables/reporting surfaces
  - the FixtureAgent point should be narrowed to: it does not validate prompt text/shape directly, so it is weaker evidence than the plan implies for exemplar-prompt stability

### phase_3_three_axis_codex_expansion.md corrections

- The first-pass claim that no strong file-local contradictions surfaced was too soft. There are at least two concrete file-local inconsistencies:
  - Phase 2 is described as blocking in some places, while fallback behavior without `𝒜_global` is documented later
  - the claimed future agent-catalog count is internally inconsistent with the enumerated totals

### phase_4_polish_production.md corrections

- The B7 fallout point remains valid, but the original bullet was too narrow in one place and too broad in another. The stronger form is:
  - the plan correctly anticipates a broad caller inventory
  - but it still understates the real legacy-lane test fallout visible in the current repo
- The F-strict prompt/schema bullet should be narrowed. The live repo already has prompt/schema infrastructure; what it lacks are the specific snapshot-registry helpers and tests proposed by the plan.

### Net-assessment correction

- The first-pass net assessment is directionally correct, but a few of its reasons were broader than the evidence supports. The most stable conclusion after the second pass is:
  - the plan set is still not implementation-ready
  - the strongest reasons are Phase 2’s mismatch to the live artifact/result model, Phase 1 and Phase 4’s undercounted integration fallout, and cross-file inconsistencies in defaults/flags/references
  - some first-pass criticisms should be read as **narrowing edits needed**, not wholesale invalidation of the affected sections

## Final verification addendum

This final addendum records the extra direct verification pass run after the second-pass review:

- `README.md:27-31` uses informal `§2.1-§2.5` references, but they do map directly to the five numbered decisions under `00_META_PLAN.md:32-41`. The issue is imprecise labeling, not a missing target.
- The live default research path is still one top-level `CodexAppServerAgent`, one `thread_id`, and a sequential candidate loop. The narrower correction is that injected `AgentSession` and some worker/redesign flows make the earlier “flatly false” wording too strong.
- There is no repo-local skill literally named `writing-plans`, but there **is** a repo-local planning workflow skill, `planning-with-files`, under `app_bundle/skills/`.
- No `bench/` directory exists in the live repository.

These checks reinforce the second-pass pattern:

- several first-pass findings remain correct in substance
- some needed narrowing from “contradiction” to “imprecise / weakly evidenced / forward-looking”

## Supplemental direct verification addendum

One additional direct verification pass was run after the second-pass corrections to confirm the highest-impact narrowed claims:

- `README.md:27-31` is best described as **informal section labeling**, not a missing target. The five references map cleanly to the five numbered decisions in `00_META_PLAN.md:32-41`.
- The live baseline agent catalog under `app_bundle/codex/agents/` is `4` TOMLs:
  - `component_author.toml`
  - `evaluation_reviewer.toml`
  - `redesign_reviewer.toml`
  - `request_planner.toml`
- There is still no repo-local skill literally named `writing-plans`; the only repo-local planning workflow skill present is `planning-with-files`.
- The prompt-schema snapshot surfaces proposed by Phase 4 still do not exist in the live repo:
  - `tests/fixtures/prompt_schemas/`
  - `tests/test_prompt_schema_snapshots.py`
  - `scripts/update_prompt_schemas.py`
- The stronger Phase 3 / Phase 4 criticisms remain supported by direct reads:
  - `phase_3_three_axis_codex_expansion.md` contains a real internal contradiction between Phase-2-blocking language and later fallback-without-archive language, and its future agent-catalog count is internally inconsistent.
  - `phase_4_polish_production.md` still underestimates the B7 legacy-lane fallout and still assumes prompt-schema helper surfaces that are not present today.

This extra pass did not overturn the current net assessment. It reinforces that the revised audit should be read as:

- stable on the big-picture conclusion
- corrected on earlier over-broad wording
- now backed by one more round of direct command evidence

## Quantified verification addendum

One more direct verification pass was run to quantify the strongest surviving claims:

- The live shipped Codex-agent baseline under `app_bundle/codex/agents/` is exactly `4` TOMLs:
  - `component_author.toml`
  - `evaluation_reviewer.toml`
  - `redesign_reviewer.toml`
  - `request_planner.toml`
- The current legacy-lane footprint is still large in the live repo:
  - `compatibility_lane` appears `88` times across the checked `tests/`, `src/dt_builder_backend/app/`, and `src/dt_builder_backend/packages/` slices
  - `run_structured_stage1_pipeline` appears `3` times across that same checked surface
- The specific prompt-schema helper surfaces proposed by Phase 4 are still absent:
  - `tests/fixtures/prompt_schemas/` → absent
  - `tests/test_prompt_schema_snapshots.py` → absent
  - `scripts/update_prompt_schemas.py` → absent
  - `PromptManager.get_schema(...)` → absent from `src/dt_builder_research/prompts.py`
  - `build_architecture_critic_prompt(...)` → absent from `src/dt_builder_research/prompts.py`
  - `build_pareto_analyst_prompt(...)` → absent from `src/dt_builder_research/prompts.py`

These counts strengthen two practical conclusions already present in the audit:

- the Phase 4 B7 retirement/test-fallout scope is materially larger than a “minor update” story suggests
- the Phase 4 F-strict prompt-schema plan is still targeting helper/test infrastructure that does not exist in the current repo

## Coverage verification addendum

One final direct verification pass checked two remaining planning-scope questions:

- The current `architecture.md §15.2` follow-up items are still uncovered by the `revision_plans_4_21/` folder as written. Direct fixed-string checks found no matches for:
  - `gated live outer-loop smoke`
  - `prompt-pack cleanup`
  - `Richer capability and evaluation seed templates`
  - `candidate_budget=2`
- The Phase 2 archive assumptions are still not grounded in the live research-layer artifact surfaces:
  - the plans assume run-root `archive/` artifacts under `phase_2_methodology_core.md:80-88`
  - the live research layer exposes fixed deliverables through `src/dt_builder_research/pipeline.py:920-943`
  - `BuildResult` and `RunManifest` currently expose no archive-specific fields beyond the existing deliverables/run-root surfaces in `src/dt_builder_research/contracts.py:529-570`

This strengthens two already-recorded conclusions:

- the meta/README claim that the folder closes `architecture.md §15` is still too broad
- Phase 2 still needs a more concrete integration story for archive artifacts and how they surface through the live research-layer outputs

## Artifact-surface verification addendum

One more direct verification pass checked the exact live research-layer output surfaces that Phase 2 would need to extend:

- `RunManifest` currently exposes:
  - `best_candidate_index`
  - `best_candidate_dir`
  - `deliverables`
  - `metadata`
  - but no archive-specific fields
  - see `src/dt_builder_research/contracts.py:529-549`
- `BuildResult` currently exposes:
  - fixed path outputs such as `run_manifest_path`, `request_pack_path`, `compiled_package_path`, `deliverables_manifest_path`, `summary_path`
  - `best_candidate_index`
  - `compile_report`, `optimization_summary`, `candidate_summaries`
  - but no archive-specific fields
  - see `src/dt_builder_research/contracts.py:556-573`
- The live pipeline still writes a fixed deliverables set through `src/dt_builder_research/pipeline.py:920-943`, and the current end-to-end fixture test locks that exact set in `tests/test_end_to_end_fixture.py:73-91`.

This makes the Phase 2 integration gap more concrete:

- adding run-root archive artifacts is not just a storage/layout change
- it also requires an explicit decision about whether archive outputs remain sidecar files or become part of the research-layer manifest/result contract

## Phase 3/4 verification addendum

One more direct verification pass sharpened two of the surviving conclusions:

- The `phase_3_three_axis_codex_expansion.md` contradiction is not just a cross-file implication; it is directly visible inside the file:
  - multiple lines describe Phase 2 as blocking / required (`phase_3_three_axis_codex_expansion.md:19`, `:39`)
  - a later risk row says D1/D2/D4 can fall back to an empty exemplar list when `𝒜_global` is absent (`phase_3_three_axis_codex_expansion.md:592`)
  - the file therefore mixes “Phase 2 must be in place” with “Phase 3 can still proceed without it”
- The `phase_4_polish_production.md` prompt-schema dependency gap is fully command-backed now:
  - the plan explicitly calls for `tests/fixtures/prompt_schemas/`, `tests/test_prompt_schema_snapshots.py`, `scripts/update_prompt_schemas.py`, and `PromptManager.get_schema(...)`
  - all four are still absent in the live repo
  - `PromptManager` currently exposes `build_request_pack_prompt(...)` and `build_skeleton_draft_prompt(...)`, but no `get_schema(...)`, `build_architecture_critic_prompt(...)`, or `build_pareto_analyst_prompt(...)`

This strengthens the earlier audit language in two ways:

- `phase_3_three_axis_codex_expansion.md` does have at least one clear file-local contradiction
- `phase_4_polish_production.md` is still planning against prompt/schema infrastructure that is not yet present today

## Plan-internal consistency addendum

One further direct verification pass checked a few of the most concrete plan-internal consistency claims:

- The `phase_1_foundations.md` file-inventory mismatch remains directly supported:
  - the plan introduces `.pre-commit-config.yaml` under `phase_1_foundations.md:376`
  - `.pre-commit-config.yaml` is still absent in the live repo
  - the “New files” list at `phase_1_foundations.md:450` does not include it
- The `phase_2_methodology_core.md` proposed test/file surface remains largely hypothetical:
  - `tests/test_pipeline_phase2.py` → absent
  - `tests/test_live_phase2_end_to_end.py` → absent
  - `tests/test_pipeline_ranking.py` → absent
  - `tests/test_prompts_exemplars.py` → absent
  - `tests/test_pareto_archive_properties.py` → absent
- The `phase_1_foundations.md:123` criticism is still well grounded: the cited `tests/test_catalog.py` surface is a research-catalog test file, with `test_reference_catalog_loads_seed_templates()` and `test_render_parameter_surface_includes_registry_discrete_choices()`, not a backend KPI-registration regression surface.

This reinforces that several of the strongest `phase_1` / `phase_2` findings are not just architectural objections; they are also simple file-level consistency problems inside the plan set itself.

## §15 coverage verification addendum

One final direct verification pass checked the specific `architecture.md §15` coverage claim from the plan-folder README/meta surfaces:

- `architecture.md §15.1` still contains active issue `M2`:
  - `Custom-component validator is hardened, not a true sandbox`
  - see `architecture.md:1485`
- `architecture.md §15.2` still contains three follow-up items:
  - `gated live outer-loop smoke` with `candidate_budget=2`
  - `prompt-pack cleanup`
  - `Richer capability and evaluation seed templates`
  - see `architecture.md:1491-1495`
- Direct fixed-string checks over `revision_plans_4_21/*.md` found no matches for those items anywhere in the planning folder **except** in `plan_docs_audit.md` itself.

This keeps one first-pass conclusion firmly supported:

- the README/meta claim that the `revision_plans_4_21/` folder closes `architecture.md §15` is still too broad against the current live plan set

## Phase 2 semantics verification addendum

One more direct verification pass sharpened two of the remaining Phase 1 / Phase 2 findings:

- The `phase_1_foundations.md:123` criticism remains directly grounded:
  - `tests/test_catalog.py` contains `test_reference_catalog_loads_seed_templates()` and `test_render_parameter_surface_includes_registry_discrete_choices()`
  - that is a research-catalog test surface, not a backend KPI-registration regression surface
- The Phase 2 archive semantics are internally mixed in exactly the way the audit says:
  - the plan defines non-dominated archive behavior and marginal HV helpers in `phase_2_methodology_core.md:72`, `:95`, `:141`, and `:185`
  - but later tells `tests/test_pipeline_phase2.py` to assert the archive “grows monotonically” in `phase_2_methodology_core.md:371`
  - while the same file separately frames monotonicity as a hypervolume property at `phase_2_methodology_core.md:437`

This makes the current audit wording more durable:

- the `tests/test_catalog.py` citation problem is not just a subjective scope complaint
- the archive-monotonicity criticism is not only inferred from the methodology; the Phase 2 file itself mixes the concepts

## Source-table and agent-count verification addendum

One more direct verification pass confirmed two remaining concrete inconsistencies:

- The source-of-truth omission is still asymmetric:
  - `README.md:17-23` still omits `architecture_audit.md`
  - `00_META_PLAN.md:24` still tells readers to trust `architecture_audit.md` over `architecture.md`
  - that mismatch remains a clean documentation inconsistency inside the planning folder itself
- The Phase 3 future agent-catalog count is still internally inconsistent:
  - live baseline is `4` shipped Codex agent TOMLs (`architecture.md:977`)
  - `phase_3_three_axis_codex_expansion.md:553` lists `7` new agent TOMLs
  - `phase_3_three_axis_codex_expansion.md:603` still says this expands the catalog to `9`
  - the arithmetic from the document’s own terms is `4 + 5 + 2 = 11`, not `9`

This strengthens two first-pass findings that remain fully intact:

- the planning-folder source-of-truth contract is still inconsistent
- `phase_3_three_axis_codex_expansion.md` still contains a hard numeric inconsistency around the future agent catalog size

## Planned-file presence verification addendum

One more direct verification pass checked the concrete planned-file claims that were still most actionable:

- `.pre-commit-config.yaml` is still absent in the live repo, while `phase_1_foundations.md:376` introduces it and `phase_1_foundations.md:450` still omits it from the listed “New files.”
- The following Phase 2 proposed test files are all still absent in the live repo:
  - `tests/test_pipeline_phase2.py`
  - `tests/test_live_phase2_end_to_end.py`
  - `tests/test_pipeline_ranking.py`
  - `tests/test_prompts_exemplars.py`
  - `tests/test_pareto_archive_properties.py`

This reinforces two practical conclusions already in the audit:

- the Phase 1 file-inventory mismatch is a direct file-level inconsistency, not just an architectural concern
- the Phase 2 plan still names a substantial future test surface that does not yet exist, so its rollout/testing story remains aspirational rather than repo-grounded

## Reference-distribution addendum

One more direct verification pass checked how the planning folder actually distributes its references to `architecture_audit.md` and the still-open `architecture.md §15.2` follow-up items:

- Among the real plan files, `architecture_audit.md` currently appears only in:
  - `00_META_PLAN.md`
- It does **not** appear in:
  - `README.md`
  - `phase_1_foundations.md`
  - `phase_2_methodology_core.md`
  - `phase_3_three_axis_codex_expansion.md`
  - `phase_4_polish_production.md`
- The current `architecture.md §15.2` follow-up strings:
  - `gated live outer-loop smoke`
  - `prompt-pack cleanup`
  - `Richer capability and evaluation seed templates`
  - `candidate_budget=2`
  appear nowhere in the real plan docs; they only appear in `plan_docs_audit.md`.

This makes the source-of-truth and coverage problem even more concrete:

- the planning folder is not yet uniformly oriented around the corrected audit surface
- the still-open `§15.2` follow-up items remain audit-noted but not plan-owned

## Traceability verification addendum

One more direct verification pass checked two remaining traceability details:

- `00_META_PLAN.md` is still the **only** real plan file that mentions `architecture_audit.md`; the rest of the plan set still does not cite the corrected audit surface directly.
- `phase_2_methodology_core.md:464` still misstates its closure target:
  - it says `§15.1` closes A1/A2/A3/A5 rows
  - but the methodology-gap rows actually live in `architecture.md §15.5`
  - `architecture.md §15.1` is the active-issues table, while `architecture.md §15.5` is the paper-methodology gap section

This keeps the traceability criticism active in a more specific form:

- the folder is not just missing some references
- it also still points one of its biggest methodology plans at the wrong architecture-document section

## Flag-policy verification addendum

One more direct verification pass sharpened the remaining flag/default and Phase-4-independence claims:

- The archive-flag inconsistency remains directly supported:
  - `00_META_PLAN.md:144` still uses `--archive-selection=hypervolume`
  - `phase_2_methodology_core.md:172` and `:388` use `--archive-strategy`
- The default-graduation inconsistency also remains direct:
  - `README.md:56` and `00_META_PLAN.md:146` still say flags graduate in or after Phase 4
  - `phase_3_three_axis_codex_expansion.md:120` still makes `--three-axis` default `always` at Phase 3 exit
- The “Phase 4 is largely independent” criticism is best read in its narrowed form:
  - README/meta are not claiming absolute independence
  - but they still understate the importance of the prompt-schema/helper infrastructure that Phase 4 itself assumes and that the live repo still lacks

This leaves the flag-policy conclusion intact in a refined form:

- the plans still disagree on flag names and default-graduation timing
- the Phase 4 independence story still needs tighter qualification against its actual implementation prerequisites

## Audit-counts verification addendum

One more direct verification pass checked the specific `~60 drift points` language in `00_META_PLAN.md` against the live audit surfaces:

- `00_META_PLAN.md:24` still says `architecture_audit.md` confirmed `~60 drift points`
- the live implementation-side audit trail in `architecture.md` currently says:
  - `44 issues/gaps` were identified
  - `43` were confirmed and incorporated
  - see `architecture.md:1605` and `architecture.md:1609`
- `architecture_audit.md` itself does not state a `~60` count

This keeps the count-overstatement criticism fully supported:

- the meta plan is still overstating the size of the confirmed `architecture.md` drift relative to the live audit documents

## Section-reference verification addendum

One more direct verification pass sharpened the section-reference problem:

- `phase_2_methodology_core.md:464` still says `§15.1` closes `A1/A2/A3/A5`
- but the live `architecture.md` places the methodology-gap material under:
  - `§15.5` at `architecture.md:1505`
  - with the relevant gap rows beginning at `architecture.md:1511`
- `§15.1` is the active-issues table at `architecture.md:1475`

This keeps the section-reference criticism fully supported:

- the Phase 2 methodology plan still points one of its biggest closure claims at the wrong section of `architecture.md`

## Legacy-lane footprint addendum

One more direct verification pass quantified the live legacy-lane surface relevant to the B7 retirement plan:

- Across the checked `tests/`, `src/dt_builder_backend/app/`, and `src/dt_builder_backend/packages/` slices:
  - `compatibility_lane` appears in `11` Python files and `88` total occurrences
  - `run_structured_stage1_pipeline` appears in `2` Python files and `3` total occurrences
- The concrete file set confirms that the fallout is not confined to a tiny caller surface:
  - tests: `tests/test_blocksim_parameter_surface.py`, `tests/test_pipeline.py`, `tests/test_blocksim_part1_wrapper.py`
  - backend packages: `authoring_contracts.py`, `compiler.py`, `components.py`, `evaluation.py`, `redesign.py`, `scoring.py`, and pilot/benchmark helpers
  - backend package pipeline: `src/dt_builder_backend/packages/pipeline.py`

This strengthens the B7 conclusion in a more measurable way:

- the legacy-lane retirement scope is not just “broader than minor”
- it is still spread across a double-digit file surface in the live repo

## Archive-surface absence addendum

One more direct verification pass checked the exact live research-layer archive surface:

- In the checked research-layer contract and ledger files:
  - `src/dt_builder_research/contracts.py`
  - `src/dt_builder_research/run_ledger.py`
  there are still no archive-specific field names or helpers analogous to `archive_dir`, archive manifest fields, or archive-specific `BuildResult` / `RunManifest` members.
- In the checked end-to-end tests:
  - `tests/test_end_to_end_fixture.py`
  - `tests/test_run_ledger.py`
  the only archive-like wording is the candidate archive directory name in `test_run_ledger_creates_candidate_archive_and_root_mirror_dirs`; there is still no assertion surface for a run-root archive contract.

This reinforces the earlier Phase 2 integration criticism in a simpler form:

- the live research layer still has no explicit archive contract surface
- Phase 2 still needs to define whether archive outputs are just extra files on disk or part of the formal result/manifest API

## Agent-catalog arithmetic addendum

One more direct verification pass tightened the Phase 3 future-agent-count issue into a simple arithmetic inconsistency:

- Live shipped Codex-agent baseline = `4` TOMLs under `app_bundle/codex/agents/`
- `phase_3_three_axis_codex_expansion.md:553` explicitly lists `7` new agent TOMLs
- `phase_3_three_axis_codex_expansion.md:603` still says this expands the catalog to `9` and even writes the expression `4 existing + 5 new D1–D5 + 2 bootstrap`
- The document’s own arithmetic is therefore:
  - `4 + 5 + 2 = 11`
  - not `9`

This is stronger than a generic “count drift” complaint:

- the file currently contains a direct numeric inconsistency between its own enumeration and its own stated total

## Prompt-builder verification addendum

One more direct verification pass quantified the live prompt-builder surface behind the Phase 4 F-strict assumptions:

- `src/dt_builder_research/prompts.py` currently defines exactly **two** `build_*` methods:
  - `build_request_pack_prompt(...)`
  - `build_skeleton_draft_prompt(...)`
- The following planned prompt-builder helpers are still absent:
  - `build_architecture_critic_prompt(...)`
  - `build_pareto_analyst_prompt(...)`
  - `build_stability_cost_proposer_prompt(...)`
  - `build_constraint_domination_explainer_prompt(...)`
  - `build_redesign_diagnostician_prompt(...)`
- `PromptManager.get_schema(...)` is also still absent.

This makes the Phase 4 prompt-schema criticism even more concrete:

- the live repo does not just lack snapshot fixtures/tests
- it still lacks the broader prompt-builder surface that the Phase 3/4 plans assume will exist by the time F-strict lands

## §15 reference-map addendum

One more direct verification pass clarified how the planning folder actually references `architecture.md §15`:

- The folder is not uniformly silent about `§15`; instead, it references different subsections inconsistently:
  - `00_META_PLAN.md` source table names `§15.1` active issues and `§15.5` paper-methodology gaps
  - `phase_1_foundations.md` cites `§15.1 H1`, `§15.1 M3`, and `§15.4`
  - `phase_2_methodology_core.md` still says `§15.1` closes A1/A2/A3/A5, while also saying `§15.5` marks them implemented
  - `phase_3_three_axis_codex_expansion.md` points to `§15.5`
  - `phase_4_polish_production.md` points repeatedly to `§15.1`
- What remains unsupported is the broad README/meta framing that the folder “fixes `architecture.md §15`” as a whole:
  - the live follow-up items in `§15.2`
  - and active issue `M2` in `§15.1`
  are still not owned by the real plan docs

This refines the earlier coverage criticism:

- the problem is not absence of `§15` references in general
- it is inconsistent and incomplete `§15` coverage across the plan set

## §15.1 row-target addendum

One more direct verification pass sharpened the `phase_4_polish_production.md` closeout language:

- `phase_4_polish_production.md:702` still says to close the remaining `architecture.md §15.1` rows:
  - `H1`
  - `M1`
  - `M3`
  - `M4`
  - `M5`
  - `dual-lane drift`
  - `schema regression`
- But the live `architecture.md §15.1` table only contains:
  - `H1`, `H2`, `H3`, `H6`, `H7`
  - `M1`, `M2`, `M3`, `M4`, `M5`
  - `L1-L13`
- So the Phase 4 checklist is mixing:
  - real `§15.1` row IDs (`H1`, `M1`, `M3`, `M4`, `M5`)
  - with non-row labels (`dual-lane drift`, `schema regression`)

This sharpens the section-reference problem further:

- some plan-doc `§15.1` closure claims are not just pointed at the wrong subsection
- they also name closure targets that do not exist as literal rows in the current `§15.1` table

## M2 coverage verification addendum

One more direct verification pass checked the still-open `M2` issue from `architecture.md §15.1`:

- `architecture.md:1485` still lists:
  - `M2 | Custom-component validator is hardened, not a true sandbox`
- Across the real `revision_plans_4_21/*.md` plan files, direct fixed-string checks found `M2` and the associated wording only in:
  - `plan_docs_audit.md`
- They do **not** appear in:
  - `README.md`
  - `00_META_PLAN.md`
  - `phase_1_foundations.md`
  - `phase_2_methodology_core.md`
  - `phase_3_three_axis_codex_expansion.md`
  - `phase_4_polish_production.md`

This strengthens the broader `§15`-coverage criticism in a specific way:

- active issue `M2` is still audit-noted but not plan-owned anywhere in the actual plan set

## Phase 2 test-surface omission addendum

One more direct verification pass checked the concrete live test surfaces against the Phase 2 plan’s proposed new public behavior:

- `phase_2_methodology_core.md` still introduces:
  - new CLI flag surface (`--archive-strategy`, `DT_EXEMPLAR_TOP_K`)
  - new archive/reporting artifacts
  - migration/versioning work
- But direct fixed-string checks confirm the file still does **not** mention:
  - `tests/test_cli.py`
  - `tests/test_run_ledger.py`
  - `BuildResult`
  - `deliverables_manifest_path`
  - `best_candidate_index`
- The live repo already has those concrete surfaces:
  - CLI regression surface in `tests/test_cli.py`
  - ledger/deliverables surface in `tests/test_run_ledger.py`

This strengthens one of the earlier Phase 2 criticisms:

- the omission of `tests/test_cli.py` and `tests/test_run_ledger.py` is not hypothetical
- it is a direct mismatch between the plan’s proposed public/archive-facing changes and the live regression surfaces already available in the repo

## Phase 4 row-target and backend-cli addendum

One more direct verification pass sharpened two remaining file-level claims:

- The `phase_4_polish_production.md` `§15.1` closeout wording is still over-specific in the wrong way:
  - `phase_4_polish_production.md:421`, `:687`, and `:702` still speak about closing a `dual-lane drift row` and `schema regression` under `architecture.md §15.1`
  - but the live `architecture.md §15.1` table has no literal rows with those names
  - the exact current row set is `H1`, `H2`, `H3`, `H6`, `H7`, `M1`, `M2`, `M3`, `M4`, `M5`, and `L1-L13`
- The `tests/test_backend_cli.py` scope is also now directly pinned:
  - the file contains parser/helper-focused tests such as `test_backend_cli_parser_exposes_expected_commands`, `test_fit_report_for_package_preserves_build_command_schema`, `test_custom_component_summary_preserves_expected_output_shape`, and helper-source invariants
  - it still does **not** provide an end-to-end `optimize.run` execution surface

This strengthens two earlier criticisms:

- the Phase 4 checklist is still naming some `§15.1` closure targets that are not literal rows
- the `phase_1_foundations.md:178` criticism of `tests/test_backend_cli.py` remains directly supported by the current test file contents

## Exact-issue-mapping addendum

One more direct verification pass checked the README promise that *each phase plan cross-references the exact `architecture.md §15` issue it closes*:

- `phase_1_foundations.md` does cite concrete issue IDs / rows:
  - `§15.1 H1`
  - `§15.1 M3`
  - `§15.4`
- `phase_2_methodology_core.md` does **not** do that cleanly:
  - it talks about closing `A1/A2/A3/A5`
  - then points those closures at `§15.1`
  - even though those methodology-gap items live under `§15.5`
- `phase_3_three_axis_codex_expansion.md` only points broadly to `§15.5` for a bundle of items; it does not cross-reference exact issue rows in the sense the README claims
- `phase_4_polish_production.md` mixes exact row IDs (`M1`, `M3`, `M4`, `M5`) with non-row labels (`dual-lane drift`, `schema regression`)

This leaves the README claim too strong in a more precise way:

- the plans do reference `architecture.md §15`
- but they do **not** consistently cross-reference the exact issue/row they close

## H1 narrowing addendum

One more direct verification pass strengthened the narrowed reading of the H1/workspace-root issue:

- The live research path already has install-aware pieces in place:
  - `src/dt_builder_research/backend.py:9-13,23` explicitly says installed-package mode falls back to `Path.cwd()` as workspace root
  - `src/dt_builder_research/catalog.py:49-56` resolves the installed backend catalog module and uses `app_bundle_layout(__file__)` for seeds
  - `src/dt_builder_backend/_paths.py:44-65` already provides install-aware bundle resolution
- The Phase 1 packaged-install proof still does not directly hit the narrowed workspace-root defect:
  - the plan cites that proof at `phase_1_foundations.md:68`
  - the existing packaged-install smoke path still passes `--output-dir` in `tests/test_packaged_install.py:158`

This keeps the narrower H1 criticism well supported:

- the remaining issue is not generic installed-wheel `src/` brittleness
- it is the more specific workspace-root / default-output-root behavior that survives after the install-aware path fixes already in the repo

## Phase 2 implementation-surface addendum

One more direct verification pass checked the exact live research-layer implementation surface for the planned Phase 2 archive features:

- In the checked live files:
  - `src/dt_builder_research/cli.py`
  - `src/dt_builder_research/pipeline.py`
  - `src/dt_builder_research/contracts.py`
  direct searches found no occurrences of:
  - `ParetoArchive`
  - `archive_strategy`
  - `--enable-global-archive`
  - `DT_EXEMPLAR_TOP_K`
- Those names currently exist only in the planning documents, not in the live research-layer implementation surface.

This strengthens the Phase 2 gap in a very direct way:

- the archive/exemplar feature set is still not just incomplete
- it is entirely absent from the current top-level research-layer CLI / pipeline / contract surface

## File-count sanity addendum

One more direct verification pass narrowed the file-inventory criticism:

- `phase_1_foundations.md` still has a real inventory problem, but it is **not** that the stated count is wrong:
  - `**New files (7):**` does enumerate `7` items
  - the real issue is that `.pre-commit-config.yaml` is introduced elsewhere in the plan but omitted from that list
- `phase_2_methodology_core.md`’s `**New files (7):**` block is internally consistent: it still lists exactly `7` numbered new files.
- `phase_4_polish_production.md` does not state a numeric total for its `**New files:**` block, and the visible block currently lists `12` dash items.

This refines the inventory criticism:

- the strongest file-list problem is selective omission, not a blanket inability of the plans to count their own new files

## Version-preflight addendum

One more direct verification pass checked the planned Codex version-preflight surface from Phase 4:

- `phase_4_polish_production.md` still plans:
  - a top-level `required_min_version` key in `app_bundle/codex/config.toml`
  - `codex --version` preflight logic in `src/dt_builder_research/app_server.py`
  - new tests for version preflight in `tests/test_app_server.py`
- The live repo still has none of those surfaces:
  - `app_bundle/codex/config.toml` has no `required_min_version`
  - `src/dt_builder_research/app_server.py` has no version-preflight logic
  - the current phase audit file already correctly notes those surfaces as future work

This strengthens the Phase 4 F-strict criticism in a more specific way:

- the version-preflight path is still entirely planned
- it has not yet begun to land in the live shipped config or app-server runtime surface

## Archive-feature absence addendum

One more direct verification pass checked the exact named Phase 2 archive feature set against the live repo:

- The following planned Phase 2 archive surfaces are still absent from the live research-layer implementation:
  - `src/dt_builder_research/pareto_archive.py`
  - `src/dt_builder_backend/optimization/hypervolume.py`
  - `tests/test_pareto_archive.py`
  - `tests/test_hypervolume.py`
  - `tests/test_pareto_archive_properties.py`
- The following user/control surfaces are also still absent from the live top-level research-layer implementation:
  - `--enable-global-archive`
  - `--archive-strategy`
  - `DT_EXEMPLAR_TOP_K`
- In this pass, those names were found in the planning documents but not in the live checked `src/dt_builder_research` CLI / pipeline / contracts surface.

This makes the Phase 2 implementation gap even more concrete:

- the archive/exemplar system is still not partially landed
- its named files, tests, and top-level control surfaces are all still planning-only

## app_server test-gap addendum

One more direct verification pass checked the current `tests/test_app_server.py` surface against the Phase 4 version-preflight plan:

- `phase_4_polish_production.md` still explicitly plans:
  - extending `tests/test_app_server.py` with a version-preflight test
  - `codex --version` preflight on every `AppServerClient.start()`
- The live `tests/test_app_server.py` still contains tests for:
  - final-text extraction
  - fenced JSON parsing
  - isolated Codex home/auth seeding
  - stdout-loop routing and invalid-JSON diagnostics
  - request handling / approvals / user input
  - close/reinitialize behavior
- It still contains no test that mentions:
  - `required_min_version`
  - `codex --version`
  - version preflight

This strengthens the Phase 4 F-strict critique from the testing side:

- the version-preflight path is not only absent in runtime code
- its planned regression-test coverage is also still entirely absent from the live app-server test surface

## Phase 4 new-file surface addendum

One more direct verification pass checked the concrete “New files” surface listed in `phase_4_polish_production.md`:

- Every checked Phase 4 new-file path in that block is still absent from the live repo:
  - `LICENSE`
  - `NOTICE`
  - `.pre-commit-config.yaml`
  - `tests/test_compiler_cache.py`
  - `tests/test_optimization_warmstart.py`
  - `tests/test_license.py`
  - `tests/test_dt_engine_entry.py`
  - `tests/test_no_legacy_lanes.py`
  - `tests/test_prompt_schema_snapshots.py`
  - `tests/test_turn_parser_robustness.py`
  - `tests/fixtures/prompt_schemas/`
  - `scripts/update_prompt_schemas.py`
  - `docs/maintenance/legacy_lane_inventory.md`
  - `docs/maintenance/legacy_lane_retirement_log.md`
  - `docs/maintenance/phase_4_completion_log.md`

This sharpens the Phase 4 readiness critique:

- the planned productionization surface is still entirely future-facing
- none of the named “new files” in the checked Phase 4 block have landed yet

## Prompt-integration absence addendum

One more direct verification pass checked the exact live prompt path against the Phase 2 exemplar-integration plan:

- The live prompt builder still exposes:
  - `_feedback_section(feedback_history)` in `src/dt_builder_research/prompts.py:163`
  - `build_skeleton_draft_prompt(...)` with `feedback_history` in `src/dt_builder_research/prompts.py:237` and `:246`
- The live outer loop still threads `feedback_history` through candidate generation in:
  - `src/dt_builder_research/pipeline.py:843`
  - `src/dt_builder_research/pipeline.py:865`
  - `src/dt_builder_research/pipeline.py:895`
- The planned Phase 2 prompt surfaces are still absent:
  - no `exemplars` parameter on `build_skeleton_draft_prompt(...)`
  - no `_exemplar_section()`
  - no archive-driven prompt path in the live research-layer prompt/pipeline code

This gives the Phase 2 prompt-integration critique a direct code-path basis:

- the current repo still uses `feedback_history`
- the planned exemplar path is still entirely absent from the live prompt/build flow

## Artifact-schema-version addendum

One more direct verification pass sharpened the artifact-schema versioning gap:

- The planning set still stages schema bumps across phases:
  - Phase 1 → `v2`
  - Phase 2 → `v2`
  - Phase 3 → `v3`
  - Phase 4 → `v4`
- But the checked live research-layer surfaces still show no `artifact_schema_version` field on:
  - `RunManifest`
  - `BuildResult`
  - `RunLedger` persistence helpers
- The current end-to-end and run-ledger tests still assert the existing unversioned manifest/deliverables shapes, not a versioned artifact contract.

This strengthens the artifact-schema criticism:

- the schema-version roadmap is still entirely plan-side
- it has not yet landed in the live research-layer manifest/result/test surface at all

## Phase 3 committee-surface addendum

One more direct verification pass checked the concrete Phase 3 committee surfaces that the plan names explicitly:

- None of the planned new agent TOMLs exist yet under `app_bundle/codex/agents/`:
  - `architecture_critic.toml`
  - `pareto_analyst.toml`
  - `stability_cost_proposer.toml`
  - `constraint_domination_explainer.toml`
  - `redesign_diagnostician.toml`
  - `skill_drafter.toml`
  - `skill_reviewer.toml`
- None of the planned Phase 3 committee/agent test files exist yet:
  - `tests/test_agent_architecture_critic.py`
  - `tests/test_agent_pareto_analyst.py`
  - `tests/test_agent_stability_cost_proposer.py`
  - `tests/test_agent_constraint_domination_explainer.py`
  - `tests/test_agent_redesign_diagnostician.py`
  - `tests/test_skill_bootstrap.py`
  - `tests/test_committee_orchestration.py`
  - `tests/test_parallel_component_synthesis.py`

This strengthens the Phase 3 readiness critique:

- the committee surface is still not only conceptually downstream on unresolved Phase 2 work
- its named agent and test surfaces are also still entirely absent from the live repo

## Phase 3 skill-surface addendum

One more direct verification pass checked the 10 planned Phase 3 skill directories named in `phase_3_three_axis_codex_expansion.md:554`:

- None of the following planned skill directories exist yet under `app_bundle/skills/`:
  - `pareto-frontier-reasoning`
  - `metrics-j-stab-catalog`
  - `metrics-j-cost-guidance`
  - `three-axis-skeleton-authoring`
  - `novel-capability-composition`
  - `calibration-without-trace`
  - `redesign-diagnostic-playbook`
  - `constraint-domination-authoring`
  - `hypervolume-intuition`
  - `top-k-exemplar-reading`

This strengthens the Phase 3 readiness critique further:

- not only the planned committee agent TOMLs and tests are absent
- the planned skill surface is also still entirely absent from the live repo

## Committee-orchestration surface addendum

One more direct verification pass checked the live top-level research-layer surface against the planned Phase 3 committee orchestration:

- The live top-level research-layer CLI / pipeline still has no visible committee orchestration surface:
  - no `--committee-mode` in `src/dt_builder_research/cli.py`
  - no committee-stage orchestration path in `src/dt_builder_research/pipeline.py`
  - no committee artifact write path alongside the current winner/deliverables flow
- The plan’s committee surface remains entirely planning-side:
  - `phase_3_three_axis_codex_expansion.md` still specifies the committee flow, bootstrap flow, new agent TOMLs, and committee tests
  - but those surfaces have not yet begun to land in the live research-layer CLI or pipeline

This strengthens the Phase 3 readiness critique again:

- the missing Phase 3 surface is not limited to future agent files/tests/skills
- the current top-level research-layer execution path itself still has no committee-mode concept at all

## compile-cache / warm-start absence addendum

One more direct verification pass checked the planned Phase 4 cache / warm-start surface against the live repo:

- The plan still introduces:
  - compile-cache helpers such as `_compute_compile_cache_key(...)`
  - CLI flags like `--enable-compile-cache`, `--warm-start-fraction`, and `--clear-compile-cache`
  - new tests `tests/test_compiler_cache.py` and `tests/test_optimization_warmstart.py`
- The live repo still shows none of those surfaces on the checked paths:
  - `tests/test_compiler_cache.py` → absent
  - `tests/test_optimization_warmstart.py` → absent
  - `src/dt_builder_research/cli.py` still shows no cache/warm-start flags
  - the checked `mixed_nsga2.py` and `packages/compiler.py` surfaces still show no named cache/warm-start helper entrypoints from the plan text

This strengthens the Phase 4 readiness critique from another angle:

- the planned productionization surface is absent not only for version-preflight and prompt-schema tooling
- the compile-cache / warm-start surface is also still entirely planning-side

## Archive-artifact file-surface addendum

One more direct verification pass checked the exact archive artifact/file names that Phase 2 proposes:

- The plan still names these archive artifacts and helper surfaces:
  - `archive/archive.json`
  - `archive/hypervolume_history.jsonl`
  - `archive/exemplars_by_iteration.json`
  - `ArchiveLedger.write_archive()`
  - `ArchiveLedger.load_archive()`
  - `ArchiveLedger.append_hypervolume_history()`
- In the live research-layer surfaces checked:
  - `src/dt_builder_research/run_ledger.py`
  - `src/dt_builder_research/pipeline.py`
  - `tests/test_run_ledger.py`
  none of those file names or helper methods exist today

This sharpens the archive-gap finding one step further:

- the Phase 2 archive plan is not just missing abstract “integration”
- its concrete named archive files and ledger helper API are still entirely absent from the live research-layer implementation and tests

## `dt-engine` packaging addendum

One more direct verification pass checked the planned `dt-engine` productionization path from Phase 4:

- `phase_4_polish_production.md` still plans:
  - adding `dt-engine = "dt_builder_backend.app.cli:main"` to `[project.scripts]`
  - a new `tests/test_dt_engine_entry.py`
  - `dt-engine --help` working after wheel install
- The live repo still has:
  - `src/dt_builder_backend/app/cli.py` with `prog="dt-engine"`
  - but no `dt-engine` entry in `pyproject.toml [project.scripts]`
  - and no `tests/test_dt_engine_entry.py`

This strengthens the Phase 4 readiness critique in one more concrete place:

- the planned `dt-engine` packaging/test surface is still entirely future-facing

## Deliverable-shape verification addendum

One more direct verification pass checked exactly what the current end-to-end and run-ledger tests already lock:

- `tests/test_end_to_end_fixture.py` still asserts:
  - `result.best_candidate_index`
  - `run_manifest["best_candidate_index"]`
  - the exact set of current deliverable keys
- `tests/test_run_ledger.py` still asserts persisted redesign/package-journal deliverable keys:
  - `stage2_redesign`
  - `stage2_package_journal`
- Those tests still do **not** assert any archive-specific run-root contract or archive-specific fields on the result objects.

This sharpens the Phase 2 archive/result-surface criticism:

- the live tests already pin the current deliverables shape quite tightly
- so any Phase 2 archive integration will need an explicit decision about whether archive outputs are additive sidecar artifacts or part of the formal deliverables/result contract

## committee-mode rollout/test addendum

One more direct verification pass checked the planned `--committee-mode` rollout surface against the live CLI and test suite:

- `phase_3_three_axis_codex_expansion.md` still plans:
  - `--committee-mode {legacy, full}`
  - end-to-end committee tests
  - back-compat checks for `--committee-mode=legacy`
- The live repo still shows none of that surface on the checked paths:
  - no `--committee-mode` in `src/dt_builder_research/cli.py`
  - no committee-mode coverage in `tests/test_cli.py`
  - no committee-mode assertions in `tests/test_end_to_end_fixture.py`
  - no committee-mode packaged-install coverage in `tests/test_packaged_install.py`

This strengthens the Phase 3 readiness critique from the rollout side:

- committee mode is still not just missing implementation code
- it also has no visible CLI/test rollout surface in the current repo

## B4 asset-execution test-surface addendum

One more direct verification pass checked the current bundle-skill test surface against the Phase 4 B4 plan:

- `phase_4_polish_production.md` still plans deterministic execution smoke tests for bundle skill scripts, hooks, and templates.
- The current live tests still cover only lighter-weight surfaces such as:
  - bundle-manifest layout/checksums
  - frontmatter presence
  - reference/link hygiene
  - specific doc-skill text expectations
- In particular, the checked live test files:
  - `tests/test_bundle_assets.py`
  - `tests/test_skills.py`
  - `tests/test_prompts.py`
  still show no evidence of actually executing bundle skill scripts/hooks/templates.

This strengthens the B4 critique from the test side:

- the current repo still validates bundle skill metadata and references
- but it still does not exercise bundle skill runtime behavior the way the Phase 4 plan proposes

## `bench/` surface addendum

One more direct verification pass checked the planned top-level `bench/` surface from Phase 1:

- `phase_1_foundations.md` still introduces:
  - `bench/`
  - `bench/__init__.py`
  - `bench/replay.py`
  - `bench/schemas.py`
- The live repo still has none of those paths.
- The current packaging/discovery contract still targets `src/` package discovery in `pyproject.toml`, so this remains a real planning/packaging boundary issue rather than just a missing file.

This strengthens the existing `bench/` criticism:

- the `bench/` surface is still fully absent
- and it is still positioned outside the current package-discovery boundary the repo actually uses

## Committee-artifact absence addendum

One more direct verification pass checked the concrete committee artifact surface that Phase 3 proposes:

- `phase_3_three_axis_codex_expansion.md` still plans:
  - `<candidate_dir>/committee/`
  - `<candidate_dir>/committee/turn_durations.json`
  - `run.json.committee_mode`
  - `run.json.committee_cost_summary`
- In the checked live research-layer surfaces:
  - `src/dt_builder_research/contracts.py`
  - `src/dt_builder_research/run_ledger.py`
  - `src/dt_builder_research/pipeline.py`
  - `tests/test_end_to_end_fixture.py`
  - `tests/test_run_ledger.py`
  none of those committee artifact names or result/manifest fields appear today.

This strengthens the Phase 3 rollout critique in a concrete artifact-level way:

- the planned committee mode is missing not only from CLI and tests
- it is also missing from the live result/manifest/artifact surface entirely

## CI/config discipline addendum

One more direct verification pass checked the broader Phase 4 CI/config discipline surface:

- `phase_4_polish_production.md` still plans:
  - Python 3.11/3.12 matrix CI
  - `ruff`, `black`, `coverage`, and `pytest --strict-markers`
  - `.pre-commit-config.yaml`
  - `pyproject.toml` tool config for those surfaces
- The live repo still shows none of those configuration surfaces today:
  - no `.pre-commit-config.yaml`
  - no `[tool.ruff...]` sections in `pyproject.toml`
  - no `[tool.black...]` sections in `pyproject.toml`
  - no `[tool.coverage...]` sections in `pyproject.toml`
  - no `[tool.pytest.ini_options]` section in `pyproject.toml`
- The live `repo-hygiene.yml` is still a single Python 3.11 job and does not run `ruff`, `black --check`, `coverage --fail-under=80`, or `pytest --strict-markers`.

This strengthens the Phase 4 readiness critique from the CI/config side:

- the planned productionization story is still absent not only in code and tests
- it is also absent in the repo’s current config and CI enforcement surfaces

## skill-bootstrap surface addendum

One more direct verification pass checked the planned Phase 3 skill-bootstrap agent/test surface:

- `phase_3_three_axis_codex_expansion.md` still plans:
  - `skill_drafter.toml`
  - `skill_reviewer.toml`
  - `tests/test_skill_bootstrap.py`
- The live repo still has none of those surfaces:
  - `app_bundle/codex/agents/skill_drafter.toml` → absent
  - `app_bundle/codex/agents/skill_reviewer.toml` → absent
  - `tests/test_skill_bootstrap.py` → absent

This strengthens the Phase 3 readiness critique one step further:

- the planned skill-bootstrap path is still entirely future-facing in both agent and test surfaces

## Bundle-script execution addendum

One more direct verification pass sharpened the B4 asset-execution gap with a concrete shipped-skill example:

- The shipped `planning-with-files` skill still points to real executable script surfaces such as:
  - `scripts/check-complete.sh`
  - `scripts/session-catchup.py`
  - `scripts/init-session.*`
- The checked live tests still only cover metadata/text-level surfaces:
  - `tests/test_bundle_assets.py`
  - `tests/test_skills.py`
  - `tests/test_prompts.py`
- Those tests still show no evidence of executing the shipped `planning-with-files` scripts or hook commands.

This strengthens the B4 critique beyond a generic “scripts aren’t executed” statement:

- there are concrete shipped script surfaces with real runtime behavior
- and the current live tests still do not exercise them

## Licensing-surface addendum

One more direct verification pass checked the planned Phase 4 licensing surface against the live repo:

- `phase_4_polish_production.md` still plans:
  - `LICENSE`
  - `NOTICE`
  - `tests/test_license.py`
- The live repo still has none of those surfaces:
  - `LICENSE` → absent
  - `NOTICE` → absent
  - `tests/test_license.py` → absent
- This remains consistent with the current live issue table, where `architecture.md §15.1 M5` still says `No public LICENSE | Deferred by owner`.

This strengthens the Phase 4 readiness critique in one more concrete place:

- the licensing surface is still entirely future-facing
- and the corresponding live issue remains unresolved, not yet plan-closed

## Existing regression-surface addendum

One more direct verification pass checked the live regression surfaces that the planning set would have to preserve:

- `tests/test_backend_packages.py` already pins:
  - runtime-requirements construction
  - package-revision collection behavior
  - stage-2 package-pipeline collection behavior
  - helper-source extraction invariants
- `tests/test_optimization_nsga2.py` already pins:
  - sequence-input selection behavior
  - helper-module extraction invariants
  - fast non-dominated sort behavior on concrete populations
- `tests/test_pipeline.py` already pins:
  - one active `run_build`
  - extracted-helper boundaries
  - attachment-content hashing
  - score-report-based ranking
  - default-on Stage-2 redesign artifact persistence

This sharpens the “undercounted test fallout” critique:

- the live repo already has a richer regression surface around package flow, optimizer behavior, and pipeline structure than the planning files usually acknowledge
- future implementation planning needs to account for those existing invariants explicitly, not only for the new tests the plans propose

## Packaged-install path addendum

One more direct verification pass sharpened the H1/workspace-root point using the current packaged-install suite:

- `tests/test_packaged_install.py` already includes a useful install-aware negative check:
  - it creates a bogus local `app_bundle/skills/foreign-skill/SKILL.md`
  - the installed console-script / installed build paths still ignore that bogus local skill
- But the same packaged-install build smoke still passes `--output-dir`
  - so it does not directly exercise the remaining default-output-root/workspace-root behavior described by the narrowed H1 issue

This makes the H1 critique more precise:

- the installed-path asset-resolution part is already covered better than the Phase 1 plan implies
- the remaining gap is specifically around workspace-root/default-output behavior, not generic installed-path asset loading

## Active-issue row coverage addendum

One more direct verification pass checked which literal `architecture.md §15.1` row IDs are actually named anywhere in the real plan docs:

- Named somewhere in the actual plan set:
  - `H1`
  - `M1`
  - `M3`
  - `M4`
  - `M5`
- Not named anywhere in the actual plan set:
  - `H2`
  - `H3`
  - `H6`
  - `H7`
  - `M2`

This sharpens the `§15.1` coverage problem:

- the plans do not just miss some follow-up work outside `§15.1`
- they also leave several current active-issue rows in `§15.1` entirely unowned

## Final Phase 2 test-set confirmation

One final direct verification pass re-checked the named Phase 2 test surfaces for completeness:

- The following planned Phase 2 test files are all still absent:
  - `tests/test_pareto_archive.py`
  - `tests/test_hypervolume.py`
  - `tests/test_pareto_archive_properties.py`
  - `tests/test_pipeline_phase2.py`
  - `tests/test_live_phase2_end_to_end.py`

This does not change the earlier conclusion; it simply locks the named Phase 2 test surface in one place at the end of the audit artifact.

## Phase 1 modified-files omission addendum

One more direct verification pass re-checked a concrete Phase 1 file-inventory mismatch:

- `phase_1_foundations.md` still says it will:
  - extend `tests/test_end_to_end_fixture.py` for telemetry output checks
  - rely on the packaged-install smoke path already present in `tests/test_packaged_install.py`
- But the `Modified files (~14)` block at `phase_1_foundations.md:459` still does not list either:
  - `tests/test_end_to_end_fixture.py`
  - `tests/test_packaged_install.py`

This sharpens the earlier inventory criticism:

- the Phase 1 modified-files list is not just missing `.pre-commit-config.yaml` on the new-files side
- it also still omits at least two concrete test files the plan text says it will touch

## Bundled-mirror absence addendum

One more direct verification pass checked the packaged `_bundled_app_bundle` mirror for the planned Phase 3 agent/skill surfaces:

- The planned new Phase 3 agent TOMLs are still absent from the packaged mirror:
  - `architecture_critic.toml`
  - `pareto_analyst.toml`
  - `skill_drafter.toml`
  - `skill_reviewer.toml`
- The planned new Phase 3 skill cards are also still absent from the packaged mirror:
  - `pareto-frontier-reasoning`
  - `metrics-j-stab-catalog`
  - `metrics-j-cost-guidance`
  - `three-axis-skeleton-authoring`
  - `novel-capability-composition`
  - `calibration-without-trace`
  - `redesign-diagnostic-playbook`
  - `constraint-domination-authoring`
  - `hypervolume-intuition`
  - `top-k-exemplar-reading`

This strengthens the installed-path readiness critique:

- the planned Phase 3 surfaces are absent not only from the canonical `app_bundle/`
- they are also absent from the packaged fallback mirror used by installed-wheel flows

## `asset_exec` / strict-markers addendum

One more direct verification pass checked the planned `asset_exec` marker and strict-markers surface from Phase 4:

- `phase_4_polish_production.md` still plans:
  - a new `asset_exec` pytest marker
  - `[tool.pytest.ini_options]` marker registration
  - `pytest --strict-markers`
- The live repo still shows none of those surfaces:
  - no `[tool.pytest.ini_options]` section in `pyproject.toml`
  - no live `asset_exec` marker usage outside the planning docs
  - the current workflow does not run `pytest --strict-markers`

This strengthens the Phase 4 CI/test-discipline critique in one more concrete way:

- the marker/strict-markers rollout is still entirely planning-side
- it has not yet landed in the live repo’s config or CI surface

## Bundle-skill count addendum

One more direct verification pass fixed the live bundle-skill baseline numerically:

- The canonical bundle currently has exactly `21` skill directories under `app_bundle/skills/`.
- The packaged fallback mirror currently also has exactly `21` skill directories under `src/dt_builder_backend/_bundled_app_bundle/skills/`.
- Phase 3 still plans `10` new skill directories, and Phase 4 still talks about `31 bundle skills (21 shipped + E1–E10)`.

This makes the skill-surface readiness gap more explicit:

- the current shipped baseline is still `21` in both canonical and bundled form
- the planned jump to `31` remains entirely future-facing today

## `docs/maintenance` surface addendum

One more direct verification pass checked the planned Phase 4 maintenance-doc surface:

- The current live `docs/maintenance/` directory still contains exactly `4` markdown files:
  - `deferred-risk-review.md`
  - `deferred-risk-team-review.md`
  - `high-value-risk-verification.md`
  - `large-function-backlog.md`
- The Phase 4 planned maintenance docs are still all absent:
  - `docs/maintenance/legacy_lane_inventory.md`
  - `docs/maintenance/legacy_lane_retirement_log.md`
  - `docs/maintenance/phase_4_completion_log.md`

This strengthens the Phase 4 documentation/maintenance critique:

- the planned maintenance-doc surface is still entirely future-facing
- it has not yet started to land even in the repo’s existing maintenance-doc area

## Dataclass field-surface addendum

One more direct verification pass introspected the live research-layer dataclass fields directly:

- `RunManifest` currently exposes:
  - `run_id`, `run_dir`, `created_at_utc`, `status`, `model`, `enable_custom_runtime`, `seed`, `candidate_budget`, `stage2_max_iterations`, `repair_attempts`, `request_text`, `attachments`, `thread_id`, `selected_skills`, `best_candidate_index`, `best_candidate_dir`, `stage_status`, `candidates`, `deliverables`, `metadata`
- `BuildResult` currently exposes:
  - `run_dir`, `run_manifest_path`, `request_pack_path`, `skeleton_draft_path`, `design_brief_path`, `authored_package_path`, `compiled_package_path`, `compiled_skeleton_path`, `compile_report_path`, `deliverables_manifest_path`, `summary_path`, `thread_id`, `enable_custom_runtime`, `best_candidate_index`, `compile_report`, `optimization_summary`, `candidate_summaries`
- `SkeletonCandidateRecord` currently exposes:
  - `candidate_index`, `candidate_dir`, `status`, `stage2_seed`, `seed_names`, `skill_names`, `compile_attempts`, `request_pack_path`, `skeleton_draft_path`, `design_brief_path`, `authored_package_path`, `compiled_package_path`, `compiled_skeleton_path`, `compile_report_path`, `optimization_summary_path`, `score_report_path`, `best_configuration_path`, `best_simulation_path`, `compiled_skeleton`, `score_summary`, `feedback_summary`, `selected`, `metadata`

None of those dataclass field sets currently include:

- archive-specific fields
- committee-specific fields
- artifact-schema-version fields

This strengthens several earlier critiques at once:

- the archive surface is absent from the live result/manifest datamodel
- the committee artifact surface is absent from the live result/manifest datamodel
- the schema-version roadmap is still entirely plan-side at the research-layer contract boundary

## Top-level CLI flag-surface addendum

One more direct verification pass checked the live top-level research CLI against the planned Phase 2/3/4 flag surfaces:

- The live `src/dt_builder_research/cli.py` still exposes the current build flags such as:
  - `--candidate-budget`
  - `--stage2-max-iterations`
  - `--disable-stage2-redesign`
  - `--stage2-redesign-worker`
  - `--stage2-redesign-safety-worker`
  - `--enable-custom-runtime`
- It still does **not** expose the planned rollout flags such as:
  - `--enable-global-archive`
  - `--archive-strategy`
  - `--three-axis`
  - `--committee-mode`
  - `--enable-compile-cache`
  - `--warm-start-fraction`
  - `--clear-compile-cache`
  - `--skip-codex-version-check`

This strengthens the overall planning-readiness critique:

- multiple major planned features remain absent at the most visible user-facing CLI layer
- so the gap is not only internal architecture/tests/docs, but also top-level product surface

## Three-axis seed/test-surface addendum

One more direct verification pass checked the planned Phase 3 three-axis seed/test surface:

- `phase_3_three_axis_codex_expansion.md` still plans:
  - a new `app_bundle/seeds/evaluation-three-axis.json`
  - a matching bundled fallback seed
  - Phase 3 test coverage that assumes a broader three-axis validation surface
- The live repo still has none of these checked surfaces:
  - `app_bundle/seeds/evaluation-three-axis.json` → absent
  - `src/dt_builder_backend/_bundled_app_bundle/seeds/evaluation-three-axis.json` → absent
  - `tests/test_kpi_calculators.py` → absent

This strengthens the Phase 3 readiness critique from another concrete angle:

- the three-axis rollout is still missing one of its named seed surfaces
- and part of the intended supporting test surface is also still absent

## Three-axis identifier absence addendum

One more direct verification pass checked the live code/test/bundle surface for the Phase 3 symbolic three-axis identifiers:

- Across the checked live surfaces:
  - `src/`
  - `tests/`
  - `app_bundle/`
  - `src/dt_builder_backend/_bundled_app_bundle/`
  there are currently zero matches for:
  - `J_fit`
  - `J_stab`
  - `J_cost`
  - `evaluation-three-axis`

This strengthens the three-axis rollout critique in one more specific way:

- the live repo still does not expose the planned symbolic three-axis surface anywhere outside the planning documents

## B7 deprecation-warning addendum

One more direct verification pass checked the first step of the Phase 4 B7 retirement cycle:

- `phase_4_polish_production.md` still plans an early deprecation-warning phase for:
  - `run_structured_stage1_pipeline`
  - the legacy `authored_package_*` constructors
  - the `compatibility_lane` compile branch
- The checked live legacy-helper surfaces still show no `DeprecationWarning`, `warnings.warn(...)`, or equivalent deprecation hooks on those paths.

This sharpens the B7 readiness critique:

- the retirement plan is not only missing deletion/inventory artifacts
- even its earliest deprecation-warning stage has not started to land in the live legacy surfaces
