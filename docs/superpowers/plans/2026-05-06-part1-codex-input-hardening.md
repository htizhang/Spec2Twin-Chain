# Part 1 Codex Input Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve Part 1 Codex-worker performance by hardening generic app-bundle calibration skills, isolating paper-specific Part 1 context under `paper_experiments`, increasing serious outer-loop budgets, and adding validation evidence without changing the core request-native runtime.

**Architecture:** Keep `src/dt_builder_backend` runtime behavior frozen. Treat `app_bundle` as reusable core worker material and `paper_experiments` as the paper-specific overlay that supplies BlockSim facts, failure notes, sweep budgets, and result refresh commands. Protect `METHODOLOGY.md` top-K exemplar semantics: top-K remains high-utility archive feedback, while generic anti-patterns live in skills and Part 1-specific warnings live in experiment context.

**Tech Stack:** Python 3.11/3.12, pytest, JSON app-bundle seeds, Markdown Codex skills, `paper_experiments/scripts/run_part1_calibration.py`, `scripts/sync_app_bundle.py`.

---

## File structure map

- Modify: `app_bundle/skills/evm-pow-calibration/SKILL.md` — new generic EVM-PoW calibration skill replacing the paper-specific calibration skill.
- Delete: `app_bundle/skills/part1-evm-pow-calibration/SKILL.md` — old paper-specific core skill name/content.
- Modify: `app_bundle/skills/reference-family-evm-pow/SKILL.md` — deepen reusable EVM-PoW mechanism and parameter-scale guidance.
- Modify: `app_bundle/skills/blockchain-mempool-modeling/SKILL.md` — deepen reusable transaction-flow, capacity, and fee/gas coupling guidance.
- Modify: `app_bundle/skills/evaluation-normalization/SKILL.md` — deepen reusable KPI and objective-normalization guidance.
- Modify: `app_bundle/seeds/evaluation-evm-pow-calibration.json` — new generic evaluation seed replacing the paper-specific seed.
- Delete: `app_bundle/seeds/evaluation-part1-evm-pow-calibration.json` — old paper-specific core seed.
- Modify: `src/dt_builder_backend/_bundled_app_bundle/**` — generated mirror of `app_bundle`, updated only via `python3 scripts/sync_app_bundle.py`.
- Modify: `src/dt_builder_research/skills.py` — update generic skill auto-selection for BlockSim/reference-simulator evidence attachments.
- Modify: `paper_experiments/scripts/run_part1_calibration.py` — invoke generic skills, add experiment-local failure-note context, and keep top-K archive semantics unchanged.
- Create: `paper_experiments/config/part1/failure_notes.md` — Part 1-specific diagnostics and warnings, not methodology exemplars.
- Modify: `paper_experiments/config/part1/adapter_config.json` — register optional failure-notes path.
- Modify: `paper_experiments/results/part1/sweep_matrix.json` — increase serious Part 1 sweep controls and Stage 2 budget overrides.
- Create or modify: `tests/test_part1_input_hardening.py` — boundary tests for generic app-bundle materials, Part 1 context placement, exemplar semantics, and sweep budget controls.
- Modify: `tests/test_request_native_skill_selection.py` — update expected generic skill/seed names.
- Modify: `tests/test_codex_worker_skill_delivery.py` — update expected generic skill names and skill invocation assertions.
- Modify: `tests/test_blocksim_part1_wrapper.py` — assert failure notes are appended in the Part 1 overlay, not as top-K exemplars.
- Modify: `tests/test_runtime_fidelity_regression.py` — keep duration/top-K protections and update any old skill name expectations if encountered.
- Modify: `tests/test_part1_sweep.py` — add/adjust assertions for larger matrix defaults and preserved override behavior.

## Commit cadence

Use frequent commits:

1. Tests for input-hardening boundaries.
2. Generic skill/seed rename and app-bundle sync.
3. Deepened skill content and Part 1 failure-note overlay.
4. Larger sweep budgets and validation updates.
5. Result refresh evidence, if replay/live runs are executed in the implementation session.

---

### Task 1: Add failing boundary tests for generic core skills and Part 1 overlay placement

**Files:**
- Create: `tests/test_part1_input_hardening.py`

- [ ] **Step 1: Write the failing boundary tests**

Create `tests/test_part1_input_hardening.py` with this content:

```python
from __future__ import annotations

import json
import re
from pathlib import Path

from paper_experiments.scripts import run_part1_calibration as part1

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_BUNDLE = PROJECT_ROOT / "app_bundle"
PART1_CONFIG = PROJECT_ROOT / "paper_experiments" / "config" / "part1"
SWEEP_MATRIX = PROJECT_ROOT / "paper_experiments" / "results" / "part1" / "sweep_matrix.json"

FORBIDDEN_CORE_SKILL_PATTERNS = {
    "part_section_label": re.compile(r"\bPart\s+1\b", re.IGNORECASE),
    "paper_experiment_path": re.compile(r"paper_experiments", re.IGNORECASE),
    "paper_experiment_phrase": re.compile(r"paper[- ]experiment", re.IGNORECASE),
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_core_calibration_skills_are_generic_not_paper_specific() -> None:
    skill_paths = [
        APP_BUNDLE / "skills" / "evm-pow-calibration" / "SKILL.md",
        APP_BUNDLE / "skills" / "reference-family-evm-pow" / "SKILL.md",
        APP_BUNDLE / "skills" / "blockchain-mempool-modeling" / "SKILL.md",
        APP_BUNDLE / "skills" / "evaluation-normalization" / "SKILL.md",
    ]
    for path in skill_paths:
        assert path.is_file(), path
        text = _read(path)
        for label, pattern in FORBIDDEN_CORE_SKILL_PATTERNS.items():
            assert not pattern.search(text), f"{path} contains forbidden {label} wording"


def test_core_app_bundle_does_not_ship_part1_named_calibration_assets() -> None:
    assert not (APP_BUNDLE / "skills" / "part1-evm-pow-calibration").exists()
    assert not (APP_BUNDLE / "seeds" / "evaluation-part1-evm-pow-calibration.json").exists()
    assert (APP_BUNDLE / "skills" / "evm-pow-calibration" / "SKILL.md").is_file()
    assert (APP_BUNDLE / "seeds" / "evaluation-evm-pow-calibration.json").is_file()


def test_part1_specific_failure_notes_live_in_paper_experiments() -> None:
    config = json.loads((PART1_CONFIG / "adapter_config.json").read_text(encoding="utf-8"))
    failure_notes_path = PROJECT_ROOT / config["paths"]["failure_notes"]
    assert failure_notes_path == PART1_CONFIG / "failure_notes.md"
    text = failure_notes_path.read_text(encoding="utf-8")
    assert "Part 1" in text
    assert "100-tick" in text
    assert "not methodology exemplars" in text


def test_part1_context_places_failure_notes_before_methodology_exemplars(tmp_path: Path) -> None:
    config = {
        "paths": {
            "requirements": str(tmp_path / "requirements.json"),
            "resolved_requirements_template": str(tmp_path / "template.json"),
            "protocol_context": str(tmp_path / "protocol_context.md"),
            "failure_notes": str(tmp_path / "failure_notes.md"),
        }
    }
    (tmp_path / "requirements.json").write_text(
        json.dumps({"paper_context": {"protocol_context_markdown": ""}}),
        encoding="utf-8",
    )
    (tmp_path / "template.json").write_text(json.dumps({}), encoding="utf-8")
    (tmp_path / "protocol_context.md").write_text("# Protocol\n", encoding="utf-8")
    (tmp_path / "failure_notes.md").write_text("# Failure notes\nnot methodology exemplars\n", encoding="utf-8")
    archive = [
        {
            "iteration": 1,
            "fit_error": 0.9,
            "best_iteration_index": 0,
            "parameter_bounds": {"block_interval_sec": [10, 14]},
            "dt_kpis": {"tx_avg_per_block": 100},
        }
    ]

    resolved, _ = part1._load_resolved_requirements(
        config,
        tmp_path / "out",
        archive=archive,
        top_k_exemplars=1,
    )

    context = resolved["paper_context"]["protocol_context_markdown"]
    assert context.index("# Failure notes") < context.index("## Prior iteration archive")
    assert "not methodology exemplars" in context


def test_methodology_exemplars_remain_top_k_by_fit_error() -> None:
    archive = [
        {"iteration": 1, "fit_error": 9.0, "best_iteration_index": 0, "parameter_bounds": {}, "dt_kpis": {}},
        {"iteration": 2, "fit_error": 0.2, "best_iteration_index": 0, "parameter_bounds": {}, "dt_kpis": {}},
        {"iteration": 3, "fit_error": 0.5, "best_iteration_index": 0, "parameter_bounds": {}, "dt_kpis": {}},
    ]
    block = part1._format_exemplar_block(archive, top_k=2)
    assert "iteration 2" in block
    assert "iteration 3" in block
    assert "iteration 1" not in block
    assert "not methodology exemplars" not in block


def test_serious_part1_sweep_uses_larger_algorithm2_controls() -> None:
    matrix = json.loads(SWEEP_MATRIX.read_text(encoding="utf-8"))
    assert matrix["outer_iterations"] >= 8
    assert matrix["top_k_exemplars"] >= 5
    for row in matrix["configs"]:
        stage2 = dict(row.get("config_overrides", {}).get("stage2", {}) or {})
        assert int(stage2.get("max_iterations", 0)) >= 30
```

- [ ] **Step 2: Run the new tests and verify they fail**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q tests/test_part1_input_hardening.py
```

Expected: FAIL because `evm-pow-calibration` does not exist yet, the old Part 1 skill/seed still exist, `failure_notes` is not registered, and the sweep matrix still uses `outer_iterations=2`, `top_k_exemplars=3`.

- [ ] **Step 3: Commit the failing tests**

```bash
git add tests/test_part1_input_hardening.py
git commit -m "Protect Part 1 input-hardening boundaries" -m "Add tests that define the agreed separation between reusable app-bundle skills and paper-specific Part 1 context. The tests also pin METHODOLOGY.md top-K exemplar semantics and the larger serious sweep controls before implementation changes land.\n\nConstraint: Core runtime remains frozen unless a test exposes a real bug\nConfidence: high\nScope-risk: narrow\nTested: .venv/bin/python -m pytest --strict-markers -q tests/test_part1_input_hardening.py (expected failing red phase)"
```

---

### Task 2: Generalize the core calibration skill and seed names

**Files:**
- Create: `app_bundle/skills/evm-pow-calibration/SKILL.md`
- Delete: `app_bundle/skills/part1-evm-pow-calibration/SKILL.md`
- Create: `app_bundle/seeds/evaluation-evm-pow-calibration.json`
- Delete: `app_bundle/seeds/evaluation-part1-evm-pow-calibration.json`
- Modify: `src/dt_builder_research/skills.py`
- Modify: `paper_experiments/scripts/run_part1_calibration.py`
- Modify: `tests/test_request_native_skill_selection.py`
- Modify: `tests/test_codex_worker_skill_delivery.py`

- [ ] **Step 1: Replace the paper-specific skill with a generic skill**

Create `app_bundle/skills/evm-pow-calibration/SKILL.md`:

```markdown
---
name: evm-pow-calibration
description: Use when calibrating an Ethereum proof-of-work digital twin against external trace, simulator, or benchmark evidence; guides evidence extraction, KPI vocabulary, parameter bounds, and calibration self-checks.
---

# EVM PoW Calibration

Use this skill when authoring or reviewing an Ethereum proof-of-work digital twin that must be calibrated against external trace, simulator, benchmark, or historical aggregate evidence.

## Inputs to inspect

- Reference configuration or simulator specification.
- Trace or aggregate event evidence.
- Baseline KPI targets.
- Requested chain profile, enabled modules, parameter bounds, objectives, constraints, and primary progress metric.
- Any experiment-local diagnostic notes supplied by the caller.

## Required output discipline

- Preserve the requested `chain_profile` unless the evidence proves it is wrong.
- Keep EVM proof-of-work semantics when evidence points to PoW timing, mining, stale blocks, or uncle blocks.
- Preserve machine-readable reference facts in authored artifacts instead of leaving them only in prose.
- Treat Stage 1 as architecture and search-surface authoring; Stage 2 owns numeric calibration inside the authored bounds.
- Use existing canonical KPI names instead of inventing aliases.

## Canonical KPI vocabulary

Use these names when supported by the backend or supplied evidence:

- `blocksim_fit_error`
- `blocks`
- `block_time_avg`
- `block_time_p95`
- `block_time_p99`
- `tx_total`
- `tx_avg_per_block`
- `total_gas_used`
- `tps`
- `uncle_rate`
- `uncle_count_total`

Keep queue pressure, mempool utilization, and other helper quantities as derived telemetry or notes unless the backend exposes them as canonical KPIs.

## Canonical parameter keys

Prefer the existing EVM-PoW parameter surface:

- `block_interval_sec`
- `pow_hash_rate`
- `pow_difficulty`
- `block_gas_limit`
- `base_tx_per_tick`
- `mempool_max_size`
- `network_latency_ms`
- `fee_per_tx`
- `gas_per_tx`

## Bound authoring rules

- Use realistic uncertainty ranges, not registry-wide ranges.
- Avoid fixed single-point bounds unless the request requires a fixed parameter.
- Keep cross-parameter capacity coherent: `block_gas_limit / gas_per_tx` defines an approximate per-block transaction capacity ceiling.
- Keep offered demand coherent: transaction arrival parameters and simulation duration determine how many transactions can enter the system.
- Keep propagation latency coherent with stale or uncle behavior: latency that is tiny relative to block interval suppresses stale/uncle production.
- For hash-rate or difficulty parameters whose registry bounds span many orders of magnitude, choose a realistic 2-4 order-of-magnitude search window.

## Generic anti-patterns

Bad patterns to avoid:

- Setting `pow_hash_rate` or `pow_difficulty` to registry-wide ranges such as `[1, 1e18]` when realistic EVM-PoW ranges are known.
- Setting `gas_per_tx` so high that the per-block capacity collapses below the reference transaction count.
- Ignoring duration-dependent count metrics such as total blocks, total transactions, total gas used, or total uncle count.
- Drifting into proof-of-stake, PBS, builder-relay, or MEV-specific assumptions when the evidence is proof-of-work calibration evidence.
- Treating an exact reference simulator clone as required when the request asks for bounded aggregate calibration.

## Self-check before returning

Confirm that the authored package preserves:

- EVM-PoW profile and required modules.
- Canonical KPI names and primary progress metric.
- Reference timing, duration, transaction, gas, propagation, and mining facts when supplied.
- Parameter bounds that give Stage 2 a meaningful search surface.
- Structured acceptance rules or constraints using literal metric names and thresholds when thresholds are provided.
```

Delete the old directory:

```bash
rm -rf app_bundle/skills/part1-evm-pow-calibration
```

- [ ] **Step 2: Replace the paper-specific seed with a generic seed**

Create `app_bundle/seeds/evaluation-evm-pow-calibration.json`:

```json
{
  "name": "evaluation-evm-pow-calibration",
  "kind": "evaluation",
  "description": "Generic EVM proof-of-work calibration seed for external simulator, trace, benchmark, or historical aggregate evidence.",
  "match": {
    "chain_family_candidates": [
      "evm_pow"
    ],
    "keywords": [
      "ethereum",
      "proof-of-work",
      "pow",
      "calibration",
      "mempool",
      "external evidence",
      "reference simulator",
      "baseline kpis"
    ]
  },
  "recommended_skill_names": [
    "evm-pow-calibration",
    "reference-family-evm-pow",
    "blockchain-mempool-modeling",
    "blockchain-component-catalog",
    "evaluation-normalization"
  ],
  "catalog_refs": [
    "profile:evm_pow",
    "component:mempool",
    "component:consensus",
    "component:mining",
    "component:execution"
  ],
  "draft_seed": {
    "primary_progress_metric": "blocksim_fit_error",
    "acceptance_rules": {
      "all_of": [],
      "any_of": [],
      "notes": [
        "Populate numeric thresholds from attached external evidence when available.",
        "Keep all_of/any_of/notes structure so compiler normalization can preserve bounded acceptance checks."
      ]
    }
  },
  "prompt_notes": [
    "Use canonical EVM-PoW KPI names and avoid generic aliases such as latency or throughput when precise names are available.",
    "Treat external baseline KPIs as primary calibration evidence.",
    "Keep proof-of-work timing, mining, and stale/uncle assumptions unless the request explicitly selects a different protocol family."
  ],
  "priority": 80,
  "metadata": {
    "core_asset": true,
    "paper_specific": false
  }
}
```

Delete the old seed:

```bash
rm -f app_bundle/seeds/evaluation-part1-evm-pow-calibration.json
```

- [ ] **Step 3: Update generic skill auto-selection**

In `src/dt_builder_research/skills.py`, replace:

```python
_PART1_ATTACHMENT_NAMES = frozenset({"baseline_kpis.json", "blocksim_spec.json"})
```

with:

```python
_REFERENCE_CALIBRATION_ATTACHMENT_NAMES = frozenset({"baseline_kpis.json", "blocksim_spec.json"})
```

Then replace:

```python
        if _PART1_ATTACHMENT_NAMES.issubset(attachment_names):
            add("part1-evm-pow-calibration")
```

with:

```python
        if _REFERENCE_CALIBRATION_ATTACHMENT_NAMES.issubset(attachment_names):
            add("evm-pow-calibration")
```

- [ ] **Step 4: Update Part 1 script skill names and prompt wording**

In `paper_experiments/scripts/run_part1_calibration.py`, replace `PART1_REQUEST_NATIVE_SKILL_NAMES` with:

```python
PART1_REQUEST_NATIVE_SKILL_NAMES: tuple[str, ...] = (
    'evm-pow-calibration',
    'reference-family-evm-pow',
    'blockchain-mempool-modeling',
    'blockchain-component-catalog',
    'evaluation-normalization',
)
```

Replace `_part1_skill_prompt_block()` with:

```python
def _part1_skill_prompt_block() -> str:
    invocations = ', '.join(_part1_skill_invocations())
    return (
        'Use these Codex skills for this request-native EVM-PoW calibration run: '
        f'{invocations}. Treat them as the active reusable app-bundle skill set; '
        'use evm-pow-calibration for reference-evidence grounding, the EVM-PoW '
        'reference-family skill for protocol defaults, the mempool/component '
        'catalog skills for runtime structure, and evaluation-normalization for '
        'KPI/scoring terminology.'
    )
```

Do not remove paper-specific wording from `_stage1_request_text(...)`; Part 1-specific request text is allowed in `paper_experiments/scripts`.

- [ ] **Step 5: Update tests for the generic skill and seed names**

In `tests/test_request_native_skill_selection.py`:

- Rename `_part1_request_pack()` to `_evm_pow_reference_request_pack()` and update assertions from `part1-evm-pow-calibration` to `evm-pow-calibration`.
- Update expected seed name from `evaluation-part1-evm-pow-calibration` to `evaluation-evm-pow-calibration`.
- Update the final test to read `app_bundle/seeds/evaluation-evm-pow-calibration.json` and `app_bundle/skills/evm-pow-calibration/SKILL.md`.
- Rename test names that claim “part1 skill” to generic wording such as `test_skill_registry_recommends_evm_pow_calibration_guidance_for_reference_evidence`.

In `tests/test_codex_worker_skill_delivery.py`, replace the `PART1_SKILLS` tuple with:

```python
PART1_SKILLS = (
    "evm-pow-calibration",
    "reference-family-evm-pow",
    "blockchain-mempool-modeling",
    "blockchain-component-catalog",
    "evaluation-normalization",
)
```

- [ ] **Step 6: Run focused tests and verify failures shrink**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q \
  tests/test_request_native_skill_selection.py \
  tests/test_codex_worker_skill_delivery.py \
  tests/test_part1_input_hardening.py
```

Expected: remaining failures should be from missing failure-notes wiring, deeper skill content assertions if already added, and larger sweep budget controls. The generic skill/seed name failures should be resolved.

- [ ] **Step 7: Commit the generic rename**

```bash
git add app_bundle/skills app_bundle/seeds src/dt_builder_research/skills.py paper_experiments/scripts/run_part1_calibration.py tests/test_request_native_skill_selection.py tests/test_codex_worker_skill_delivery.py tests/test_part1_input_hardening.py
git commit -m "Generalize EVM PoW calibration worker assets" -m "Rename the paper-specific calibration skill and seed into reusable EVM-PoW calibration assets, then update automatic selection and Part 1 skill invocation to consume the generic core assets.\n\nConstraint: app_bundle is core reusable material and must not encode paper section names\nRejected: Keep part1-evm-pow-calibration as a core skill | violates the agreed core-vs-paper boundary\nConfidence: high\nScope-risk: moderate\nTested: focused skill-selection and skill-delivery pytest slice\nNot-tested: bundled mirror sync runs in the next task"
```

---

### Task 3: Deepen reusable core skill content

**Files:**
- Modify: `app_bundle/skills/reference-family-evm-pow/SKILL.md`
- Modify: `app_bundle/skills/blockchain-mempool-modeling/SKILL.md`
- Modify: `app_bundle/skills/evaluation-normalization/SKILL.md`
- Modify: `tests/test_part1_input_hardening.py`

- [ ] **Step 1: Add content assertions for skill depth**

Append this test to `tests/test_part1_input_hardening.py`:

```python
def test_generic_evm_pow_skills_include_operational_calibration_guidance() -> None:
    combined = "\n\n".join(
        [
            _read(APP_BUNDLE / "skills" / "evm-pow-calibration" / "SKILL.md"),
            _read(APP_BUNDLE / "skills" / "reference-family-evm-pow" / "SKILL.md"),
            _read(APP_BUNDLE / "skills" / "blockchain-mempool-modeling" / "SKILL.md"),
            _read(APP_BUNDLE / "skills" / "evaluation-normalization" / "SKILL.md"),
        ]
    ).lower()
    for phrase in (
        "stage 1 as architecture and search-surface authoring",
        "stage 2 owns numeric calibration",
        "duration-dependent count metrics",
        "registry-wide ranges",
        "block_gas_limit / gas_per_tx",
        "uncle_rate",
        "top-k",
        "canonical kpi",
    ):
        assert phrase in combined
```

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q tests/test_part1_input_hardening.py::test_generic_evm_pow_skills_include_operational_calibration_guidance
```

Expected: FAIL until the supporting skills are deepened.

- [ ] **Step 2: Deepen `reference-family-evm-pow`**

Replace `app_bundle/skills/reference-family-evm-pow/SKILL.md` with:

```markdown
---
name: reference-family-evm-pow
description: Reference skill for reusable EVM proof-of-work DT skeleton resolution, protocol mechanics, schemas, parameter semantics, and bounded replacement seams.
---

# EVM PoW Reference

Use this skill when resolving or reviewing an EVM proof-of-work digital twin skeleton.

## Compiler-owned defaults

- profile: `evm-pow`
- execution schema: `evm_pow_block_v1`
- canonical components: `network`, `mempool`, `consensus`, `execution`, `state`, `fee_market`, `mev_pbs`, `mining`, `oracles`, `bridges`, `protocols`, `agents`, `telemetry`
- required components: `network`, `mempool`, `consensus`, `execution`, `state`, `mining`, `telemetry`
- allowed replacement seams: `mempool`, `consensus`, `mining`, `execution`

## Protocol mechanics to preserve

- Proof-of-work block timing is stochastic around a target interval; do not replace it with proof-of-stake slot semantics.
- Stale or uncle production depends on the relationship between propagation delay, block interval, miner distribution, and fork resolution.
- Mining and consensus are coupled: hash power, difficulty, block interval, and stale probability cannot be treated as unrelated knobs.
- Execution capacity is bounded by gas limit and transaction gas usage.
- Mempool throughput is bounded by offered demand, admission/eviction policy, per-block capacity, and simulation duration.

## Parameter scale guidance

- `block_interval_sec`: seconds to tens of seconds for EVM-PoW-style calibration.
- `network_latency_ms`: thousands of milliseconds when reference evidence includes multi-second propagation delay.
- `block_gas_limit`: millions to low tens of millions for Ethereum-era aggregate calibration.
- `gas_per_tx`: tens of thousands for simple transfers; larger values should be justified by workload evidence.
- `base_tx_per_tick`: should be coherent with offered demand and the simulation horizon.
- `mempool_max_size`: should be large enough not to clip offered demand unless congestion is intended.
- `pow_hash_rate` and `pow_difficulty`: avoid registry-wide ranges; use realistic 2-4 order-of-magnitude windows when exact units differ across evidence sources.

## Calibration checks

- Stage 1 is architecture and search-surface authoring.
- Stage 2 owns numeric calibration within the authored bounds.
- Preserve canonical KPI names such as `blocksim_fit_error`, `block_time_avg`, `uncle_rate`, `tx_avg_per_block`, `total_gas_used`, and `tps` when they are available.
- Treat duration-dependent count metrics carefully: total blocks, transactions, gas, and uncles are not comparable if the runtime horizon does not match the reference evidence.
- Keep optional DeFi, bridge, oracle, MEV, PBS, and builder-relay surfaces disabled unless the request explicitly selects them.
```

- [ ] **Step 3: Deepen `blockchain-mempool-modeling`**

Append these sections to `app_bundle/skills/blockchain-mempool-modeling/SKILL.md` after the existing EVM PoW calibration guidance:

```markdown
## Throughput and capacity checks

Use these checks when calibrating a mempool-driven chain model:

- Offered demand is controlled by arrival-rate parameters and the simulation duration.
- Per-block inclusion capacity is approximately `block_gas_limit / gas_per_tx` for homogeneous transfer-like workloads.
- Realized `tx_avg_per_block` cannot exceed both offered demand and per-block capacity over the run horizon.
- If `tx_avg_per_block` is too low, inspect `base_tx_per_tick`, `gas_per_tx`, `block_gas_limit`, and mempool clipping before changing unrelated consensus parameters.
- If `total_gas_used` is too high or too low while transaction count is close, inspect `gas_per_tx` first.

## Propagation and uncle-rate coupling

- Network propagation delay affects stale or uncle behavior only relative to the block interval and miner distribution.
- Very low `network_latency_ms` can suppress uncle production even when the reference evidence contains non-zero uncles.
- Very high `network_latency_ms` can overproduce uncles and destabilize block-time tails.
- Keep `uncle_rate` and `uncle_count_total` separate: the latter is duration-dependent, while the former is a rate-like diagnostic.

## Generic anti-patterns

- Do not tune mempool pressure by inventing unsupported KPI names.
- Do not use registry-wide ranges when the evidence gives a realistic operating regime.
- Do not treat queue pressure as a primary objective unless the request provides that objective.
- Do not hide capacity mismatch in prose; expose it through parameter bounds and diagnostic notes.
```

- [ ] **Step 4: Deepen `evaluation-normalization`**

Append these sections to `app_bundle/skills/evaluation-normalization/SKILL.md`:

```markdown
## Objective and exemplar interpretation

- `J_fit` tracks behavioral divergence from the supplied reference evidence.
- `J_stab` tracks stability or variance across repeated optimization/evaluation runs when requested.
- `J_cost` tracks wall-clock, token, or compute cost when requested.
- Top-K methodology exemplars are high-utility archive entries selected from prior optimization iterations. They are not the same as generic skill anti-patterns or experiment-local warning notes.

## Duration-dependent metrics

Treat these metrics as duration-dependent counts unless the request defines them otherwise:

- `blocks`
- `tx_total`
- `total_gas_used`
- `uncle_count_total`

Rate-like or average metrics such as `block_time_avg`, `tx_avg_per_block`, `tps`, and `uncle_rate` still depend on runtime mechanics, but they are not simple count totals.

## Fit-error caution

When a primary progress metric aggregates relative errors across multiple KPIs, a single badly scaled dimension can dominate the result. Before adding new objectives, check whether the mismatch is caused by duration, capacity, parameter bounds, or unsupported mechanism drift.
```

- [ ] **Step 5: Run the skill-depth tests**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q tests/test_part1_input_hardening.py::test_generic_evm_pow_skills_include_operational_calibration_guidance
```

Expected: PASS.

- [ ] **Step 6: Commit the skill-depth changes**

```bash
git add app_bundle/skills tests/test_part1_input_hardening.py
git commit -m "Deepen reusable EVM PoW calibration skills" -m "Expand the generic app-bundle skills with operational calibration guidance, capacity checks, duration-dependent KPI warnings, and methodology-safe top-K wording.\n\nConstraint: Core skill content must remain reusable and paper-agnostic\nRejected: Add Part 1-specific failure stories to app_bundle skills | belongs under paper_experiments overlay\nConfidence: high\nScope-risk: narrow\nTested: .venv/bin/python -m pytest --strict-markers -q tests/test_part1_input_hardening.py::test_generic_evm_pow_skills_include_operational_calibration_guidance"
```

---

### Task 4: Add Part 1-specific failure notes as an experiment overlay

**Files:**
- Create: `paper_experiments/config/part1/failure_notes.md`
- Modify: `paper_experiments/config/part1/adapter_config.json`
- Modify: `paper_experiments/scripts/run_part1_calibration.py`
- Modify: `tests/test_blocksim_part1_wrapper.py`
- Modify: `tests/test_part1_input_hardening.py`

- [ ] **Step 1: Add experiment-local failure notes**

Create `paper_experiments/config/part1/failure_notes.md`:

```markdown
# Part 1 diagnostic notes

These notes are experiment-local warnings for the Part 1 BlockSim calibration harness. They are not methodology exemplars. Methodology exemplars remain top-K high-utility archive entries selected from the global archive according to `METHODOLOGY.md` Section 2.3.

## Known failure patterns

- A stale 100-tick runtime horizon caused count-based KPIs to mismatch the 33-block BlockSim trace. Accepted runs must keep `duration_ticks`, `max_ticks`, and realised `blocks` aligned with the trace block count.
- Over-wide hash-rate or difficulty bounds waste lower-level search budget. Prefer realistic EVM-PoW orders of magnitude when exact units differ across tools.
- Low transaction throughput usually indicates incoherent `base_tx_per_tick`, `gas_per_tx`, `block_gas_limit`, or mempool-cap bounds.
- Uncle-rate overshoot usually indicates propagation latency that is too large relative to block interval, or mining/stale semantics that are too aggressive.
- Gas-used mismatch with roughly correct transaction count usually indicates a `gas_per_tx` or gas-limit capacity mismatch.

## Use in prompts

Treat these notes as diagnostic warnings, not as additional top-K archive exemplars. They should help the worker avoid previously observed mistakes while preserving the frozen exemplar semantics in the methodology loop.
```

- [ ] **Step 2: Register the notes in adapter config**

In `paper_experiments/config/part1/adapter_config.json`, add a `failure_notes` path inside `paths`:

```json
"paths": {
  "requirements": "paper_experiments/config/part1/requirements.json",
  "resolved_requirements_template": "paper_experiments/config/part1/resolved_requirements.template.json",
  "protocol_context": "paper_experiments/config/part1/protocol_context.md",
  "failure_notes": "paper_experiments/config/part1/failure_notes.md"
}
```

Keep the existing `stage2.max_iterations` value unchanged in this task.

- [ ] **Step 3: Load failure notes before top-K exemplars**

In `paper_experiments/scripts/run_part1_calibration.py`, add this helper after `_deep_merge(...)`:

```python
def _part1_context_markdown(config: Mapping[str, Any], protocol_context_path: Path) -> str:
    paths = dict(config.get('paths', {}) or {})
    sections = [protocol_context_path.read_text(encoding='utf-8').strip()]
    failure_notes_raw = str(paths.get('failure_notes', '')).strip()
    if failure_notes_raw:
        failure_notes_path = Path(failure_notes_raw)
        if failure_notes_path.exists():
            failure_notes = failure_notes_path.read_text(encoding='utf-8').strip()
            if failure_notes:
                sections.append(failure_notes)
    return '\n\n'.join(section for section in sections if section).strip()
```

Then in `_load_resolved_requirements(...)`, replace:

```python
    base_context = protocol_context_path.read_text(encoding='utf-8')
    exemplar_block = _format_exemplar_block(archive or [], top_k_exemplars)
    paper_context['protocol_context_markdown'] = base_context + exemplar_block
```

with:

```python
    base_context = _part1_context_markdown(config, protocol_context_path)
    exemplar_block = _format_exemplar_block(archive or [], top_k_exemplars)
    paper_context['protocol_context_markdown'] = base_context + exemplar_block
```

- [ ] **Step 4: Update the wrapper test fixture**

In `tests/test_blocksim_part1_wrapper.py`, update `_write_common_config(...)` to create and register `failure_notes.md`:

```python
    failure_notes_path = config_dir / "failure_notes.md"
    failure_notes_path.write_text("Part 1 diagnostic notes\nnot methodology exemplars", encoding="utf-8")
```

and add this key to the `paths` object written to `adapter_config.json`:

```python
"failure_notes": str(failure_notes_path),
```

Update assertions that currently compare exact protocol context text. Replace:

```python
assert stage1_calls["requirements"]["paper_context"]["protocol_context_markdown"] == "Part 1 protocol context"
```

with:

```python
context = stage1_calls["requirements"]["paper_context"]["protocol_context_markdown"]
assert "Part 1 protocol context" in context
assert "Part 1 diagnostic notes" in context
assert "not methodology exemplars" in context
```

Apply the same containment-style assertion for `stage2_calls["extra_requirements"]["paper_context"]["protocol_context_markdown"]`.

- [ ] **Step 5: Run focused tests**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q \
  tests/test_part1_input_hardening.py \
  tests/test_blocksim_part1_wrapper.py
```

Expected: PASS except for the serious sweep budget test if the matrix has not been updated yet.

- [ ] **Step 6: Commit the Part 1 overlay**

```bash
git add paper_experiments/config/part1/failure_notes.md paper_experiments/config/part1/adapter_config.json paper_experiments/scripts/run_part1_calibration.py tests/test_blocksim_part1_wrapper.py tests/test_part1_input_hardening.py
git commit -m "Isolate Part 1 failure notes in experiment context" -m "Load BlockSim-specific diagnostic warnings from paper_experiments so Codex sees prior failure modes without redefining METHODOLOGY.md top-K archive exemplars or polluting reusable app-bundle skills.\n\nConstraint: Top-K exemplars remain archive-selected high-utility candidates\nRejected: Put stale 100-tick warning into core app-bundle skills | paper-specific diagnostic\nConfidence: high\nScope-risk: narrow\nTested: focused Part 1 wrapper and input-hardening pytest slice"
```

---

### Task 5: Increase serious Part 1 loop/search budgets without changing core runtime

**Files:**
- Modify: `paper_experiments/results/part1/sweep_matrix.json`
- Modify: `tests/test_part1_sweep.py`
- Modify: `tests/test_part1_input_hardening.py`
- Modify only if needed: `tests/test_runtime_fidelity_regression.py`

- [ ] **Step 1: Update the sweep matrix controls**

In `paper_experiments/results/part1/sweep_matrix.json`:

- Change root `outer_iterations` from `2` to `8`.
- Change root `top_k_exemplars` from `3` to `5`.
- Add `"max_iterations": 30` inside every row’s `config_overrides.stage2` object.

For rows whose `stage2` override currently has only seed, make it:

```json
"stage2": {
  "seed": 0,
  "max_iterations": 30
}
```

For the baseline rows whose `config_overrides` is currently `{}`, make it:

```json
"config_overrides": {
  "stage2": {
    "max_iterations": 30
  }
}
```

Keep the existing seed lists and modes unchanged.

- [ ] **Step 2: Add sweep matrix assertions to `tests/test_part1_sweep.py`**

Append this test to `tests/test_part1_sweep.py`:

```python
def test_checked_in_part1_sweep_matrix_uses_serious_algorithm2_controls() -> None:
    matrix_path = Path("paper_experiments/results/part1/sweep_matrix.json")
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    assert matrix["outer_iterations"] == 8
    assert matrix["top_k_exemplars"] == 5
    for row in matrix["configs"]:
        stage2 = dict(row.get("config_overrides", {}).get("stage2", {}) or {})
        assert stage2["max_iterations"] == 30
```

- [ ] **Step 3: Keep existing sweep override behavior tests meaningful**

Do not change tests that intentionally set temporary matrix controls to `2` and `1`. Those tests prove explicit matrix values are forwarded and stale entries with mismatched metadata are not reused. The checked-in matrix test from Step 2 covers the serious default controls.

- [ ] **Step 4: Run focused sweep tests**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q \
  tests/test_part1_sweep.py \
  tests/test_part1_input_hardening.py::test_serious_part1_sweep_uses_larger_algorithm2_controls
```

Expected: PASS.

- [ ] **Step 5: Commit the budget changes**

```bash
git add paper_experiments/results/part1/sweep_matrix.json tests/test_part1_sweep.py tests/test_part1_input_hardening.py
git commit -m "Raise serious Part 1 loop and search budgets" -m "Move the checked-in Part 1 sweep matrix from the stale T=2/K=3 budget to a serious Algorithm 2 setting with T=8, K=5, and Stage 2 max_iterations=30 while keeping runtime behavior unchanged.\n\nConstraint: Budget changes live in paper_experiments inputs, not in core runtime\nRejected: Change the request-native methodology runner | unnecessary for loop-budget evaluation\nConfidence: medium\nScope-risk: narrow\nTested: focused Part 1 sweep matrix pytest slice"
```

---

### Task 6: Sync the app bundle mirror and protect packaging consistency

**Files:**
- Modify generated mirror files under `src/dt_builder_backend/_bundled_app_bundle/**`
- Existing tests: `tests/test_bundle_sync.py`, `tests/test_codex_worker_skill_delivery.py`, relevant phase bundle tests

- [ ] **Step 1: Sync canonical app bundle into bundled fallback**

Run:

```bash
python3 scripts/sync_app_bundle.py
```

Expected: report ends with:

```text
missing: 0
extra: 0
different: 0
```

- [ ] **Step 2: Verify the mirror is in sync**

Run:

```bash
python3 scripts/sync_app_bundle.py --check
```

Expected: exit code 0 and report with zero missing, extra, and different files.

- [ ] **Step 3: Run bundle/skill tests**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q \
  tests/test_bundle_sync.py \
  tests/test_codex_worker_skill_delivery.py \
  tests/test_packaged_install.py \
  tests/test_wheel_contents.py
```

Expected: PASS.

- [ ] **Step 4: Commit the synced mirror**

```bash
git add src/dt_builder_backend/_bundled_app_bundle app_bundle tests/test_codex_worker_skill_delivery.py
git commit -m "Sync bundled app assets after calibration skill cleanup" -m "Update the packaged app-bundle fallback after renaming and deepening the generic EVM-PoW calibration assets so installed workers see the same skills and seeds as repo-local workers.\n\nConstraint: app_bundle is canonical; _bundled_app_bundle is generated mirror\nConfidence: high\nScope-risk: narrow\nTested: python3 scripts/sync_app_bundle.py --check; bundle and packaging pytest slice"
```

---

### Task 7: Run full targeted regression for Part 1 and request-native boundaries

**Files:**
- No new source files expected unless failures expose a real issue.

- [ ] **Step 1: Run the Part 1/request-native regression slice**

Run:

```bash
.venv/bin/python -m pytest --strict-markers -q \
  tests/test_part1_input_hardening.py \
  tests/test_request_native_skill_selection.py \
  tests/test_codex_worker_skill_delivery.py \
  tests/test_blocksim_adapter.py \
  tests/test_blocksim_parameter_surface.py \
  tests/test_blocksim_part1_wrapper.py \
  tests/test_part1_sweep.py \
  tests/test_part1_results_extraction.py \
  tests/test_part1_results_draft.py \
  tests/test_generate_paper_tables.py \
  tests/test_experiment_manifest.py \
  tests/test_runtime_fidelity_regression.py
```

Expected: PASS.

- [ ] **Step 2: Run bundle sync check again**

Run:

```bash
python3 scripts/sync_app_bundle.py --check
```

Expected: PASS with zero drift.

- [ ] **Step 3: Commit any regression fixes**

If Step 1 or Step 2 required fixes, commit only those fixes:

```bash
git add <fixed-files>
git commit -m "Stabilize Part 1 input-hardening regression slice" -m "Resolve focused test failures introduced by the generic calibration skill and Part 1 overlay changes without changing core request-native runtime behavior.\n\nConstraint: Fix only evidence or input-layer regressions unless a test proves runtime breakage\nConfidence: medium\nScope-risk: narrow\nTested: targeted Part 1/request-native regression slice; bundle sync check"
```

If no fixes are needed, do not create an empty commit.

---

### Task 8: Refresh replay evidence with the stronger input stack

**Files:**
- Modify generated results under `paper_experiments/results/part1/**`
- Modify generated draft/table outputs if extraction scripts update them.

- [ ] **Step 1: Run a fast replay smoke with the new inputs**

Run:

```bash
rm -rf /tmp/dt_part1_input_hardening_smoke
.venv/bin/python paper_experiments/scripts/run_part1_calibration.py \
  --config paper_experiments/config/part1/adapter_config.json \
  --output-dir /tmp/dt_part1_input_hardening_smoke \
  --mode replay \
  --outer-iterations 4 \
  --top-k-exemplars 3
```

Expected:

- command exits 0,
- `run_manifest.json` reports `outer_iterations=4`,
- `run_manifest.json` reports `top_k_exemplars=3`,
- realised Stage 2 block count remains aligned with trace duration.

- [ ] **Step 2: Inspect smoke artifacts**

Run:

```bash
python3 - <<'PY'
import json
from pathlib import Path
root = Path('/tmp/dt_part1_input_hardening_smoke')
manifest = json.loads((root / 'run_manifest.json').read_text())
resolved = json.loads(Path(manifest['resolved_requirements_path']).read_text())
stage2_dir = Path(manifest['stage2']['output_dir'])
best = json.loads((stage2_dir / 'best_simulation.json').read_text()) if (stage2_dir / 'best_simulation.json').exists() else {}
print('outer_iterations=', manifest['outer_iterations'])
print('top_k_exemplars=', manifest['top_k_exemplars'])
print('selected_skills=', manifest['selected_skill_names'])
print('duration_ticks=', resolved.get('duration_ticks'))
print('max_ticks=', resolved.get('max_ticks'))
print('dt_blocks=', dict(best.get('dt_kpis', {}) or {}).get('blocks'))
print('fit=', best.get('blocksim_fit_error'))
PY
```

Expected output includes:

```text
outer_iterations= 4
top_k_exemplars= 3
selected_skills= ['evm-pow-calibration', 'reference-family-evm-pow', 'blockchain-mempool-modeling', 'blockchain-component-catalog', 'evaluation-normalization']
duration_ticks= 33
max_ticks= 33
dt_blocks= 33
```

- [ ] **Step 3: Run the serious replay sweep**

Run:

```bash
.venv/bin/python paper_experiments/scripts/run_part1_sweep.py \
  --matrix paper_experiments/results/part1/sweep_matrix.json \
  --results-root paper_experiments/results/part1 \
  --force \
  --parallel-replay-workers 3
```

Expected: command exits 0 and writes `paper_experiments/results/part1/sweep_execution.json` with `outer_iterations=8` and `top_k_exemplars=5`.

- [ ] **Step 4: Regenerate Part 1 extracted results and draft/table artifacts**

Run the existing extraction/reporting commands used by the repo:

```bash
.venv/bin/python paper_experiments/scripts/extract_part1_results.py paper_experiments/results/part1
.venv/bin/python paper_experiments/scripts/write_part1_results_draft.py paper_experiments/results/part1 paper_experiments/paper_drafts/part1_results.md
.venv/bin/python paper_experiments/scripts/generate_paper_tables.py
```

Expected: commands exit 0 and update Part 1 summaries/tables with the new loop controls.

- [ ] **Step 5: Commit replay evidence**

```bash
git add paper_experiments/results/part1 paper_experiments/paper_drafts/part1_results.md paper_experiments/tables tests
git commit -m "Refresh Part 1 replay evidence with stronger inputs" -m "Regenerate deterministic Part 1 replay evidence after moving to generic calibration skills, experiment-local failure notes, and serious T=8/K=5 budget controls.\n\nConstraint: Replay evidence is deterministic synthetic evidence; live Codex remains opt-in\nConfidence: medium\nScope-risk: moderate\nTested: Part 1 replay smoke; serious replay sweep; extraction and table generation commands\nNot-tested: Live Codex author sweep"
```

If generated table paths differ, add the actual changed table/draft paths shown by `git status --short`.

---

### Task 9: Run limited live Codex author evidence only after replay is stable

**Files:**
- Modify generated live author results under `paper_experiments/results/part1/**` if this task is executed.

- [ ] **Step 1: Confirm live Codex should run in this implementation session**

This task uses credentials and real Codex. Keep it opt-in and do not add it to default CI. If executing autonomously in a credentialed local session where prior user direction explicitly requested real Codex tests, run Step 2. If credentials are unavailable, record `Not-tested: Live Codex author run unavailable in this session` in the final report.

- [ ] **Step 2: Run one limited author run**

Run:

```bash
rm -rf /tmp/dt_part1_input_hardening_author
.venv/bin/python paper_experiments/scripts/run_part1_calibration.py \
  --config paper_experiments/config/part1/adapter_config.json \
  --output-dir /tmp/dt_part1_input_hardening_author \
  --mode author \
  --outer-iterations 8 \
  --top-k-exemplars 5
```

Expected:

- command exits 0,
- `run_manifest.json` reports `use_llm=true` under `stage1`,
- selected skills use `evm-pow-calibration`, not the old Part 1 skill,
- duration remains 33 ticks,
- `fit_error_metrics_compared` is positive.

- [ ] **Step 3: Copy or archive live evidence only if it is paper-ready**

If the live run is stable and improves or clarifies performance, copy it into the checked-in Part 1 result structure using the existing sweep runner or a clearly named author run directory. If the run fails or is non-comparable, keep it in `/tmp` and summarize it in the final report without committing partial artifacts.

- [ ] **Step 4: Commit live evidence only if accepted**

```bash
git add paper_experiments/results/part1 paper_experiments/paper_drafts/part1_results.md paper_experiments/tables
git commit -m "Add limited live Codex Part 1 author evidence" -m "Record an opt-in credential-bearing Codex author run after deterministic replay stabilized the stronger Part 1 input stack.\n\nConstraint: Live Codex tests remain opt-in and are not default CI\nConfidence: medium\nScope-risk: moderate\nTested: one live Codex author run with T=8/K=5\nNot-tested: Full live author sweep across every matrix row"
```

Skip this commit if no live evidence is accepted.

---

### Task 10: Final verification and report

**Files:**
- No source changes expected unless verification exposes drift.

- [ ] **Step 1: Run the default non-live verification slice**

Run:

```bash
python3 scripts/sync_app_bundle.py --check
.venv/bin/python -m pytest --strict-markers -q \
  tests/test_part1_input_hardening.py \
  tests/test_request_native_skill_selection.py \
  tests/test_codex_worker_skill_delivery.py \
  tests/test_blocksim_adapter.py \
  tests/test_blocksim_parameter_surface.py \
  tests/test_blocksim_part1_wrapper.py \
  tests/test_part1_sweep.py \
  tests/test_part1_results_extraction.py \
  tests/test_part1_results_draft.py \
  tests/test_generate_paper_tables.py \
  tests/test_experiment_manifest.py \
  tests/test_runtime_fidelity_regression.py \
  tests/test_bundle_sync.py \
  tests/test_packaged_install.py \
  tests/test_wheel_contents.py
```

Expected: all commands PASS.

- [ ] **Step 2: Confirm core runtime remained frozen**

Run:

```bash
git diff --name-only HEAD~10..HEAD -- src/dt_builder_backend | grep -v '^src/dt_builder_backend/_bundled_app_bundle/' || true
```

Expected: no output, unless a previous task recorded a test-proven runtime bug fix. The generated bundled app copy is allowed.

- [ ] **Step 3: Prepare final report**

Include these sections in the final response:

```markdown
## Changed files
- Core generic skills/seeds:
- Part 1 overlay/config/harness:
- Tests:
- Generated bundle mirror:
- Results/tables:

## What changed
- Core runtime unchanged except generated bundle mirror.
- Generic app-bundle skills no longer encode Part 1-specific wording.
- Part 1 failure notes live under paper_experiments.
- Top-K exemplar semantics preserved.
- Serious Part 1 budgets increased.

## Verification
- Bundle sync:
- Pytest slices:
- Replay smoke/sweep:
- Live Codex author run, if executed:

## Remaining risks
- Larger outer loops cost more.
- K=5/K=8 may still include mediocre archive entries if early candidates are weak.
- If fit remains poor, the next discussion may need methodology extension rather than runtime cleanup.
```

- [ ] **Step 4: Commit verification-only doc updates if any**

If final verification required only doc/result metadata updates, commit them:

```bash
git add <doc-or-result-files>
git commit -m "Record Part 1 input-hardening verification" -m "Capture verification evidence for the generic skill, Part 1 overlay, larger budget, and replay/live result refresh work.\n\nConfidence: high\nScope-risk: narrow\nTested: final non-live verification slice; replay evidence refresh"
```

Skip this commit if no files changed.
