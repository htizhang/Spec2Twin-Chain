# Worker Bundle Manifest Notes

This directory stores static bundle metadata and audit-friendly notes for the
repo-owned worker bundle. The supported worker-delivery source is
`app_bundle/`.

The live bundle layout is:

- `skills/`
- `settings/`
- `policies/`
- `manifests/`
- `codex/`

Codex-specific delivery truth:

- `app_bundle/codex/config.toml` is the shipped project-scoped Codex config.
- `app_bundle/codex/agents/` contains the shipped project agents:
  - `request_planner.toml`
  - `component_author.toml`
  - `evaluation_reviewer.toml`
  - `redesign_reviewer.toml`
- isolated Codex runtimes receive `app_bundle/codex/` as `.codex/`

Manifest truth:

- `bundle_manifest.json` is the checked-in snapshot of the current app-bundle
  roots and file checksums.
- task-scoped bundle delivery still writes filtered runtime manifests and
  worker-context audit artifacts under isolated worker runtime roots
- doc/test drift checks should treat the Codex project-agent surface as part of
  the canonical bundle contract
