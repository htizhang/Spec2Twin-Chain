from __future__ import annotations

from pathlib import Path

from dt_builder_backend.methodology import (
    methodology_runtime_semantics_markdown,
    write_iteration_progress_csv,
)


def test_write_iteration_progress_csv_writes_generic_progress_table(tmp_path) -> None:
    output = tmp_path / "progress.csv"

    write_iteration_progress_csv(
        output,
        iterations=[
            {
                "iteration_index": 1,
                "fit_error": 0.2,
                "stage1_dir": "stage1",
                "stage2_dir": "stage2",
                "best_simulation": {"fit_error_metrics_compared": 3},
            }
        ],
    )

    text = output.read_text(encoding="utf-8")
    assert "iteration,fit_error,metrics_compared,stage1_dir,stage2_dir" in text
    assert "1,0.2,3,stage1,stage2" in text


def test_runtime_semantics_markdown_is_experiment_agnostic() -> None:
    markdown = methodology_runtime_semantics_markdown(
        title="Methodology runtime run diagnosis",
        runtime_payload={
            "status": "complete",
            "candidate_budget_status": "bounded_single_candidate",
            "archive_state": {"member_count": 1},
            "iterations": [
                {
                    "iteration_index": 1,
                    "archive_member_count": 1,
                    "prompt_history_input_hash": None,
                    "proposal_consumed_prompt_history_hash": None,
                    "methodology_feedback_context_input_hash": "feedback",
                    "stage2_consumed_methodology_feedback_context_hash": "feedback",
                }
            ],
        },
        best_iteration={"iteration_index": 1, "fit_error": 0.1},
        footer="See experiment-specific KPI comparison files.",
    )

    assert "Methodology runtime run diagnosis" in markdown
    assert (
        "| iteration | archive members | prompt hash | proposal ack | feedback-context hash | stage2 ack |"
        in markdown
    )
    assert "Part 1" not in markdown
    assert "BlockSim" not in markdown


def test_part1_audit_uses_packaged_audit_helpers() -> None:
    source = Path(
        "paper_experiments/scripts/run_part1_methodology_runtime_one_run.py"
    ).read_text(encoding="utf-8")

    assert "write_iteration_progress_csv" in source
    assert "methodology_runtime_semantics_markdown" in source
