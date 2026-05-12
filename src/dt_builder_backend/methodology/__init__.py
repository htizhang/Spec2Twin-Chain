"""Backend-owned Algorithm-2 methodology runtime package."""

from .artifacts import (
    best_iteration,
    frontier_or_best,
    jsonable,
    runtime_result_payload,
    write_json,
    write_stage2_outputs,
)
from .audit import (
    methodology_runtime_semantics_markdown,
    write_iteration_progress_csv,
)
from .bounds import (
    numeric_bound_pair,
    numeric_parameter_bounds_from_requirements,
)
from .experiment_harness import (
    MethodologyExperimentHarness,
    MethodologyExperimentHooks,
    MethodologyHarnessInputs,
)
from .feedback import (
    MetricFeedback,
    MetricResidual,
    build_metric_residual_feedback,
)
from .replay import (
    ReplayWorker,
    create_replay_worker_runtime,
)
from .request_context import build_methodology_request_text

from .archive import (
    ArchiveBucket,
    ArchiveMember,
    ArchiveState,
    archive_bucket_key,
    archive_member_utility,
    build_archive_members,
    exemplar_payload,
    extract_stage2_frontier,
    local_frontier_payload,
    merge_archive_state,
    new_archive_state,
    objective_signature_from_payload,
    rank_bucket_members,
)
from .context import (
    build_methodology_prompt_history,
    build_methodology_feedback_context_with_archive,
)
from .invariants import (
    ProgressSignal,
    iteration_advanced,
    validate_methodology_progress,
)
from .parameter_surface import (
    ObjectiveParameterSurfaceRequest,
    ParameterSurfaceCandidate,
    ParameterSurfaceDiscoveryReport,
    discover_parameter_surface,
    normalize_discovery_mode,
    sanitize_parameter_surface_discovery_report,
    stable_discovery_hash,
)
from .runtime import (
    MethodologyIterationRecord,
    MethodologyRuntimeConfig,
    MethodologyRuntimeInputs,
    MethodologyRuntimeResult,
    MethodologyStage2Result,
    ProposalCandidate,
    ProposalRequest,
    ProposalResult,
    Stage2Request,
    run_methodology_runtime,
)

__all__ = [
    "write_stage2_outputs",
    "write_iteration_progress_csv",
    "write_json",
    "jsonable",
    "methodology_runtime_semantics_markdown",
    "runtime_result_payload",
    "numeric_bound_pair",
    "numeric_parameter_bounds_from_requirements",
    "frontier_or_best",
    "create_replay_worker_runtime",
    "build_metric_residual_feedback",
    "build_methodology_request_text",
    "best_iteration",
    "ReplayWorker",
    "MethodologyHarnessInputs",
    "MethodologyExperimentHooks",
    "MethodologyExperimentHarness",
    "MetricResidual",
    "MetricFeedback",
    "ArchiveBucket",
    "ArchiveMember",
    "ArchiveState",
    "MethodologyIterationRecord",
    "MethodologyRuntimeConfig",
    "MethodologyRuntimeInputs",
    "MethodologyRuntimeResult",
    "MethodologyStage2Result",
    "ObjectiveParameterSurfaceRequest",
    "ParameterSurfaceCandidate",
    "ParameterSurfaceDiscoveryReport",
    "ProgressSignal",
    "ProposalCandidate",
    "ProposalRequest",
    "ProposalResult",
    "Stage2Request",
    "archive_bucket_key",
    "archive_member_utility",
    "build_archive_members",
    "build_methodology_prompt_history",
    "build_methodology_feedback_context_with_archive",
    "discover_parameter_surface",
    "exemplar_payload",
    "extract_stage2_frontier",
    "iteration_advanced",
    "local_frontier_payload",
    "merge_archive_state",
    "new_archive_state",
    "normalize_discovery_mode",
    "objective_signature_from_payload",
    "rank_bucket_members",
    "run_methodology_runtime",
    "sanitize_parameter_surface_discovery_report",
    "stable_discovery_hash",
    "validate_methodology_progress",
]
