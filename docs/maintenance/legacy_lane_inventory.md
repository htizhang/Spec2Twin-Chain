# Legacy Lane Inventory

Phase 4 Wave 7 refresh of the remaining legacy structured Stage-1 and
`compatibility_lane` surfaces. This inventory now tracks the **still-live**
retirement surface after the optimize/benchmark direct callers were migrated to
the new skeleton-contract rehydration helper.

## Canonical migration boundaries

| Surface | File:line | Kind | Status |
| --- | --- | --- | --- |
| `run_stage1_package_pipeline` | `src/dt_builder_backend/packages/pipeline.py:317` | canonical Stage-1 migration facade | Stable canonical boundary for callers that still begin from bundle inputs. |
| `run_request_native_stage1_pipeline` | `src/dt_builder_backend/packages/pipeline.py:136` | canonical request-native authoring path | Retained as the underlying Stage-1 path for request-native intake. |
| `authored_package_from_skeleton_contract` | `src/dt_builder_backend/packages/compiler.py:843` | canonical authored-package rehydration from an existing skeleton contract | New in Wave 7; use this instead of direct calls to the deprecated skeleton-payload helper. |

## Remaining direct legacy helper callers

| Surface | File:line | Caller kind | Retirement status |
| --- | --- | --- | --- |
| `run_structured_stage1_pipeline` | `paper_experiments/scripts/run_part1_calibration.py:225` | paper experiment wrapper still calling the deprecated structured Stage-1 helper directly | Deferred in Wave 7 because the caller sits outside the approved write scope for this lane. |

## Legacy helper definitions still retained

| Surface | File:line | Kind | Retirement status |
| --- | --- | --- | --- |
| `run_structured_stage1_pipeline` | `src/dt_builder_backend/packages/pipeline.py:278` | legacy structured Stage-1 pipeline helper | Still retained until the out-of-scope paper wrapper is migrated. |
| `authored_package_from_stage1` | `src/dt_builder_backend/packages/compiler.py:395` | structured compatibility package author | Still retained for the structured helper family above. |
| `authored_package_from_skeleton_payload` | `src/dt_builder_backend/packages/compiler.py:584` | deprecated compatibility-lane skeleton author | Still retained as an internal fallback for older compatibility payloads while callers migrate to `authored_package_from_skeleton_contract`. |

## Active `compatibility_lane` branch points still blocking full deletion

| File:line | Branch kind | Retirement status |
| --- | --- | --- |
| `src/dt_builder_backend/packages/compiler.py:1280` | compiled-package compatibility metadata propagation | Still live; full retirement requires deleting `compatibility_lane` from compiled-package flow. |
| `src/dt_builder_backend/packages/evaluation.py:647` | compatibility-lane evaluation shaping | Still live. |
| `src/dt_builder_backend/packages/evaluation.py:710` | compatibility-lane evaluation shaping | Still live. |
| `src/dt_builder_backend/packages/evaluation.py:994` | non-compatibility branch guard | Still live. |
| `src/dt_builder_backend/packages/scoring.py:577` | compatibility metadata read in scoring | Still live. |
| `src/dt_builder_backend/packages/scoring.py:835` | non-compatibility branch guard | Still live. |
| `src/dt_builder_backend/packages/redesign.py:270` | compatibility metadata read in redesign | Still live. |
| `src/dt_builder_backend/packages/redesign.py:385` | compatibility metadata read in redesign | Still live. |
| `src/dt_builder_backend/packages/authoring_contracts.py:481` | compatibility-lane tolerance for parameter-surface normalization | Still live and covered by BlockSim parameter-surface tests. |
| `src/dt_builder_backend/packages/authoring_contracts.py:823` | compatibility-lane allowance during scaffold merge | Still live. |
| `src/dt_builder_backend/packages/authoring_contracts.py:901` | compatibility-lane allowance for discrete choice merge | Still live. |
| `src/dt_builder_backend/packages/components.py:1300` | compatibility metadata read during custom-component synthesis | Still live. |
| `src/dt_builder_research/pipeline_compile.py:241` | request-native path explicitly marks `compatibility_lane=False` | Canonical non-legacy boundary retained as a comparison point while deletion is incomplete. |
