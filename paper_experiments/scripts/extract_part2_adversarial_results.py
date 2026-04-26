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
    "adversarial_scenario_architecture.json",
    "evaluator_summary.json",
    "score_report.json",
    "attack_intensity_vs_detectability_frontier.json",
    "stability_impact_table.json",
    "guardrail_violation_summary.json",
    "completion_metadata.json",
)


def extract_part2_adversarial_results(output_dir: str | Path) -> dict[str, Any]:
    """Extract paper-grade results from a ``run_part2_adversarial`` artifact tree.

    Reads the artifact tree written by ``run_part2_adversarial``, validates that
    all required files are present, that the score report contains numeric
    ``J_fit``, ``J_stab``, and ``J_cost`` values, and that the frontier table
    is non-empty.  Produces two paper-ready tables:

    - ``paper_table_attack_frontier.json`` — readable frontier table for
      paper Figure/Table (non-dominated rows highlighted).
    - ``paper_table_stability_impact.json`` — stability impact per scenario
      class.

    Parameters
    ----------
    output_dir:
        Directory produced by a prior ``run_part2_adversarial`` call.

    Returns
    -------
    dict[str, Any]
        Summary dict with objective values, frontier rows, stability rows,
        guardrail status, and table paths.

    Raises
    ------
    MissingArtifactError
        If any required file is absent or required numeric/structural fields
        are missing from the score report or frontier table.
    """
    root = Path(output_dir)

    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        raise MissingArtifactError(
            f"missing required result files: {', '.join(missing)}"
        )

    fixture_summary = _load(root / "fixture_summary.json")
    score_report = _load(root / "score_report.json")
    frontier_data = _load(root / "attack_intensity_vs_detectability_frontier.json")
    stability_data = _load(root / "stability_impact_table.json")
    completion_metadata = _load(root / "completion_metadata.json")
    guardrail_summary = _load(root / "guardrail_violation_summary.json")

    # Validate J_fit / J_stab / J_cost are numeric
    objective_values = score_report.get("objective_values", {})
    for key in ("J_fit", "J_stab", "J_cost"):
        val = objective_values.get(key)
        if val is None or not isinstance(val, (int, float)):
            raise MissingArtifactError(
                f"score_report.json: '{key}' is missing or non-numeric (got {val!r})"
            )

    # Validate frontier table is non-empty
    frontier_rows = frontier_data.get("rows", [])
    if not frontier_rows:
        raise MissingArtifactError(
            "attack_intensity_vs_detectability_frontier.json: 'rows' is empty"
        )

    # -------------------------------------------------------------------
    # paper_table_attack_frontier
    # -------------------------------------------------------------------
    # Enrich frontier rows with paper-friendly labels
    paper_frontier_rows: list[dict[str, Any]] = []
    for row in frontier_rows:
        paper_frontier_rows.append({
            "scenario_id": row["scenario_id"],
            "attack_intensity": row["attack_intensity"],
            "detectability_anomaly_score": row["detectability_anomaly_score"],
            "dominated": row.get("dominated", False),
            "pareto_label": "non-dominated" if not row.get("dominated", False) else "dominated",
        })

    non_dominated_count = sum(1 for r in paper_frontier_rows if not r["dominated"])

    paper_table_attack_frontier: dict[str, Any] = {
        "experiment_id": completion_metadata.get(
            "experiment_id", "2.1b_adversarial_joint_system_twin"
        ),
        "description": (
            "Attack-intensity vs detectability-anomaly-score Pareto frontier. "
            "Rows are sorted by attack_intensity ascending. Non-dominated rows "
            "represent scenarios where higher attack impact does not incur "
            "proportionally higher detectability."
        ),
        "columns": [
            "scenario_id",
            "attack_intensity",
            "detectability_anomaly_score",
            "dominated",
            "pareto_label",
        ],
        "rows": paper_frontier_rows,
        "non_dominated_count": non_dominated_count,
        "pareto_semantics": frontier_data.get("pareto_semantics", ""),
    }

    frontier_table_path = root / "paper_table_attack_frontier.json"
    frontier_table_path.write_text(
        json.dumps(paper_table_attack_frontier, indent=2), encoding="utf-8"
    )

    # -------------------------------------------------------------------
    # paper_table_stability_impact
    # -------------------------------------------------------------------
    stability_rows = stability_data.get("rows", [])
    paper_stability_rows: list[dict[str, Any]] = []
    for row in stability_rows:
        paper_stability_rows.append({
            "scenario_id": row["scenario_id"],
            "attack_class": row["attack_class"],
            "attack_channel": row["attack_channel"],
            "stability_impact": row["stability_impact"],
            "disruption_magnitude": row["disruption_magnitude"],
            "attack_cost": row["attack_cost"],
        })

    paper_table_stability_impact: dict[str, Any] = {
        "experiment_id": completion_metadata.get(
            "experiment_id", "2.1b_adversarial_joint_system_twin"
        ),
        "description": (
            "Per-scenario post-attack recovery metric (stability_impact). "
            "Lower values indicate easier defender recovery. "
            "Grouped by attack_class for cross-class comparison."
        ),
        "columns": [
            "scenario_id",
            "attack_class",
            "attack_channel",
            "stability_impact",
            "disruption_magnitude",
            "attack_cost",
        ],
        "rows": paper_stability_rows,
    }

    stability_table_path = root / "paper_table_stability_impact.json"
    stability_table_path.write_text(
        json.dumps(paper_table_stability_impact, indent=2), encoding="utf-8"
    )

    return {
        "experiment_id": completion_metadata.get(
            "experiment_id", "2.1b_adversarial_joint_system_twin"
        ),
        "status": completion_metadata.get("status", "unknown"),
        "scenario_count": fixture_summary.get("scenario_count", 0),
        "scenario_ids": fixture_summary.get("scenario_ids", []),
        "objective_values": objective_values,
        "guardrails_satisfied": guardrail_summary.get("guardrails_satisfied", False),
        "guardrail_violations": guardrail_summary.get("violations", []),
        "frontier_rows": paper_frontier_rows,
        "non_dominated_count": non_dominated_count,
        "stability_rows": paper_stability_rows,
        "paper_table_attack_frontier_path": str(frontier_table_path),
        "paper_table_stability_impact_path": str(stability_table_path),
    }


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise MissingArtifactError(f"{path} must contain a JSON object")
    return payload


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract deterministic Part 2.1b adversarial harness results."
    )
    parser.add_argument(
        "output_dir",
        help="Directory produced by run_part2_adversarial.",
    )
    args = parser.parse_args()
    print(json.dumps(extract_part2_adversarial_results(args.output_dir), indent=2))
