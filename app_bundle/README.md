# app_bundle

`app_bundle/` is the canonical, hand-authored worker/reference asset layer. It contains the skills, seeds, settings, policies, Codex agent configs, and manifest data that local tooling and packaged fallback flows use when authoring digital-twin packages.

Use this README as a local ownership boundary. Use the repository-root `architecture.md` for the full implementation crosswalk and repository-root `METHODOLOGY.md` for the frozen formal methodology target.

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
python3 scripts/sync_app_bundle.py --check
```

If the check reports drift, run:

```bash
python3 scripts/sync_app_bundle.py
```

Then rerun the check. The mirror should stay byte-for-byte aligned except for ignored files such as `.DS_Store` and `__pycache__` outputs.
