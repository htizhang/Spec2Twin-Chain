# Agent TOML runtime audit

**Audit date:** 2026-05-03
**Scope:** Whether the 15 codex agent TOMLs shipped under `app_bundle/codex/agents/` are actually invoked by codex during Part 1 author-mode runtime.
**Status:** empirical findings only; no code is changed by this document.

## 1. Executive verdict

The 15 agent TOML personas in `app_bundle/codex/agents/` are **deployed to runtime CODEX_HOME and discoverable by codex**, but **codex does not invoke any of them** during Part 1 author-mode calibration runs under the current request-native live-Codex lane. The "multi-agent" two-turn pattern observed in CODEX_HOME session traces is **Python-driven**, not codex-dispatcher-driven. Deterministic replay remains the default paper reproducibility tier; live Codex author runs are opt-in and credential-bearing evidence.

Specifically:

- The agent TOMLs and `multi_agent = true` reach CODEX_HOME under the request-native live-Codex lane (`_worker_runtime.py`), but that setting only makes dispatch possible; it is not evidence of runtime-wide agent dispatch.
- The same TOMLs are explicitly forced inactive under the research-side lane (`app_server.py:159` sets `forced_features["multi_agent"] = False`).
- Across 5 independent real LLM author runs, none of the 15 TOML names ever appears in codex's session JSONL event payloads.
- The two-turn `intake-planner` → `evaluation-verifier` pattern comes from `src/dt_builder_backend/builder/stage0/intake.py:1176, 1224`, where Python authors hardcoded prompts and calls codex twice with different model kwargs.

## 2. Inventory of agent assets

`app_bundle/codex/agents/` ships 15 TOML personas:

```
adversarial_scenario_architect.toml   architecture_critic.toml
component_author.toml                 component_contract_author.toml
congestion_regime_architect.toml      detection_oracle_reviewer.toml
evaluation_reviewer.toml              guardrail_formulator.toml
mev_policy_architect.toml             parameter_surface_designer.toml
redesign_diagnostician.toml           redesign_reviewer.toml
request_planner.toml                  scoring_plan_reviewer.toml
sender_inclusion_policy_architect.toml
```

Each file declares `description`, `model`, `model_reasoning_effort`, and a `developer_instructions` block — i.e., they are codex sub-agent persona definitions. Example: `request_planner.toml` declares `description = "Plan request-native DT build intent, family selection, component scope, and evaluation criteria."`.

The TOMLs are tracked for SHA-256 integrity in `app_bundle/manifests/bundle_manifest.json` and mirrored under `src/dt_builder_backend/_bundled_app_bundle/codex/agents/` for the packaged distribution.

## 3. Two lanes, two configurations

### 3.1 Research-side lane: `src/dt_builder_research/app_server.py`

When `CodexAppServerClient` builds an isolated CODEX_HOME (line 126 `_isolated_codex_home`), the runtime config is constructed by `_runtime_config_payload(...)` at lines 147-162. That method explicitly mutates the `[features]` block:

```python
forced_features["apps"] = False
forced_features["multi_agent"] = False
forced_features["codex_hooks"] = False
payload["features"] = forced_features
```

Therefore, runs that go through `CodexAppServerClient` have `multi_agent = False` in their CODEX_HOME and the agent TOMLs cannot be invoked even in principle. This is the lane the legacy structured-artifact Stage 1 used.

### 3.2 Request-native lane: `src/dt_builder_backend/app/commands/_worker_runtime.py`

When `create_worker_runtime("codex", ...)` builds a worker via `dt_workers.CodexWorkerConfig`, it does **not** mutate the shipped `[features]` block. The codex CLI is invoked with `runtime_root` as `CODEX_HOME` (`_worker_runtime.py:463`), and `_seed_codex_runtime_surface(...)` (line 645) deploys the shipped `app_bundle/codex/config.toml` with its features intact.

Consequence:

```
$ cat <runtime_root>/.codex/config.toml
model = "gpt-5.4"
model_reasoning_effort = "xhigh"
required_min_version = "0.47.0"

[agents]
max_threads = 6
max_depth = 1

[features]
multi_agent = true
```

This is the live-Codex author lane the current Part 1 wrapper (`run_part1_calibration.py`) can use. The deterministic replay lane remains the default reproducibility path and does not require live Codex credentials. In live author mode, the agent TOMLs are deployed to `<runtime_root>/.codex/agents/` and `multi_agent = true` is enabled, but deployment plus config is still not evidence that sub-agents were invoked.

### 3.3 Net effect

| Lane | `multi_agent` in CODEX_HOME | Agent TOMLs deployed | Agent TOMLs invokable in principle |
|---|---|---|---|
| `app_server.py` (research-side, structured) | `False` (forced) | Yes (mirrored) | **No** |
| `_worker_runtime.py` (request-native, current Part 1) | `True` (shipped) | Yes | **Yes** (in principle) |

## 4. Empirical evidence — agent invocation never observed

### 4.1 Test methodology

5 real LLM Part 1 author-mode runs were executed across the request-native lane (4 launched in parallel as task `bb35dku82`, plus one earlier v8 reference run). For each run, the corresponding CODEX_HOME under `/var/folders/.../T/dt_engine_worker_runtime/codex-*` was preserved after exit and its session traces under `sessions/2026/MM/DD/rollout-*.jsonl` were scanned.

### 4.2 Event-type fingerprint

Every one of the 5 sessions produced the same event-type structure:

```
session_meta:    1
turn_context:    2
event_msg:      12
response_item:  10
```

No additional event types corresponding to sub-agent dispatch, agent-tool calls, or multi-thread spawn appear.

### 4.3 Models per turn

All 5 sessions show **two distinct models** across the two `turn_context` records:

```
turn 1 (intake): model = gpt-5.4
turn 2 (verifier): model = gpt-5.5
```

This looks superficially like multi-agent behavior, but inspecting the response_item user-message texts at indices 5 and 17 reveals the prompts are hardcoded:

- Turn 1 user prompt: *"You are the DT engine Stage-0 intake planner."* (sourced from `src/dt_builder_backend/builder/stage0/intake.py:1176`)
- Turn 2 user prompt: *"You are the DT engine Stage-0 evaluation verifier."* (sourced from `src/dt_builder_backend/builder/stage0/intake.py:1224`)

So the two-turn pattern is **Python orchestration calling codex twice with different `model` kwargs and hardcoded role-play prompts**, not codex's `[features] multi_agent = true` dispatcher selecting from the 15 TOMLs.

### 4.4 Agent-name search

A literal search of every line of every session JSONL for any of the 15 TOML stem names (`adversarial_scenario_architect`, `architecture_critic`, `component_author`, etc.) returned **zero hits across 5 sessions, ~2 MB of session data total**. None of the agent personas was referenced — by name, in tool-call payloads, in response items, or anywhere else.

## 5. Where the multi-turn behavior actually lives

`src/dt_builder_backend/builder/stage0/intake.py` invokes the codex worker twice per Part 1 live author build:

1. **Intake planner** (line 1176): authors the request-native problem-formulation payload. Returns a JSON object with `summary`, parameter bounds, etc.
2. **Evaluation verifier** (line 1224): reviews the candidate problem formulation against the request and evidence. Returns a JSON object with `verdict`, `confidence`, `required_fixes`, `strengths`, `weaknesses`.

Both prompts are constructed from Python f-strings inside `intake.py`. Neither prompt references any of the 15 agent TOML names. The verifier-style output (`{"verdict":"PASS","confidence":0.96,...}`) coincidentally matches the kind of artifact a TOML reviewer like `evaluation_reviewer` or `architecture_critic` would emit — because the Python prompt asks for that shape, not because a TOML reviewer was invoked.

## 6. Why the TOMLs are dormant despite being available

Three plausible explanations consistent with the empirical data:

1. **No prompt-side referencing.** Codex's multi-agent dispatcher needs the parent thread to either name a sub-agent (e.g. `@parameter_surface_designer`) or use a tool-call mechanism to delegate. Just having `multi_agent = true` makes delegation *possible*; it does not auto-route. The Python prompts in `intake.py` are directive ("You are...") rather than delegating ("Use the parameter_surface_designer agent to...").

2. **xhigh reasoning + directive prompt anchors the parent thread.** The shipped `model_reasoning_effort = "xhigh"` plus the explicit role-play prompt likely produces a strong, single-thread answer that codex is satisfied with. Spawning a sub-thread would be redundant and incurs extra latency.

3. **`max_depth = 1` plus `max_threads = 6` allows up to 6 sub-threads per turn but doesn't compel delegation.** This is the codex CLI's natural behavior — sub-agents are an opt-in capability for the parent thread.

## 7. Skills, by contrast, *are* threaded through

To set the agent-TOML finding in context, skills under `app_bundle/skills/` are demonstrably wired into the runtime:

- `src/dt_builder_research/skills.py:SkillRegistry._load()` reads every `SKILL.md`, parses YAML frontmatter, and produces `SkillDefinition` records.
- `src/dt_builder_backend/builder/shared/worker_config.py:263 default_skill_sources()` returns the skill bundle paths.
- `src/dt_builder_backend/builder/stage1/agents/{skeleton_designer,safety_review,perception}/node.py` attach `bundle_paths=tuple(default_skill_sources(workspace_root) or [])` to every `WorkerRequest`.
- The codex worker receives the skills as resolvable references via the bundle-paths mechanism.
- `final_telemetry.resolved_skill_set` records which skills were active per simulation run.

So skill content reaches codex through a typed Python channel, not a "maybe codex will pick the right TOML" channel.

## 8. Implications for methodology framing

`METHODOLOGY.md` §2.1 frames the upper-level LLM as a *knowledgeable architect* navigating the combinatorial design space. The 15 agent TOMLs were presumably designed to specialize this role — `request_planner` for intake, `architecture_critic` for review, `parameter_surface_designer` for bounds proposals, `mev_policy_architect` for the 2.2a flagship, etc.

In practice today:

- The methodology contribution of the 15 TOMLs to actual fit-error results is **unverified and most likely zero**.
- Documentation that asserts a multi-agent upper-level architect is **descriptive of intent, not of behaviour** under the current Part 1 runtime.
- Auditable upper-level behaviour comes from **two Python-authored mini-agents** (`stage0/intake.py:1176, 1224`), not from the TOML registry.
- The shipped TOMLs are non-load-bearing artefacts: removing them would not alter Part 1 fit numbers, but removing them would weaken any future opt-in dispatch.

## 9. What would be needed to actually exercise the TOMLs

If the methodology claim of multi-agent upper-level architecture is meant to be honoured at runtime, three changes would be required:

1. **Prompt-side referencing.** Update the Python prompts in `stage0/intake.py` (and any other call sites) to reference TOMLs by name where appropriate. Example: replace *"You are the DT engine Stage-0 intake planner"* with *"Delegate intake to the `request_planner` sub-agent and return its planning output verbatim."*

2. **Codex dispatch surface.** Verify that codex CLI 0.128's multi-agent feature actually honours name references in the prompt, or pass agent-routing hints via an explicit kwarg. The dispatcher mechanism is documented poorly in the repo — a focused experiment is needed to determine the canonical invocation path.

3. **Telemetry to track delegation.** Add post-run scanning of CODEX_HOME `sessions/*.jsonl` for sub-agent invocation events and surface them in `run_manifest.json` so future audits can confirm without re-scanning temp dirs.

These are documentation/instrumentation changes plus possible prompt edits, not a methodology change.

## 10. Recommended claim language

### Safe to say
- "The repo ships 15 specialized agent TOML personas under `app_bundle/codex/agents/` and deploys them into CODEX_HOME at runtime."
- "Multi-agent dispatch is enabled in CODEX_HOME's config under the request-native lane and disabled under the research-side lane."
- "Part 1's multi-turn upper-level behaviour today comes from a Python-driven intake-then-verify pair authored in `stage0/intake.py`, not from codex's TOML dispatcher."
- "Across 5 independent author runs, no TOML persona was empirically observed to be invoked."

### Avoid saying
- "The DT engine uses a 15-agent specialized architect" — not exercised at runtime.
- "Agent TOMLs implement Algorithm 2's upper-level multi-agent search" — they could; they don't.
- "Codex selects the right specialized agent per request" — codex never selected one in 5 trials.
- "The shipped TOMLs are load-bearing for Part 1 fit error" — fit error stays at 0.3718 regardless.

## 11. Reproduction

```bash
# Launch a fresh Part 1 author run under the request-native lane
mkdir -p /tmp/agent_audit && \
.venv/bin/python paper_experiments/scripts/run_part1_calibration.py \
    --config paper_experiments/config/part1/adapter_config.json \
    --output-dir /tmp/agent_audit --mode author

# Locate the run's CODEX_HOME (most-recent codex-* dir)
ls -td /var/folders/*/T/dt_engine_worker_runtime/codex-* | head -1

# Inspect the session JSONL for agent-name hits
python -c "
import json, glob
TOMLs = ['adversarial_scenario_architect','architecture_critic','component_author',
         'component_contract_author','congestion_regime_architect','detection_oracle_reviewer',
         'evaluation_reviewer','guardrail_formulator','mev_policy_architect',
         'parameter_surface_designer','redesign_diagnostician','redesign_reviewer',
         'request_planner','scoring_plan_reviewer','sender_inclusion_policy_architect']
for sf in glob.glob('/var/folders/*/T/dt_engine_worker_runtime/codex-*/sessions/**/*.jsonl', recursive=True):
    text = open(sf).read()
    hits = {t: text.count(t) for t in TOMLs if t in text}
    if hits:
        print(sf, hits)
"
```

## 12. Bottom line

The 15 codex agent TOMLs in `app_bundle/codex/agents/` are infrastructure that is shipped, integrity-tracked, and deployed to the request-native CODEX_HOME with `multi_agent = true` enabled. They are **not** invoked by codex during current Part 1 author runs. Auditable upper-level multi-turn behaviour today is Python-driven via `stage0/intake.py:1176, 1224`. The TOMLs would need explicit prompt-side referencing or a CLI-level routing kwarg to fire — neither is currently wired by the orchestration code.
