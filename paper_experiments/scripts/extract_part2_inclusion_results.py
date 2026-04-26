from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class MissingArtifactError(FileNotFoundError):
    """Raised when a required artifact file is absent from the run directory."""


REQUIRED_FILES = (
    "request_pack.json",
    "fixture_summary.json",
    "parameter_admission_report.json",
    "component_contract_report.json",
    "sender_policy_architecture.json",
    "optimizer_summary.json",
    "score_report.json",
    "completion_metadata.json",
)


def extract_part2_inclusion_results(output_dir: str | Path) -> dict[str, Any]:
    """Extract paper-grade results from a ``run_part2_inclusion`` artifact tree.

    Reads the artifact tree written by ``run_part2_inclusion``, validates that
    all required files are present and that the score report contains numeric
    ``J_fit``, ``J_stab``, and ``J_cost`` values, then produces a
    fee-vs-inclusion table at ``output_dir/paper_table_inclusion_curve.json``.

    Parameters
    ----------
    output_dir:
        Directory produced by a prior ``run_part2_inclusion`` call.

    Returns
    -------
    dict[str, Any]
        Summary dict with objective values, guardrail status, table path, and
        table rows.

    Raises
    ------
    MissingArtifactError
        If any required file is absent or required numeric fields are missing
        from the score report.
    """
    root = Path(output_dir)

    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        raise MissingArtifactError(
            f"missing required result files: {', '.join(missing)}"
        )

    fixture_summary = _load(root / "fixture_summary.json")
    optimizer_summary = _load(root / "optimizer_summary.json")
    score_report = _load(root / "score_report.json")
    completion_metadata = _load(root / "completion_metadata.json")

    # Validate J_fit / J_stab / J_cost are numeric
    objective_values = score_report.get("objective_values", {})
    for key in ("J_fit", "J_stab", "J_cost"):
        val = objective_values.get(key)
        if val is None or not isinstance(val, (int, float)):
            raise MissingArtifactError(
                f"score_report.json: '{key}' is missing or non-numeric (got {val!r})"
            )

    # Build fee-vs-inclusion table
    # Rows: one per scenario, columns: scenario_id, target_horizon_blocks,
    #       min_fee_gwei, achieved_inclusion_probability, reference_inclusion_probability,
    #       ks_delta, guardrail_pass
    per_scenario_results: list[dict[str, Any]] = optimizer_summary.get(
        "per_scenario_results", []
    )
    per_scenario_ks: dict[str, float] = score_report.get("per_scenario_ks_distances", {})
    guardrail_violations: set[str] = set(
        v.split(":")[0] for v in score_report.get("guardrail_violations", [])
    )

    table_rows: list[dict[str, Any]] = []
    for row in per_scenario_results:
        scenario_id: str = row["scenario_id"]
        probs: list[float] = row.get("inclusion_probability_over_n_blocks", [])
        achieved_prob = max(probs) if probs else 0.0
        target_horizon = row.get("time_horizon_blocks", 0)
        fee_paid = row.get("total_fee_paid_gwei", 0.0)
        ks_delta = per_scenario_ks.get(scenario_id, 0.0)
        # Reference inclusion probability: max on the scenario's reference curve
        # We approximate it as 1.0 - ks_delta (since ks is the max deviation from 1.0)
        # A better estimate: achieved_prob + ks_delta (the reference is "above" achieved)
        reference_prob = min(1.0, achieved_prob + ks_delta)
        guardrail_pass = scenario_id not in guardrail_violations

        table_rows.append({
            "scenario_id": scenario_id,
            "target_horizon_blocks": target_horizon,
            "min_fee_gwei": round(fee_paid, 6),
            "achieved_inclusion_probability": round(achieved_prob, 6),
            "reference_inclusion_probability": round(reference_prob, 6),
            "ks_delta": round(ks_delta, 6),
            "guardrail_pass": guardrail_pass,
        })

    paper_table: dict[str, Any] = {
        "experiment_id": completion_metadata.get("experiment_id", "2.2b_inclusion_policy_twin"),
        "description": (
            "Fee-vs-inclusion probability table for the 2.2b sender-policy twin experiment. "
            "Rows correspond to evaluated scenarios; columns show fee level, achieved and "
            "reference inclusion probabilities, KS deviation, and guardrail status."
        ),
        "columns": [
            "scenario_id",
            "target_horizon_blocks",
            "min_fee_gwei",
            "achieved_inclusion_probability",
            "reference_inclusion_probability",
            "ks_delta",
            "guardrail_pass",
        ],
        "rows": table_rows,
    }

    table_path = root / "paper_table_inclusion_curve.json"
    table_path.write_text(json.dumps(paper_table, indent=2), encoding="utf-8")

    return {
        "experiment_id": completion_metadata.get("experiment_id", "2.2b_inclusion_policy_twin"),
        "status": completion_metadata.get("status", "unknown"),
        "scenario_count": fixture_summary.get("scenario_count", 0),
        "scenario_ids": fixture_summary.get("scenario_ids", []),
        "objective_values": objective_values,
        "guardrails_satisfied": score_report.get("guardrails_satisfied", False),
        "guardrail_violations": score_report.get("guardrail_violations", []),
        "paper_table_path": str(table_path),
        "paper_table_rows": table_rows,
    }


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise MissingArtifactError(f"{path} must contain a JSON object")
    return payload


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract deterministic Part 2.2b inclusion policy harness results."
    )
    parser.add_argument("output_dir", help="Directory produced by run_part2_inclusion.")
    args = parser.parse_args()
    print(json.dumps(extract_part2_inclusion_results(args.output_dir), indent=2))
