"""Cross-experiment paper table generator (Phase 10 Wave 3).

Reads ``paper_experiments/manifest.json`` and emits the five paper-grade tables
to a chosen output directory. Each entry's ``paper_table_slot`` selects which
table the entry contributes to (slots 1..5, no collision); ``result_root`` and
``table_source_artifacts`` declare the in-tree files the generator consumes.

CLI::

    python paper_experiments/scripts/generate_paper_tables.py \\
        --manifest paper_experiments/manifest.json \\
        --output-dir paper_experiments/results/paper_tables

For Phase 10 Table 4 (2.2a reward vs MEV-Boost), this generator additionally
reads:

- ``paper_experiments/results/part2_mev/deterministic_smoke/historical_synthetic_per_slot.json``
  (deterministic synthetic per-slot rows; always populated);
- the entry's ``historical_fixture_path`` directory of archive-shaped fixtures
  (committed deterministic local rows; always populated when the path exists);
- live archive rows when the ``live_data_gate`` env-var is set AND
  ``live_data_source`` resolves to a reachable source (otherwise live rows are
  absent — never silently faked).

A missing required artifact raises :class:`MissingArtifactError` (a named
exception class, not a generic ``FileNotFoundError``) whose message includes
the artifact path.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]

# Make sibling validator importable both when invoked as a script and as a
# module (`python paper_experiments/scripts/generate_paper_tables.py` and
# `python -m paper_experiments.scripts.generate_paper_tables`).
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dt_builder_backend.mev_pbs.dataset import (  # noqa: E402
    HistoricalDataGateError,
    compare_to_historical,
    load_archive,
)
from validate_experiment_manifest import (  # noqa: E402
    ManifestValidationError,
    validate_manifest,
)


class MissingArtifactError(FileNotFoundError):
    """Raised when a manifest-declared result artifact is missing.

    Distinct from generic :class:`FileNotFoundError` because the generator
    contract is to fail clearly (with the artifact path in the message), not
    silently emit empty tables.
    """

    def __init__(self, artifact_path: str | Path, *, entry_id: str | None = None):
        self.artifact_path = str(artifact_path)
        self.entry_id = entry_id
        prefix = f"[{entry_id}] " if entry_id else ""
        super().__init__(f"{prefix}required artifact missing: {self.artifact_path}")


class GeneratorError(RuntimeError):
    """Raised on generator-internal errors that are not artifact-missing."""


@dataclass(frozen=True, slots=True)
class GeneratedTable:
    slot: int
    json_path: Path
    txt_path: Path
    row_count: int


def generate_paper_tables(
    *,
    manifest_path: str | Path,
    output_dir: str | Path,
    repo_root: Path | None = None,
) -> dict[int, GeneratedTable]:
    """Read ``manifest_path``, emit five paper tables to ``output_dir``.

    Returns a dict mapping ``paper_table_slot`` -> :class:`GeneratedTable`.
    """
    repo = repo_root or REPO_ROOT
    try:
        manifest = validate_manifest(manifest_path)
    except ManifestValidationError as exc:
        raise GeneratorError(f"manifest invalid: {exc}") from exc
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    by_slot: dict[int, dict[str, Any]] = {}
    for entry in manifest["entries"]:
        slot = entry.get("paper_table_slot")
        if not isinstance(slot, int):
            continue
        by_slot.setdefault(slot, entry)

    table_files: dict[int, GeneratedTable] = {}
    for slot in sorted(by_slot.keys()):
        entry = by_slot[slot]
        table_payload = _build_table_for_slot(slot, entry, repo)
        json_path, txt_path, row_count = _write_table(
            out_dir, slot, entry, table_payload
        )
        table_files[slot] = GeneratedTable(
            slot=slot,
            json_path=json_path,
            txt_path=txt_path,
            row_count=row_count,
        )
    return table_files


def _build_table_for_slot(
    slot: int,
    entry: Mapping[str, Any],
    repo: Path,
) -> dict[str, Any]:
    if slot == 1:
        return _build_table1_part1(entry, repo)
    if slot == 2:
        return _build_table2_congestion(entry, repo)
    if slot == 3:
        return _build_table3_adversarial(entry, repo)
    if slot == 4:
        return _build_table4_mev_reward_vs_boost(entry, repo)
    if slot == 5:
        return _build_table5_inclusion(entry, repo)
    raise GeneratorError(f"unknown paper_table_slot: {slot}")


# ---------------------------------------------------------------------------
# Slot-specific builders
# ---------------------------------------------------------------------------


def _build_table1_part1(entry: Mapping[str, Any], repo: Path) -> dict[str, Any]:
    expected_path = repo / entry["result_root"] / "expected_results.json"
    if expected_path.is_file():
        expected = _read_json(expected_path)
        row = {
            "run_label": "canonical_live_author_evidence_guided",
            "mode": expected.get("mode"),
            "algorithm_iterations": expected.get("algorithm_iterations"),
            "stage2_max_iterations": expected.get("stage2_max_iterations"),
            "optimizer_population_size": expected.get("optimizer_population_size"),
            "optimizer_generations": expected.get("optimizer_generations"),
            "fit_error_metrics_compared": expected.get("fit_error_metrics_compared"),
            "blocksim_fit_error": expected.get("best_validated_fit_error"),
            "claim_boundary": "; ".join(
                str(item) for item in expected.get("claim_boundaries", [])
            ),
        }
        return {
            "table_id": "Table 1: Part 1 BlockSim calibration result",
            "experiment_id": expected.get("experiment_id", entry["experiment_id"]),
            "columns": [
                "run_label",
                "mode",
                "algorithm_iterations",
                "stage2_max_iterations",
                "optimizer_population_size",
                "optimizer_generations",
                "fit_error_metrics_compared",
                "blocksim_fit_error",
                "claim_boundary",
            ],
            "rows": [row],
            "metadata": {
                "canonical_surface": entry["result_root"],
                "result_summary": str(expected_path.relative_to(repo)),
                "source_artifact": expected.get("source_artifact"),
                "target_threshold": expected.get("target_threshold"),
                "deterministic_fallback": entry["deterministic_fallback"],
            },
        }

    sweep_path = _required_artifact(entry, repo, "sweep_results.json")
    sweep = _read_json(sweep_path)
    runs = sweep.get("runs", [])
    rows: list[dict[str, Any]] = []
    for run in runs:
        row = {
            "config_id": run.get("config_id"),
            "mode": run.get("mode"),
            "seed": run.get("seed"),
            "outer_iterations": run.get("outer_iterations"),
            "top_k_exemplars": run.get("top_k_exemplars"),
            "blocksim_fit_error": run.get("blocksim_fit_error"),
            "constraint_satisfaction_ratio": run.get("constraint_satisfaction_ratio"),
            "searched_parameter_count": run.get("searched_parameter_count"),
        }
        rows.append(row)
    return {
        "table_id": "Table 1: Part 1 calibration KPI comparison (baseline vs DT)",
        "experiment_id": entry["experiment_id"],
        "columns": [
            "config_id",
            "mode",
            "seed",
            "outer_iterations",
            "top_k_exemplars",
            "blocksim_fit_error",
            "constraint_satisfaction_ratio",
            "searched_parameter_count",
        ],
        "rows": rows,
        "metadata": {
            "result_root": entry["result_root"],
            "deterministic_fallback": entry["deterministic_fallback"],
        },
    }


def _build_table2_congestion(entry: Mapping[str, Any], repo: Path) -> dict[str, Any]:
    bc_path = _required_artifact(entry, repo, "breakdown_curve_table.json")
    score_path = _required_artifact(entry, repo, "score_report.json")
    breakdown = _read_json(bc_path)
    score = _read_json(score_path)
    thresholds = breakdown.get("scenario_thresholds", [])
    rows: list[dict[str, Any]] = []
    for t in thresholds:
        rows.append(
            {
                "scenario_id": t.get("scenario_id"),
                "breakdown_threshold_tps": t.get("breakdown_threshold_tps"),
                "guardrails_satisfied": bool(score.get("guardrails_satisfied", True)),
            }
        )
    return {
        "table_id": "Table 2: Congestion breakdown thresholds + guardrails",
        "experiment_id": entry["experiment_id"],
        "columns": ["scenario_id", "breakdown_threshold_tps", "guardrails_satisfied"],
        "rows": rows,
        "metadata": {
            "result_root": entry["result_root"],
            "deterministic_fallback": entry["deterministic_fallback"],
            "wall_clock_cost_ms": score.get("wall_clock_cost_ms"),
        },
    }


def _build_table3_adversarial(entry: Mapping[str, Any], repo: Path) -> dict[str, Any]:
    frontier_path = _required_artifact(
        entry, repo, "attack_intensity_vs_detectability_frontier.json"
    )
    stability_path = _required_artifact(entry, repo, "stability_impact_table.json")
    frontier = _read_json(frontier_path)
    stability = _read_json(stability_path)
    frontier_rows = frontier.get("rows") or frontier.get("frontier") or []
    stability_rows = stability.get("rows") or []
    rows: list[dict[str, Any]] = []
    stability_index = {
        r.get("scenario_id"): r for r in stability_rows if isinstance(r, dict)
    }
    for fr in frontier_rows:
        if not isinstance(fr, dict):
            continue
        scenario = fr.get("scenario_id")
        st = stability_index.get(scenario, {})
        rows.append(
            {
                "scenario_id": scenario,
                "attack_intensity": fr.get("attack_intensity")
                or fr.get("disruption_magnitude"),
                "detectability_score": fr.get("detectability_anomaly_score")
                or fr.get("detectability_score"),
                "defender_cost": fr.get("defender_cost"),
                "stability_impact": st.get("stability_impact"),
            }
        )
    return {
        "table_id": "Table 3: Attack intensity vs detectability + stability impact",
        "experiment_id": entry["experiment_id"],
        "columns": [
            "scenario_id",
            "attack_intensity",
            "detectability_score",
            "defender_cost",
            "stability_impact",
        ],
        "rows": rows,
        "metadata": {
            "result_root": entry["result_root"],
            "deterministic_fallback": entry["deterministic_fallback"],
        },
    }


def _build_table4_mev_reward_vs_boost(
    entry: Mapping[str, Any], repo: Path
) -> dict[str, Any]:
    per_slot_path = _required_artifact(
        entry, repo, "historical_synthetic_per_slot.json"
    )
    per_slot = _read_json(per_slot_path)
    synthetic_rows = per_slot.get("rows", [])

    # Always-populated synthetic rows.
    rows_synthetic: list[dict[str, Any]] = []
    for r in synthetic_rows:
        rows_synthetic.append(
            {
                "row_kind": "synthetic",
                "slot": r.get("slot"),
                "policy_family": r.get("policy_family"),
                "reward_eth": r.get("total_value_eth"),
                "selected_bundle_count": r.get("selected_bundle_count"),
                "valid_block": bool(r.get("valid_block", True)),
            }
        )

    # Archive-shaped rows from committed historical fixtures.
    rows_archive: list[dict[str, Any]] = []
    historical_path = entry.get("historical_fixture_path")
    if historical_path:
        archive_dir = repo / historical_path
        archive_records: list[Any] = []
        if archive_dir.is_dir():
            for archive_file in sorted(archive_dir.iterdir()):
                if not archive_file.is_file():
                    continue
                if archive_file.suffix.lower() not in {".json", ".jsonl"}:
                    continue
                try:
                    archive_records.extend(
                        load_archive(archive_file, committed_root=archive_dir)
                    )
                except HistoricalDataGateError:
                    # archive file is outside committed_root (paranoia); skip
                    continue
        if archive_records:
            report = compare_to_historical(synthetic_rows, archive_records)
            for delta in report.per_slot_deltas:
                if delta.relay_name == "<missing>":
                    continue
                rows_archive.append(
                    {
                        "row_kind": "archive_shaped",
                        "slot": delta.slot,
                        "synthetic_reward_eth": delta.synthetic_value_eth,
                        "archive_reward_eth": delta.archive_value_eth,
                        "reward_delta_eth": delta.reward_delta_eth,
                        "relay_name": delta.relay_name,
                        "builder_pubkey": delta.builder_pubkey,
                    }
                )

    # Live historical rows: only when gate AND an operator-wired archive path
    # is available. `live_data_source` may remain null in the manifest when the
    # Wave 0 repo-level decision is defer; downstream operators then provide a
    # local archive path via DT_ENGINE_LIVE_MEV_ARCHIVE_PATH.
    rows_live: list[dict[str, Any]] = []
    note_live: str | None = None
    gate_env = entry.get("live_data_gate")
    live_source = entry.get("live_data_source")
    live_archive_path_env = "DT_ENGINE_LIVE_MEV_ARCHIVE_PATH"
    gate_value = (
        os.environ.get(gate_env, "") if isinstance(gate_env, str) and gate_env else ""
    )
    gate_set = bool(gate_value) and gate_value.lower() not in {"0", "false", "no", ""}
    if not gate_set:
        note_live = f"live historical rows absent: gate env " f"{gate_env!r} not set"
    elif not os.environ.get(live_archive_path_env, "").strip():
        note_live = (
            f"live historical rows absent: gate env set but no {live_archive_path_env} "
            "operator path configured"
        )
    else:  # pragma: no cover — exercised in gated local-archive tests
        try:
            live_archive_records: list[Any] = []
            for part in os.environ.get(live_archive_path_env, "").split(os.pathsep):
                candidate = Path(part).expanduser()
                if not candidate.exists():
                    continue
                if candidate.is_dir():
                    for child in sorted(candidate.iterdir()):
                        if child.is_file() and child.suffix.lower() in {
                            ".json",
                            ".jsonl",
                        }:
                            live_archive_records.extend(load_archive(child))
                else:
                    live_archive_records.extend(load_archive(candidate))
            if not live_archive_records:
                note_live = (
                    f"live historical rows absent: {live_archive_path_env} "
                    "resolved to no readable archive records"
                )
            else:
                report_live = compare_to_historical(
                    synthetic_rows, live_archive_records
                )
                for delta in report_live.per_slot_deltas:
                    if delta.relay_name == "<missing>":
                        continue
                    rows_live.append(
                        {
                            "row_kind": "live",
                            "slot": delta.slot,
                            "synthetic_reward_eth": delta.synthetic_value_eth,
                            "archive_reward_eth": delta.archive_value_eth,
                            "reward_delta_eth": delta.reward_delta_eth,
                            "relay_name": delta.relay_name,
                            "builder_pubkey": delta.builder_pubkey,
                        }
                    )
                note_live = None
        except HistoricalDataGateError as exc:
            note_live = f"live historical rows absent: {exc}"

    return {
        "table_id": (
            "Table 4: MEV/PBS reward vs MEV-Boost "
            "(synthetic + archive-shaped + gated live)"
        ),
        "experiment_id": entry["experiment_id"],
        "columns_synthetic": [
            "row_kind",
            "slot",
            "policy_family",
            "reward_eth",
            "selected_bundle_count",
            "valid_block",
        ],
        "columns_archive_shaped": [
            "row_kind",
            "slot",
            "synthetic_reward_eth",
            "archive_reward_eth",
            "reward_delta_eth",
            "relay_name",
            "builder_pubkey",
        ],
        "rows": rows_synthetic + rows_archive + rows_live,
        "metadata": {
            "result_root": entry["result_root"],
            "deterministic_fallback": entry["deterministic_fallback"],
            "live_data_gate": gate_env,
            "live_data_source": live_source,
            "live_rows_note": note_live,
            "synthetic_row_count": len(rows_synthetic),
            "archive_row_count": len(rows_archive),
            "live_row_count": len(rows_live),
        },
    }


def _build_table5_inclusion(entry: Mapping[str, Any], repo: Path) -> dict[str, Any]:
    inc_path = _required_artifact(entry, repo, "paper_table_inclusion_curve.json")
    inc = _read_json(inc_path)
    rows = inc.get("rows", [])
    columns = inc.get("columns") or [
        "scenario_id",
        "target_horizon_blocks",
        "min_fee_gwei",
        "achieved_inclusion_probability",
        "reference_inclusion_probability",
        "ks_delta",
        "guardrail_pass",
    ]
    return {
        "table_id": "Table 5: Fee-vs-inclusion probability curve",
        "experiment_id": entry["experiment_id"],
        "columns": columns,
        "rows": rows,
        "metadata": {
            "result_root": entry["result_root"],
            "deterministic_fallback": entry["deterministic_fallback"],
        },
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _required_artifact(
    entry: Mapping[str, Any], repo: Path, artifact_name: str
) -> Path:
    result_root = repo / entry["result_root"]
    candidate = result_root / artifact_name
    if not candidate.is_file():
        raise MissingArtifactError(candidate, entry_id=str(entry["experiment_id"]))
    if artifact_name not in entry.get("table_source_artifacts", []):
        # Soft warning: artifact is read but not declared. Fail clearly so the
        # manifest stays the source of truth.
        raise GeneratorError(
            f"[{entry['experiment_id']}] artifact '{artifact_name}' is not "
            "declared in 'table_source_artifacts'"
        )
    return candidate


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GeneratorError(f"{path}: invalid JSON: {exc}") from exc


def _write_table(
    out_dir: Path,
    slot: int,
    entry: Mapping[str, Any],
    table_payload: dict[str, Any],
) -> tuple[Path, Path, int]:
    rows = table_payload.get("rows", [])
    json_name = _table_filename(slot, entry, "json")
    txt_name = _table_filename(slot, entry, "txt")
    json_path = out_dir / json_name
    txt_path = out_dir / txt_name
    json_path.write_text(json.dumps(table_payload, indent=2), encoding="utf-8")
    txt_path.write_text(_render_ascii_table(table_payload), encoding="utf-8")
    return json_path, txt_path, len(rows)


def _table_filename(slot: int, entry: Mapping[str, Any], suffix: str) -> str:
    short = {
        1: "part1",
        2: "congestion",
        3: "adversarial",
        4: "mev_reward_vs_boost",
        5: "inclusion",
    }.get(slot, f"slot{slot}")
    return f"table_{slot}_{short}.{suffix}"


def _render_ascii_table(payload: Mapping[str, Any]) -> str:
    title = str(payload.get("table_id", "Table"))
    rows = list(payload.get("rows", []))
    columns = list(payload.get("columns", []))
    if not columns and rows:
        # Table 4 may have multi-section columns; collapse for ASCII view.
        first = rows[0] if isinstance(rows[0], dict) else {}
        columns = list(first.keys())
    if not rows:
        return f"{title}\n(no rows)\n"
    rendered = [title, ""]
    rendered.append(" | ".join(columns))
    rendered.append("-+-".join("-" * len(c) for c in columns))
    for row in rows:
        if not isinstance(row, dict):
            continue
        rendered.append(" | ".join(str(row.get(c, "")) for c in columns))
    rendered.append("")
    return "\n".join(rendered)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Generate the five paper-grade tables from "
            "paper_experiments/manifest.json."
        )
    )
    parser.add_argument(
        "--manifest",
        default=str(REPO_ROOT / "paper_experiments" / "manifest.json"),
        help="Path to manifest.json (default: paper_experiments/manifest.json)",
    )
    parser.add_argument(
        "--output-dir",
        default=str(REPO_ROOT / "paper_experiments" / "results" / "paper_tables"),
        help="Where to write the table_* files (default: paper_experiments/results/paper_tables)",
    )
    args = parser.parse_args(argv)
    try:
        tables = generate_paper_tables(
            manifest_path=args.manifest,
            output_dir=args.output_dir,
        )
    except (MissingArtifactError, GeneratorError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "tables": {
                    slot: {
                        "json": str(t.json_path),
                        "txt": str(t.txt_path),
                        "row_count": t.row_count,
                    }
                    for slot, t in tables.items()
                }
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
