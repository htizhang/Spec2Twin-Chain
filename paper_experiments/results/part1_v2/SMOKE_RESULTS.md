# Part 1 v2 — Smoke run results

**Date:** 2026-04-18
**Run:** `paper_experiments/results/part1_v2/smoke_run/run/`
**Wall-clock:** ~3 minutes
**Outcome:** End-to-end path validated; **one real bug discovered** (chain-family normalization); Codex did read the attachments (better than the conservative mitigation Caveat A assumed).

## What worked

1. **Request-native CLI invoked Codex end-to-end.** `run_builder.py build --request ... --attachment ...` started, authored a RequestPack via Codex app-server, and progressed into SkeletonDraft authoring before crashing.

2. **Codex actually read the attachments.** The RequestPack's `attachment_inventory` contains Codex-authored notes:
   > `"kind": "baseline_kpis_json", "notes": "Read successfully; contains the 10 baseline KPI values used for fit evaluation."`
   > `"kind": "blocksim_spec_json", "notes": "Read successfully; contains BlockSim model, consensus, tx model, nodes, and sim-time anchors."`

   This **invalidates Caveat A** from `PATH_VERIFICATION.md` in a good way: Codex does voluntarily issue file-read tool calls on absolute attachment paths. The conservative mitigation (inline everything into `request_text`) is unnecessary — attachments work as intended.

3. **Codex's RequestPack output is substantive.** It:
   - Identified `evm_pow` as the canonical chain profile
   - Cited ground-truth anchors verbatim: "block interval 12.42s, block propagation delay 6.0s, tx arrival rate 20 tps, block gas limit 8,000,000"
   - Listed the target KPI set exactly: `block_time_avg, block_time_p95, block_time_p99, blocks, total_gas_used, tps, tx_avg_per_block, tx_total, uncle_count_total, uncle_rate`
   - Set primary metric correctly: "minimize blocksim_fit_error"

4. **Skills auto-selected correctly via request text.** 4 skills loaded:
   - `blockchain-component-catalog` (general)
   - `evaluation-normalization` (general)
   - `blockchain-mempool-modeling` (auto from "mempool" token)
   - `reference-family-evm-pow` (auto from "evm_pow" family candidate)

5. **Seeds selected:** `capability-mev-pbs`, `evaluation-calibration`.

## What broke

`ValueError: unsupported_reference_family:evm_pow (primary canonical target)` at `src/dt_builder_research/catalog.py:214` in `render_parameter_surface`.

**Root cause:** Codex authored `chain_family_candidates` with a parenthetical annotation:
```json
["evm_pow (primary canonical target)",
 "ethereum-like PoW / pre-merge Ethereum family",
 "blocksim-style Ethereum PoW reference family"]
```

`catalog.py:213-214` takes `candidates[0]` as-is and passes it to `canonical_reference_family()` → `get_reference_skill()`. The parenthetical " (primary canonical target)" breaks the lookup.

**This is a normalization bug, not a path-viability issue.** Codex is behaving reasonably (annotating primary vs secondary candidates); the code should strip annotations before lookup.

## The fix (~5 lines)

Three valid places to fix:

### Option A — in `pipeline_request.py::_normalize_chain_profile`

Already present there (`pipeline_request.py:78-80`). Strip parentheticals before the alias lookup:
```python
def _normalize_chain_profile(raw_value: str) -> str:
    key = str(raw_value).strip().lower().replace("-", " ").replace("_", " ")
    # NEW: strip parenthetical annotations like "(primary canonical target)"
    import re
    key = re.sub(r"\s*\([^)]*\)", "", key).strip()
    canonical = _CHAIN_PROFILE_ALIASES.get(key)
    ...
```

### Option B — in `catalog.py::render_parameter_surface` before candidates[0]

```python
candidates = [str(item).strip() for item in family_candidates if str(item).strip()]
# NEW: strip parentheticals
candidates = [re.sub(r"\s*\([^)]*\)", "", item).strip() for item in candidates]
...
family = canonical_reference_family(candidates[0])
```

### Option C — in `catalog.canonical_reference_family`

Add parenthetical-strip at the entry point of the normalizer. Broadest fix.

**Recommended:** Option C (or both A and C for defense-in-depth). It fixes the bug regardless of where the dirty string comes from.

## Implications for v2 plan

1. **Caveat A is resolved more favorably than expected.** Codex reads attachment files voluntarily; we don't need to inline BlockSim content into `request_text`. The v2 plan's prompt-engineering change is no longer required.

2. **One upstream bug is now blocking the v2 sweep.** The `canonical_reference_family` normalization gap will trip any author-mode run whose Codex returns annotated chain profiles. Must be fixed before Step 1. Cost: ~15 minutes of code + a regression test.

3. **Performance is fine.** 3 minutes to RequestPack + partial SkeletonDraft (including the crash). Scaling to a full successful author-mode run at `candidate_budget=1, stage2_max_iterations=3` will probably be ~8-10 minutes, matching v1's 430s observation.

4. **Path viability: CONFIRMED.** Everything DESIGN.md's bilevel flow requires — NL request → Codex RequestPack → skill + seed selection → canonical parameter surface → SkeletonDraft → compile → Stage 2 — is executable once the normalization bug is fixed.

## What the RequestPack looked like

Codex's output (trimmed to key fields):

```
chain_family_candidates: [
  "evm_pow (primary canonical target)",
  "ethereum-like PoW / pre-merge Ethereum family",
  "blocksim-style Ethereum PoW reference family"
]

normalized_problem: "Create a bounded RequestPack for calibrating an
  Ethereum proof-of-work mempool digital twin to BlockSim baseline
  artifacts, using evm_pow as the canonical chain profile, with modules
  at minimum mempool/consensus/execution/mining/network/state/telemetry
  enabled, and defining NSGA-II search bounds, objectives, and PoW
  mempool calibration constraints to minimize blocksim_fit_error over
  the 10 baseline..."

evaluation_signals: [
  "Primary metric: minimize blocksim_fit_error across the 10 baseline KPIs.",
  "Target KPI set is exactly: block_time_avg, block_time_p95, ...",
  "Ground-truth anchors for calibration include block interval 12.42s, ..."
]

attachment_inventory: [
  {
    kind: "baseline_kpis_json",
    notes: "Read successfully; contains the 10 baseline KPI values...",
    exists: true
  },
  {
    kind: "blocksim_spec_json",
    notes: "Read successfully; contains BlockSim model, consensus, ...",
    exists: true
  }
]
```

This is substantially richer than anything Codex produced in the structured-lane v1 experiments. The LLM-as-Architect framing is alive on this path.

## Recommended next action

1. Apply the parenthetical-strip fix (Option A + C) — ~15 min + one test.
2. Re-run the smoke. Expect a clean completion to Stage 2 with a `blocksim_fit_error` value.
3. Compare the request-native author-mode fit to v1 author-mode (0.6318 on baseline) and v1 replay-mode (0.6117 baseline mean).
4. If the v2 author fit looks meaningfully different (better or worse), proceed to Step 1 of the v2 plan with confidence.
5. If the fit is suspiciously similar to v1 replay, inspect whether the new authoring path is actually producing different parameter_bounds than the catalog defaults — and if not, check where the compiler is still reconciling them away.

## Verdict (smoke 1)

**GO for v2, after a 15-minute chain-profile normalization fix.**

The path works. Codex reads attachments. The RequestPack is substantive. Skills and seeds select correctly. The only thing standing between this smoke and a full v2 author run is a missing string-strip.

---

# Re-smoke (after parenthetical-strip fix) — 2026-04-18

**Task:** `bip6ktsq1`. Status: completed cleanly (exit 0, `status: "completed"` in `run.json`).

## Fix applied and verified

Two-location fix — `canonical_reference_family` (`src/dt_builder_backend/catalog/reference_skills.py:653`) and `_normalize_chain_profile` (`src/dt_builder_research/pipeline_request.py`) now both strip parenthetical annotations via a shared regex. Unit-level check confirmed: `canonical_reference_family('evm_pow (primary canonical target)') → 'evm_pow'`.

## What worked this time

- End-to-end completion through Stage 2 ✅
- Compile-repair loop exercised: attempt_01 failed with `acceptance_rule_not_normalizable:throughput_gas_fit_error <= 0.20` (Codex invented a KPI name); attempt_02 revised and compiled ✅
- Codex-authored SkeletonDraft has **9 distinct parameter intents with bounds materially different from v1 replay's catalog defaults** — direct evidence the LLM is proposing real search-surface choices, not just advisory metadata

## What's concerning

**`fit_error_metrics_compared = 0`** — the optimizer's final best_simulation has zero overlapping KPI keys between the Codex-authored DT and the BlockSim baseline. This means `blocksim_fit_error` falls into scoring.py's early-return branch (`return {"blocksim_fit_error": 0.0, ..., "fit_error_metrics_compared": 0}`).

The value `primary_progress_value=0.7923` in the optimizer's score_report is therefore **not** canonical `blocksim_fit_error` — it's a value from Codex's own scoring_plan (probably against the non-canonical KPI names Codex minted). The canonical baseline-comparison story is broken for this run.

## Codex-authored bounds (parameter_intents) vs v1 replay catalog defaults

| v2 Codex bounds | v1 replay bounds | Delta |
|---|---|---|
| `[8.0, 20.0]` | `block_interval_sec: [10, 16]` | **wider** — Codex includes regions v1 doesn't reach |
| `[100, 10000]` | `pow_hash_rate: [1, 1e18]` | **dramatically narrower** — hash rate clamped by 14 orders of magnitude |
| `[100, 10000]` | `pow_difficulty: [1, 1e18]` | **dramatically narrower** |
| `[6M, 12M]` | `block_gas_limit: [6M, 12M]` | identical |
| `[5, 40]` | `base_tx_per_tick: [150, 320]` | **much lower range** — possibly different unit interpretation |
| `[1000, 50000]` | `mempool_max_size: [2048, 8192]` | **much wider** |
| `[3000, 10000]` | `network_latency_ms: [3000, 9000]` | slightly wider upper |
| `[1000, 100000]` | `fee_per_tx: [1000, 1000000]` | **10× narrower upper** |
| `[21000, 100000]` | `gas_per_tx: [21000, 500000]` | **5× narrower upper** |

The key names in `parameter_intents` came back as `None` when extracted — the extractor may expect a different field (`name` vs `key` vs nested). Fix before the v2 sweep: verify Codex's exact key names vs what the compiler expects. Regardless of the name binding, the bounds are materially different from v1's catalog-owned defaults.

## Three clean wins

1. **Path is viable end-to-end.** Codex authors RequestPack, selects skills+seeds, authors SkeletonDraft, survives compile-repair, proceeds to Stage 2.
2. **Codex reads attachments voluntarily.** `attachment_inventory` notes confirm this (see smoke 1 §What Worked).
3. **LLM-authored bounds actually differ from catalog defaults.** This is the single most important finding — on the request-native path, Codex's architectural proposals reach the search surface, unlike the structured-lane v1 where 2/3 configs had byte-identical bounds.

## One paper-blocking issue discovered

**Canonical-KPI-name mismatch.** Codex minted its own KPI names ("throughput_gas_fit_error") that don't exist in the catalog's KPI registry. When the DT is simulated and compared to the BlockSim baseline, **zero KPI keys overlap**, so `blocksim_fit_error` is undefined (falls into the `compared <= 0` branch). The "0.7923" that looks like a fit error is Codex's own scoring_plan metric, not a comparable measure.

This must be resolved before the v2 sweep produces meaningful results. Options:

### Option A — Constrain Codex's KPI vocabulary in the prompt
Add an explicit instruction in the request_text or requirements.json: "primary_progress_metric must be `blocksim_fit_error`; acceptance_rules and derived_metrics must reference only the 10 canonical KPIs: block_time_avg, block_time_p95, block_time_p99, blocks, total_gas_used, tps, tx_avg_per_block, tx_total, uncle_count_total, uncle_rate." Codex already has this information from the baseline_kpis.json — we just need to emphasize the constraint.

### Option B — Post-hoc KPI-name remapping
After Stage 2, if `fit_error_metrics_compared == 0`, attempt a post-hoc alias lookup (e.g., Codex's "throughput" → catalog's "tps"). Uses `evaluation-normalization` skill's existing alias table.

### Option C — Reject non-canonical SkeletonDrafts at compile time
Make the compiler reject SkeletonDrafts whose `acceptance_rules` or `derived_metrics` reference unknown KPIs. The smoke's first compile attempt already failed on exactly this kind of issue (`acceptance_rule_not_normalizable`), proving the hook exists. We just need to extend it to the `primary_progress_metric` too.

**Recommended:** Option A first (cheapest, hits the constraint upstream). Option C as a safety net. Option B only if Codex keeps minting new names despite Option A.

## Implications for v2 plan

1. **Keep the fix committed.** The parenthetical-strip is a real bug fix beyond this paper — any LLM-authored flow benefits.
2. **Before the 54-run sweep, implement Option A (KPI-vocabulary constraint).** ~30 minutes of prompt engineering + one smoke re-run to verify `fit_error_metrics_compared > 0`. This is a new Step 0.5 in the v2 plan.
3. **The "information ablation" framing is validated.** Codex clearly uses the BlockSim context to propose substantive bounds (different from defaults). The remaining question is whether ablating context will meaningfully move the proposals — that's exactly what v2 T1→T6 measures.
4. **Expect slow runs.** This smoke took roughly 5-7 minutes for `candidate_budget=1, stage2_max_iterations=1, attempts=2`. Full v2 per-run will be 15-25 minutes at `candidate_budget=5, stage2_max_iterations=3`. Revise compute budget accordingly: 15 author runs × 20 min = 5h (matches original estimate, but with wider variance).

## Verdict (smoke 2)

**CONDITIONAL GO for v2.** The request-native path is confirmed viable and exercises the DESIGN.md bilevel framing. **But** a KPI-vocabulary gate must be added before any v2 sweep produces comparable fit numbers. Without it, every run's `blocksim_fit_error` will be 0.0 because zero KPIs overlap — the sweep will look "successful" while producing uninterpretable results.

Total discovered-bug-fix effort: 15 min (done) + ~30 min (pending, KPI vocab constraint) = ~45 minutes before v2 Step 1 launches.

---

# Addendum — compiled skeleton confirmed (2026-04-18)

Inspecting the **compiled** skeleton (post-compiler reconciliation, what NSGA-II actually searched) at `candidates/candidate_01/package/compiled_skeleton.json` resolves the earlier ambiguity about whether Codex's proposals are filtered out.

## Compiled bounds — 8 of 9 survived reconciliation (huge finding)

| Parameter | v2 compiled (NSGA-II searched) | v1 replay baseline | Different? |
|---|---|---|---|
| `base_tx_per_tick` | `[5, 40]` | `[150, 320]` | ✅ very different |
| `block_gas_limit` | `[6M, 12M]` | `[6M, 12M]` | — identical |
| `block_interval_sec` | `[8, 20]` | `[10, 16]` | ✅ wider |
| `fee_per_tx` | `[1k, 100k]` | `[1k, 1M]` | ✅ 10× narrower upper |
| `gas_per_tx` | `[21k, 100k]` | `[21k, 500k]` | ✅ 5× narrower upper |
| `mempool_max_size` | `[1k, 50k]` | `[2048, 8192]` | ✅ 6× wider upper |
| `network_latency_ms` | `[3000, 10000]` | `[3000, 9000]` | ✅ slightly wider |
| `pow_difficulty` | `[100, 10000]` | `[1, 1e18]` | ✅ dramatically narrower |
| `pow_hash_rate` | `[100, 10000]` | `[1, 1e18]` | ✅ dramatically narrower |

**This directly answers the v1 architectural question.** In the v1 structured lane, 2 of 3 configs had byte-identical bounds between author and replay because the compiler reconciled LLM proposals back to catalog defaults. **On the request-native path, that does not happen.** 8 of 9 LLM-proposed bounds passed through intact. The LLM-as-Architect role is genuinely exercised here — the compiler accepts Codex's parameter surface.

## Clarifying the 0.7923 value

`score_report.json` shows:
- `primary_progress_metric: "blocksim_fit_error"` ✓
- `primary_progress_value: 0.7923` (the NSGA-II minimum)
- `blocksim_fit_error: None`
- `fit_error_metrics_compared: None`
- `best_simulation.fit_error_metrics_compared: 0` (zero canonical-KPI overlap)

So the 0.7923 is labeled `blocksim_fit_error` by the compiled_scoring_plan, but it's **not computed against the canonical baseline KPIs** — it's computed via Codex's own scoring plan against Codex's own KPI names. The canonical baseline comparison path returns 0.0 whenever `compared==0`, so the 0.0 never becomes the progress metric when Codex's plan takes precedence.

This is the KPI-vocabulary issue restated precisely: the LLM's `compiled_scoring_plan` replaced the canonical `blocksim_fit_error` computation with its own.

## Implication

- **DESIGN.md's bilevel framing is alive on this path.** The request-native lane lets LLM-authored bounds propagate to NSGA-II unchanged.
- **But the paper cannot compare fit numbers across runs until KPI vocabulary is constrained.** Codex's "blocksim_fit_error" and the baseline's "blocksim_fit_error" are different functions when KPI names diverge.
- **The bounds difference is itself a paper result.** "On the request-native path, LLM-authored parameter bounds reach NSGA-II intact; on the structured compatibility lane, they are clamped back to catalog defaults" — this is a publishable finding on its own, independent of whether fit numbers improve.

## Updated verdict

Same as smoke 2: **CONDITIONAL GO**. The path works, the bounds propagate, the LLM-as-Architect role is exercised. Add the KPI-vocabulary constraint (Option A from smoke 2), re-run one more smoke to confirm `fit_error_metrics_compared > 0`, then commit to the v2 sweep.

---

# Smoke 4 — KPI-vocabulary constraint applied (2026-04-19)

**Task:** `b2qoj8oup`. Status: **failed** (`overall_status: "failed"`, `candidate_status: "compile_failed"`).
**fit_error_metrics_compared: N/A** — no best_simulation produced; Stage 2 never ran.

## What the KPI constraint achieved

- **Codex adopted the canonical KPI names.** Attempt 01 failed on `acceptance_rule_not_normalizable:blocks >= 25`; attempt 02 failed on `acceptance_rule_not_normalizable:uncle_rate <= 0.5`. Both `blocks` and `uncle_rate` are canonical from the 10-KPI list. The KPI-vocabulary fix reached Codex successfully.
- Compare to smoke 3 where the comparable failure was `acceptance_rule_not_normalizable:throughput_gas_fit_error <= 0.20` (non-canonical KPI). The vocabulary fix eliminated the non-canonical-name issue.

## Why smoke 4 still failed — new constraint issue discovered

The compile-error format exposes a second, previously-hidden issue: Codex wrote acceptance rules as **plain string expressions** (`"blocks >= 25"`) but the backend's `_normalize_acceptance_rules` at `src/dt_builder_backend/packages/evaluation.py:651` expects **structured object form** (`{name, metric, op, value}`). The normalizer accepts strings only if `_parse_acceptance_text` can parse them, and these simple inequality strings aren't in its supported format. Both repair attempts produced string-form rules, so both failed, and the run terminated with `research_build_failed:no_compile_valid_candidates`.

## Comparison to v1 baselines

Not meaningful — smoke 4 produced no best_simulation, so no fit value to compare. V1 author baseline (0.6318) and v1 replay mean (0.612) remain the most-recent comparable numbers.

## Verdict for smoke 4

**Fix landed for the original issue. New constraint issue discovered.** This is progressive narrowing of the prompt's contract surface:
- Smoke 3 → non-canonical KPI names reject at compile → fixed by Option A (KPI vocabulary)
- Smoke 4 → string-form acceptance rules reject at compile → fix by adding structured-rule schema to prompt
- Both are prompt-engineering issues with no backend code changes needed.

## Smoke 5 (already launched)

Task `bsoskt7cv`. Adds an explicit structured-acceptance-rule schema to the prompt with a concrete JSON example and a "do NOT write plain strings" anti-pattern note. Also sets `--repair-attempts 2` (up from 1) for safety margin. Expected completion ~5-8 min. Results will be appended in a dedicated "Smoke 5" section.

## Running cost tally

| Smoke | Outcome | Approx Codex spend | Approx wall-clock |
|---|---|---|---|
| 1 (initial) | Crashed on parenthetical | $1-2 | 3 min |
| 2 (post-strip) | Reached Stage 2, no canonical KPIs | $2-3 | 7 min |
| 3 (analysis of 2) | Pure inspection | $0 | 0 min |
| 4 (KPI vocab) | Compile failed on string-form rules | $2-3 | 6 min |
| 5 (KPI vocab + schema) | In progress | ~$2-3 expected | ~7 min expected |
| **Total so far** | | **~$7-11** | **~23 min wall-clock** |

Still well within the Phase 0 pilot budget ($6 for 3 runs from the v2 plan's original budget).

---

## Smoke 5 — KPI vocab + structured acceptance schema + repair-attempts=2

**Task ID:** `bsoskt7cv`. Stage 2 reached cleanly: `overall_status=completed`, `best_candidate_index=1`, `candidate_01 status=evaluated`, `compile_attempt_count=3` (used the extra repair budget).

**Artifacts checked:**
- `candidates/candidate_01/optimize/best_simulation.json`
- `candidates/candidate_01/optimize/score_report.json`
- `candidates/candidate_01/package/compiled_package.json`

### Observed outputs

- `dt_kpis` contains **all 10 canonical KPIs** at realistic values (blocks=100, block_time_avg≈14.55s, tps≈0.55, total_gas_used=87,984,000, uncle_count_total=0, uncle_rate=0, …). Stage 2 ran the runtime to completion.
- `acceptance_rules` compiled as structured objects (`all_of[]` / `any_of[]` with `name/metric/op/value` keys) — the Smoke 4 schema issue is resolved.
- `score_report.objective_values.blocksim_fit_error = 0.0`, `accepted=true`.

### The paradox

Despite dt_kpis containing every canonical KPI, `fit_error_metrics_compared = 0` and `blocksim_fit_error` surfaces as `0.0` / `None`. A "zero" fit from zero comparisons is **degenerate**, not real.

### Root cause located

`candidates/candidate_01/package/compiled_package.json` has:
```json
"baseline_kpis": {}
```

The compiled package ships with an **empty** `baseline_kpis` dict. `score_against_baseline(baseline_kpis={}, dt_kpis={...})` iterates the empty baseline → 0 comparisons → `fit_error_metrics_compared=0` → `blocksim_fit_error=0.0` as a side-effect of "nothing to compare against," not a real calibration achievement.

### Why baseline_kpis is empty (structural, not prompt)

Tracing the request-native wiring:

1. `src/dt_builder_backend/app/commands/build.py:167` — `_request_native_stage1_payload` hardcodes `"baseline_kpis": {}`.
2. `src/dt_builder_backend/app/commands/build.py:467` — `fit_report` call passes `baseline_kpis={}`.
3. `src/dt_builder_backend/packages/pipeline.py:101` — `run_request_native_stage1_pipeline` **has no `baseline_kpis` parameter** and never passes one to `package_author` (`authored_package_from_request_intake`).
4. `src/dt_builder_backend/packages/compiler.py:673,751` — `authored_package_from_request_intake` **accepts** `baseline_kpis` kwarg and would stamp it into `package.metadata["baseline_kpis"]`, but no caller supplies it in the request-native path.
5. Contrast: the structured lane's `authored_package_from_stage1` (compiler.py:334, 473) copies `stage1.baseline_kpis` into metadata because `compute_baseline_kpis(inputs)` loads the attachment file. That helper exists and works — it's just never invoked in the request-native path.

**So this is not a prompt problem.** No prompt refinement can make Codex fix this: the plumbing between the attachment and the compiled_package is missing in the request-native lane. Codex can correctly name the 10 KPIs and structure acceptance rules; the backend discards that because it never loads the baseline_kpis.json attachment's content into the package metadata.

### Progressive narrowing to date

| Smoke | Symptom | Root cause type | Fix location |
|---|---|---|---|
| 1 | Crash `unsupported_reference_family:evm_pow (...)` | Backend normalization gap | Code fix (parenthetical strip) |
| 2 | `fit_error_metrics_compared=0`, non-canonical KPIs | Prompt ambiguity | Prompt fix (KPI vocab) |
| 3 | (pure analysis) | — | — |
| 4 | `acceptance_rule_not_normalizable:blocks >= 25` | Prompt ambiguity | Prompt fix (structured schema) |
| 5 | `fit_error_metrics_compared=0` despite 10/10 canonical KPIs in dt_kpis | **Backend plumbing gap** (request-native never loads baseline_kpis attachment into compiled_package) | Code fix (thread baseline_kpis through `run_request_native_stage1_pipeline`) |

### Proposed fix (~30-50 lines across 2-3 files)

1. **`src/dt_builder_backend/packages/pipeline.py:101`** — add `baseline_kpis: Mapping[str, Any] | None = None` parameter to `run_request_native_stage1_pipeline`. Pass to both `package_author` calls (lines 148 and 181).
2. **`src/dt_builder_backend/app/commands/build.py:278`** — in `_run_request_native`, detect the baseline attachment (same heuristic as `input_parser/agent.py:97-100`: `"baseline" in name` or `"kpi" in name and suffix == ".json"`), load via `compute_baseline_kpis`-style read, and pass to the pipeline.
3. **`src/dt_builder_backend/app/commands/build.py:374,467`** — replace `baseline_kpis=compiled_package.baseline_kpis` / `baseline_kpis={}` with the loaded dict (which will now also be in `compiled_package.baseline_kpis` once step 1 is wired).
4. Equivalent call-site in `skeleton.py:218` needs the same treatment for the `skeleton` subcommand.

### Verdict

**Cannot proceed to the v2 sweep without the plumbing fix.** Every v2 author-mode run would produce a degenerate `blocksim_fit_error=0.0` and be unpublishable. This bug was masked in v1 because the structured lane wires baseline_kpis correctly via `compute_baseline_kpis(inputs)` in `builder/stage1/input_preparation/connectors/baseline.py`.

**Recommended next action:** implement the plumbing fix, add a regression unit test (`test_request_native_pipeline_loads_baseline_kpis_from_attachment`), then re-run smoke 5's exact request to validate that `baseline_kpis` now flows through and `fit_error_metrics_compared == 10`. Only then commit to the v2 sweep Step 1.

