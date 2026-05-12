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
| `run_stage1_package_pipeline` | `src/dt_builder_backend/packages/pipeline.py:480` | canonical Stage-1 migration facade | Stable canonical boundary for callers that still begin from bundle inputs. |
| `run_request_native_stage1_pipeline` | `src/dt_builder_backend/packages/pipeline.py:286` | canonical request-native authoring path | Retained as the underlying Stage-1 path for request-native intake. |
| `run_stage1_package_pipeline` | `paper_experiments/scripts/run_part1_calibration.py:919` | Part 1 paper wrapper request-native Stage-1 entry | Passed as the Stage-1 runner to the shared request-native methodology shell; still avoids `InputBundle` and the direct structured helper. |
| `authored_package_from_skeleton_contract` | `src/dt_builder_backend/packages/compiler.py:843` | canonical authored-package rehydration from an existing skeleton contract | Use this instead of direct calls to the deprecated skeleton-payload helper. |

## Remaining direct legacy helper callers

| Surface | File:line | Caller kind | Retirement status |
| --- | --- | --- | --- |
| _None_ | _n/a_ | No direct in-repo caller of `run_structured_stage1_pipeline` remains outside the compatibility facade/tests. | Direct Part 1 paper wrapper usage remains retired; deletion is still blocked by retained helper definitions, downstream-compatibility uncertainty, and compatibility branches below. |

## Legacy helper definitions still retained

| Surface | File:line | Kind | Retirement status |
| --- | --- | --- | --- |
| `run_structured_stage1_pipeline` | `src/dt_builder_backend/packages/pipeline.py:441` | legacy structured Stage-1 pipeline helper | Still retained for explicit compatibility tests and any downstream bundle callers until the Stage-1 safety-gate risk is closed or a quarantined fallback replaces it. |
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
| CL-13 | `src/dt_builder_research/pipeline_compile.py:284` | request-native path explicitly marks `compatibility_lane=False` | Canonical non-legacy boundary retained as a comparison point while deletion is incomplete. |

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
| `src/dt_builder_backend/packages/compiler.py:1377` | compatibility metadata propagation into compiled report | Tracked with CL-01. |
| `src/dt_builder_backend/packages/compiler.py:1471` | compatibility metadata propagation into runtime capability report | Tracked with CL-01. |
| `src/dt_builder_backend/packages/compiler.py:1544` | compatibility metadata propagation into component validation report | Tracked with CL-01. |
| `src/dt_builder_backend/packages/compiler.py:1889` | compatibility metadata read for package revision contract | Tracked with CL-01. |
| `src/dt_builder_backend/packages/redesign.py:954` | request-native redesign metadata marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/novel_skeleton_pilot.py:203` | novel-skeleton pilot canonical marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/novel_skeleton_pilot.py:351` | novel-skeleton pilot authoring-contract marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/skeleton_decision_pilot.py:145` | decision-pilot canonical marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/skeleton_decision_pilot.py:276` | decision-pilot authoring-contract marker | Canonical non-legacy `compatibility_lane=False`. |
| `src/dt_builder_backend/packages/quality_benchmarks.py:369` | Tier-6 benchmark evaluation contract marker | Canonical non-legacy `compatibility_lane=False`. |

## 2026-05-08 line-anchor refresh

Current anchors after objective-aware parameter-surface discovery inserted compiler/runtime code. This section is a line-anchor parity supplement only; it does not change legacy-lane disposition.

| Anchor | Classification |
|---|---|
| `src/dt_builder_backend/builder/stage0/intake.py:1474` | Canonical non-legacy marker. |
| `src/dt_builder_backend/builder/stage0/intake.py:1871` | Canonical non-legacy marker. |
| `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py:82` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py:149` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/builder/stage1/agents/skeleton_designer/node.py:211` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/builder/stage1/compiler/skeleton_compiler.py:39` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:468` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:481` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:487` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:496` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:509` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:516` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:523` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:624` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:629` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:791` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:815` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:823` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:839` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:847` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:891` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:901` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1125` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1156` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1161` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1294` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/authoring_contracts.py:1321` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:489` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:511` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:549` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:553` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:554` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:560` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:575` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:657` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:668` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:695` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:699` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:703` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:704` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:710` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:725` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:908` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/compiler.py:970` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/compiler.py:1029` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/compiler.py:1151` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/compiler.py:1205` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/compiler.py:1321` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/compiler.py:1325` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:1423` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:1518` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:1600` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/compiler.py:1950` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/components.py:1300` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/components.py:1315` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:606` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:647` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:679` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:710` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:809` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/evaluation.py:945` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:994` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:1237` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/evaluation.py:1262` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/novel_skeleton_pilot.py:203` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/novel_skeleton_pilot.py:351` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/quality_benchmarks.py:369` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/redesign.py:270` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/redesign.py:385` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/redesign.py:954` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/scoring.py:577` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/scoring.py:579` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/scoring.py:856` | Compatibility/legacy read or write site tracked for retirement. |
| `src/dt_builder_backend/packages/skeleton_decision_pilot.py:145` | Canonical non-legacy marker. |
| `src/dt_builder_backend/packages/skeleton_decision_pilot.py:276` | Canonical non-legacy marker. |
| `src/dt_builder_research/pipeline_compile.py:284` | Canonical non-legacy marker. |


## 2026-05-08 source-authority anchor refresh

| Anchor | Classification |
|---|---|
| `src/dt_builder_backend/packages/compiler.py:884` | Source-authority helper anchor after line drift. |
| `src/dt_builder_backend/packages/compiler.py:436` | Source-authority helper anchor after line drift. |
| `src/dt_builder_backend/packages/compiler.py:625` | Source-authority helper anchor after line drift. |

## 2026-05-08 pipeline anchor refresh

| Anchor | Classification |
|---|---|
| `src/dt_builder_backend/packages/pipeline.py:286` | Request-native Stage-1 entry anchor after discovery metadata threading. |
| `src/dt_builder_backend/packages/pipeline.py:480` | Structured Stage-1 compatibility entry anchor after discovery metadata threading. |
| `src/dt_builder_backend/packages/pipeline.py:441` | Package Stage-1 compatibility entry anchor after discovery metadata threading. |

## 2026-05-08 compiler/intake anchor refresh after discovery sanitization

| Anchor | Classification |
|---|---|
| `src/dt_builder_backend/packages/compiler.py:492` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:514` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:552` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:556` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:557` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:563` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:578` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:660` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:671` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:698` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:702` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:706` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:707` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:713` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:728` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:911` | Canonical non-legacy marker after line drift. |
| `src/dt_builder_backend/packages/compiler.py:973` | Canonical non-legacy marker after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1032` | Canonical non-legacy marker after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1154` | Canonical non-legacy marker after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1208` | Canonical non-legacy marker after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1324` | Compatibility source-authority marker after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1328` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1426` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1521` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1596` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:1946` | Canonical non-legacy marker after line drift. |
| `src/dt_builder_backend/builder/stage0/intake.py:1480` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/builder/stage0/intake.py:1877` | Compatibility/legacy read or write site tracked after line drift. |
| `src/dt_builder_backend/packages/compiler.py:887` | Source-authority helper anchor after line drift. |
| `src/dt_builder_backend/packages/compiler.py:439` | Source-authority helper anchor after line drift. |
| `src/dt_builder_backend/packages/compiler.py:628` | Source-authority helper anchor after line drift. |

## 2026-05-08 runtime-requirement filter anchor refresh

| Anchor | Classification |
|---|---|
| `src/dt_builder_backend/packages/pipeline.py:303` | Request-native Stage-1 entry anchor after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/pipeline.py:497` | Structured Stage-1 compatibility entry anchor after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/pipeline.py:458` | Package Stage-1 compatibility entry anchor after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:533` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:571` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:576` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:582` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:597` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:679` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:690` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:717` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:721` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:726` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:732` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:747` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:930` | Canonical non-legacy marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:992` | Canonical non-legacy marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1051` | Canonical non-legacy marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1173` | Canonical non-legacy marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1227` | Canonical non-legacy marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1343` | Compatibility source-authority marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1347` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1445` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1540` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1615` | Compatibility/legacy read or write site tracked after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:1965` | Canonical non-legacy marker after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:906` | Source-authority helper anchor after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:458` | Source-authority helper anchor after runtime-requirement filtering. |
| `src/dt_builder_backend/packages/compiler.py:647` | Source-authority helper anchor after runtime-requirement filtering. |

## 2026-05-08 post-deslop shared-filter anchor refresh

| Anchor | Classification |
|---|---|
| `src/dt_builder_backend/packages/pipeline.py:286` | Request-native Stage-1 entry anchor after shared runtime-requirement filter extraction. |
| `src/dt_builder_backend/packages/pipeline.py:480` | Structured Stage-1 compatibility entry anchor after shared runtime-requirement filter extraction. |
| `src/dt_builder_backend/packages/pipeline.py:441` | Package Stage-1 compatibility entry anchor after shared runtime-requirement filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:491` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:551` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:555` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:562` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:577` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:659` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:670` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:697` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:701` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:705` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:712` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:727` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:910` | Canonical non-legacy marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:972` | Canonical non-legacy marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1031` | Canonical non-legacy marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1153` | Canonical non-legacy marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1207` | Canonical non-legacy marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1323` | Compatibility source-authority marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1327` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1425` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1520` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1595` | Compatibility/legacy read or write site tracked after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:1945` | Canonical non-legacy marker after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:886` | Source-authority helper anchor after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:438` | Source-authority helper anchor after shared-filter extraction. |
| `src/dt_builder_backend/packages/compiler.py:627` | Source-authority helper anchor after shared-filter extraction. |

## 2026-05-08 parameter-surface discovery anchor refresh

Parameter-surface discovery compiler insertions shifted compiler.py line anchors only;
this section records the current anchors without changing the retirement scope.

| Anchor | Note |
| --- | --- |
| `src/dt_builder_backend/packages/compiler.py:536` | `authored_package_from_stage1` compatibility helper anchor after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:589` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:611` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:649` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:653` | Compatibility helper call-site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:675` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:725` | `authored_package_from_skeleton_payload` compatibility helper anchor after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:757` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:768` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:795` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:799` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:803` | Compatibility helper call-site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:804` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:810` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:825` | Compatibility metadata write site after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:984` | `authored_package_from_skeleton_contract` compatibility helper anchor after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1008` | Compatibility metadata branch after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1070` | Request-native canonical lane marker after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1129` | Request-native canonical lane marker after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1251` | Request-native canonical lane marker after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1305` | Request-native canonical lane marker after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1421` | Compile-time compatibility branch after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1527` | Compile-report compatibility field after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1622` | Runtime-requirements compatibility field after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:1697` | Compiled-metadata compatibility field after discovery insertion. |
| `src/dt_builder_backend/packages/compiler.py:2047` | Score-report compatibility branch after discovery insertion. |

## 2026-05-09 diagnostic-key unification anchor refresh

Shared discovery diagnostic-key filtering removed the compiler-local key set and
shifted compiler.py anchors only; this section records the current anchors
without changing the compatibility-lane retirement scope.

| Anchor | Note |
| --- | --- |
| `src/dt_builder_backend/packages/compiler.py:583` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:605` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:643` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:648` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:751` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:762` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:789` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:793` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:797` | Compatibility helper call-site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:798` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:819` | Compatibility metadata write site after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:978` | `authored_package_from_skeleton_contract` compatibility helper anchor after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1002` | Compatibility metadata branch after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1064` | Request-native canonical lane marker after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1123` | Request-native canonical lane marker after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1245` | Request-native canonical lane marker after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1299` | Request-native canonical lane marker after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1415` | Compile-time compatibility branch after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1419` | Compile-time compatibility branch after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1616` | Compile-report compatibility field after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:1691` | Compiled-metadata compatibility field after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:2041` | Score-report compatibility branch after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:530` | `authored_package_from_stage1` compatibility helper anchor after diagnostic-key unification. |
| `src/dt_builder_backend/packages/compiler.py:719` | `authored_package_from_skeleton_payload` compatibility helper anchor after diagnostic-key unification. |

## 2026-05-09 prompt-safe discovery anchor refresh

Prompt-safe discovery report filtering shifted Stage-0 intake anchors only; this
section records the current anchors without changing compatibility-lane scope.

| Anchor | Note |
| --- | --- |
| `src/dt_builder_backend/builder/stage0/intake.py:1492` | Compatibility/legacy marker after prompt-safe discovery filtering. |
| `src/dt_builder_backend/builder/stage0/intake.py:1889` | Compatibility/legacy marker after prompt-safe discovery filtering. |

## 2026-05-09 Black-format anchor refresh

Black formatting shifted `compiler.py` anchors without changing behavior. These
entries preserve inventory-test traceability for current source locations.

| Anchor | Note |
| --- | --- |
| `src/dt_builder_backend/packages/compiler.py:606` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:644` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:655` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:752` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:763` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:790` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:794` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:805` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:820` | Compatibility-lane metadata write site. |
| `src/dt_builder_backend/packages/compiler.py:979` | Compatibility-lane structured-package helper anchor. |
| `src/dt_builder_backend/packages/compiler.py:1003` | Compatibility-lane read/decision site. |
| `src/dt_builder_backend/packages/compiler.py:1065` | Request-native compatibility-lane false marker. |
| `src/dt_builder_backend/packages/compiler.py:1124` | Request-native compatibility-lane false marker. |
| `src/dt_builder_backend/packages/compiler.py:1246` | Request-native compatibility-lane false marker. |
| `src/dt_builder_backend/packages/compiler.py:1300` | Request-native compatibility-lane false marker. |
| `src/dt_builder_backend/packages/compiler.py:1416` | Compile-time compatibility-lane decision site. |
| `src/dt_builder_backend/packages/compiler.py:1420` | Compile-time compatibility-lane propagation site. |
| `src/dt_builder_backend/packages/compiler.py:1522` | Compile-report compatibility-lane metadata site. |
| `src/dt_builder_backend/packages/compiler.py:1617` | Compile-report compatibility-lane metadata site. |
| `src/dt_builder_backend/packages/compiler.py:1692` | Compiled-package compatibility-lane metadata site. |
| `src/dt_builder_backend/packages/compiler.py:2042` | Redesign compatibility-lane propagation site. |
| `src/dt_builder_backend/packages/compiler.py:531` | Stage-1 authored-package helper anchor after Black formatting. |
| `src/dt_builder_backend/packages/compiler.py:720` | Skeleton-payload authored-package helper anchor after Black formatting. |
