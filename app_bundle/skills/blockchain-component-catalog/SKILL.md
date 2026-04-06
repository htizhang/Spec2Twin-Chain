---
name: blockchain-component-catalog
description: Reference skill for DT engine blockchain component taxonomy, manifests, runtime ownership, and synthesis-safe component planning.
---

# Blockchain Component Catalog

Use this skill when synthesizing or reviewing blockchain runtime components for the DT engine.

Reference only:
- canonical component manifests live in `src/dt_builder_backend/blockchain_components/definitions/catalog/`
- canonical contracts and specs live in `src/dt_builder_backend/blockchain_components/definitions/`
- canonical runtime handlers live in `src/dt_builder_backend/blockchain_components/runtime/`

When proposing new components:
1. align with the existing component taxonomy
2. name the component and runtime prefix consistently
3. state which runtime keys are read and written
4. list expected telemetry and invariants
5. never treat this skill as the source of truth over engine code
