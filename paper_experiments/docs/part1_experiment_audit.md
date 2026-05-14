# Part 1 experiment audit

**Audit date:** 2026-05-03
**Scope:** Part 1 (`paper_experiments/manifest.json` entry `experiment_id=part1`) plus the code paths, results artifacts, and methodology claims needed to interpret it.
**Status:** refreshed after the 2026-05-03 workflow/duration pass; documents current implementation, results, and remaining bounded caveats.

## 1. Executive verdict

Part 1 is **real, executable, and correctly classified as a construction experiment**, and its Stage 1 package-authoring path now uses the repository's request-native pipeline rather than the structured compatibility lane.

The current state is best described as:

1. **Methodology alignment is strong at the conceptual level.** Part 1 maps cleanly onto `METHODOLOGY.md`'s bi-level construction program: an upper-level LLM authors architecture/bounds, Stage 2 performs NSGA-II lower-level parameter search, `blocksim_fit_error` instantiates `J_fit`, schema/preflight checks instantiate `I_ct`, and `block_time_avg <= 20` is the concrete dynamic guardrail.
2. **Execution is now request-native at the package workflow boundary.** The Part 1 calibration wrapper builds request text, raw-artifact attachments, a request Stage-1 manifest, resolved requirements, and a worker runtime, then delegates the invariant Stage 1 → Stage 2 package shell to `run_request_native_methodology_iteration`. Replay mode remains deterministic by using a local request-native replay worker; author mode remains credential-bearing Codex.
3. **The locked Part 1 matrix now exercises the outer-loop path.** The 2026-05-01 refresh regenerated the full 18-row matrix with `outer_iterations=2` and `top_k_exemplars=3`, including 15 replay rows and 3 credential-bearing live Codex author rows.
4. **The honest paper-grade result is still distributional, not cherry-picked.** The post-migration request-native T=2 matrix has mixed and generally worse fit than the older structured-lane result layer: baseline and low-latency author rows remain better than their replay means, while long-interval authoring is worse. The best refreshed checked row is low-latency replay seed 3 with `blocksim_fit_error = 1.3460`; earlier Phase 11 L-max tail evidence (`0.1130`) remains a separate pre-migration evidence layer unless separately regenerated as a locked request-native result pack.
5. **The result tree is now regenerable locally and version-control visible.** `paper_experiments/results/part1` contains `runs/`, `repro_checks/`, aggregate tables, sweep JSON, figures, and the paper-table output needed to audit the refreshed numbers on this checkout; `.gitignore` now explicitly unignores the Part 1 `runs/` evidence pack.

## 2. Source-of-truth reading order

Use this order when auditing or writing claims about Part 1:

1. `METHODOLOGY.md` — formal objective vector, structural validity, guardrails, bi-level split, NSGA-II lower-level loop, and Algorithm 2 archive/exemplar loop.
2. `architecture.md` — implementation crosswalk and boundedness caveats; especially runtime topology, request-native flow, archive/top-K semantics, and paper-experiment scope.
3. `paper_experiments/part1-experiment-contract.md` — Part 1-specific scope and fidelity boundary.
4. `paper_experiments/manifest.json` — machine-readable experiment classification, inputs, runner, extraction command, expected artifacts, table slot, and reproducibility metadata.
5. `paper_experiments/config/part1/*` — concrete Part 1 calibration config, requirements, and LLM protocol context.
6. `paper_experiments/scripts/run_part1_calibration.py` — Part 1 adapter that prepares BlockSim request/evidence/config inputs for the shared request-native methodology runner.
7. `paper_experiments/scripts/run_part1_sweep.py` and `extract_part1_results.py` — locked paper-results matrix and extraction layer.
8. `docs/maintenance/phase_11_completion_log.md` — empirical diagnosis, fixes, attribution, and known limitations from the latest Part 1 fidelity pass.
9. `paper_experiments/part1_calibration/*` and `paper_experiments/results/paper_tables/table_1_part1.*` — current canonical paper-facing summary; `paper_experiments/paper_drafts/part1_results.md` is now only a legacy redirect.

## 3. Methodology mapping

### 3.1 Formal elements

`METHODOLOGY.md` defines the construction problem as a constrained multi-objective optimization over candidate twin configuration `c = (d, theta)`:

- `J = [J_fit, J_stab, J_cost]` is the objective vector.
- `I_ct(d, theta) = 1` is the structural-validity filter.
- `g_k(d, theta) <= 0` is the set of dynamic guardrails.
- The bi-level decomposition separates LLM-driven architectural search from NSGA-II continuous-parameter refinement.
- Algorithm 2 adds `A_global`, top-K exemplars, and prompt-history feedback across upper-level iterations.

Part 1 instantiates that formalism as follows:

| Methodology concept | Part 1 realization | Audit verdict |
|---|---|---|
| Target system / evidence `E` | BlockSim model 2 Ethereum-PoW reference artifacts (`blocksim_spec.json`, `trace.jsonl`, `baseline_kpis.json`) | Accurate within PoW-era boundary |
| Discrete architecture `d` | `SkeletonContract` fields such as `chain_profile`, `enabled_modules`, objectives, constraints, interaction template | Present and authored through the request-native Stage 1 package pipeline |
| Parameter surface `theta in Theta(d)` | `parameter_bounds` in `requirements.json` and LLM-authored/normalized skeleton contracts | Present and optimizer-visible |
| `J_fit` | `blocksim_fit_error` over 10 BlockSim/DT KPI dimensions | Present and primary |
| `J_stab` | Stability is mostly implicit through guardrails and runtime behavior in Part 1; manifest defines variance-based stability for reporting | Partially explicit; acceptable for this construction slice but not a rich stability study |
| `J_cost` | Wall-clock cost is recorded/reported; Stage 2 budget is configured by `stage2.max_iterations` | Present as reporting/budget metadata, not dominant optimizer axis |
| `I_ct` | Preflight, schema validation, skeleton contract validation, Stage-1 safety gate | Present; still a live fragility point in author mode |
| `g_k` | Concrete guardrail: `block_time_avg <= 20.0` | Present |
| Lower-level optimizer | `run_stage2_package_pipeline` -> design loop -> mixed NSGA-II | Present and shared with package pipeline |
| Algorithm 2 archive feedback | `--outer-iterations` plus top-K exemplar serialization into `paper_context.protocol_context_markdown` | Wired for the single-run harness and sweep orchestration; current locked matrix uses `outer_iterations=2`, `top_k_exemplars=3` |

### 3.2 Methodology compliance after Phase 11

The Phase 11 changes do **not** change the mathematical method. They improve the simulator oracle and expose a Part 1 wrapper control for Algorithm 2:

- `J = [J_fit, J_stab, J_cost]` is unchanged.
- `I_ct` is unchanged.
- `g_k` is unchanged.
- NSGA-II constraint-domination is unchanged.
- Increasing `stage2.max_iterations` is a budget/config change, not a method change.
- Stochastic PoW timing and uncle production are implementation-level fidelity improvements to the deterministic runtime; they are not new methodology terms.

## 4. Workflow and architecture audit

### 4.1 General repository workflow

The shared package-first/request-native execution choreography is canonical around:

1. Natural-language request and attachments.
2. RequestPack/request intake.
3. Seed bundle selection.
4. LLM-authored skeleton draft.
5. Normalization/validation/compile into a package.
6. Stage 2 optimization.
7. Candidate archive/ranking.
8. Mirrored winning compiled package.

`architecture.md` documents this request-native flow and separately notes the runtime topology split:

- research-layer Codex app-server;
- backend worker runtime;
- deterministic Python simulation runtime.

This means the workflow semantics are unified at the model/package/methodology level, but runtime materialization is intentionally split by reproducibility tier.

### 4.2 Part 1 workflow today

Part 1 now follows the request-native package path:

```text
adapter_config.json
  -> blocksim_adapter.run_adapter(...)
  -> normalized BlockSim artifacts
  -> resolved_requirements.json + protocol_context.md
  -> request_stage1_manifest.json + request text + attachments
  -> run_request_native_methodology_iteration(...)
       -> run_stage1_package_pipeline(request_text=..., attachments=..., worker_runtime=...)
       -> authored/compiled Stage 1 package
       -> run_stage2_package_pipeline(...)
  -> Stage 2 summary, best_simulation, dt_kpis, run_manifest.json
```

Key observations:

- **Stage 1 is request-native package authoring.** `run_part1_calibration.py` no longer imports or calls `run_structured_stage1_pipeline`; it supplies request text, artifact attachments, `request_stage1_manifest.json`, baseline KPIs, resolved requirements, benchmark metadata, and a worker runtime to the shared `run_request_native_methodology_iteration` shell.
- **Stage 2 is unified.** The shared methodology shell uses the same `run_stage2_package_pipeline` as other package surfaces.
- **Structural redesign is disabled for Part 1 Stage 2.** The wrapper explicitly sets `enable_structural_feedback_loop = False` and `structural_feedback_use_llm = False` before Stage 2. This keeps Part 1 focused on calibrating a fixed architecture/bounds rather than letting Stage 2 perform structural LLM redesign.
- **Duration semantics are now explicit artifacts, not prompt-only prose.** The adapter trace block count is written into `resolved_requirements.json` as `max_ticks` / `duration_ticks`; the backend request-native package pipeline also threads that value into request-envelope metadata and `SkeletonContract.metadata.duration_ticks` so downstream replays do not fall back to the compiler default of 100 ticks.
- **BlockSim evidence facts are now structured Stage 1 inputs.** The wrapper derives `blocksim_reference`, `component_overrides`, `target_kpis`, and `evaluation_targets` from the adapter output so Stage 1 artifacts preserve `reference_tx_rate_tps`, `reference_sim_time_sec`, propagation delays, hash-power split, and all baseline KPI target values as machine-readable context.
- **Author mode is real but credential-bearing.** `mode=author` creates a Codex worker runtime and runs a preflight that requires the worker. `mode=replay` skips live LLM use.
- **Algorithm 2-style exemplar feedback is now available per run and per sweep.** `--outer-iterations` repeats Stage 1+Stage 2 and serializes top-K prior exemplars into the next iteration's protocol context. The sweep runner forwards these controls, and the refreshed locked matrix now runs `T=2`, while one-off wrapper invocations can still choose `T=1` for compatibility.

### 4.3 Unified workflow answer for Part 1

Part 1 now participates in the unified request-native package workflow, while still not proving that the whole repository has one packed runtime/transport.

- **Unified:** request text + attachments Stage 1 intake, shared methodology iteration shell, package format, compiled runtime contract, Stage 2 optimizer, manifest schema, table-generation surface, methodology vocabulary, objective/guardrail interpretation.
- **Still split:** replay uses a deterministic local request-native worker; author mode uses credential-bearing Codex; result paths remain local absolute provenance paths rather than repo-relative portable paths.

The precise wording should be: Part 1 is a **bounded request-native construction experiment over the shared package/optimizer methodology**, not a demonstration that every experiment currently uses one packed runtime/transport.

## 5. Part 1 configuration audit

### 5.1 Manifest classification

`paper_experiments/manifest.json` classifies Part 1 as:

- `classification: construction`
- `reproducibility_status: deterministic_synthetic`
- `deterministic_fallback: true`
- `runner_command: python paper_experiments/scripts/run_part1_calibration.py`
- `extraction_command: python paper_experiments/scripts/extract_part1_results.py {result_root}`
- `result_root: paper_experiments/results/part1`
- `paper_table_slot: 1`

This is correct. Part 1 constructs/calibrates a twin; it is not a downstream application/policy experiment.

### 5.2 Contract boundary

`paper_experiments/part1-experiment-contract.md` correctly states the fidelity boundary:

- in scope: Ethereum-PoW-shaped BlockSim calibration, mempool evidence, block interval, propagation delay, gas/tx shape, hash-power distribution, uncle settings;
- out of scope: PBS, searcher/builder/MEV optimization, post-Merge Ethereum fidelity, vendoring BlockSim, or adding a new runtime backend.

The contract wording has been refreshed to say the wrapper calls request-native Stage 1 via `run_stage1_package_pipeline` with request text, attachments, and a worker runtime.

### 5.3 Adapter config

`paper_experiments/config/part1/adapter_config.json` currently encodes:

- BlockSim root: `paper_experiments/_external/BlockSim`.
- Model: BlockSim model 2.
- Baseline simulation shape: 500 seconds, 12.42 second interval, 20 tps offered load, 8M gas limit, uncle support, 3 nodes with 50/20/30 hash-power split.
- Stage 1 worker: Codex, `gpt-5.4`, high reasoning.
- Stage 2 budget: `max_iterations = 15`, `seed = 0`.

Audit verdict: config is coherent with the Part 1 contract and the Phase 11 fidelity work.

### 5.4 Requirements

`paper_experiments/config/part1/requirements.json` currently sets:

- `chain_profile = evm_pow`.
- enabled modules: `network`, `mempool`, `consensus`, `execution`, `state`, `mining`, `telemetry`, `fee_market`.
- search bounds for block interval, PoW variables, gas limit, mempool feed, network latency, fees, and gas per tx.
- objective: `blocksim_fit_error`.
- dynamic guardrail: `block_time_avg <= 20.0`.
- structural feedback disabled.

Audit verdict: this is now aligned with the 10 KPI fit surface and avoids the earlier omission that made uncle/mempool behaviors impossible to fit.

### 5.5 Protocol context

`paper_experiments/config/part1/protocol_context.md` is now a non-target-leaking L-max-style context. It teaches domain physics and authoring discipline without embedding the exact BlockSim target numbers.

This is important because Phase 11 found that:

- runtime fixes alone moved bare-context fit only modestly (`0.6891 -> 0.6395`);
- non-target-leaking protocol enrichment was load-bearing (`0.6395 -> 0.1130` in the best single-shot L-max run);
- the enriched context stays methodologically legitimate because it provides mechanism knowledge, not target answers.

Audit verdict: the current context is defensible and should be cited as an upper-level prompt component, not as a hidden target leak.

## 6. Runtime-fidelity audit

Phase 11 identified four runtime ceilings that distorted Part 1 calibration before the fixes:

| Area | Old problem | Current state | Audit verdict |
|---|---|---|---|
| Mempool demand | Part 1 omitted the upstream agents/market-participants module, so `tx_demand` stayed at seed value `8` and ignored `base_tx_per_tick` | `mempool.py` now treats `base_tx_per_tick` as a demand floor while preserving higher runtime demand | Correct and regression-tested |
| `network_stability=0.0` | Falsy-zero handling collapsed `0.0` to `1.0`, removing maximum-instability effects | `execution.py` uses explicit `None` handling | Correct and regression-tested |
| PoW block timing | Block timestamps were deterministic `tick * block_interval`, collapsing p95/p99 to the mean | With RNG, execution uses exponential interblock times; no-RNG replay path remains deterministic | Correct and regression-tested |
| Uncle production | Deterministic rounding usually produced zero uncles | With RNG, uncle production uses propagation-delay/orphan-rate pressure and stochastic draws; deterministic fallback remains | Correct and regression-tested |

These fixes are implementation-level simulator-oracle improvements. They should be described as enabling better fit to the BlockSim evidence, not as changes to the paper's optimization formulation.

## 7. Algorithm 2 / outer-loop audit

Part 1 now has wrapper-level support for Algorithm 2 mechanics:

- `--outer-iterations T` controls repeated upper-level authoring plus lower-level optimization.
- `--top-k-exemplars K` controls how many prior archive entries are serialized into the next prompt.
- `_format_exemplar_block` sorts archive entries by ascending `fit_error` and emits parameter bounds plus realized KPIs.
- `_load_resolved_requirements` appends the exemplar block into `paper_context.protocol_context_markdown`.
- `run_manifest.json` records `outer_iterations`, `top_k_exemplars`, `best_iter_index`, and the per-iteration archive.

Audit verdict:

- This is a run-scoped, single-objective exemplar-feedback approximation of the Algorithm 2 in-context-learning mechanics for Part 1.
- It is not a permanent repository-global Pareto archive; the archive is scoped to the run.
- Sweep orchestration now forwards `outer_iterations` and `top_k_exemplars`; the locked paper-results matrix is explicitly `outer_iterations=2`, `top_k_exemplars=3`, so the current Table 1 rows exercise the run-scoped exemplar-feedback path.

## 8. Results and artifacts audit

### 8.1 Current committed/working result surface

`paper_experiments/results/part1` currently contains the locked-paper T=2 result layer:

- `sweep_results.json` with 18 rows.
- `sweep_execution.json` with the 18-row execution ledger.
- `runs/<config>/<mode>/seed_<seed>/` with 18 raw run manifests and per-iteration artifacts.
- `repro_checks/baseline_replay_seed0_rerun/` with the explicit replay rerun used by `tables/replay_determinism_check.json`.
- `tables/summary.csv` with aggregate rows by config and mode.
- `tables/replay_determinism.json` from the extractor.
- `tables/replay_determinism_check.json` used by the draft writer.
- `figures/` with refreshed fit and wall-clock plots.
- `PROTOCOL.md`.

The old paper-draft narrative path now contains only a redirect to `paper_experiments/part1_calibration/`; current paper claims should use `expected_results.json` and the regenerated Table 1 artifact.

Extraction, plots, paper tables, and the draft can now be regenerated from the checked working tree's raw `runs/` artifacts.

### 8.2 Locked sweep summary

The currently checked summary table reports 18 locked runs with `outer_iterations=2` and `top_k_exemplars=3`:

| Config | Mode | N | Mean `blocksim_fit_error` | Std `blocksim_fit_error` | Mean SMAPE | Mean wall clock sec |
|---|---:|---:|---:|---:|---:|---:|
| baseline | author | 1 | 1.4113186818311987 | 0.0 | 0.6746490400556218 | 141.58490637500654 |
| baseline | replay | 5 | 2.8646940624068042 | 2.3901996468476123 | 0.7701492592211338 | 58.1274252664065 |
| long_interval | author | 1 | 3.4758016406755106 | 0.0 | 0.7859778584380152 | 135.7976755000127 |
| long_interval | replay | 5 | 2.8164066514380623 | 1.07439965351506 | 0.8047475429251516 | 61.572567625006194 |
| low_latency | author | 1 | 2.251802970255794 | 0.0 | 0.7243816028519536 | 135.61802966700634 |
| low_latency | replay | 5 | 2.3695643285425616 | 0.6690281524716675 | 0.7518844137402512 | 60.0480912750063 |

Interpretation:

- Replay mode is statistically replicated; author mode is sampled once per config and is live Codex-backed.
- Author mode improves over replay mean for baseline and low-latency, but not for long-interval; all three author rows completed through the request-native Stage 1 path.
- All rows report `fit_error_metrics_compared = 10`, which is a valid hard-run gate signal.

### 8.3 Absolute path issue

`sweep_results.json` rows contain local absolute paths such as `/Users/htizhang/.../paper_experiments/results/part1/runs/...`. This is acceptable as provenance of the machine that generated the sweep, but it weakens cross-machine portability and should not be treated as stable repo-relative metadata.

A future cleanup could store relative paths in committed aggregate JSON while allowing absolute paths in local run ledgers.

### 8.4 Extraction/draft mismatch

There are two replay-determinism artifacts:

- `extract_part1_results.py` writes `tables/replay_determinism.json` as a per-config/seed dictionary.
- `write_part1_results_draft.py` reads `tables/replay_determinism_check.json` as a single explicit rerun check.

Both files exist in the current tree, and `replay_determinism_check.json` has been refreshed for the post-migration request-native T=2 baseline replay seed-0 rerun (`1.4186261437712626`, identical). This is acceptable for the draft, though the producer/consumer contract could still be simplified later.

### 8.5 Table generator nuance

The manifest lists both `sweep_results.json` and `tables/summary.csv` as Part 1 table-source artifacts. `generate_paper_tables.py` currently builds Table 1 from `sweep_results.json` only. The summary CSV is still useful for paper narrative, but it is not consumed by the slot-1 table builder.

### 8.6 Outer-loop smoke refresh

`paper_experiments/results/part1_outer_loop_smoke` is a retained historical replay-only smoke pack created before the full locked T=2 refresh and before the request-native Stage 1 migration. It uses `outer_iterations=2` and `top_k_exemplars=1`, keeps the mode to `replay`, and proves that the sweep/extraction path can handle nested `iter_###/stage1` and `iter_###/stage2` artifacts.

Current smoke result:

| Config | Mode | Seed | Outer iterations | Top-K exemplars | `blocksim_fit_error` | Metrics compared |
|---|---|---:|---:|---:|---:|---:|
| `baseline_outer_loop_smoke` | replay | 0 | 2 | 1 | 0.3379501634617773 | 10 |

This pack is now supplemental historical evidence only; the locked `paper_experiments/results/part1` matrix is the current post-migration 18-run outer-loop/live-author result surface.

## 9. Test and verification audit

### 9.1 Targeted evidence suite run during this audit cycle

Fresh verification evidence for the Part 1-related slice:

```bash
.venv-test/bin/python -m pytest -q \
  tests/test_runtime_fidelity_regression.py \
  tests/test_blocksim_part1_wrapper.py \
  tests/test_request_native_baseline.py \
  tests/test_experiment_runner_pipeline.py \
  tests/test_part1_sweep.py \
  tests/test_part1_results_extraction.py \
  tests/test_part1_results_draft.py \
  tests/test_generate_paper_tables.py \
  tests/test_part1_plots.py \
  tests/test_repo_hygiene_additional.py \
  tests/test_experiment_manifest.py
```

Result observed during the final risk-closure verification cycle is recorded in `progress.md`; the targeted Part 1/docs/environment slice passed after adding the experiment dependency extra and refreshing the T=2 results.

Manifest validation:

```bash
.venv-test/bin/python paper_experiments/scripts/validate_experiment_manifest.py \
  paper_experiments/manifest.json
```

Result observed during the audit cycle: **OK, 5 entries validated**.

`git diff --check` on the Part 1/runtime-fidelity slice produced no whitespace errors.

### 9.2 What the tests cover

| Test file | Coverage relevant to Part 1 |
|---|---|
| `tests/test_runtime_fidelity_regression.py` | Mempool demand floor, preserving higher runtime demand, stochastic block intervals, uncle production, `network_stability=0.0`, outer-loop exemplar serialization, `top_k=0` escape hatch, Stage 2 `max_ticks` duration pinning |
| `tests/test_blocksim_part1_wrapper.py` | Replay and author modes call request-native Stage 1 and reject the structured helper; author mode runs preflight and worker setup; resolved requirements carry `max_ticks` / `duration_ticks` into Stage 1 and Stage 2 |
| `tests/test_request_native_baseline.py` | Request-native baseline-KPI loading, Stage 1 duration metadata threading, and fallback hydration of EvaluationContract targets from structured telemetry/baseline context |
| `tests/test_experiment_runner_pipeline.py` | Shared `run_request_native_methodology_iteration` owns the request-native Stage 1 → Stage 2 orchestration shell |
| `tests/test_part1_sweep.py` | Sweep smoke, resume behavior, full execution ledger shape, outer-loop forwarding, stale-run metadata mismatch handling |
| `tests/test_part1_results_extraction.py` | Extraction outputs, nested multi-iteration layout handling, and determinism artifact behavior |
| `tests/test_part1_results_draft.py` | Draft generation includes outer-loop metadata |
| `tests/test_generate_paper_tables.py` | Table 1 includes outer-loop metadata and regenerated Part 1 rows |
| `tests/test_part1_plots.py` | Refreshed Part 1 plot generation |
| `tests/test_repo_hygiene_additional.py` | `dev` and `paper-experiments` extras include BlockSim/plot runtime dependencies (`scikit-learn`, `openpyxl`, `matplotlib`) |
| `tests/test_experiment_manifest.py` | Manifest schema/entry validation including Part 1 |
| `tests/test_request_native_prompt_contract.py` | Generic request-native prompts do not hardcode Part 1-specific rules |

### 9.3 Interpreter note

A plain system `python3` invocation on this machine is too old for parts of the test/runtime stack (`dataclass(slots=True)` requires newer Python). Use `.venv-test/bin/python` or another Python >= 3.11 environment for verification. The `paper-experiments` extra now records the additional BlockSim/plot dependencies needed for one interpreter to run capture, extraction, and plotting: `scikit-learn`, `openpyxl`, and `matplotlib`.

## 10. Risks and gaps

### High priority

1. **Author-mode Stage-1 safety-gate fragility remains a live-run risk.** The refreshed matrix completed all three live Codex author rows with successful preflight, but live authoring is credential-bearing and can still fail or vary across time/model/runtime conditions.
2. **Outer-loop evidence is shallow (`T=2`).** The locked matrix now exercises exemplar feedback, but it is not an `T=8+` stability study and should not be overstated as proving monotonic archive-feedback improvement.
3. **Request-native replay is deterministic but not a live LLM claim.** Replay mode now exercises request-native intake through a local worker that emits the same Stage-0 JSON contract; only author mode is live Codex evidence.

### Medium priority

4. **Result summary and historical L-max evidence are different evidence layers.** The checked request-native T=2 18-run summary now includes live author rows, but the earlier `0.1130` L-max tail result is still documented in the phase log rather than regenerated as a dedicated locked request-native result pack. Keep those layers separate.
5. **Draft writer and extractor still use different determinism files.** Both current files exist and are refreshed, but the pipeline contract is not as clean as having a single extractor-produced artifact consumed by the draft writer.
6. **Manifest table-source metadata is broader than the table generator's actual input.** `tables/summary.csv` is listed but not consumed for Table 1 generation.
7. **Local absolute paths in aggregate JSON reduce portability.** They should be normalized if the result JSON is intended as a durable cross-machine artifact.

### Lower priority / wording risks

8. **PoW fidelity boundary must remain explicit.** Part 1 does not prove PBS, MEV-Boost, post-Merge, builder/searcher, or validator-side block-construction fidelity.
9. **Runtime fixes should not be overstated as methodology changes.** They are simulator-oracle fixes that make the existing methodology meaningful.
10. **L-max context should be described as non-target-leaking domain guidance.** Do not imply it is zero-shot with no prompt engineering; also do not imply it includes target numbers.

## 11. Recommended claim language

### Safe

- "Part 1 is an executable construction experiment for Ethereum-PoW-shaped BlockSim calibration."
- "The Part 1 wrapper uses request text plus raw BlockSim artifacts as request-native Stage 1 attachments, then delegates the Stage 1 → Stage 2 package shell to the shared methodology runner."
- "Phase 11 fixed runtime-fidelity ceilings in mempool demand, PoW timing, and uncle production, then added run-scoped Algorithm 2-style outer-loop/exemplar support to the Part 1 harness and sweep surface."
- "The current evidence supports a PoW-era BlockSim fidelity claim, not a post-Merge PBS/MEV-Boost claim."
- "The refreshed locked matrix uses `outer_iterations=2`, `top_k_exemplars=3`, includes 18 raw runs, and contains three successful live Codex author rows."
- "In the post-migration request-native matrix, baseline and low-latency author rows improve over their replay means, while long-interval authoring does not; absolute fit is worse than the older structured-lane result layer, so report this as mixed transport-migration evidence."
- "The earlier L-max author-run tail (`0.1130`) is separate pre-migration Phase 11 evidence unless regenerated as its own locked request-native result pack."

### Avoid

- "Part 1 proves the repository has one unified packed runtime." It does not; request-native package workflow and runtime materialization remain distinct concepts.
- "Part 1 proves modern Ethereum/PBS/MEV-Boost fidelity." It does not.
- "Algorithm 2 is fully implemented as a global Pareto archive." Part 1 implements run-scoped, single-objective exemplar feedback, not a repo-global Pareto store.
- "Runtime fixes alone explain the full fit-error improvement." Phase 11 found protocol-context enrichment was load-bearing.
- "Live Codex author rows are deterministic default-CI evidence." They are checked result artifacts from an opt-in, credential-bearing run; default CI should continue to avoid live credentials.

## 12. Recommended follow-ups

1. **Refresh locked Part 1 results after the request-native Stage 1 migration if the paper tables should reflect the new transport evidence.** Keep historical structured-lane result packs labeled as pre-migration evidence.
2. **Create a dedicated Phase 11/L-max author result pack only if the lower tail evidence is intended for paper tables.** Keep it separate from the refreshed 18-run matrix unless the paper explicitly changes its result policy.
3. **Normalize committed aggregate paths.** Store repo-relative paths in `sweep_results.json` where possible; keep absolute paths only in local provenance sidecars.
4. **Unify determinism artifacts.** Either make `write_part1_results_draft.py` consume `replay_determinism.json` or make the extractor produce `replay_determinism_check.json` explicitly.
5. **Add an outer-loop stability study.** Run `T=8+` on L-max context to quantify whether archive feedback reliably moves authoring into the high-fit regime or merely adds variance.

## 13. Bottom line

Part 1 is now a credible, bounded request-native construction experiment for BlockSim/EVM-PoW calibration with a refreshed, raw-artifact-backed, 18-row T=2 matrix and live Codex author coverage. The Stage 1 structured-compatibility risk has been closed in code and results, and the 33-block duration contract is now threaded through requirements, request-envelope metadata, skeleton metadata, and Stage 2 `max_ticks`. Live-author evidence should still be reported as opt-in/credential-bearing rather than default-CI evidence. The remaining work is to improve request-native fit quality, path portability, and longer-horizon outer-loop stability evidence.
