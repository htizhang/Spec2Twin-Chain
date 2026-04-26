# Phase 2 - Methodology Core (detailed plan)

> Planning only - no production code. See [`00_META_PLAN.md`](./00_META_PLAN.md) for cross-cutting rules, source-of-truth docs, and locked-in decisions.

This phase closes the largest paper-to-code delta in `METHODOLOGY.md` Section 2 by introducing a run-scoped archive, top-K exemplar selection, hypervolume-aware upper-level selection, and archive-driven prompt context. This plan **explicitly assumes Phase 1 is complete**: the refactors, benchmark harness, and foundational test/runtime cleanup from [`phase_1_foundations.md`](./phase_1_foundations.md) are already in place before Phase 2 starts.

The purpose of this second-pass rewrite is to preserve that stronger post-Phase1 ambition while keeping only the constraints that still survive after that assumption:

- Phase 2 still has to fit the actual research-layer control flow, especially the existing post-build winner-selection point.
- Phase 2 still has to explain how archive artifacts surface through the run/result contract instead of hand-waving them as pure theory.
- Phase 2 still has to support heterogeneous objective surfaces until the always-on three-axis rollout lands in Phase 3.
- Phase 2 should reduce the manuscript gap substantially, but it should not claim full closure of every `architecture.md` Section 15.5 row unless the code and tests actually justify that claim.

---

## 1. Goal

After Phase 1 is done, Phase 2 should implement the first full methodology-heavy expansion of the research builder:

1. introduce a run-scoped global archive `A_global` that accumulates non-dominated results across candidates;
2. expose a formal top-K exemplar mechanism for upper-level in-context learning;
3. add hypervolume and utility-based upper-level selection options on top of the existing candidate loop;
4. preserve current back-compat behavior when archive mode is disabled.

This is meant to move the repo materially closer to the bi-level loop described in `METHODOLOGY.md` Sections 2.1-2.3:

- upper level proposes candidate architectures,
- lower level returns local Pareto frontiers,
- the run archive accumulates those frontiers,
- the next upper-level turns see curated exemplars rather than only raw chronological feedback.

### What this phase is intended to close

Phase 2 is the primary owner of:

- A1: `A_global`
- A2: archive-aware upper-level selection
- A3: top-K exemplar construction and prompt injection
- A5: hypervolume support

### What this phase is **not** intended to own

- A4 always-on three-axis `J = [J_fit, J_stab, J_cost]` remains a Phase 3 rollout.
- Phase 2 should support the current objective surface and prepare for Phase 3; it should not force a premature three-axis user-facing rollout.

### Live anchors this phase must respect

- `src/dt_builder_research/pipeline.py:257-643` - candidate build flow
- `src/dt_builder_research/pipeline.py:645-982` - top-level `run_build`, candidate loop, winner selection, fixed winner mirror
- `src/dt_builder_research/pipeline_ranking.py:64-211` - current score summary extraction and `_select_best_candidate`
- `src/dt_builder_research/prompts.py:163-290` - current `feedback_history` prompt path
- `src/dt_builder_research/contracts.py:397-573` - `CandidateFeedbackSummary`, `SkeletonCandidateRecord`, `RunManifest`, `BuildResult`
- `src/dt_builder_research/run_ledger.py:67-143` - run ledger and deliverables-manifest helpers
- `src/dt_builder_backend/optimization/mixed_nsga2.py:688-818` - objective weights/directions and local Pareto frontier in Stage 2 output
- `tests/test_end_to_end_fixture.py:55-91` - current deterministic deliverables contract
- `tests/test_run_ledger.py:46-71` - current deliverables-manifest persistence contract
- `tests/test_cli.py:90-106` - current CLI regression surface

---

## 2. Scope

| Axis | Item | Phase 2 subsection |
|---|---|---|
| A | A1 run-scoped archive, persistence, and reporting | Section 4.1 |
| A | A5 hypervolume helpers and reference-point policy | Section 4.2 |
| A | A2 archive-aware upper-level selection | Section 4.3 |
| A | A3 top-K exemplars and prompt integration | Section 4.4 |

---

## 3. Dependencies

### 3.1 Upstream assumption

Phase 2 assumes Phase 1 is already complete. Concretely, this means:

- foundational refactors in `pipeline.py`, `mixed_nsga2.py`, and related surfaces are already landed;
- the benchmark/telemetry surface exists and can measure archive/hypervolume overhead and benefit;
- the deterministic regression surface is strong enough to lock behavior before methodology changes;
- the Phase 1 B7a groundwork is already in place: caller inventory exists, legacy helper warnings exist, and new work is expected to route through the canonical request-native/package-authoring path rather than deepen dependence on legacy constructors;
- the Phase 1 F0 groundwork is already in place: baseline app-server boundary protections exist for the currently shipped prompts and transport surface, so Phase 2 can expand prompts on top of a guarded orchestration edge rather than an unguarded one;
- Phase 1 and Phase 2 are **not** being interleaved in the same change set.

### 3.2 Downstream relationship

- Phase 3 consumes the stable archive/exemplar surface.
- Phase 4 may later add warm-start and cache policies that read archive/frontier outputs, but it should not redefine the Phase 2 archive contract underneath Phase 3.

---

## 4. Concrete work items

### 4.1 A1 - run-scoped archive, persistence, and reporting

`METHODOLOGY.md` Section 2.3 defines a global archive that accumulates local frontiers across upper-level iterations. After Phase 1, Phase 2 should implement that directly rather than only gesturing at it.

#### 4.1.1 Archive location and ownership

Primary location:

- `src/dt_builder_research/pareto_archive.py`

Reason:

- `A_global` is an upper-level, research-layer concept;
- non-dominance and hypervolume helpers can still live in backend optimization helpers and be imported into the archive implementation.

#### 4.1.2 Data model

Phase 2 should use a stronger archive model than the previous conservative rewrite. A reasonable target shape is:

```python
@dataclass(frozen=True)
class ArchiveCandidate:
    candidate_index: int
    candidate_dir: str
    skeleton_id: str
    architecture_summary: dict[str, Any]
    parameter_configuration: dict[str, Any]
    objective_values: dict[str, float]
    objective_weights: dict[str, float]
    objective_directions: dict[str, str]
    objective_signature: tuple[tuple[str, str], ...]
    constraints_satisfied: bool
    violations: tuple[str, ...]
    constraint_ratio: float | None
    primary_progress_metric: str
    primary_progress_direction: str
    primary_progress_value: float | None
    best_iteration_index: int | None
    local_frontier_rank: int | None
    source_paths: dict[str, str]
    archive_metadata: dict[str, Any]
```

This is stronger than the previous sidecar-only framing because it gives Phase 2 a real archive object and real provenance. It is still constrained by the live repo in two ways:

1. it is derived from real Stage 2 outputs and candidate artifacts, not invented paper-only fields;
2. it carries `objective_signature` because the current repo still allows heterogeneous objective surfaces.

#### 4.1.3 Archive API

```python
class ParetoArchive:
    def __init__(self, *, objective_signature: tuple[tuple[str, str], ...] | None = None): ...
    def add_local_frontier(
        self,
        *,
        candidate_record: SkeletonCandidateRecord,
        local_frontier: Sequence[Mapping[str, Any]],
        objective_weights: Mapping[str, Any],
        objective_directions: Mapping[str, Any],
    ) -> tuple[int, int]: ...
    def top_k(
        self,
        *,
        k: int = 5,
        utility_weights: Mapping[str, float] | None = None,
        max_per_skeleton: int = 1,
    ) -> list[ArchiveCandidate]: ...
    def hypervolume(self, *, reference_point: Mapping[str, float]) -> float: ...
    def marginal_hypervolume(
        self,
        *,
        frontier: Sequence[ArchiveCandidate],
        reference_point: Mapping[str, float],
    ) -> float: ...
    def to_dict(self) -> dict[str, Any]: ...
    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ParetoArchive": ...
```

#### 4.1.4 Local frontier source

After Phase 1, Phase 2 should read local frontier data from the Stage 2 result surface already emitted by the backend optimizer:

- `stage2.summary["pareto_frontier"]`
- `best_configuration`
- `score_report`
- compiled scoring plan / objective metadata

Phase 2 should normalize that into:

- one candidate-local `local_frontier.json`
- one archive merge/update operation against the run-level `A_global`

Unlike the previous conservative rewrite, this plan does **not** have to avoid creating a concrete archive contract. It just has to derive it from real outputs instead of idealized placeholders.

#### 4.1.5 Persistence layout

Run root:

```text
<run_dir>/archive/
  archive.json
  hypervolume_history.jsonl
  exemplars_by_iteration.json
  selection_summary.json
```

Candidate-local:

```text
<run_dir>/candidates/candidate_XX/archive/
  local_frontier.json
  exemplars_at_proposal.json
  exemplars_at_acceptance.json
```

#### 4.1.6 Run/result contract

This is one place where the stronger Phase 2 scope must still keep a surviving constraint: it must say **how** archive outputs surface through the research-layer contract.

Phase 2 should explicitly do all of the following:

1. `run.json` gains an archive summary object, either top-level or under `metadata`.
2. `deliverables/manifest.json` gains explicit archive-related keys.
3. `BuildResult` may be extended with archive paths if that produces a cleaner typed contract; if not, the plan must explicitly say archive discovery happens through the deliverables manifest.
4. the root mirror remains the existing single-winner mirror in Phase 2.

The important point is not "avoid all contract changes." The important point is "make the contract explicit and tested."

#### 4.1.7 Ledger integration

Phase 2 should extend `RunLedger` with concrete archive helpers, for example:

```python
def write_archive_state(self, payload: Mapping[str, Any]) -> Path: ...
def append_archive_history(self, payload: Mapping[str, Any]) -> Path: ...
def write_selection_summary(self, payload: Mapping[str, Any]) -> Path: ...
```

Whether those helpers live directly on `RunLedger` or behind a small archive helper object is an implementation detail. The requirement is that archive writes become first-class, deterministic, and testable.

---

### 4.2 A5 - hypervolume helpers and reference-point policy

Phase 2 should restore the stronger hypervolume ambition from the original plan, but keep the surviving constraints that still matter after Phase 1.

#### 4.2.1 Scope

Primary location:

- `src/dt_builder_backend/optimization/hypervolume.py`

Expected support in Phase 2:

- exact 2D support
- exact or bounded-recursive 3D support
- support for the signatures that are actually produced by Phase 2 deterministic tests

#### 4.2.2 Surviving constraint: objective-surface compatibility

Even after Phase 1, Phase 2 should not assume that every candidate uses the same three-axis objective vocabulary. Until Phase 3 lands, objective heterogeneity still survives.

So Phase 2 should:

- compute hypervolume only within compatible `objective_signature` buckets;
- fall back to utility or legacy rank when signatures are incompatible or too sparse.

This keeps the stronger plan honest without collapsing back to the overly conservative version.

#### 4.2.3 Reference-point policy

Reference points must be defined in **objective space**, not parameter space.

Recommended policy:

1. freeze one reference point per compatible signature bucket per run;
2. derive defaults from scoring defaults and observed frontier values;
3. allow CLI override via objective-name keyed JSON.

#### 4.2.4 Performance budget

Phase 1's telemetry/bench harness is now assumed available, so Phase 2 should use it directly:

- measure hypervolume cost against total simulation cost
- record archive size and selection overhead
- prove the added methodology logic is not dominating wall-clock

That was the original intended relationship between Phase 1 and Phase 2, and it should be explicit again.

---

### 4.3 A2 - archive-aware upper-level selection

Phase 2 should restore a stronger winner-selection story than the previous rewrite, but keep one critical surviving constraint: the live research loop still selects the winner **after all candidates are built**.

#### 4.3.1 Selection hook

Archive-aware selection should plug into the existing research-layer winner hook:

```python
def _select_best_candidate(
    records: Sequence[SkeletonCandidateRecord],
    *,
    archive_state: ParetoArchive | None = None,
    strategy: str = "legacy_rank",
) -> SkeletonCandidateRecord | None:
    ...
```

That means:

- no fake in-loop winner choice;
- no pretending Phase 2 changes the outer candidate-loop ordering;
- archive-aware logic is still a real upper-level selection mechanism because it now evaluates the set of finished candidate frontiers.

#### 4.3.2 Strategy surface

Canonical Phase 2 flags:

- `--enable-global-archive`
- `--archive-strategy {legacy_rank, top_k, hypervolume}`
- `--exemplar-top-k N`
- optional utility-weight override flag

The original ambition of `top_k` and `hypervolume` should come back. The surviving constraint is only that their semantics must be reconciled with the live post-build selection point.

#### 4.3.3 Strategy semantics

1. **`legacy_rank`**
   - exact current behavior
   - remains the rollout baseline

2. **`top_k`**
   - rank archive members by normalized utility
   - select the winning candidate by the best compatible archive/frontier contribution it produced
   - tie-break by current legacy ranking

3. **`hypervolume`**
   - compute candidate contribution using its local frontier against the current run archive bucket
   - tie-break by `top_k`, then `legacy_rank`

This is stronger than the previous rewrite because it restores real archive-aware selection. It still keeps the surviving constraint that Phase 2 must score **frontiers**, not pretend isolated single-point results are enough.

#### 4.3.4 Root mirror and public output

Phase 2 keeps the current one-winner root mirror:

- `package/`
- `optimize/`
- one deliverables manifest

That is not overconservative. It is simply the correct post-build output contract for this phase. The stronger archive logic changes winner choice, not the one-winner root mirror semantics.

---

### 4.4 A3 - top-K exemplars and prompt integration

Phase 2 should restore the stronger exemplar goal while keeping the one surviving prompt constraint: the current repo already uses `feedback_history`, and Phase 2 should not blindly delete it without preserving its valid diagnostic role.

#### 4.4.1 Prompt contract

`build_skeleton_draft_prompt(...)` should gain explicit exemplar support:

```python
def build_skeleton_draft_prompt(
    ...,
    exemplars: Sequence[ArchiveCandidate] = (),
    feedback_history: Sequence[CandidateFeedbackSummary] = (),
    ...
) -> PromptPack:
    ...
```

#### 4.4.2 Behavioral rule

Phase 2 should make exemplars the **primary methodology memory** and keep `feedback_history` as bounded supporting context:

- exemplars carry the formal `E_t` role from `METHODOLOGY.md`
- `feedback_history` remains useful for compile failures, acceptance failures, and redesign diagnostics

That is stronger than the previous additive-only wording, but still keeps the valid surviving constraint: do not throw away a useful existing signal without an explicit replacement for its diagnostic role.

#### 4.4.3 Exemplar construction

Top-K exemplar selection should use:

```text
U(d, theta*) = sum_j w_j * J_tilde_j(d, theta*)
```

with:

- explicit utility-weight source priority,
- normalization over compatible archive buckets,
- deterministic ordering,
- `max_per_skeleton=1` by default to avoid near-duplicate prompt spam.

#### 4.4.4 Candidate-loop integration

After each candidate:

1. merge local frontier into `A_global`
2. write archive update artifacts
3. recompute exemplars
4. feed those exemplars into the next candidate's prompt

This is the core methodology loop Phase 2 is supposed to land.

---

## 5. Artifact and reporting contract

Phase 2 is allowed to be stronger here than the previous rewrite, but it must stay explicit.

### 5.1 Contract changes Phase 2 should make

Phase 2 should extend the Phase 1 artifact/reporting surface with:

- explicit archive information in `run.json`
- explicit archive artifacts in the deliverables manifest
- candidate-local archive artifacts
- optionally typed archive paths on `BuildResult` if that improves clarity

### 5.2 Surviving constraint: explicitness over hand-waving

The plan should not leave archive/result wiring ambiguous.

It is acceptable for Phase 2 to:

- extend `BuildResult`,
- extend `RunManifest`,
- update candidate summaries,
- update deterministic tests.

It is **not** acceptable to say "archive files will exist somewhere under the run root" and leave the public contract undefined.

### 5.3 Schema-version claim

Phase 2 should stay modest about schema-versioning claims:

- if formal schema-version fields are introduced, they must be planned and tested explicitly;
- if they are not introduced yet, do not pretend they already exist.

That surviving constraint still holds even after assuming Phase 1 is complete.

---

## 6. Test strategy

### 6.1 Unit and property tests

- `tests/test_pareto_archive.py`
  - non-dominated merge
  - idempotency
  - bucket compatibility
  - top-K ordering
- `tests/test_hypervolume.py`
  - 2D and 3D exact cases
  - monotonicity under valid archive growth
  - bucket incompatibility fallback behavior
- `tests/test_pareto_archive_properties.py`
  - randomized merge behavior
  - no dominated survivors after merge

### 6.2 Deterministic integration tests

- `tests/test_pipeline_phase2.py`
  - 3-candidate deterministic run
  - archive files written
  - exemplars appear in candidate-2+ prompt artifacts
  - `legacy_rank`, `top_k`, and `hypervolume` selection behavior
- extend `tests/test_run_ledger.py`
  - archive artifact persistence
  - archive keys in deliverables manifest
- extend `tests/test_end_to_end_fixture.py`
  - additive archive outputs
  - run manifest archive summary
  - winner mirror still singular
- extend `tests/test_cli.py`
  - archive flags
  - invalid combinations

### 6.3 Prompt tests

- `tests/test_prompts_exemplars.py`
  - exemplar rendering
  - deterministic ordering
  - feedback-history fallback/support behavior
  - no prompt regression when archive is empty

### 6.4 Live-gated smoke

Add one small live-gated 2-candidate run after deterministic tests are stable:

- archive enabled
- strategy `top_k` or `hypervolume`
- archive artifacts produced
- prompt exemplar artifacts produced

As before, this is a confidence check, not the main proof.

---

## 7. Open questions Phase 2 still has to settle

1. exact `objective_signature` key shape
2. utility normalization behavior for zero-weight objectives
3. archive size cap or no cap within a run
4. whether archive paths become explicit `BuildResult` fields or stay discoverable through the deliverables manifest
5. exact reference-point derivation policy for each compatible objective bucket

These are genuine remaining questions even under the stronger post-Phase1 reading.

---

## 8. Estimated deliverables

**New files**

1. `src/dt_builder_research/pareto_archive.py`
2. `src/dt_builder_backend/optimization/hypervolume.py`
3. `tests/test_pareto_archive.py`
4. `tests/test_pareto_archive_properties.py`
5. `tests/test_hypervolume.py`
6. `tests/test_pipeline_phase2.py`
7. `tests/test_prompts_exemplars.py`

**Likely modified files**

1. `src/dt_builder_research/pipeline.py`
2. `src/dt_builder_research/pipeline_ranking.py`
3. `src/dt_builder_research/prompts.py`
4. `src/dt_builder_research/run_ledger.py`
5. `src/dt_builder_research/contracts.py`
6. `src/dt_builder_research/cli.py`
7. `tests/test_cli.py`
8. `tests/test_run_ledger.py`
9. `tests/test_end_to_end_fixture.py`

---

## 9. Success criteria for Phase 2 exit

- [ ] run-scoped `A_global` exists and persists across candidates
- [ ] local frontiers are merged into the run archive deterministically
- [ ] top-K exemplars are available to candidate-2+ prompts
- [ ] `top_k` and `hypervolume` winner-selection modes work at the post-build winner hook
- [ ] archive artifacts are explicitly wired into the run/result contract and deterministic tests assert them
- [ ] `legacy_rank` remains compatible when archive mode is off
- [ ] no Phase 2 feature introduces a new dependency on `run_structured_stage1_pipeline`, `authored_package_from_stage1`, `authored_package_from_skeleton_payload`, or the `compatibility_lane` compile branch
- [ ] Phase 2 materially reduces the Section 2 manuscript gap without claiming closure beyond what code and tests prove

---

## 10. Architecture and methodology updates after Phase 2

If Phase 2 lands successfully, the follow-up documentation work should be stronger than in the previous rewrite, but still precise:

- `architecture.md`
  - update the research-layer flow with explicit archive update and exemplar-selection steps
  - update Section 15.5 and Section 16 with exact implemented vs partially implemented wording
- `architecture_audit.md`
  - record which audit findings Phase 2 actually resolved
- `METHODOLOGY.md`
  - remains frozen

Do not mark all methodology rows "implemented" unless the landed code and tests justify that wording.

---

*End Phase 2 plan. This phase assumes Phase 1 is done and should now be read as the first major methodology implementation phase: real run archive, real exemplars, real archive-aware selection, and a materially closer approximation of the bi-level loop described in `METHODOLOGY.md` Section 2.*
