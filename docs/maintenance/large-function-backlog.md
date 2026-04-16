# Large Function Backlog

This file tracks confirmed large-function follow-up work that is intentionally
**deferred** from the packaged-installability remediation wave.

## Why deferred

The current priority is restoring packaged-installability truth, install-aware
path resolution, and deterministic reproducibility. These functions are real
maintainability risks, but they are not all direct blockers for packaged-wheel
support.

## Deferred targets

1. `src/dt_builder_backend/catalog/spec/kpi_calculators.py::_register_all_kpis`
   - very large KPI registration bootstrap
   - defer because it is high-churn but low immediate leverage for packaged install support
2. `src/dt_builder_research/pipeline.py::_build_candidate_v2`
   - defer until installability changes stabilize
3. `src/dt_builder_research/pipeline.py::run_build`
   - revisit after packaged/install-aware path work lands
4. `src/dt_builder_backend/catalog/reference_skills.py::_build_registry`
   - revisit after packaged asset-loading changes settle
5. `src/dt_builder_backend/app/commands/optimize.py::run`
   - separate CLI orchestration cleanup follow-up

## Follow-up rule

Any refactor in this backlog should be handled in a separate, regression-locked
slice unless a narrowly scoped extraction is required to unblock the current
installability work.
