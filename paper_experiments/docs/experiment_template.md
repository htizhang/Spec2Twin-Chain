# Experiment Manifest Template

**Version:** 1.0.0  
**Purpose:** Phase-agnostic template for adding experiment packs to `paper_experiments/manifest.json` and extending the manifest schema in future phases.

---

## 1. Manifest top-level structure

Every `paper_experiments/manifest.json` must begin with the following top-level fields:

```json
{
  "manifest_version": "1.0.0",
  "schema_version": "1.0.0",
  "classification_whitelist": [
    "construction",
    "application",
    "hybrid_calibration_policy_twin"
  ],
  "classification_whitelist_note": "<human-readable note on reserved values>",
  "entries": [ ... ]
}
```

| Field | Type | Description |
|---|---|---|
| `manifest_version` | string (semver) | Version of the manifest file itself. Bump minor for new entry fields, major for breaking schema changes. |
| `schema_version` | string (semver) | Version of the entry schema. Used by validators and tooling. |
| `classification_whitelist` | list of strings | Published set of valid `classification` values. Additive extensions are allowed without a schema version bump (see §3). |
| `classification_whitelist_note` | string | Human-readable note. Must document any reserved values and the extension rule. |
| `entries` | list of objects | One entry per experiment pack. |

---

## 2. Entry schema (all fields required unless noted)

```json
{
  "experiment_id": "<unique-slug>",
  "schema_version": "1.0.0",
  "classification": "<string from classification_whitelist>",
  "substrate_dependency": null,
  "input_config_files": [
    "paper_experiments/config/<pack>/fixture_pack.json",
    "paper_experiments/config/<pack>/reference.json",
    "paper_experiments/config/<pack>/request.md"
  ],
  "runner_command": "python paper_experiments/scripts/run_<pack>.py",
  "extraction_command": "python paper_experiments/scripts/extract_<pack>_results.py <output_dir>",
  "expected_artifacts": [
    "request_pack.json",
    "fixture_summary.json",
    "parameter_admission_report.json",
    "component_contract_report.json",
    "<pack>_architecture.json",
    "optimizer_summary.json",
    "score_report.json",
    "completion_metadata.json"
  ],
  "objective_definitions": {
    "J_fit": "<description of fit objective for this experiment>",
    "J_stab": "<description of stability objective for this experiment>",
    "J_cost": "<description of cost objective for this experiment>"
  },
  "guardrails": [
    "<named guardrail constraint 1>",
    "<named guardrail constraint 2>"
  ],
  "acceptance_thresholds": {
    "J_fit": "<named pass criterion; no absolute pass counts>",
    "J_stab": "<named pass criterion>",
    "J_cost": "<named pass criterion>"
  },
  "paper_table_outputs": [
    "Table N: <label>",
    "Table SN: <supplementary label>"
  ],
  "reproducibility_status": "deterministic_synthetic",
  "live_data_gate": null
}
```

### Field reference

| Field | Type | Required | Description |
|---|---|---|---|
| `experiment_id` | string | yes | Unique slug. Must be stable across phases (e.g. `"part1"`, `"part2_mev_2.2a"`). |
| `schema_version` | string (semver) | yes | Entry schema version. Copy from top-level `schema_version` when creating; bump only when the entry shape changes. |
| `classification` | string | yes | Must appear in the top-level `classification_whitelist`. See §3 for extension rules. |
| `substrate_dependency` | string or null | yes | `null` if the experiment is self-contained. Otherwise the `experiment_id` of the experiment whose calibrated substrate this experiment depends on. |
| `input_config_files` | list of strings | yes | Repo-relative paths to all config files consumed by the runner. Validator checks these exist in the live tree. |
| `runner_command` | string | yes | Shell command that fully reproduces the experiment. Validator checks the referenced script exists. |
| `extraction_command` | string | yes | Shell command that extracts paper-grade results from the artifact tree. |
| `expected_artifacts` | list of strings | yes | Basename of every file the runner is expected to produce. Non-empty. |
| `objective_definitions` | object | yes | Must contain `J_fit`, `J_stab`, and `J_cost` keys, each with a non-empty string description specific to this experiment. |
| `guardrails` | list of strings | yes | Named guardrail constraints enforced during evaluation. Non-empty. |
| `acceptance_thresholds` | object | yes | Named pass criteria (no absolute pass counts). Keys should align with objective names and guardrail names. |
| `paper_table_outputs` | list of strings | yes | Labels for paper-facing tables and figures this experiment contributes. Non-empty. |
| `reproducibility_status` | string | yes | One of the three tier values (see §4). |
| `live_data_gate` | string or null | yes | `null` for fully deterministic packs. Env-var name for live-gated packs (see §5). |

---

## 3. Classification whitelist — extension rule

The Phase 8 whitelist is:

```
construction
application
hybrid_calibration_policy_twin
```

**Rule:** Future phases extend the whitelist **additively** by appending new values to `classification_whitelist` in `manifest.json`. This does **not** require:
- a `schema_version` bump,
- a validator rewrite, or
- modifying existing entries.

The validator reads the whitelist from the manifest at runtime, so a new value added to the list is immediately accepted by the validator without any code change.

**Reserved value:** `hybrid_calibration_policy_twin` is reserved for the Phase 9 adversarial joint-system pack. Do not use it for Phase 8 entries. The validator accepts it today so that Phase 9 can land the entry without a code change.

**How to add a new classification value:**
1. Append the value to `classification_whitelist` in `manifest.json`.
2. Update `classification_whitelist_note` to describe the new value.
3. Add the new entry using the value.
4. No validator code change is needed.

---

## 4. Reproducibility status tiers

| Tier value | Meaning | `live_data_gate` |
|---|---|---|
| `deterministic_synthetic` | All fixtures are committed to the repo. The runner produces identical output on every run with no external dependencies. | `null` |
| `deterministic_historical` | Fixtures are derived from historical on-chain data committed to the repo. Output is deterministic given the committed snapshots, but the data originates from a live network. | `null` |
| `live_historical` | Runner calls a live network endpoint or relay to fetch current data. Results may differ across runs. | env-var name (see §5) |

**Choosing a tier:**
- Use `deterministic_synthetic` for experiments where all inputs (fixtures, reference curves) are hand-crafted or algorithmically generated and committed.
- Use `deterministic_historical` when fixtures are derived from a historical chain snapshot that is committed to the repo.
- Use `live_historical` only when the runner must reach out to a live mempool, relay, or RPC endpoint at run time.

---

## 5. Live data gate pattern

When `reproducibility_status` is `live_historical`, set `live_data_gate` to the name of the environment variable that enables the live call:

```json
"live_data_gate": "DT_ENGINE_RUN_REAL_LLM_TESTS"
```

The runner script must check the env var at startup and skip (not fail) when it is unset:

```python
import os, pytest

GATE = os.environ.get("DT_ENGINE_RUN_REAL_LLM_TESTS")
if not GATE:
    pytest.skip("live data gate DT_ENGINE_RUN_REAL_LLM_TESTS is not set")
```

The validator does not enforce that the gate var is set at validation time. It only checks that the `live_data_gate` field is either `null` or a non-empty string.

---

## 6. Checklist for adding a new experiment pack

- [ ] Create `paper_experiments/config/<pack>/` with at least `fixture_pack.json` and a `request_<pack>.md`.
- [ ] Create `paper_experiments/scripts/run_<pack>.py` with a reproducible, self-contained runner.
- [ ] Create `paper_experiments/scripts/extract_<pack>_results.py` with a `REQUIRED_FILES` list and extraction function.
- [ ] Add an entry to `paper_experiments/manifest.json` following the schema in §2.
- [ ] Set `classification` to a value in `classification_whitelist` (or extend the whitelist following §3).
- [ ] Set `substrate_dependency` to `null` (construction pack) or a valid `experiment_id` (application pack).
- [ ] Set `reproducibility_status` to the correct tier (§4) and wire `live_data_gate` if needed (§5).
- [ ] Fill in all three `objective_definitions` keys (`J_fit`, `J_stab`, `J_cost`).
- [ ] Add at least one `guardrails` entry and one `acceptance_thresholds` entry.
- [ ] Add at least one `paper_table_outputs` label.
- [ ] Run `python paper_experiments/scripts/validate_experiment_manifest.py paper_experiments/manifest.json` and confirm exit 0.
- [ ] Add tests for the new entry in `tests/test_experiment_manifest.py`.

---

## 7. Seven-surface stack

Each experiment pack should address the following seven surfaces:

1. **Component contract** — what the DT or policy component must implement (interfaces, schemas).
2. **Parameter surface** — which parameters are optimizer-visible, their bounds, and admission mode (package-scoped vs canonical).
3. **Scoring plan** — how `J_fit`, `J_stab`, and `J_cost` are computed from evaluator output.
4. **Guardrails** — named constraints that determine feasibility; violations flip the constraint-dominance flag.
5. **Evaluator / oracle** — the deterministic function that maps (component, parameters, fixture) → metrics.
6. **Fixtures / data** — the committed synthetic or historical data the evaluator runs over.
7. **Reproducible artifacts** — the complete set of files the runner writes, which the extraction script validates.

Every field in the manifest entry maps to one or more of these surfaces. The `objective_definitions` field covers surfaces 3; `guardrails` covers surface 4; `expected_artifacts` covers surface 7.

---

### Hybrid-pattern entry (Phase 9+)

**When to use `hybrid_calibration_policy_twin` classification**

Use `hybrid_calibration_policy_twin` for joint-system experiments that combine two distinct shapes in a single pack:

- **Calibration side (environment):** the experiment inherits a calibrated substrate (e.g. a Part 1 mempool model) as its operating environment. This side is identified by `substrate_dependency`.
- **Policy-twin side (adversary):** the experiment introduces an adversarial or policy-twin agent whose behavior is encoded through `input_config_files` and scored through `objective_definitions`.

Do not use this classification for experiments that operate on only one shape. Use `construction` for self-contained calibration packs and `application` for policy-application packs that depend on a substrate but do not introduce an adversarial dimension.

**How `substrate_dependency` identifies the inherited environment side**

Set `substrate_dependency` to the `experiment_id` of the construction-phase experiment whose calibrated environment the hybrid pack runs inside. For Phase 9 adversarial experiments this is `"part1"`. The validator now enforces that `substrate_dependency` is either `null` (self-contained) or an existing `experiment_id` in the same manifest.

**How the adversary/policy side is encoded**

- `input_config_files`: list all attack scenario fixture files (e.g. `fixtures/attack_scenario_*.json`) plus the fixture pack index (`fixture_pack.json`). The validator checks that every listed path exists in the live tree.
- `objective_definitions`: specialize `J_fit`, `J_stab`, and `J_cost` for the adversarial context. For Phase 9:
  - `J_fit` — RMS deviation from the reference disruption/detectability profile.
  - `J_stab` — post-attack system stability and recovery.
  - `J_cost` — adversary budget consumed plus defender mitigation cost.
- `guardrails`: name each adversarial constraint explicitly (e.g. `no_impossible_adversarial_state`, `valid_attack_channel`, `covertness_threshold`).
- `acceptance_thresholds`: use named slice references — no absolute pass counts. Reference test file globs rather than numeric pass counts.

**Seven-surface stack for hybrid entries**

Hybrid entries address all seven surfaces defined in §7, with the following specializations:

1. **Component contract** — covers both the environment DT component and the adversary module schema.
2. **Parameter surface** — includes both substrate parameters (inherited) and adversary action parameters.
3. **Scoring plan** — `objective_definitions` covers `J_fit` (disruption accuracy), `J_stab` (recovery), and `J_cost` (resource consumption).
4. **Guardrails** — adversarial feasibility constraints (impossible-state, channel validity, covertness, detection consistency, resource budget).
5. **Evaluator / oracle** — the detection oracle and disruption evaluator run over each attack scenario fixture.
6. **Fixtures / data** — the five committed `attack_scenario_*.json` files plus `fixture_pack.json`.
7. **Reproducible artifacts** — includes adversarial-specific outputs: `attack_intensity_vs_detectability_frontier.json`, `stability_impact_table.json`, `guardrail_violation_summary.json`.

**Additive extension — no schema rewrite**

`hybrid_calibration_policy_twin` is an additive extension to the Phase 8 whitelist. It was reserved in Phase 8 by including it in `classification_whitelist` before any entry used it. Phase 9 lands the first entry using this value without:

- bumping `schema_version`,
- modifying the validator code, or
- changing any of the four pre-existing Phase 8 entries.

The validator reads `classification_whitelist` from the manifest at runtime. Adding a new value to the list immediately makes it accepted by the validator without any code change. This is the designed extension path for all future hybrid or novel classification shapes.

## 8. Phase 10 additive fields (manifest schema 1.1.0)

Phase 10 evolved the manifest **additively** to schema **1.1.0**. The
v1.0.0 contract is preserved: legacy entries with per-entry
`schema_version: "1.0.0"` continue to validate without the new fields. Entries
declaring per-entry `schema_version: "1.1.0"` (or higher) MUST carry every
additive field below.

### 8.1 New per-entry fields

| Field | Type | Description |
|---|---|---|
| `live_data_source` | `null` or string | Identifier of the operator-wired live data source (e.g. `"flashbots"`, `"bloxroute_max_profit"`). `null` means deterministic-only / no live source wired. |
| `license_notes` | non-empty string | One-line license / redistribution notes for any committed historical fixtures and any operator-wired live source. **Required to be non-empty** so the paper-deliverable contract carries an explicit license boundary. |
| `historical_fixture_path` | `null` or repo-relative path | Points at a committed directory (or file) of license-safe deterministic archive-shaped fixtures. `null` if the experiment has no historical-comparison surface. When non-null, the path MUST exist in the live tree (validator-enforced). |
| `deterministic_fallback` | `bool` | `true` for every Phase 10 entry. The historical upgrade must NOT remove the synthetic / deterministic path; this flag is the explicit invariant. |
| `result_root` | repo-relative path string | Where the runner / extractor writes deterministic artifacts. The cross-experiment paper-table generator reads from `<result_root>/<artifact>`. The validator does NOT require `result_root` to exist on disk at validation time (results may not yet have been generated); the generator raises `MissingArtifactError` at table-generation time when an artifact is missing. |
| `paper_table_slot` | integer in `[1, 5]` | Which final paper table this entry contributes to. Phase 10 normalizes the canonical numbering: 1 = Part 1 calibration, 2 = 2.1a congestion, 3 = 2.1b adversarial, 4 = 2.2a MEV reward vs MEV-Boost, 5 = 2.2b inclusion. Slots MUST be unique across entries (validator-enforced). |
| `table_source_artifacts` | non-empty list of strings | Filenames the cross-experiment generator consumes from `result_root`. The generator's `_required_artifact()` helper rejects undeclared artifacts so the manifest stays the source of truth. |

### 8.2 Gated-historical pattern

Each Phase 10 entry that exposes a historical / live-data tier follows the
same pattern:

1. **Default deterministic path** — committed synthetic fixtures + committed
   archive-shaped fixtures (when relevant). No env var required, no network.
2. **Opt-in live tier** — gated behind the existing `live_data_gate` env var
   (continuing the Phase 6 pattern). Tests in
   `tests/test_phase10_live_mev_historical.py` skip cleanly when the gate is
   absent.
3. **Operator-wired source** — when a downstream operator wires their own
   credentialed source (e.g. via `DT_ENGINE_LIVE_MEV_ARCHIVE_PATH` for the
   2.2a entry), the live tests exercise it. License responsibility for any
   live source lies with that operator.

The `live_data_gate` field remains the canonical gate-env identifier. If a
future alias `ingestion_gate_env` is introduced, the validator enforces it
must equal `live_data_gate`.

### 8.3 Backward compatibility

Legacy v1.0.0 entries (per-entry `schema_version: "1.0.0"`) continue to
validate without the additive fields. This is verified by
`tests/test_manifest_phase10_schema.py::test_manifest_current_style_entries_still_pass_with_additive_fields`.
Bumping a legacy entry's per-entry `schema_version` to `"1.1.0"` opts it into
the additive-field requirement.

### 8.4 Worked example (Phase 10 2.2a entry)

```json
{
  "experiment_id": "part2_mev_2.2a",
  "schema_version": "1.1.0",
  "classification": "application",
  "substrate_dependency": "part1",
  "...": "...",
  "live_data_gate": "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST",
  "live_data_source": null,
  "license_notes": "Phase 6 deterministic synthetic fixtures + Phase 10 license-safe deterministic archive-shaped fixtures (no real relay data redistributed). License: repository default (MIT-style).",
  "historical_fixture_path": "paper_experiments/config/part2_mev/historical/default",
  "deterministic_fallback": true,
  "result_root": "paper_experiments/results/part2_mev/deterministic_smoke",
  "paper_table_slot": 4,
  "table_source_artifacts": [
    "optimizer_summary.json",
    "score_report.json",
    "historical_synthetic_per_slot.json"
  ]
}
```

The Phase 10 cross-experiment paper-table generator reads this entry and
emits `table_4_mev_reward_vs_boost.json` with always-populated synthetic rows,
always-populated archive-shaped rows from the committed historical fixtures,
and live rows only when the gate AND operator data are both present.
