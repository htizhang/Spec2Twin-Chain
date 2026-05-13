# Core Ownership READMEs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add concise connected README files at the three core ownership boundaries: backend, research, and app bundle.

**Architecture:** Root `README.md` remains the primary navigation surface. Three local READMEs act as boundary markers and link upward to `METHODOLOGY.md` and `architecture.md`; they do not replace the architecture crosswalk. Because `app_bundle/` is mirrored into the packaged fallback bundle, adding `app_bundle/README.md` also requires mirror sync, manifest checksum refresh, and package-data inclusion for root bundle Markdown.

**Tech Stack:** Markdown documentation, Python file-hygiene tests with `pytest`, bundle sync via `scripts/sync_app_bundle.py`, package-data in `pyproject.toml`.

---

## Preflight notes for implementers

- Work from a clean branch or a dedicated worktree if possible. If the checkout contains unrelated dirty files, do not stage them with this implementation.
- This plan intentionally ignores `paper_experiments/` and `docs/maintenance/` except for the already-approved spec file.
- Do not add new root-level Markdown files.
- Use Lore commit messages for every commit, matching the repo's `AGENTS.md` protocol.

## Files to create or modify

- Create: `src/dt_builder_backend/README.md` — backend ownership boundary.
- Create: `src/dt_builder_research/README.md` — research orchestration ownership boundary.
- Create: `app_bundle/README.md` — canonical app-bundle source ownership boundary.
- Create by sync: `src/dt_builder_backend/_bundled_app_bundle/README.md` — packaged mirror copy of `app_bundle/README.md`.
- Modify: `app_bundle/manifests/bundle_manifest.json` — add checksum for `app_bundle/README.md`.
- Modify by sync: `src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json` — packaged mirror copy of updated bundle manifest.
- Modify: `pyproject.toml` — include root bundled Markdown files in package data.
- Modify: `README.md` — add compact links to the three local ownership READMEs.
- Modify: `tests/test_repo_hygiene_additional.py` — add documentation graph tests.

---

### Task 1: Lock the desired documentation graph with failing tests

**Files:**
- Modify: `tests/test_repo_hygiene_additional.py`

- [ ] **Step 1: Add test helpers and tests**

Append these tests near the existing root Markdown hygiene tests in `tests/test_repo_hygiene_additional.py`:

```python
def _read(path: str) -> str:
    return (PROJECT_ROOT / path).read_text(encoding="utf-8")


def test_core_ownership_readmes_exist_and_share_boundary_sections() -> None:
    required_sections = {
        "## What this folder owns",
        "## What this folder does not own",
        "## Canonical entry points",
        "## Important subfolders / files",
        "## How this connects to METHODOLOGY.md",
        "## How this connects to architecture.md",
    }
    readme_paths = [
        "src/dt_builder_backend/README.md",
        "src/dt_builder_research/README.md",
        "app_bundle/README.md",
    ]

    for relative in readme_paths:
        path = PROJECT_ROOT / relative
        assert path.is_file(), relative
        content = path.read_text(encoding="utf-8")
        for section in required_sections:
            assert section in content, f"{relative} missing {section}"
        assert "METHODOLOGY.md" in content
        assert "architecture.md" in content


def test_core_ownership_readmes_label_cross_layer_non_ownership() -> None:
    backend = _read("src/dt_builder_backend/README.md")
    research = _read("src/dt_builder_research/README.md")
    bundle = _read("app_bundle/README.md")

    assert "concrete Codex app-server orchestration" in backend
    assert "research-run ledgers" in backend
    assert "paper-specific experiment claims" in backend
    assert "hand-authored app-bundle source assets" in backend

    assert "backend package compilation rules" in research
    assert "deterministic runtime semantics" in research
    assert "app-bundle source-of-truth assets" in research
    assert "frozen formal methodology text" in research

    assert "runtime execution logic" in bundle
    assert "optimizer behavior" in bundle
    assert "methodology semantics" in bundle
    assert "paper result claims" in bundle


def test_root_readme_links_core_ownership_readmes_without_expanding_root_docs() -> None:
    readme = _read("README.md")

    assert "## Core ownership READMEs" in readme
    assert "src/dt_builder_backend/README.md" in readme
    assert "src/dt_builder_research/README.md" in readme
    assert "app_bundle/README.md" in readme
```

- [ ] **Step 2: Run the new tests and verify they fail for missing docs**

Run:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_exist_and_share_boundary_sections tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_label_cross_layer_non_ownership tests/test_repo_hygiene_additional.py::test_root_readme_links_core_ownership_readmes_without_expanding_root_docs
```

Expected: FAIL. The first failure should report that `src/dt_builder_backend/README.md` or another new README path does not exist.

- [ ] **Step 3: Commit the failing documentation-graph tests**

Run:

```bash
git add tests/test_repo_hygiene_additional.py
git commit -m "Guard the core ownership documentation graph" \
  -m $'Constraint: Root Markdown surface must stay small while adding local ownership docs.\nRejected: Rely on manual doc review only | It would not catch missing local READMEs or broken root navigation.\nConfidence: high\nScope-risk: narrow\nDirective: Keep these tests focused on ownership boundaries, not paper_experiments or docs/maintenance.\nTested: New targeted tests fail before the READMEs exist.\nNot-tested: Runtime behavior is unchanged and not exercised in this test-only commit.'
```

---

### Task 2: Add the backend ownership README

**Files:**
- Create: `src/dt_builder_backend/README.md`

- [ ] **Step 1: Create `src/dt_builder_backend/README.md`**

Write this exact content:

```md
# dt_builder_backend

`src/dt_builder_backend/` is the canonical backend and engine layer for this repository. It turns authored DT package structures into validated, executable, optimizable digital-twin artifacts.

Use this README as a local ownership boundary. Use [`../../architecture.md`](../../architecture.md) for the full implementation crosswalk and [`../../METHODOLOGY.md`](../../METHODOLOGY.md) for the frozen formal methodology target.

## What this folder owns

- Typed DT contracts, schemas, and catalog-backed validation surfaces.
- Package compilation from authored skeleton/package structures into executable backend artifacts.
- Runtime-capability checks and compiler-owned admission boundaries.
- Deterministic tick-runtime execution and runtime handler orchestration.
- Evaluation and scoring normalization used by compiled packages.
- NSGA-II lower-level optimization for fixed compiled architectures.
- The packaged methodology runtime facade for Algorithm-2 archive, top-K, prompt-history, feedback-context, and experiment-harness mechanics.
- The packaged `dt-engine` CLI entry point.

## What this folder does not own

- Concrete Codex app-server orchestration.
- Research-run ledgers or run-root artifact mirroring.
- Paper-specific experiment claims, result tables, or prose conclusions.
- Hand-authored app-bundle source assets under `app_bundle/`.
- The frozen formal methodology text in `METHODOLOGY.md`.

## Canonical entry points

- `dt_builder_backend.app.cli:main` — installed `dt-engine` CLI.
- `dt_builder_backend.packages.pipeline` — request-native package pipeline bridge.
- `dt_builder_backend.packages.compiler` — skeleton/package compilation boundary.
- `dt_builder_backend.methodology.runtime` — packaged Algorithm-2 runtime facade.
- `dt_builder_backend.methodology.experiment_harness` — reusable experiment harness choreography.
- `dt_builder_backend.runtime` — deterministic runtime engine and handlers.
- `dt_builder_backend.optimization.mixed_nsga2` — lower-level NSGA-II solver.

## Important subfolders / files

- `app/` — packaged CLI commands and local worker runtime helpers.
- `builder/` — Stage 0/1/2 builder stages used by package flows.
- `catalog/` — chain profiles, component manifests, schema authority, and parameter registry.
- `contracts/` — typed contracts shared across backend stages.
- `interfaces/` — backend protocols such as `WorkerClient`; this layer must not import concrete research workers.
- `methodology/` — backend-owned packaged methodology runtime, archive, context, feedback, replay, and harness utilities.
- `optimization/` — mixed-variable NSGA-II and Pareto utilities.
- `packages/` — middle-tier package compilation, scoring, custom component synthesis, redesign helpers, and request-native package pipeline.
- `runtime/` — deterministic tick engine, runtime configuration, timeline building, and handlers.
- `_bundled_app_bundle/` — packaged mirror of the canonical root `app_bundle/` source tree.

## How this connects to METHODOLOGY.md

`METHODOLOGY.md` defines digital-twin construction as a bi-level optimization problem: LLM-supported architecture search at the upper level and NSGA-II parameter refinement at the lower level. This backend owns the executable lower-level machinery and the packaged methodology runtime facade that carries Algorithm-2 state such as archive entries, top-K exemplars, prompt history, and feedback context.

The backend does not define new methodology semantics. It implements bounded, testable runtime and compilation surfaces that `architecture.md` cross-walks to the methodology.

## How this connects to architecture.md

`architecture.md` is the maintained deep implementation reference. Read it when you need cross-file details about the compiler/runtime boundary, package pipeline, runtime handler catalog, optimizer behavior, app-bundle mirror, or methodology crosswalk.

This README is only the local ownership map for `src/dt_builder_backend/`.
```

- [ ] **Step 2: Run the first ownership test and verify backend progress**

Run:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_exist_and_share_boundary_sections tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_label_cross_layer_non_ownership
```

Expected: still FAIL because `src/dt_builder_research/README.md` and `app_bundle/README.md` do not exist yet. The backend-specific non-ownership assertions should now be satisfiable once the other files exist.

- [ ] **Step 3: Commit the backend README**

Run:

```bash
git add src/dt_builder_backend/README.md
git commit -m "Mark the backend ownership boundary" \
  -m $'Constraint: Backend documentation must orient readers without replacing architecture.md.\nRejected: Put backend ownership details in the root README | It would make the root navigation surface heavier.\nConfidence: high\nScope-risk: narrow\nDirective: Keep backend-specific ownership claims here and leave paper claims outside this README.\nTested: Targeted ownership tests rerun; remaining failures are expected missing sibling READMEs.\nNot-tested: Runtime tests not run because this commit only adds documentation.'
```

---

### Task 3: Add the research ownership README

**Files:**
- Create: `src/dt_builder_research/README.md`

- [ ] **Step 1: Create `src/dt_builder_research/README.md`**

Write this exact content:

```md
# dt_builder_research

`src/dt_builder_research/` is the research orchestration layer. It owns the repo-local builder workflow around Codex app-server turns, request interpretation, candidate generation, run ledgers, and artifact layout.

Use this README as a local ownership boundary. Use [`../../architecture.md`](../../architecture.md) for the full implementation crosswalk and [`../../METHODOLOGY.md`](../../METHODOLOGY.md) for the frozen formal methodology target.

## What this folder owns

- The repo-local `dt-builder-research` workflow and CLI behavior.
- Codex app-server client integration and request/response handling.
- Natural-language request intake orchestration at the research layer.
- Candidate-loop orchestration over authored skeletons and backend package execution.
- Prompt, skill, seed, and feedback selection for research-builder turns.
- Run ledger writing, run-root artifact mirroring, and inspection helpers.
- Compatibility wrappers around backend runtime and methodology surfaces where older callers still use the research path.

## What this folder does not own

- Backend package compilation rules.
- Deterministic runtime semantics.
- Backend optimizer behavior or runtime handler behavior.
- App-bundle source-of-truth assets.
- Paper-specific result claims.
- Frozen formal methodology text.

## Canonical entry points

- `dt_builder_research.cli:main` — installed `dt-builder-research` console script.
- `pipeline.py` — main research-builder candidate-search orchestration.
- `app_server.py` — Codex app-server client surface.
- `prompts.py` — prompt-pack construction for research-builder turns.
- `worker_client.py` — worker-client adapter used by research orchestration.
- `contracts.py` — research-layer run and feedback dataclasses.
- `pareto_archive.py` — bounded research-side archive utilities retained for compatibility with the research wrapper.

## Important subfolders / files

- `cli.py` — command-line entry point for build, skills, and run inspection flows.
- `pipeline.py` and `pipeline_*.py` helpers — request normalization, candidate construction, compilation handoff, ranking, and artifact handling.
- `app_server.py` — live Codex app-server subprocess/client integration.
- `skills.py` — deterministic skill discovery and selection support.
- `run_ledger.py` — run metadata and artifact tracking.
- `runtime.py` — research-facing runtime helpers, not the canonical backend tick engine.

## How this connects to METHODOLOGY.md

`METHODOLOGY.md` defines the formal bi-level builder strategy. This research layer is where natural-language requests, Codex-authored architecture candidates, selected skills/seeds, and feedback history are assembled into builder turns that can exercise that strategy.

The research layer does not define methodology semantics. It coordinates worker-facing turns and delegates compilation, runtime execution, scoring, and lower-level optimization to `src/dt_builder_backend/`.

## How this connects to architecture.md

`architecture.md` describes how the research layer fits into the three-layer repo topology, how the candidate loop works, and where compatibility wrappers remain. Read it when changing cross-layer behavior or when deciding whether logic belongs in research orchestration or backend execution.

This README is only the local ownership map for `src/dt_builder_research/`.
```

- [ ] **Step 2: Run the ownership tests and verify only app-bundle/root navigation remains**

Run:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_exist_and_share_boundary_sections tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_label_cross_layer_non_ownership tests/test_repo_hygiene_additional.py::test_root_readme_links_core_ownership_readmes_without_expanding_root_docs
```

Expected: still FAIL because `app_bundle/README.md` is missing and root `README.md` does not yet contain the new navigation section.

- [ ] **Step 3: Commit the research README**

Run:

```bash
git add src/dt_builder_research/README.md
git commit -m "Mark the research ownership boundary" \
  -m $'Constraint: Research documentation must distinguish orchestration from backend execution.\nRejected: Describe research behavior only in architecture.md | Local readers need an entry-point boundary before deep-diving.\nConfidence: high\nScope-risk: narrow\nDirective: Keep compilation and runtime semantics owned by dt_builder_backend.\nTested: Targeted ownership tests rerun; remaining failures are expected missing app-bundle/root navigation work.\nNot-tested: Live Codex tests not run because this commit only adds documentation.'
```

---

### Task 4: Add the app-bundle ownership README and keep the packaged mirror complete

**Files:**
- Create: `app_bundle/README.md`
- Create by sync: `src/dt_builder_backend/_bundled_app_bundle/README.md`
- Modify: `app_bundle/manifests/bundle_manifest.json`
- Modify by sync: `src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json`
- Modify: `pyproject.toml`

- [ ] **Step 1: Create `app_bundle/README.md`**

Write this exact content:

```md
# app_bundle

`app_bundle/` is the canonical, hand-authored worker/reference asset layer. It contains the skills, seeds, settings, policies, Codex agent configs, and manifest data that local tooling and packaged fallback flows use when authoring digital-twin packages.

Use this README as a local ownership boundary. Use [`../architecture.md`](../architecture.md) for the full implementation crosswalk and [`../METHODOLOGY.md`](../METHODOLOGY.md) for the frozen formal methodology target.

## What this folder owns

- Worker skills under `skills/`.
- Seed templates under `seeds/`.
- Codex agent configuration files under `codex/agents/`.
- Worker policy text under `policies/`.
- Worker settings under `settings/`.
- Bundle manifest metadata under `manifests/`.
- The canonical source tree mirrored into `src/dt_builder_backend/_bundled_app_bundle/` for packaged fallback execution.

## What this folder does not own

- Runtime execution logic.
- Optimizer behavior.
- Backend package compilation rules.
- Methodology semantics.
- Paper result claims.
- Research-run ledgers or run-root artifact layout.

## Canonical entry points

- `skills/*/SKILL.md` — worker-facing skill instructions.
- `seeds/*.json` — deterministic seed templates and evaluation/capability guidance.
- `codex/config.toml` — Codex worker configuration template.
- `codex/agents/*.toml` — Codex agent configuration assets.
- `policies/worker_policy.md` — worker policy rules.
- `settings/*.json` — worker settings assets.
- `manifests/bundle_manifest.json` — checked-in checksum manifest for canonical bundle files.
- `manifests/worker_bundle.md` — worker-facing bundle note.

## Important subfolders / files

- `skills/` — named skill cards loaded by worker surfaces.
- `seeds/` — reference, capability, and evaluation seeds used as authoring guidance.
- `codex/` — Codex configuration and agent metadata.
- `policies/` — policy text included in worker materialization.
- `settings/` — JSON settings for worker surfaces.
- `manifests/` — manifest and worker-bundle metadata.

## How this connects to METHODOLOGY.md

`METHODOLOGY.md` defines the builder methodology, not the wording of individual worker assets. This bundle provides reusable authoring context that helps Codex workers propose valid architectures, select relevant references, and stay inside the runtime and compilation boundaries.

The bundle does not define the formal optimization problem, objective semantics, or runtime behavior.

## How this connects to architecture.md

`architecture.md` describes the app bundle as Layer 3 of the repo topology and explains the canonical-to-packaged mirror. The source of truth is this root `app_bundle/` directory. The packaged fallback copy lives at `src/dt_builder_backend/_bundled_app_bundle/`.

After changing files in this directory, run:

```bash
python scripts/sync_app_bundle.py --check
```

If the check reports drift, run:

```bash
python scripts/sync_app_bundle.py
```

Then rerun the check. The mirror should stay byte-for-byte aligned except for ignored files such as `.DS_Store` and `__pycache__` outputs.
```

- [ ] **Step 2: Update package data for root bundled Markdown**

Modify the `dt_builder_backend` package-data list in `pyproject.toml` so the bundled root README is included in wheels. Add this line before the existing `_bundled_app_bundle/codex/*.toml` entry:

```toml
    "_bundled_app_bundle/*.md",
```

The package-data block should include this local excerpt after the edit:

```toml
[tool.setuptools.package-data]
dt_builder_backend = [
    "catalog/manifests/*.json",
    "catalog/profiles/*.json",
    "catalog/spec/*.json",
    "catalog/spec/VERSION",
    "_bundled_app_bundle/*.md",
    "_bundled_app_bundle/codex/*.toml",
```

- [ ] **Step 3: Refresh the canonical bundle manifest checksums**

Run this command to update `app_bundle/manifests/bundle_manifest.json` so it includes `app_bundle/README.md`:

```bash
uv run python - <<'PY'
from __future__ import annotations

import hashlib
import json
from pathlib import Path

root = Path.cwd()
bundle_root = root / "app_bundle"
manifest_path = bundle_root / "manifests" / "bundle_manifest.json"
payload = json.loads(manifest_path.read_text(encoding="utf-8"))
ignored_names = {".DS_Store"}
ignored_suffixes = {".pyc"}
ignored_parts = {"__pycache__"}
checksums: dict[str, str] = {}
for candidate in sorted(bundle_root.rglob("*")):
    if not candidate.is_file():
        continue
    relative = candidate.relative_to(root)
    relative_text = relative.as_posix()
    if candidate.name in ignored_names:
        continue
    if candidate.suffix in ignored_suffixes:
        continue
    if any(part in ignored_parts for part in relative.parts):
        continue
    if relative_text == "app_bundle/manifests/bundle_manifest.json":
        continue
    checksums[relative_text] = hashlib.sha256(candidate.read_bytes()).hexdigest()
payload["bundle_checksums"] = checksums
manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
PY
```

- [ ] **Step 4: Sync the packaged app-bundle mirror**

Run:

```bash
python scripts/sync_app_bundle.py
python scripts/sync_app_bundle.py --check
```

Expected: the second command exits 0 and reports `missing: 0`, `extra: 0`, `different: 0`.

- [ ] **Step 5: Run bundle and wheel checks**

Run:

```bash
uv run pytest -q tests/test_bundle_assets.py::test_bundle_manifest_checksums_cover_canonical_bundle_files tests/test_bundle_assets.py::test_bundle_manifest_checksum_values_match_canonical_bundle_files tests/test_wheel_contents.py::test_wheel_contains_complete_bundled_app_bundle
```

Expected: PASS.

- [ ] **Step 6: Run ownership tests and confirm only root README navigation remains**

Run:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_exist_and_share_boundary_sections tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_label_cross_layer_non_ownership tests/test_repo_hygiene_additional.py::test_root_readme_links_core_ownership_readmes_without_expanding_root_docs
```

Expected: first two tests PASS; the root navigation test still FAILS because `README.md` has not yet been patched.

- [ ] **Step 7: Commit the app-bundle README, manifest, package-data, and mirror**

Run:

```bash
git add app_bundle/README.md app_bundle/manifests/bundle_manifest.json src/dt_builder_backend/_bundled_app_bundle/README.md src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json pyproject.toml
git commit -m "Mark the app-bundle ownership boundary" \
  -m $'Constraint: app_bundle is mirrored into the packaged fallback bundle.\nRejected: Add app_bundle/README.md without syncing the mirror | Bundle parity and wheel completeness would drift.\nConfidence: high\nScope-risk: narrow\nDirective: Keep app-bundle docs about worker/reference assets, not runtime execution or paper results.\nTested: Bundle checksum tests, bundle sync check, wheel bundled-app-bundle completeness check, and targeted ownership tests.\nNot-tested: Live worker materialization not run because this commit changes documentation and packaged docs only.'
```

---

### Task 5: Add compact root README navigation and run final verification

**Files:**
- Modify: `README.md`
- Verify: `tests/test_repo_hygiene_additional.py`

- [ ] **Step 1: Patch root `README.md` with compact ownership links**

Insert this section immediately after the existing `## Repository map` list and before `## Entry points`:

```md
## Core ownership READMEs

For local ownership boundaries, use these short READMEs before deep-diving into `architecture.md`:

- [`src/dt_builder_backend/README.md`](./src/dt_builder_backend/README.md) — backend contracts, compilation, runtime, optimization, and packaged methodology runtime.
- [`src/dt_builder_research/README.md`](./src/dt_builder_research/README.md) — research-builder orchestration, Codex app-server turns, candidate loop, and run artifacts.
- [`app_bundle/README.md`](./app_bundle/README.md) — canonical worker/reference assets mirrored into the packaged fallback bundle.
```

- [ ] **Step 2: Run targeted documentation graph tests**

Run:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py::test_repo_root_markdown_surface_is_intentional tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_exist_and_share_boundary_sections tests/test_repo_hygiene_additional.py::test_core_ownership_readmes_label_cross_layer_non_ownership tests/test_repo_hygiene_additional.py::test_root_readme_links_core_ownership_readmes_without_expanding_root_docs
```

Expected: PASS.

- [ ] **Step 3: Run bundle parity check**

Run:

```bash
python scripts/sync_app_bundle.py --check
```

Expected: PASS with `missing: 0`, `extra: 0`, `different: 0`.

- [ ] **Step 4: Run focused regression slice**

Run:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py tests/test_bundle_assets.py tests/test_wheel_contents.py::test_wheel_contains_complete_bundled_app_bundle
```

Expected: PASS.

- [ ] **Step 5: Run style and whitespace checks for changed code/config files**

Run:

```bash
uv run ruff check tests/test_repo_hygiene_additional.py
uv run black --check tests/test_repo_hygiene_additional.py
git diff --check
```

Expected: all PASS.

- [ ] **Step 6: Commit the root navigation patch**

Run:

```bash
git add README.md tests/test_repo_hygiene_additional.py
git commit -m "Connect the core ownership README graph" \
  -m $'Constraint: README.md remains the primary navigation surface without expanding root Markdown count.\nRejected: Add a separate root documentation index | It would violate the anti-sprawl direction.\nConfidence: high\nScope-risk: narrow\nDirective: Future ownership docs should be local and linked from README.md only after an approved design widens scope.\nTested: Repo-hygiene doc tests, bundle sync check, bundle asset checks, wheel bundled-app-bundle completeness check, ruff, black, and git diff whitespace check.\nNot-tested: Full test suite not run because this is a documentation-only ownership graph change.'
```

---

## Final verification checklist

After Task 5, run these commands from the repository root:

```bash
uv run pytest -q tests/test_repo_hygiene_additional.py tests/test_bundle_assets.py tests/test_wheel_contents.py::test_wheel_contains_complete_bundled_app_bundle
python scripts/sync_app_bundle.py --check
uv run ruff check tests/test_repo_hygiene_additional.py
uv run black --check tests/test_repo_hygiene_additional.py
git diff --check
```

Expected final state:

- `README.md` has one compact `Core ownership READMEs` section.
- `src/dt_builder_backend/README.md` exists and labels backend ownership/non-ownership.
- `src/dt_builder_research/README.md` exists and labels research ownership/non-ownership.
- `app_bundle/README.md` exists and labels app-bundle ownership/non-ownership.
- `src/dt_builder_backend/_bundled_app_bundle/README.md` exists as a synced mirror copy.
- `app_bundle/manifests/bundle_manifest.json` includes `app_bundle/README.md` in `bundle_checksums`.
- `src/dt_builder_backend/_bundled_app_bundle/manifests/bundle_manifest.json` mirrors the canonical manifest.
- `pyproject.toml` includes `_bundled_app_bundle/*.md` package data.
- Root Markdown hygiene still permits only `README.md`, `CONTRIBUTING.md`, `METHODOLOGY.md`, and `architecture.md`.
