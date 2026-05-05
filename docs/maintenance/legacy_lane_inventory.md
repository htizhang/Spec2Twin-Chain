# Legacy Lane Inventory

2026-05-05 Ralph Phase 0 refresh of the remaining legacy structured Stage-1 and
`compatibility_lane` surfaces. This inventory tracks **source-authority** matches
from the approved clean runtime-simplification plan and distinguishes active
retirement debt from canonical non-legacy markers.

This is retirement bookkeeping for compatibility surfaces, not runtime architecture
guidance. Use code/tests for behavioral authority and `architecture.md` for the
maintained implementation commentary/crosswalk.

Refresh evidence:
- Direct structured-helper scan:
  `rg -n "run_structured_stage1_pipeline\\(" src tests paper_experiments/scripts docs/maintenance --glob '!**/__pycache__/**' --glob '!build/**' --glob '!dist/**'`
- Broad compatibility scan:
  `rg -n "compatibility_lane" src/dt_builder_backend src/dt_builder_research tests docs/maintenance/legacy_lane_inventory.md`
- Phase 0 baseline: `scripts/sync_app_bundle.py --check` passed with missing/extra/different = 0; `tests/test_runtime_fidelity_regression.py` passed 9 tests; `METHODOLOGY.md` hash remained `7bdd3616147ded1974011a4563bb5b5e09d05cb344e6546cb47dcfa82d1059ac`.

## Canonical migration boundaries

| Surface | File:line | Kind | Status |
| --- | --- | --- | --- |
| `run_stage1_package_pipeline` | `src/dt_builder_backend/packages/pipeline.py:443` | canonical Stage-1 migration facade | Stable canonical boundary for callers that still begin from bundle inputs. |
| `run_request_native_stage1_pipeline` | `src/dt_builder_backend/packages/pipeline.py:252` | canonical request-native authoring path | Retained as the underlying Stage-1 path for request-native intake. |
| `run_stage1_package_pipeline` | `paper_experiments/scripts/run_part1_calibration.py:919` | Part 1 paper wrapper request-native Stage-1 entry | Passed as the Stage-1 runner to the shared request-native methodology shell; still avoids `InputBundle` and the direct structured helper. |
| `authored_package_from_skeleton_contract` | `src/dt_builder_backend/packages/compiler.py:843` | canonical authored-package rehydration from an existing skeleton contract | Use this instead of direct calls to the deprecated skeleton-payload helper. |

## Remaining direct legacy helper callers

| Surface | File:line | Caller kind | Retirement status |
| --- | --- | --- | --- |
| _None_ | _n/a_ | No direct in-repo caller of `run_structured_stage1_pipeline` remains outside the compatibility facade/tests. | Direct Part 1 paper wrapper usage remains retired; deletion is still blocked by retained helper definitions, downstream-compatibility uncertainty, and compatibility branches below. |

## Legacy helper definitions still retained

| Surface | File:line | Kind | Retirement status |
| --- | --- | --- | --- |
| `run_structured_stage1_pipeline` | `src/dt_builder_backend/packages/pipeline.py:404` | legacy structured Stage-1 pipeline helper | Still retained for explicit compatibility tests and any downstream bundle callers until the Stage-1 safety-gate risk is closed or a quarantined fallback replaces it. |
| `authored_package_from_stage1` | `src/dt_builder_backend/packages/compiler.py:395` | structured compatibility package author | Still retained for the structured helper family above. |
| `authored_package_from_skeleton_payload` | `src/dt_builder_backend/packages/compiler.py:584` | deprecated compatibility-lane skeleton author | Still retained as an internal fallback for older compatibility payloads while callers migrate to `authored_package_from_skeleton_contract`. |

## Active `compatibility_lane` branch points still blocking full deletion

These CL rows are read-side decision points from the package/research compatibility path. They are the Phase 3B branch-removal map; writer/stamping sites are listed separately below.

| ID | File:line | Branch kind | Retirement status |
| --- | --- | --- | --- |
| CL-01 | `src/dt_builder_backend/packages/compiler.py:1280` | compiled-package compatibility metadata propagation | Still live; full retirement requires deleting `compatibility_lane` from compiled-package flow after artifact parity. |
| CL-02 | `src/dt_builder_backend/packages/evaluation.py:647` | compatibility-lane evaluation shaping | Still live; quarantine/measure before removal. |
| CL-03 | `src/dt_builder_backend/packages/evaluation.py:710` | compatibility-lane evaluation shaping | Still live; quarantine/measure before removal. |
| CL-04 | `src/dt_builder_backend/packages/evaluation.py:994` | non-compatibility branch guard | Still live; retain until source branches are retired or marker semantics are replaced. |
| CL-05 | `src/dt_builder_backend/packages/scoring.py:577` | compatibility metadata read in scoring | Still live; quarantine/measure before removal. |
| CL-06 | `src/dt_builder_backend/packages/scoring.py:856` | non-compatibility branch guard | Still live; retain until canonical request-native scoring markers are proven unaffected. |
| CL-07 | `src/dt_builder_backend/packages/redesign.py:270` | compatibility metadata read in redesign | Still live; keep until redesign tests cover removal. |
| CL-08 | `src/dt_builder_backend/packages/redesign.py:385` | compatibility metadata read in redesign | Still live; keep until redesign tests cover removal. |
| CL-09 | `src/dt_builder_backend/packages/authoring_contracts.py:481` | compatibility-lane tolerance for parameter-surface normalization | Still live and covered by BlockSim parameter-surface tests. |
| CL-10 | `src/dt_builder_backend/packages/authoring_contracts.py:823` | compatibility-lane allowance during scaffold merge | Still live; quarantine/measure before removal. |
| CL-11 | `src/dt_builder_backend/packages/authoring_contracts.py:901` | compatibility-lane allowance for discrete choice merge | Still live; quarantine/measure before removal. |
| CL-12 | `src/dt_builder_backend/packages/components.py:1300` | compatibility metadata read during custom-component synthesis | Still live; keep until component synthesis tests cover removal. |
| CL-13 | `src/dt_builder_research/pipeline_compile.py:241` | request-native path explicitly marks `compatibility_lane=False` | Canonical non-legacy boundary retained as a comparison point while deletion is incomplete. |

## Compatibility writer/stamping surfaces tied to retained helpers

These are not separate Phase 3B branch-removal rows; they are write-side metadata emitters owned by Track 3A helper/facade retirement. Do not delete them independently from the helper family.

| File:line | Writer family | Status |
| --- | --- | --- |
| `src/dt_builder_backend/packages/compiler.py:448` | structured-compat request envelope metadata | Retained with `authored_package_from_stage1`. |
| `src/dt_builder_backend/packages/compiler.py:470` | structured-compat evidence metadata | Retained with `authored_package_from_stage1`. |
| `src/dt_builder_backend/packages/compiler.py:508` | structured-compat problem formulation metadata | Retained with `authored_package_from_stage1`. |
| `src/dt_builder_backend/packages/compiler.py:512` | structured-compat evaluation contract flag | Retained with `authored_package_from_stage1`. |
| `src/dt_builder_backend/packages/compiler.py:519` | structured-compat scoring spec metadata | Retained with `authored_package_from_stage1`. |
| `src/dt_builder_backend/packages/compiler.py:534` | structured-compat skeleton package metadata | Retained with `authored_package_from_stage1`. |
| `src/dt_builder_backend/packages/compiler.py:616` | optimize-compat request envelope metadata | Retained with `authored_package_from_skeleton_payload`. |
| `src/dt_builder_backend/packages/compiler.py:627` | optimize-compat evidence metadata | Retained with `authored_package_from_skeleton_payload`. |
| `src/dt_builder_backend/packages/compiler.py:654` | optimize-compat design brief metadata | Retained with `authored_package_from_skeleton_payload`. |
| `src/dt_builder_backend/packages/compiler.py:658` | optimize-compat problem formulation metadata | Retained with `authored_package_from_skeleton_payload`. |
| `src/dt_builder_backend/packages/compiler.py:662` | optimize-compat evaluation contract flag | Retained with `authored_package_from_skeleton_payload`. |
| `src/dt_builder_backend/packages/compiler.py:669` | optimize-compat scoring spec metadata | Retained with `authored_package_from_skeleton_payload`. |
| `src/dt_builder_backend/packages/compiler.py:684` | optimize-compat skeleton package metadata | Retained with `authored_package_from_skeleton_payload`. |


## Related compatibility parameter and pass-through sites

These rows classify support signatures, pass-through calls, and multiline metadata sites found by the broad source scan. They are tracked with the CL rows above and are not independent deletion targets.

| File:line | Support site | Classification |
| --- | --- | --- |
| `src/dt_builder_backend/packages/compiler.py:513` | structured-compat evaluation contract metadata continuation | Writer/stamping support for Track 3A helper/facade retirement. |
| `src/dt_builder_backend/packages/compiler.py:663` | optimize-compat evaluation contract metadata continuation | Writer/stamping support for Track 3A helper/facade retirement. |
| `src/dt_builder_backend/packages/compiler.py:1284` | compiled-package evaluation contract pass-through | Tracked with CL-01. |
| `src/dt_builder_backend/packages/scoring.py:579` | request-native scoring guard expression | Tracked with CL-05/CL-06. |
| `src/dt_builder_backend/packages/evaluation.py:606` | evaluation helper compatibility parameter | Tracked with CL-02/CL-03/CL-04. |
| `src/dt_builder_backend/packages/evaluation.py:679` | baseline/target compatibility block | Tracked with CL-02/CL-03. |
| `src/dt_builder_backend/packages/evaluation.py:809` | evaluation contract factory compatibility parameter | Tracked with CL-02/CL-03/CL-04. |
| `src/dt_builder_backend/packages/evaluation.py:945` | evaluation helper compatibility pass-through | Tracked with CL-02/CL-03/CL-04. |
| `src/dt_builder_backend/packages/evaluation.py:1237` | compile helper compatibility parameter | Tracked with CL-02/CL-03/CL-04. |
| `src/dt_builder_backend/packages/evaluation.py:1262` | compile helper compatibility pass-through | Tracked with CL-02/CL-03/CL-04. |
| `src/dt_builder_backend/packages/authoring_contracts.py:468` | parameter-surface compatibility parameter | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:487` | parameter-surface compatibility tolerance | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:496` | parameter-surface compatibility tolerance | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:509` | parameter-surface compatibility tolerance | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:516` | parameter-surface compatibility tolerance | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:523` | parameter-surface compatibility tolerance | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:624` | resolution helper compatibility parameter | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:629` | resolution helper compatibility pass-through | Tracked with CL-09. |
| `src/dt_builder_backend/packages/authoring_contracts.py:791` | scaffold merge compatibility parameter | Tracked with CL-10. |
| `src/dt_builder_backend/packages/authoring_contracts.py:815` | scaffold merge compatibility pass-through | Tracked with CL-10. |
| `src/dt_builder_backend/packages/authoring_contracts.py:839` | discrete-choice merge compatibility parameter | Tracked with CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:847` | discrete-choice merge compatibility pass-through | Tracked with CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:891` | discrete-choice merge compatibility pass-through | Tracked with CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1125` | authoring-contract compile compatibility parameter | Tracked with CL-09/CL-10/CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1156` | authoring-contract compile compatibility pass-through | Tracked with CL-09/CL-10/CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1161` | authoring-contract compile compatibility pass-through | Tracked with CL-09/CL-10/CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1294` | design-spec bridge compatibility parameter | Tracked with CL-09/CL-10/CL-11. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1321` | design-spec bridge compatibility pass-through | Tracked with CL-09/CL-10/CL-11. |
| `src/dt_builder_backend/packages/components.py:1315` | component synthesis compatibility pass-through | Tracked with CL-12. |

## Other source-authority markers classified during Phase 0

These matches are represented so the broad scan has no unclassified source-authority rows. They are not current deletion targets unless a later phase widens scope with replacement tests.

| File:line | Marker kind | Classification |
| --- | --- | --- |
| `src/dt_builder_backend/builder/stage1/compiler/skeleton_compiler.py:39` | Stage-1 reference compiler authoring-contract tolerance | Compatibility marker retained; not a direct structured-helper caller. |
| `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py:82` | Stage-1 graph design-spec bridge tolerance | Compatibility marker retained; not a direct structured-helper caller. |
| `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py:149` | Stage-1 graph authoring-contract tolerance | Compatibility marker retained; not a direct structured-helper caller. |
| `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py:211` | Stage-1 graph design-spec bridge tolerance | Compatibility marker retained; not a direct structured-helper caller. |
| `src/dt_builder_backend/builder/stage0/intake.py:1355` | request-native parameter-surface compile marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/builder/stage0/intake.py:1734` | request-native evaluation-contract compile marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/compiler.py:867` | defensive warning if compatibility metadata leaks into canonical contract rehydration | Guard retained. |
| `src/dt_builder_backend/packages/compiler.py:929` | canonical request-native evaluation contract marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/compiler.py:988` | canonical request-native parameter-surface marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/compiler.py:1110` | canonical request-native compile marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/compiler.py:1164` | canonical request-native metadata marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/compiler.py:1375` | compatibility metadata propagation into compiled report | Tracked with CL-01. |
| `src/dt_builder_backend/packages/compiler.py:1469` | compatibility metadata propagation into runtime capability report | Tracked with CL-01. |
| `src/dt_builder_backend/packages/compiler.py:1542` | compatibility metadata propagation into component validation report | Tracked with CL-01. |
| `src/dt_builder_backend/packages/compiler.py:1887` | compatibility metadata read for package revision contract | Tracked with CL-01. |
| `src/dt_builder_backend/packages/redesign.py:950` | request-native redesign metadata marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/novel_skeleton_pilot.py:203` | novel-skeleton pilot canonical marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/novel_skeleton_pilot.py:351` | novel-skeleton pilot authoring-contract marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/skeleton_decision_pilot.py:145` | decision-pilot canonical marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/skeleton_decision_pilot.py:276` | decision-pilot authoring-contract marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/quality_benchmarks.py:369` | Tier-6 benchmark evaluation contract marker | Canonical non-legacy `compatibility_lane=False`. |
