# Part 1 v2 Step 0 — Request-native path verification

**Date:** 2026-04-18
**Goal:** Determine whether the request-native path (`dt_builder_research.cli:main run --request ... --attachment ...`) can cleanly accept BlockSim-shaped attachments before committing to the 10-12 day v2 sweep effort.

**Verdict: PASS** — with two manageable caveats (see §4).

## 1. CLI surface confirmed

`dt-builder-research build` subcommand accepts (`src/dt_builder_research/cli.py:39-91`):

| Flag | Part 1 v2 mapping |
|---|---|
| `--request` (required) | NL problem statement ("calibrate ETH PoW mempool DT against BlockSim...") |
| `--attachment` (multiple) | `blocksim_spec.json`, `trace.jsonl`, `baseline_kpis.json`, `protocol_context.md` |
| `--skill` (multiple) | Force-load specific skills (T3 ablation) |
| `--candidate-budget` | Outer-loop iteration count (T6 = 5) |
| `--stage2-max-iterations` | Existing knob, matches v1 config |
| `--seed` | Deterministic NSGA-II seeding |
| `--disable-stage2-redesign` | Optional — off by default per DESIGN.md L270-271 |

All seven information-tier inputs from the v2 plan map to existing CLI flags. **No new CLI flags needed.**

## 2. How attachments actually flow to Codex

This is the key finding that changes the v2 plan's execution model.

**Attachments are passed to Codex as absolute file paths, not as inlined content.** From `src/dt_builder_research/prompts.py:131-134`:

```python
def _attachment_lines(attachments: Sequence[str]) -> str:
    if not attachments:
        return "(no attachments)"
    return "\n".join(f"- {str(Path(path).resolve())}" for path in attachments)
```

And from `prompts.py:217-220`:

> "The agent may inspect attachment paths in the workspace when needed.
> Do not inspect repository files or project memory unless an attachment must be read.
> User request: ...
> Attachment paths: <list of absolute paths>"

The CODEX app-server sandbox is **read-only filesystem** (`app_bundle/settings/codex.json: sandbox_mode=read-only`), and the prompt explicitly permits attachment reading. So the LLM *can* read `blocksim_spec.json`, `trace.jsonl`, etc., but **whether it chooses to read them depends on its own tool-use policy**. This has implications for the information-ablation ladder (see §3).

File-suffix → kind mapping is permissive (`pipeline_request.py:31-32`): `.json → "json"`, `.jsonl → "jsonl"`, `.md → "md"`. No suffixes are filtered out. All four v2 attachment types pass through.

## 3. Per-tier feasibility (all 6 tiers implementable)

| Tier | Mechanism | Status |
|---|---|---|
| T1 — Minimal request | NL + `blocksim_spec.json` + `baseline_kpis.json` as attachments | ✅ works today, no code changes |
| T2 — + protocol context | Add `protocol_context.md` + pre-sampled trace slice | ✅ works today; pre-sampling trace to keep it small is a 20-line helper |
| T3 — + domain skills | `--skill reference-family-evm-pow --skill blockchain-mempool-modeling --skill blockchain-component-catalog --skill evaluation-normalization` | ✅ works today; auto-selection (via request text containing "evm_pow"/"mempool") also triggers these (`skills.py:22-50`), but explicit `--skill` is safer |
| T4 — + seeds + parameter surface | Already wired — `catalog.py` builds reference_summary including seed content + parameter surface when chain_family candidates are identified; prompt embeds it (`prompts.py:294`) | ✅ works today |
| T5 — + per-KPI delta feedback | Embed delta table into request text OR into a `requirements.json`-style attachment loaded via prior-candidate feedback | ✅ ~0.5 day helper to compute + format delta table; embedding is via existing prompt sections |
| T6 — + iteration history | `candidate_budget=5` triggers outer loop; prior `SkeletonDraft` + `compile_error` + `feedback_history` already embedded via `prompts.py:246-263, 289-290` | ✅ works today |

**Conclusion for §3:** All six tiers implementable without modifying the `dt_builder_research` package. The only new code is the per-KPI delta formatter for T5.

## 4. Two caveats and their mitigations

### Caveat A — Codex may not read the attachments

The prompt says "may inspect attachment paths" but doesn't force it. If Codex ignores the files and only reads the NL request text, T1's "minimal request" tier becomes "NL request only, attachments ignored" — which defeats the tier.

**Mitigation (2 options, choose one per tier):**

1. **Inline critical content into `request_text`** for T1-T5. e.g., the request text contains:
   > "Calibrate an Ethereum PoW mempool DT. Baseline KPIs to match: `{tps: 4.1, block_time_avg: 12.3, uncle_rate: 0.053, ...}`. BlockSim spec: `{model: ethereum, Binterval: 12.42, Bdelay: 6.0, ...}`. Full artifacts at: `<attachment paths>` (read these for detail)."
   
   This guarantees the content reaches Codex even if it ignores the attachments. Attachments remain for detailed inspection.

2. **Instrument the logged worker turns** per `inspect_codex_context.py` (planned in v2 Step 2) to verify whether Codex actually issued a file-read tool call. If it didn't for a tier, flag that tier's results as "information not actually consumed" in the paper.

Option 1 is safer for the paper. Option 2 is more honest but risks wasted tier runs.

**Recommendation:** Use Option 1 (inlined content) as primary, with Option 2 (instrumentation) as verification. This is a prompt-engineering enhancement, not a blocker.

### Caveat B — The "`_ATTACHMENT_SKILLS`" auto-selection trap

`skills.py:13-21` auto-selects a skill based on attachment suffix:
```
.doc/.docx → "doc"
.pdf       → "pdf"
.csv/.tsv/.xls/.xlsx → "spreadsheet"
```

There's **no** mapping for `.json`, `.jsonl`, `.md`. So the BlockSim attachments won't auto-trigger any attachment-specific skill. This is **benign** — we don't need `doc` or `pdf` skills for this experiment — but it means the general skills (`_GENERAL_SKILLS = ("blockchain-component-catalog", "evaluation-normalization")`) and reference-family skills (via request text) are the only ones auto-loaded. For T3 we'll explicitly pass `--skill` flags to force domain-skill loading; that's already the plan.

No mitigation needed. Just documented for completeness.

## 5. Additional confirmations

- ✅ `--candidate-budget` is an outer-loop control (`cli.py:46`), propagates through `run_build` → `pipeline.py:run_build` → `_build_candidate_v2` loop. T6 with `candidate_budget=5` will invoke the loop as DESIGN.md §L264-273 intends.
- ✅ `--stage2-max-iterations` is the Stage 2 inner-loop control (`cli.py:47`), already present in v1 configs.
- ✅ `--disable-stage2-redesign` is available; for v2 clean-calibration runs it should probably be set to keep Stage 2 as pure NSGA-II calibration (matches v1 behavior where structural_feedback_use_llm=False).
- ✅ Feedback history is already embedded in Stage 1 authoring prompt (`prompts.py:246, 289-290`) — T6 iteration context is free.
- ✅ Seeds are auto-selected via `ReferenceCatalog.select_seed_bundles(request_pack)` (earlier verification) — request text containing "Ethereum PoW" will pull in `family-evm-pow.json` + `evaluation-calibration.json`.
- ✅ Parameter-surface guidance (`parameter_registry_prompt_fragment()`) is embedded in the reference_summary via `catalog.render_reference_summary` + `prompts.py:294`.

## 6. Recommendations for the v2 plan

Based on this verification, update the v2 plan with these concrete adjustments:

1. **Replace "attachment content flows to LLM automatically" assumption with explicit inlining.** For T1-T5, build the NL `request_text` to contain summary content (spec core fields, baseline KPIs, delta table). Attachments are still passed but as supporting detail, not the primary content channel. Document this choice.

2. **Confirmed zero-code-changes to `dt_builder_research`** for T1, T2, T3, T4, T6. Only T5 needs a ~50-line `kpi_delta.py` helper. The sweep-driver (`run_part1_v2_sweep.py`) is still ~150 lines of orchestration code on top of `subprocess.run(["dt-builder-research", "build", ...])` or direct import of `run_build`.

3. **Direct import recommended over subprocess.** Calling `from dt_builder_research.pipeline import run_build` directly avoids subprocess startup cost and makes `inspect_codex_context.py` logging easier. Each tier's sweep-driver entry becomes one `run_build(...)` call with tier-specific args.

4. **Trace sample strategy for T2+.** `trace.jsonl` has 33 blocks for the baseline config. Pre-sample to the 10 most recent blocks in a compact summary file to keep attachment size manageable. Do this in the v2 driver, not in `dt_builder_research` core.

5. **`--disable-stage2-redesign` recommendation.** For the information-ablation experiment, Stage 2 structural redesign is a confounder — it lets Codex change the skeleton mid-optimization, which muddles the "authoring-only" isolation the ablation is testing. Pass `--disable-stage2-redesign` for T1-T6 to keep Stage 2 as pure NSGA-II on the authored skeleton. Document this as part of the experimental setup.

## 7. Risks still unvalidated

This Step 0 verification was a **read-only code audit**. Not yet tested empirically:

1. Does `run_build` with a mocked/short request actually complete end-to-end against the real `codex app-server`? (Would need a 1-run smoke test; ~10 minutes.)
2. Does Codex in practice issue file-read tool calls on absolute paths under `paper_experiments/`? (Would need one real smoke run and inspection of the worker audit log.)
3. Does `candidate_budget=5` complete within a reasonable wall-clock? (Would need one real smoke run; ~30-60 minutes.)

These are the three items a "smoke test" would resolve. Each is ~0.5-1 hour. None is a blocker for Step 0 verification — they are operational validations for when Step 1 of v2 starts.

## 8. Go / no-go

**Decision: GO.** Request-native path cleanly accepts the four Part 1 attachment types. All six ablation tiers are implementable with trivial code additions. Two caveats are mitigable via prompt engineering (inline critical content into `request_text`) and documented orthogonal risk (`--disable-stage2-redesign`).

The v2 plan's Step 0 goal — "verify the request-native path accepts BlockSim attachments cleanly" — is satisfied. Move to Step 1 (build the tier-aware sweep driver) when ready, subject to the three unvalidated operational items being addressed in a quick smoke test before the full sweep launches.
