# Worker Bundle Manifest Notes

This directory stores static bundle metadata and audit-friendly notes for the
repo-owned worker bundle. The supported worker-delivery source is
`app_bundle/`.

The live bundle layout is:

- `skills/`
- `settings/`
- `policies/`
- `manifests/`
- `seeds/`
- `codex/`

Codex-specific delivery truth:

- `app_bundle/codex/config.toml` is the shipped project-scoped Codex config for
  bundle delivery and worker/tooling flows.
- `app_bundle/codex/agents/` contains the shipped project agents:
  - `request_planner.toml`
  - `component_author.toml`
  - `evaluation_reviewer.toml`
  - `redesign_reviewer.toml`
  - `architecture_critic.toml`
  - `redesign_diagnostician.toml`
  - `parameter_surface_designer.toml`
  - `component_contract_author.toml`
  - `guardrail_formulator.toml`
  - `scoring_plan_reviewer.toml`
  - `mev_policy_architect.toml`
  - `congestion_regime_architect.toml`
- isolated Codex runtimes receive `app_bundle/codex/` as `.codex/`
- the `dt_builder_research` app-server runtime does **not** use the shipped
  `config.toml` as its exact execution config; it writes a minimal generated
  isolated `CODEX_HOME` config in `src/dt_builder_research/app_server.py`, and
  that generated config is authoritative for research-builder turns
- Phase 6 MEV/PBS bundle skills include:
  - `capability-mev-pbs`
  - `blockchain-mev-pbs`
  - `blockchain-mempool-modeling`
  - `mev-policy-twin`
- Congestion/scaling bundle assets include:
  - `congestion-regime-modeling`
  - `capability-congestion`
  - `evaluation-congestion-breakdown`

Manifest truth:

- `bundle_manifest.json` is the checked-in snapshot of the current app-bundle
  roots and file checksums.
- task-scoped bundle delivery still writes filtered runtime manifests and
  worker-context audit artifacts under isolated worker runtime roots
- doc/test drift checks should treat the Codex project-agent surface as part of
  the canonical bundle contract
- seed templates under `app_bundle/seeds/` are part of the canonical bundle
  contract and must stay in sync with preflight/tests and the packaged fallback
