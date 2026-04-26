# Phase 3 — Three-axis + Codex Expansion (detailed plan)

> Planning only — no production code. See [`00_META_PLAN.md`](./00_META_PLAN.md) for cross-cutting rules, source-of-truth docs, and locked-in decisions.

This phase implements the always-on three-axis objective vector `J = [J_fit, J_stab, J_cost]` (METHODOLOGY.md §1.2), deploys five new Codex agents (D1–D5) in a committee orchestration, bootstraps ten new skills (E1–E10) via a Codex drafter/reviewer pair, and parallelizes custom-component synthesis per candidate. Phase 3 builds on Phase 2's `𝒜_global` archive and top-K exemplar mechanism.

---

## 1. Goal

Activate the full bi-level methodology formalized in `METHODOLOGY.md` §1.2 and §2 by:

1. Making three-axis objectives `[J_fit, J_stab, J_cost]` **always-on** in every compiled skeleton, with explicit `weight=0.0` as the opt-out mechanism.
2. Deploying five new Codex agents (D1–D5) that enforce architectural critique, propose unexplored Pareto regions, diagnose Stage-2 stalls, and narrate constraint domination.
3. Bootstrapping ten new skills (E1–E10) via a Codex-driven `skill_drafter` → `skill_reviewer` loop, enabling rapid knowledge distillation into the optimization process.
4. Parallelizing custom-component synthesis per candidate to reduce compilation latency.
5. Orchestrating agents in the committee pattern locked in META_PLAN §2.3: pre-compile critic (blocking), post-Stage-2 parallel triad, redesign-triggered pair.

**Dependency on Phase 2.** `𝒜_global` and top-K exemplars must be in place — D1, D2, D4 consume them. Phase 3 does not implement the archive; it consumes the stable API from Phase 2.

---

## 2. Scope

| Axis | Item | Subsection |
|---|---|---|
| A | A4 always-on `[J_fit, J_stab, J_cost]` (weight=0 opt-out) | §4.1 |
| D | D1 `architecture_critic` (pre-compile blocking) | §4.2 |
| D | D2 `pareto_analyst` (post-Stage-2, parallel triad) | §4.3 |
| D | D3 `stability_cost_proposer` (conditional, parallel triad) | §4.4 |
| D | D4 `constraint_domination_explainer` (redesign-parallel) | §4.5 |
| D | D5 `redesign_diagnostician` (post-Stage-2, replaces raw feedback) | §4.6 |
| — | Committee orchestration + feature flag | §4.7 |
| E | E1–E10 Codex-bootstrapped skills | §4.8 |
| C | C3 parallel custom-component synthesis | §4.9 |

## 3. Dependencies

- **Upstream (blocking):** Phase 2 (`𝒜_global`, top-K exemplars, hypervolume).
- **Upstream (soft):** Phase 1 (parallel NSGA-II, candidate loop parallelism, bench harness).
- **Downstream:** Phase 4 (config consolidation, asset-execution tests for E1–E10, CI matrix expansion).

---

## 4. Concrete work items

### 4.1 A4 — three-axis always-on (weight=0 opt-out)

**Methodology basis:** METHODOLOGY.md §1.2 (three-axis `J`), §2.1 (upper-level selects over the frontier of all axes).

**Files touched:**
- `src/dt_builder_research/pipeline_skeleton.py:_normalize_skeleton_draft` (~50 new lines after objective-normalization block near line 600+)
- `src/dt_builder_backend/catalog/spec/kpi_calculators.py:_register_all_kpis` (+~80 lines for new J_stab and J_cost KPIs; see Phase 1 B3.1 which splits this function per-family — Phase 3 adds the new KPIs inside those split helpers)
- `src/dt_builder_research/contracts.py` (+~5 lines — schema v3 marker)
- `src/dt_builder_research/run_ledger.py` (+~10 lines — `score_report.json` schema)

**Normalization rule.** In `_normalize_skeleton_draft`, after existing objective-spec normalization:

```python
def _ensure_three_axis_objectives(
    draft_objectives: list[ObjectiveSpec],
    seed_type: str | None,
    request_metadata: dict,
) -> list[ObjectiveSpec]:
    """Always emit three axes (J_fit, J_stab, J_cost) with weight=0 opt-out.
    
    Map existing objectives to axes; auto-populate missing ones with weight=0.
    """
    axes = {"J_fit": None, "J_stab": None, "J_cost": None}
    for obj in draft_objectives:
        axis = _classify_axis(obj.metric)  # routes blocksim_fit_error→J_fit,
                                            # reorg_rate/… →J_stab, sim_wall_clock_ms/…→J_cost
        if axis and axes[axis] is None:
            axes[axis] = obj
    default_weights = _seed_default_weights(seed_type)  # see table below
    for axis, default_w in default_weights.items():
        if axes[axis] is None:
            axes[axis] = ObjectiveSpec(
                name=axis, metric=_default_metric_for(axis),
                direction="min", weight=default_w,
            )
    return [axes["J_fit"], axes["J_stab"], axes["J_cost"]]
```

**Default weights by seed type** (answers META_PLAN §2.1):

| Seed type | J_fit | J_stab | J_cost |
|---|---|---|---|
| `evaluation-calibration` | 1.0 | 0.0 | 0.0 |
| `evaluation-stability-cost` | 0.0 | 0.6 | 0.4 |
| `evaluation-three-axis` (new) | 0.5 | 0.3 | 0.2 |
| *no seed / default* | 0.5 | 0.3 | 0.2 |

**New seed:** `app_bundle/seeds/evaluation-three-axis.json` shipped alongside existing calibration + stability-cost seeds.

**Catalog KPI additions.** Adds per-family J_stab KPIs and universal J_cost KPIs to `kpi_calculators.py` (inside the family-split helpers created by Phase 1 B3.1):

**J_stab per-family proposals** (subset — full list to be refined in implementation with D3 agent's help):

| Family | Primary J_stab KPI | Secondary |
|---|---|---|
| `bitcoin` / `bitcoin_reference` | `reorg_rate` | `orphan_rate`, `stale_probability_avg` |
| `evm_pos` | `validator_participation_std` | `finality_delay_avg`, `missed_slots_ratio` |
| `evm_pow` | `reorg_rate` | `stale_probability_avg`, `difficulty_volatility` |
| `solana` | `leader_schedule_divergence` | `confirmation_variance` |
| `tendermint` | `round_change_rate` | `timeout_rate` |

**J_cost universal KPIs** (not family-specific):
- `sim_wall_clock_ms` — total simulation execution time.
- `sim_tick_count` — number of ticks executed.
- `peak_memory_mb` — peak process memory during simulation (optional; Phase 4 if adds overhead).

**Migration.** Skeletons authored pre-Phase-3 lacking J_stab or J_cost axes are auto-extended with `weight=0.0`. Artifact schema bumps to v3.

**Tests:**
- `tests/test_pipeline_skeleton.py` — assert three-axis presence after `_normalize_skeleton_draft` for every seed type.
- `tests/test_kpi_calculators.py` — assert new KPIs registered per family.
- FixtureAgent replay with `evaluation-calibration` seed — produce three axes, weights `[1.0, 0.0, 0.0]`.

**Feature flag.** `--three-axis {always, opt_in, off}` for rollout; default becomes `always` at Phase 3 exit. `opt_in` honors skeleton-declared axes only (Phase 2 behavior). `off` forces back to pre-Phase-3 single-axis (emergency rollback).

**Success criteria.** Every compiled skeleton declares three axes; `score_report.json` records three-axis scoring; byte-identical calibration runs at `--three-axis=always` with `weights=[1,0,0]` match pre-Phase-3 output.

---

### 4.2 D1 — `architecture_critic` (pre-compile blocking gate)

**Role.** Reviews a `SkeletonDraft` against `𝒜_global` exemplars and METHODOLOGY.md §1.3 structural-validity invariants before compilation begins. Runs in a bounded accept-or-revise loop (≤2 iterations) to prevent wasted compile attempts.

**Agent TOML** (`app_bundle/codex/agents/architecture_critic.toml`):
```toml
description = "Structural review of SkeletonDraft candidates against global Pareto exemplars and methodology invariants."
model = "gpt-5.4"
model_reasoning_effort = "medium"
developer_instructions = """
You are an architectural auditor for blockchain digital-twin design.

Role: Review a proposed SkeletonDraft and provide accept/revise feedback based on:
1. Consistency with the system specification (RequestPack).
2. Compatibility with the global Pareto archive (𝒜_global) — are there high-performing similar topologies?
3. Compliance with METHODOLOGY.md §1.3 structural validity (DAG of components, semantic rules).
4. Risk of infeasibility (e.g., unsupported KPI references, impossible parameter bounds, circular dependencies).

Output exactly one decision:
- "accept" (with brief rationale), OR
- "revise" (with specific proposed changes)

Binary gate. Never output both. Max 2 revisions before the orchestrator forces a compile attempt.
"""
```

**Prompt skeleton** (in `src/dt_builder_research/prompts.py:build_architecture_critic_prompt`):

```python
def build_architecture_critic_prompt(
    self, *, skeleton_draft, request_pack, global_archive_exemplars,
    methodology_doc_section,
) -> PromptPack:
    prompt_text = textwrap.dedent(f"""
        Stage: Architecture Critic

        Review the proposed SkeletonDraft and decide: accept or revise.

        RequestPack:
        {json.dumps(request_pack.to_dict(), indent=2)}

        Proposed SkeletonDraft:
        {json.dumps(skeleton_draft.to_dict(), indent=2)}

        Top-K exemplars from 𝒜_global:
        {json.dumps(global_archive_exemplars, indent=2)}

        Structural-validity invariants (METHODOLOGY.md §1.3):
        {methodology_doc_section}

        Output the binary decision + rationale. If "revise", list exact changes.
    """).strip()
    return PromptPack(
        stage="architecture_critic",
        schema={"decision": str, "rationale": str, "proposed_changes": [str]},
        prompt_text=prompt_text,
        skill_names=(),
        metadata={"stage": "architecture_critic"},
    )
```

**Integration** (in `pipeline.py:_build_candidate_v2`, pre-compile, before the compile-repair loop around today's line 303):

```python
critic_iterations = 0
accepted = False
while critic_iterations < 2 and not accepted:
    critic_prompt = prompt_manager.build_architecture_critic_prompt(
        skeleton_draft=current_draft,
        request_pack=request_pack,
        global_archive_exemplars=archive.top_k(k=5, utility_weights=weights),
        methodology_doc_section=load_methodology_section("1.3"),
    )
    critic_result = active_agent.run_structured_turn(...)
    if critic_result.payload["decision"] == "accept":
        accepted = True
    else:
        feedback_history.append(CandidateFeedbackSummary(
            source="architecture_critic",
            feedback=critic_result.payload.get("proposed_changes", []),
        ))
        # Re-run skeleton-draft prompt with this feedback
        current_draft = _resample_skeleton_draft(...)
        critic_iterations += 1
# After ≤2 iterations, proceed to compile regardless
```

**Tests.** FixtureAgent-backed test that D1's `accept` path bypasses the revise loop; revise path loops ≤2 times then falls through to compile.

---

### 4.3 D2 — `pareto_analyst` (post-Stage-2, parallel triad)

**Role.** After Stage 2, analyze the local Pareto frontier `P*_d` plus `𝒜_global`. Identify under-covered regions of objective space and propose specific architectural hypotheses that might fill them.

**TOML** (`app_bundle/codex/agents/pareto_analyst.toml`):
```toml
description = "Post-Stage-2 Pareto frontier analyst — identifies unexplored regions and proposes structural variations."
model = "gpt-5.4"
model_reasoning_effort = "medium"
developer_instructions = """
Analyze the local Pareto frontier from a completed Stage-2 optimization run,
and the global archive 𝒜_global. Identify objective-space regions lacking exemplars.
Propose architectural hypotheses (e.g., "add DA redundancy to reduce J_cost at
acceptable J_stab trade-off") that would fill those gaps.

Output a prioritized list of gap hypotheses, each with:
- region_description: which objective-space region lacks coverage
- root_cause: why no existing candidate has reached it
- proposed_skeleton_change: sketch of the draft change to try next
"""
```

**Output schema.** `{gap_hypotheses: [{region_description: str, root_cause: str, proposed_skeleton_change: str}]}`

**Integration.** Fired concurrently in the post-Stage-2 triad (see §4.7). Output appended to `feedback_history` and surfaced in the next candidate's skeleton-draft prompt as "proposed gap directions".

---

### 4.4 D3 — `stability_cost_proposer` (conditional, parallel triad)

**Role.** Triggered when `SkeletonDraft.objective_specs` has `weight=0.0` for J_stab or J_cost. Proposes concrete axis-enabling changes: metric choices, target bounds, and a rationale.

**Trigger condition.** Set during normalization in `pipeline_skeleton.py`:

```python
fire_d3 = any(
    obj.weight == 0.0 for obj in skeleton_draft.objective_specs
    if obj.name in ("J_stab", "J_cost")
)
```

**Output schema.** `{axis_name: str, proposed_objectives: [{metric_name: str, target_bounds: [float, float], weight: float, rationale: str}]}`

**Integration.** Post-Stage-2 triad (parallel with D2 and D5). If D3 fires and returns non-empty proposals, next candidate's skeleton prompt includes D3's proposals as "optional upgrade directions" — next architect turn decides whether to adopt.

---

### 4.5 D4 — `constraint_domination_explainer` (redesign-parallel)

**Role.** When a candidate is rejected for constraint violation (during Stage 2 or at the redesign gate), D4 produces a narrative explanation of *why* the constraints were violated, feeding human understanding and D5's root-cause diagnosis.

**Output schema.** `{violated_constraint: str, dominating_factors: [str], severity: "low"|"medium"|"high"|"critical", recovery_path: str | null}`

**Integration.** Fires in parallel with existing `redesign_reviewer` when `should_trigger_structural_redesign` returns True. Lives in `builder/stage2/orchestrator.py` around line 316 (per architecture.md §5.3 redesign trigger).

---

### 4.6 D5 — `redesign_diagnostician` (post-Stage-2, replaces raw feedback)

**Role.** Structured root-cause analysis of Stage-2 stalls. Replaces the raw textual feedback that currently flows through `loop/redesign.py:should_trigger_structural_redesign`. Outputs a decision-tree verdict: plateau, constraint-infeasibility, unreachable-targets, or metric-mismatch.

**Full prompt skeleton** (per META_PLAN requirement to include ≥2 agent prompt skeletons verbatim):

```python
def build_redesign_diagnostician_prompt(
    self, *, stage2_journal, redesign_history,
    constraint_violations, frontier_statistics,
) -> PromptPack:
    prompt_text = textwrap.dedent(f"""
        Stage: Redesign Diagnostic

        Stage-2 optimization has stalled or failed acceptance.
        Analyze the journal + frontier statistics and identify the root cause.

        Decision tree:
          1. Frontier converging?  If NO → plateau.  Recommend: broaden parameter bounds OR change components.
          2. Constraints consistently violated?  If YES → constraint_infeasibility.  Recommend: relax the
             violated constraint OR redesign the offending component.
          3. Are all J_fit values >> target?  If YES → unreachable_targets.  Recommend: recalibrate target
             or baseline KPIs.
          4. Primary_progress_metric saturated with no J improvement?  If YES → metric_mismatch.
             Recommend: switch metric or add secondary objectives.

        Inputs:
          Stage-2 journal (per-iteration):
          {json.dumps(stage2_journal, indent=2)}

          Redesign history (prior diagnoses):
          {json.dumps(redesign_history, indent=2)}

          Constraint violations:
          {json.dumps(constraint_violations, indent=2)}

          Frontier statistics (HV, spread, convergence rate):
          {json.dumps(frontier_statistics, indent=2)}

        Output exactly one diagnosis:
          {{
            "root_cause": "plateau" | "constraint_infeasibility" | "unreachable_targets" | "metric_mismatch",
            "confidence": float in [0, 1],
            "recommended_action": str,
            "estimated_effort": "low" | "medium" | "high",
            "revised_parameters": {{...}} (optional)
          }}
    """).strip()
    return PromptPack(
        stage="redesign_diagnostician",
        schema={...},
        prompt_text=prompt_text,
        skill_names=("redesign-diagnostic-playbook",),  # E7
        metadata={"stage": "redesign_diagnostician"},
    )
```

**Integration.** Called from `builder/stage2/loop/redesign.py:should_trigger_structural_redesign` when the `redesign_agent` kwarg is non-None; else falls back to the legacy heuristic. This replaces the current raw feedback pathway but preserves the boolean gate semantics.

---

### 4.7 Committee orchestration + `--committee-mode` feature flag

**Per-outer-iteration flow** (implementing META_PLAN §2.3):

```
┌─────────────────────────────────────────────────────────────────────┐
│ For each candidate in run_build:                                   │
│                                                                     │
│  1. Draft skeleton (existing architect turn)                       │
│  2. PRE-COMPILE BLOCKING: D1 architecture_critic ≤2 accept/revise │
│  3. Compile (existing compile-repair loop)                         │
│  4. Stage 2 (existing NSGA-II; Phase 2's 𝒜_global updated)        │
│  5. POST-STAGE-2 PARALLEL TRIAD:                                   │
│       ├─ D2 pareto_analyst                                          │
│       ├─ D3 stability_cost_proposer (if J_stab/J_cost weight=0)   │
│       └─ D5 redesign_diagnostician                                 │
│     (fired concurrently via asyncio.gather over worker invocations)│
│  6. If redesign triggered:                                          │
│     REDESIGN PAIR IN PARALLEL:                                      │
│       ├─ existing redesign_reviewer                                 │
│       └─ D4 constraint_domination_explainer                        │
│  7. Record SkeletonCandidateRecord; update 𝒜_global                │
└─────────────────────────────────────────────────────────────────────┘
```

**CLI flag.** `--committee-mode {legacy, full}` (default `legacy` during Phase 3 rollout). `legacy` disables D1–D5 (keeps Phase 2 behavior). `full` enables all five.

**Across candidates.** When `candidate_budget > 1`, candidates run on separate Codex app-server subprocesses via Phase 1's `--max-workers` mechanism; each subprocess has its own isolated `CODEX_HOME`. The committee pattern above runs *inside* each candidate.

**Concurrency ceiling** (answers META_PLAN §6 Q3 for C3).
- Per candidate: triad fan-out ≤ 3 concurrent worker turns.
- Across candidates (Phase 1 C2): ≤ `cpu_count() // 2`, hard cap `DT_MAX_WORKERS_CEILING` (default 4).
- C3 custom-component synth: `min(4, len(component_intents))`.

**Tests.**
- FixtureAgent-backed tests for each agent in isolation.
- End-to-end committee test with `--committee-mode full` + deterministic fixtures.
- Live-gated test under `DT_RUN_LIVE_REDESIGN_TESTS` exercising the full 9-agent committee.

---

### 4.8 E1–E10 — Codex-bootstrapped skills

**Bootstrap pipeline** (decision locked in META_PLAN §2.2):

```
topic_brief + METHODOLOGY.md excerpt + 𝒜_global exemplars
        │
        ▼
┌──────────────────────┐
│ skill_drafter agent  │ →  draft SKILL.md (frontmatter + 2-5 bullets)
└──────────────────────┘
        │
        ▼
┌──────────────────────┐
│ skill_reviewer agent │ →  refined SKILL.md  OR  "APPROVED"
└──────────────────────┘
        │                  (loop ≤3 rounds max — answers META_PLAN §6 Q4)
        ▼
┌──────────────────────┐
│ Human review gate    │ →  committed to app_bundle/skills/E{N}/SKILL.md
└──────────────────────┘
```

**Loop depth** (answers META_PLAN §6 Q4): **3 drafter↔reviewer rounds max.** If not APPROVED by round 3, the round-3 draft is saved + flagged for mandatory human review before commit.

**Two new agents** (`app_bundle/codex/agents/`):

```toml
# skill_drafter.toml
description = "Author initial SKILL.md for DT optimization guidance."
model = "gpt-5.4"
model_reasoning_effort = "medium"
developer_instructions = """
Produce a concise SKILL.md:
- YAML frontmatter with name, description (one sentence).
- Guidance section: 2-5 bullet points of concrete, actionable advice.
Tone: accessible to a blockchain engineer; examples from blockchain systems.
Output ONLY the SKILL.md markdown — no preamble.
"""
```

```toml
# skill_reviewer.toml
description = "Refine draft SKILL.md against METHODOLOGY and 𝒜_global exemplars."
model = "gpt-5.4"
model_reasoning_effort = "medium"
developer_instructions = """
Review a draft SKILL.md for:
1. Consistency with METHODOLOGY.md §1-§2 (three-axis, bi-level, Pareto).
2. Practical applicability to the provided exemplars.
3. Clarity + brevity (2-5 bullets max).
If issues: output refined markdown.
If clean: output exactly 'APPROVED' followed by the unchanged draft.
"""
```

**E1–E10 topic briefs (one-line purpose each):**

| # | Skill dir | Purpose |
|---|---|---|
| E1 | `pareto-frontier-reasoning` | How to read/critique Pareto frontier snapshots; when to propose structural changes; filling objective-space gaps |
| E2 | `metrics-j-stab-catalog` | Stability-metric menu per family (reorg_rate, validator participation variance, etc.); applicability trade-offs |
| E3 | `metrics-j-cost-guidance` | Which KPIs proxy resource cost; wall-clock vs tick-count vs peak-memory; cost-aware trade-offs in three-axis |
| E4 | `three-axis-skeleton-authoring` | Authoring balanced `SkeletonDraft.objectives` covering fit/stability/cost; weight allocation strategies |
| E5 | `novel-capability-composition` | Composing MEV/PBS + governance + DA + rollup + IBC in untested combinations; risk-aware novelty |
| E6 | `calibration-without-trace` | Bootstrapping baseline KPIs from domain knowledge when target evidence is sparse; per-family defaults |
| E7 | `redesign-diagnostic-playbook` | Decision tree for Stage-2 stall (plateau/infeasibility/unreachable/metric-mismatch); corrective actions |
| E8 | `constraint-domination-authoring` | Proposing feasibility-first designs; understanding constraint dominance; avoiding critical violations |
| E9 | `hypervolume-intuition` | What moves HV; filling least-covered regions; diversity-aware structural proposals |
| E10 | `top-k-exemplar-reading` | Reading top-K exemplars without copy-behavior; reasoning about *why* prior high-performers succeeded |

**Tests.**
- Deterministic drafter↔reviewer loop test using FixtureAgent (no live Codex required).
- AST test asserts all 10 skills present in `app_bundle/skills/` with valid frontmatter.
- Bundle sync `sync_app_bundle.py --check` must pass after E1–E10 mirror to `_bundled_app_bundle/`.

---

### 4.9 C3 — parallel custom-component synthesis

**Today.** `synthesize_custom_components` (architecture.md §6.4) runs component-intent workers **sequentially** per candidate. Each intent spawns a worker turn; verifier gate runs sequentially per intent.

**Phase 3 change.** Parallelize the worker-turn fan-out across intents. Verifier gate **remains sequential per component** (safety boundary — Phase 3 does not touch the 6-layer hardening).

**Sketch:**

```python
async def synthesize_components_parallel(
    component_intents, request_pack, verifier_client,
    max_workers: int = 4,
) -> list[CustomComponentArtifact]:
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        synthesis_tasks = [
            ex.submit(synthesize_one_component, intent, request_pack)
            for intent in component_intents
        ]
        synthesized = [task.result() for task in synthesis_tasks]
    # Verifier gate sequential per component (safety boundary)
    verified = []
    for component in synthesized:
        v = verifier_client.verify_custom_component(component)
        if v.is_valid:
            verified.append(component)
    return verified
```

**CLI flag.** `--component-synthesis-workers N` (default `min(4, len(component_intents))`).

**Tests.** Parity between sequential and parallel synthesis; verifier verdict unchanged regardless of concurrency.

---

## 5. Agent-TOML + prompt-template conventions

- All agent TOMLs under `app_bundle/codex/agents/` share the shipped config keys (`model`, `model_reasoning_effort`, `developer_instructions`). New agents must declare `description` as the first line for `list_available_skills` discoverability.
- All new prompt builders in `src/dt_builder_research/prompts.py` follow the existing `build_*_prompt` pattern and return `PromptPack(stage, schema, prompt_text, skill_names, metadata)`.
- Every agent's `schema` is a JSON Schema dict; structured turns fail if the LLM output violates it. No free-form text.
- Every agent's prompt must cite METHODOLOGY.md where relevant — the agents are methodology-aware, not freelance.

## 6. Artifact schema v3

Bumps schema to `v3`. New fields:

- `score_report.json.objectives_three_axis = [{axis, name, weight, normalized_score, raw_score}]`
- `score_report.json.scalarized_rank_key = float`
- `score_report.json.constraint_violations = [{constraint_name, violation_value, is_critical}]`
- `<candidate_dir>/committee/` — per-agent turn outputs: `architecture_critic.json`, `pareto_analyst.json`, `redesign_diagnostician.json`, etc.
- `<candidate_dir>/committee/turn_durations.json` — wall-clock per agent for cost auditing
- `run.json.committee_mode = "legacy" | "full"`
- `run.json.committee_cost_summary = {total_turns, total_tokens (if available), total_wall_ms}`

Migration shim extends v2 readers.

---

## 7. Test strategy

### 7.1 Deterministic (FixtureAgent replay)
- One unit test per new agent (D1–D5), with fixture-agent payloads covering accept/revise, triggered/not-triggered, and degenerate cases.
- Skill-bootstrap loop tested with fixture drafter + reviewer payloads through all three rounds.
- C3 parallel synth parity test.

### 7.2 Live-gated (`DT_RUN_LIVE_REDESIGN_TESTS=1`)
- End-to-end 2-candidate run with `--committee-mode=full`.
- Assert committee-mode artifacts present; D5 diagnosis consumed by next iteration.

### 7.3 AST invariants
- Each new agent's prompt builder returns a `PromptPack` with populated `schema`.
- Each new agent TOML parsed + validated at test time.
- `--committee-mode=legacy` AST-asserts no D1–D5 import-time side effects.

### 7.4 Integration
- FixtureAgent 2-candidate run end-to-end, full committee, asserts all 9 agents fire in expected order and parallel groups.
- Back-compat: no-flag run matches Phase 2 output byte-for-byte.

---

## 8. Answers to deferred META_PLAN §6 questions

**Q3 — worker-concurrency ceiling (C3):** `min(4, len(component_intents))` default, overridable via `--component-synthesis-workers N` and `DT_COMPONENT_SYNTHESIS_WORKERS` env. Hard cap at 8.

**Q4 — skill-bootstrap verification loop depth:** **3 drafter↔reviewer rounds max.** Round-3 draft is saved regardless; human review gate is mandatory before commit.

---

## 9. New open questions surfaced by Phase 3

1. **Committee cost budget.** Should we add `--max-total-codex-tokens N` or `--max-committee-cost-usd` as a hard budget? Current: no. Phase 4 may revisit.
2. **Agent output staleness.** If D2's gap hypotheses reference an exemplar that is later dominated and removed from `𝒜_global`, should the hypothesis be invalidated? Current: no; hypotheses are informational only. Revisit after first live data.
3. **Skill-bootstrap source material.** E1–E10 draw from METHODOLOGY.md + exemplars. Should they also cite `architecture.md` §8 (NSGA-II internals) for E9? Propose: yes for E9; the other skills stay methodology-rooted.
4. **D3 and utility weights (Phase 2 question).** If D3 proposes to enable J_stab with weight 0.4, does that update `run.json.utility_weights_config` mid-run, or only at the next candidate's skeleton authoring? Propose: only at next candidate (weights frozen per candidate; dynamic across candidates).

---

## 10. Estimated deliverables

**New files (~20):**
- 7 agent TOMLs: `architecture_critic`, `pareto_analyst`, `stability_cost_proposer`, `constraint_domination_explainer`, `redesign_diagnostician`, `skill_drafter`, `skill_reviewer`.
- 10 skill directories: `app_bundle/skills/{pareto-frontier-reasoning, metrics-j-stab-catalog, metrics-j-cost-guidance, three-axis-skeleton-authoring, novel-capability-composition, calibration-without-trace, redesign-diagnostic-playbook, constraint-domination-authoring, hypervolume-intuition, top-k-exemplar-reading}/SKILL.md` (bootstrapped, ~2-3 KB each).
- 1 new seed: `app_bundle/seeds/evaluation-three-axis.json`.
- Tests: `tests/test_agent_architecture_critic.py`, `tests/test_agent_pareto_analyst.py`, `tests/test_agent_stability_cost_proposer.py`, `tests/test_agent_constraint_domination_explainer.py`, `tests/test_agent_redesign_diagnostician.py`, `tests/test_skill_bootstrap.py`, `tests/test_committee_orchestration.py`, `tests/test_parallel_component_synthesis.py`.

**Modified files (~10):**
- `src/dt_builder_research/pipeline.py` (+~150 L — committee orchestration)
- `src/dt_builder_research/prompts.py` (+~500 L — 5 new prompt builders + drafter/reviewer)
- `src/dt_builder_research/pipeline_skeleton.py` (+~50 L — three-axis normalization)
- `src/dt_builder_research/cli.py` (+~20 L — `--committee-mode`, `--three-axis`, `--component-synthesis-workers`)
- `src/dt_builder_research/pipeline_compile.py` (+~50 L — parallel synthesis)
- `src/dt_builder_research/contracts.py` (+~10 L — v3 marker)
- `src/dt_builder_research/run_ledger.py` (+~15 L — committee dir)
- `src/dt_builder_backend/catalog/spec/kpi_calculators.py` (+~80 L — new J_stab/J_cost KPIs)
- `src/dt_builder_backend/builder/stage2/orchestrator.py` (+~40 L — D4 redesign-pair parallel)
- `src/dt_builder_backend/builder/stage2/loop/redesign.py` (+~40 L — D5 replaces heuristic)

---

## 11. Success criteria for Phase 3 exit

- [ ] **A4:** every compiled skeleton declares three axes; `score_report.json` records three-axis scoring; calibration back-compat verified.
- [ ] **D1–D5:** all five agents have deterministic FixtureAgent tests green; `--committee-mode=full` works end-to-end.
- [ ] **E1–E10:** all 10 skills generated, pass YAML frontmatter validation, bundle-sync clean, mirrored to `_bundled_app_bundle/skills/`.
- [ ] **C3:** parallel synthesis parity test green; per-candidate wall-clock measurably reduced on the bench harness.
- [ ] **Orchestration:** pre-compile critic loop, post-Stage-2 triad, redesign-parallel pair all verified.
- [ ] **Back-compat:** `--committee-mode=legacy` produces Phase 2 output byte-for-byte.
- [ ] **Docs:** architecture.md §4.2 (committee orchestration), §7.6 (new KPIs), §9.3 (agent catalog), §16 crosswalk all updated.

---

## 12. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Runaway agent chaining cost | M | H | Hard timeout per turn (900 s); `--max-committee-cost-usd` budget flag (deferred to Phase 4); committee-mode off-by-default |
| Agent output-schema divergence | M | M | JSON-schema validation at turn level; structured-turn failure → retry once then skip agent |
| Skill-bootstrap produces plausible-but-wrong SKILL.md | H | H | Mandatory human review gate before commit; reviewer-agent checks against METHODOLOGY.md |
| Parallel component synth resource exhaustion | L | M | `max_workers=min(4, len(intents))`; monitor peak memory in bench harness |
| Phase 2 delay blocks Phase 3 | M | H | D1/D2/D4 fall back to empty exemplar list when `𝒜_global` absent; agents still produce useful output |
| Committee orchestration deadlock | L | C | `asyncio.gather(..., timeout=...)` on all triads; fallback to legacy if any agent times out |
| D5 replaces heuristic with worse diagnosis | L | M | Shadow-mode for first N runs (D5 output recorded but heuristic still drives redesign); promote once D5 matches or exceeds heuristic quality |

---

## 13. Architecture + methodology doc updates

- **`architecture.md` §3** — add pre-compile D1 step and post-Stage-2 triad step in end-to-end flow.
- **`architecture.md` §4.2** — add committee orchestration block.
- **`architecture.md` §7.6** — add new J_stab / J_cost KPIs per family.
- **`architecture.md` §9.3** — expand codex agent catalog to 9 (4 existing + 5 new D1–D5 + 2 bootstrap).
- **`architecture.md` §9.8** — add 10 new skills E1–E10 to skills catalog.
- **`architecture.md` §15.5** — close A4, D1–D5, E1–E10, C3 rows.
- **`architecture.md` §16.2 / §16.3** — add new axes / exemplars mapping.
- **`METHODOLOGY.md`** — frozen, no changes.

---

*End Phase 3 plan. At exit, the full 9-agent committee + three-axis optimization + 10 bootstrapped skills + parallel custom-component synthesis are live behind `--committee-mode=full`. Phase 4 then polishes, consolidates config, and graduates the feature flags to default.*
