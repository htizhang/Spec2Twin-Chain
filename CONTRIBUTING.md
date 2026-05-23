# Contributing

## Canonical docs

- [`README.md`](./README.md) is the primary navigation surface for the repository.
- [`architecture.md`](./architecture.md) is the architectural deep dive.

When updating docs, prefer tightening those two files before adding new top-level documents.

## Canonical entrypoints

### Repo-local contributor flow

From a local checkout, use:

```bash
python3 run_builder.py --help
python3 run_builder.py build --request "Design a Bitcoin digital twin"
```

### Installed-package flow

After installing the package from `pyproject.toml`, the console-script entrypoints are:

```bash
dt-builder-research --help
dt-engine --help
```

The repo-local `python3 run_builder.py ...` flow is the canonical contributor path in this repository.

## Local development workflow

This repo is currently Python-first. The minimum deterministic checks are:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
python3 run_builder.py --help
python3 scripts/sync_app_bundle.py --check
python3 -m pytest -q tests/test_cli.py tests/test_pipeline.py tests/test_app_server.py tests/test_backend_preflight.py tests/test_bundle_sync.py tests/test_worker_runtime.py tests/test_stage2_redesign.py
```

Use the full test suite when making broader changes:

```bash
python3 -m pytest -q
```

For packaged-installability checks, run:

```bash
python3 -m pytest -q tests/test_wheel_contents.py tests/test_dt_engine_entry.py tests/test_packaged_install.py tests/test_end_to_end_fixture.py
```

## Pre-commit

The repo ships a `.pre-commit-config.yaml` for local convenience. CI remains the
authoritative gate, but you can install and run the same hook wrapper locally
with:

```bash
python -m pip install pre-commit
pre-commit install
pre-commit run --all-files
```

## Bundle integrity

`app_bundle/` is the canonical bundle source in the repo. Keep it synchronized with the packaged fallback via:

```bash
python3 scripts/sync_app_bundle.py --check
```

`app_bundle/codex/config.toml` and `app_bundle/settings/codex.json` are shipped
bundle artifacts. For the `dt_builder_research` app-server path, the
authoritative runtime config is the minimal generated isolated `CODEX_HOME`
written by `src/dt_builder_research/app_server.py`.

## License status

Repository license selection is currently **deferred pending owner decision**. Do not add or claim a public license in follow-up changes unless that decision is made explicitly.

## Containerization status

Container/Docker support is currently **deferred**. The canonical development path is the local Python workflow described above. Add a `Dockerfile` only when there is a concrete contributor or CI need.
