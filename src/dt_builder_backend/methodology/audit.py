"""Generic audit writers for methodology runtime runs."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Mapping, Sequence


def write_iteration_progress_csv(
    path: Path,
    *,
    iterations: Sequence[Mapping[str, Any]],
) -> None:
    """Write a generic per-iteration progress table for methodology runs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "iteration",
                "fit_error",
                "metrics_compared",
                "stage1_dir",
                "stage2_dir",
            ],
        )
        writer.writeheader()
        for item in iterations:
            best_simulation = dict(item.get("best_simulation", {}) or {})
            writer.writerow(
                {
                    "iteration": item.get("iteration_index"),
                    "fit_error": item.get("fit_error"),
                    "metrics_compared": best_simulation.get(
                        "fit_error_metrics_compared"
                    ),
                    "stage1_dir": item.get("stage1_dir"),
                    "stage2_dir": item.get("stage2_dir"),
                }
            )


def methodology_runtime_semantics_markdown(
    *,
    title: str,
    runtime_payload: Mapping[str, Any],
    best_iteration: Mapping[str, Any] | None,
    footer: str = "",
) -> str:
    """Render the generic runtime-semantics section for methodology run audits."""
    lines = [
        f"# {title}",
        "",
        f"- runtime_status: `{runtime_payload.get('status')}`",
        f"- candidate_budget_status: `{runtime_payload.get('candidate_budget_status')}`",
        f"- archive_member_count: `{dict(runtime_payload.get('archive_state', {}) or {}).get('member_count')}`",
        f"- best_iteration: `{best_iteration.get('iteration_index') if best_iteration else None}`",
        f"- best_fit_error: `{best_iteration.get('fit_error') if best_iteration else None}`",
        "",
        "## Runtime semantics",
        "",
        "| iteration | archive members | prompt hash | proposal ack | feedback-context hash | stage2 ack |",
        "|---:|---:|---|---|---|---|",
    ]
    for record in list(runtime_payload.get("iterations", []) or []):
        lines.append(
            "| {iteration_index} | {archive_member_count} | {prompt_history_input_hash} | "
            "{proposal_consumed_prompt_history_hash} | "
            "{methodology_feedback_context_input_hash} | "
            "{stage2_consumed_methodology_feedback_context_hash} |".format(
                iteration_index=record.get("iteration_index"),
                archive_member_count=record.get("archive_member_count"),
                prompt_history_input_hash=record.get("prompt_history_input_hash"),
                proposal_consumed_prompt_history_hash=record.get(
                    "proposal_consumed_prompt_history_hash"
                ),
                methodology_feedback_context_input_hash=record.get(
                    "methodology_feedback_context_input_hash"
                ),
                stage2_consumed_methodology_feedback_context_hash=record.get(
                    "stage2_consumed_methodology_feedback_context_hash"
                ),
            )
        )
    if footer:
        lines.extend(["", footer])
    return "\n".join(lines) + "\n"


__all__ = ["methodology_runtime_semantics_markdown", "write_iteration_progress_csv"]
