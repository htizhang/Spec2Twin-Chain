"""Backend-owned Algorithm-2 methodology runtime package."""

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
    build_redesign_context_with_archive,
)
from .invariants import (
    ProgressSignal,
    iteration_advanced,
    validate_methodology_progress,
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
    "ArchiveBucket",
    "ArchiveMember",
    "ArchiveState",
    "MethodologyIterationRecord",
    "MethodologyRuntimeConfig",
    "MethodologyRuntimeInputs",
    "MethodologyRuntimeResult",
    "MethodologyStage2Result",
    "ProgressSignal",
    "ProposalCandidate",
    "ProposalRequest",
    "ProposalResult",
    "Stage2Request",
    "archive_bucket_key",
    "archive_member_utility",
    "build_archive_members",
    "build_methodology_prompt_history",
    "build_redesign_context_with_archive",
    "exemplar_payload",
    "extract_stage2_frontier",
    "iteration_advanced",
    "local_frontier_payload",
    "merge_archive_state",
    "new_archive_state",
    "objective_signature_from_payload",
    "rank_bucket_members",
    "run_methodology_runtime",
    "validate_methodology_progress",
]
