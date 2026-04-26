from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dt_builder_backend.mev_pbs import (
    PolicyFamily,
    evaluate_beam_search_policy,
    evaluate_exact_subset_policy,
    evaluate_greedy_policy,
    load_fixture_pack,
    load_slot_fixture,
)
from dt_builder_backend.mev_pbs.dataset import (
    HistoricalDataGateError,
    compare_to_historical,
    default_committed_archive_root,
    load_archive,
    load_committed_fixture_pack,
)
from dt_builder_backend.packages.parameter_admission import build_parameter_admission_result
from dt_builder_backend.packages.scoring import evaluate_scoring_plan

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_ARCHIVE_ENV = "DT_ENGINE_LIVE_MEV_ARCHIVE_PATH"

_POLICY_FAMILY_ALIASES = {
    "greedy": PolicyFamily.GREEDY.value,
    "exact_subset": PolicyFamily.EXACT_SUBSET.value,
    "beam_search": PolicyFamily.BEAM_SEARCH.value,
    PolicyFamily.GREEDY.value: PolicyFamily.GREEDY.value,
    PolicyFamily.EXACT_SUBSET.value: PolicyFamily.EXACT_SUBSET.value,
    PolicyFamily.BEAM_SEARCH.value: PolicyFamily.BEAM_SEARCH.value,
}


def _normalize_policy_family_name(policy_family: str) -> str:
    normalized = _POLICY_FAMILY_ALIASES.get(str(policy_family or "").strip())
    if normalized:
        return normalized
    raise ValueError(
        f"unknown --policy-family {policy_family!r}; expected one of "
        f"{sorted(_POLICY_FAMILY_ALIASES.keys())}"
    )


def _phase10_numeric_knob_manifest() -> dict[str, Any]:
    seed_path = REPO_ROOT / "app_bundle" / "seeds" / "capability-mev-pbs.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    bounds = seed["draft_seed"]["parameter_bounds"]
    defaults = {
        "mev_beam_search_width": 4,
        "mev_beam_search_depth": 3,
        "mev_exact_subset_max_n": 6,
    }
    parameters = {
        key: {
            "bounds": list(bounds[key]),
            "default": defaults[key],
            "type": "int",
            "runtime_config_key": key,
        }
        for key in defaults
    }
    return {
        "name": "mev_policy",
        "component_spec": {
            "name": "mev_policy",
            "parameters": parameters,
        },
        "verifier_verdict": {"verdict": "PASS"},
        "validation_report": {"valid": True},
    }


def _load_operator_archive_records() -> tuple[Any, ...]:
    raw = os.environ.get(LIVE_ARCHIVE_ENV, "")
    if not raw:
        raise HistoricalDataGateError(
            f"{LIVE_ARCHIVE_ENV} not set for operator-wired archive path"
        )
    records: list[Any] = []
    for part in raw.split(os.pathsep):
        candidate = Path(part).expanduser()
        if not candidate.exists():
            continue
        if candidate.is_dir():
            for child in sorted(candidate.iterdir()):
                if child.is_file() and child.suffix.lower() in {".json", ".jsonl"}:
                    records.extend(load_archive(child))
        else:
            records.extend(load_archive(candidate))
    if not records:
        raise HistoricalDataGateError(
            f"{LIVE_ARCHIVE_ENV} resolved to no readable archive records"
        )
    return tuple(records)


def run_part2_mev_12s(
    *,
    output_dir: str | Path,
    fixture_path: str | Path | None = None,
    search_budget_ms: int = 4200,
    candidate_bundle_limit: int = 2,
    value_weight: float = 1.0,
    latency_penalty_weight: float = 0.0,
    conflict_penalty: float = 0.0,
    timeout_reserve_ms: int = 0,
    allow_conflicting_bundles: bool = False,
    policy_family: str = PolicyFamily.GREEDY.value,
    beam_width: int = 4,
    beam_depth: int = 3,
    exact_subset_max_n: int = 6,
    historical_comparison: bool = False,
) -> dict[str, str]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fixture = (
        load_slot_fixture(fixture_path)
        if fixture_path is not None
        else load_fixture_pack().fixtures[0]
    )

    request_text = (
        "Construct a validator-side MEV/PBS policy twin over the calibrated mempool "
        "substrate and evaluate bundle selection under a 12-second budget."
    )
    request_pack = {
        "normalized_problem": request_text,
        "fixture_path": str(fixture_path or "default_fixture_pack:first"),
        "requested_outcomes": [
            "policy architecture",
            "optimizer-visible parameter surface",
            "12-second guardrail",
            "reward/stability/cost scoring",
        ],
    }
    fixture_summary = {
        "slot_id": fixture.slot_id,
        "parent_block_id": fixture.parent_block_id,
        "time_budget_ms": fixture.time_budget_ms,
        "candidate_bundle_count": len(fixture.candidate_bundles),
        "baseline_selected_bundle_ids": list(fixture.baseline_outcome.selected_bundle_ids),
        "reference_selected_bundle_ids": list(fixture.reference_outcome.selected_bundle_ids),
    }
    parameter_surface = {
        "mev_search_budget_ms": [100.0, 12000.0],
        "mev_candidate_bundle_limit": [1.0, 16.0],
        "mev_surrogate_fee_weight": [0.25, 2.0],
        "mev_latency_penalty_weight": [0.0, 2.0],
        "mev_conflict_penalty": [0.0, 5.0],
        "mev_timeout_reserve_ms": [0.0, 3000.0],
    }
    parameter_admission = build_parameter_admission_result(
        raw_requested_parameter_bounds=parameter_surface,
        canonical_parameter_bounds={
            key: (float(bounds[0]), float(bounds[1]))
            for key, bounds in parameter_surface.items()
        },
        component_manifests=(_phase10_numeric_knob_manifest(),),
        mode="admit",
        enable_custom_runtime=True,
    )
    policy_family = _normalize_policy_family_name(policy_family)
    architecture = {
        "policy_name": policy_family,
        "selection_strategy": {
            PolicyFamily.GREEDY.value: "value-first greedy with conflict/budget checks",
            PolicyFamily.EXACT_SUBSET.value: f"exact subset search up to max_n={exact_subset_max_n}",
            PolicyFamily.BEAM_SEARCH.value: f"beam search width={beam_width} depth={beam_depth}",
        }[policy_family],
        "target_system": "validator_side_mev_policy_twin",
        "allow_conflicting_bundles": bool(allow_conflicting_bundles),
        "policy_family": policy_family,
        "policy_family_numeric_knobs_package_scoped": [
            "mev_beam_search_width",
            "mev_beam_search_depth",
            "mev_exact_subset_max_n",
        ],
    }
    component_contract_report = {
        "runtime_node": "mev_pbs",
        "built_in_policy": True,
        "required_runtime_keys": ["candidate_txs", "builder_efficiency"],
        "provided_runtime_keys": [
            "candidate_txs",
            "mev_captured_value",
            "mev_capture_rate",
            "mev_reward_delta",
            "mev_invalid_conflict_count",
            "mev_wall_clock_ms",
            "mev_timeout_used",
            "mev_valid_block",
        ],
    }

    if policy_family == PolicyFamily.GREEDY.value:
        evaluation = evaluate_greedy_policy(
            fixture,
            candidate_bundle_limit=int(candidate_bundle_limit),
            search_budget_ms=int(search_budget_ms),
            value_weight=float(value_weight),
            latency_penalty_weight=float(latency_penalty_weight),
            conflict_penalty=float(conflict_penalty),
            timeout_reserve_ms=int(timeout_reserve_ms),
            allow_conflicting_bundles=bool(allow_conflicting_bundles),
        )
    elif policy_family == PolicyFamily.EXACT_SUBSET.value:
        evaluation = evaluate_exact_subset_policy(
            fixture,
            max_n=int(exact_subset_max_n),
            search_budget_ms=int(search_budget_ms),
            timeout_reserve_ms=int(timeout_reserve_ms),
        )
    else:  # PolicyFamily.BEAM_SEARCH
        evaluation = evaluate_beam_search_policy(
            fixture,
            beam_width=int(beam_width),
            beam_depth=int(beam_depth),
            search_budget_ms=int(search_budget_ms),
            timeout_reserve_ms=int(timeout_reserve_ms),
        )
    optimizer_summary = {
        "selected_bundle_ids": list(evaluation.selected_bundle_ids),
        "selected_tx_count": evaluation.selected_tx_count,
        "total_value_eth": evaluation.total_value_eth,
        "total_gas_used": evaluation.total_gas_used,
        "total_latency_ms": evaluation.total_latency_ms,
        "timeout_used": evaluation.timeout_used,
        "valid_block": evaluation.valid_block,
        "reward_delta_eth": evaluation.reward_delta_eth,
    }
    score_report = evaluate_scoring_plan(
        compiled_scoring_plan={
            "derived_metrics": [],
            "objective_specs": [
                {
                    "name": "J_fit",
                    "expression": "abs(raw.mev_reward_delta - targets.reference_reward_delta)",
                    "weight": 1.0,
                    "direction": "min",
                },
                {
                    "name": "J_stab",
                    "expression": "raw.mev_invalid_conflict_count + ((1 - raw.mev_valid_block) * 1000)",
                    "weight": 0.5,
                    "direction": "min",
                },
                {
                    "name": "J_cost",
                    "expression": "raw.mev_wall_clock_ms + (raw.mev_timeout_used * 1000)",
                    "weight": 0.25,
                    "direction": "min",
                },
            ],
            "constraints": [
                {
                    "name": "budget_within_12s",
                    "expression": "raw.mev_wall_clock_ms",
                    "operator": "<=",
                    "threshold": 12000,
                },
                {
                    "name": "no_invalid_conflicts",
                    "expression": "raw.mev_invalid_conflict_count",
                    "operator": "==",
                    "threshold": 0,
                },
            ],
            "acceptance_rules": {"all_of": [], "any_of": []},
            "targets": {"reference_reward_delta": fixture.reference_outcome.total_value_eth - fixture.baseline_outcome.total_value_eth},
            "metadata": {},
        },
        simulation_result={
            "dt_kpis": {},
            "episode_kpis": {},
            "final_telemetry": {"backend_metrics": evaluation.to_runtime_metrics()},
        },
        baseline_kpis={},
    ).to_dict()
    completion_metadata = {
        "mode": "deterministic_replay",
        "agentic_authoring_mode": "admit",
        "enable_custom_runtime": True,
        "slot_id": fixture.slot_id,
        "status": "ok",
    }

    payloads: dict[str, Any] = {
        "request_pack": request_pack,
        "fixture_summary": fixture_summary,
        "parameter_admission_report": parameter_admission.to_dict(),
        "component_contract_report": component_contract_report,
        "mev_policy_architecture": architecture,
        "optimizer_summary": optimizer_summary,
        "score_report": score_report,
        "completion_metadata": completion_metadata,
    }

    if historical_comparison:
        # Phase 10 historical comparison emits a HistoricalComparisonReport
        # over the committed archive-shaped fixtures aligned by slot number.
        # Synthetic rows are read from the committed per-slot table at
        # historical_synthetic_per_slot.json (Phase 10 Table 4 source). Live
        # archive ingestion remains gated behind DT_ENGINE_RUN_HISTORICAL_MEV_BOOST
        # and is the operator's responsibility.
        try:
            gate_set = bool(os.environ.get("DT_ENGINE_RUN_HISTORICAL_MEV_BOOST"))
            archive_records = (
                _load_operator_archive_records() if gate_set else load_committed_fixture_pack()
            )
            per_slot_path = Path(out_dir) / "historical_synthetic_per_slot.json"
            if not per_slot_path.is_file():
                # Fall back to the canonical committed result root.
                per_slot_path = (
                    REPO_ROOT
                    / "paper_experiments"
                    / "results"
                    / "part2_mev"
                    / "deterministic_smoke"
                    / "historical_synthetic_per_slot.json"
                )
            synthetic_rows = json.loads(per_slot_path.read_text(encoding="utf-8"))[
                "rows"
            ]
            report = compare_to_historical(
                synthetic_rows,
                archive_records,
                metadata={
                    "source": "live_archive" if gate_set else "deterministic_synthetic",
                    "runtime": "run_part2_mev_12s",
                    "policy_family": policy_family,
                    "deterministic_fallback": "true",
                },
            )
            payloads["historical_comparison_report"] = report.to_dict()
        except (HistoricalDataGateError, FileNotFoundError) as exc:
            payloads["historical_comparison_report"] = {
                "per_slot_deltas": [],
                "aggregate_metrics": {"slot_count": 0.0},
                "metadata": {
                    "source": "deterministic_synthetic",
                    "runtime": "run_part2_mev_12s",
                    "policy_family": policy_family,
                    "skip_reason": str(exc),
                },
            }

    manifest: dict[str, str] = {}
    for name, payload in payloads.items():
        path = out_dir / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        manifest[name] = str(path)
    (out_dir / "artifacts.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="Run deterministic Part 2 MEV/PBS 12s harness.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--fixture-path", default=None)
    parser.add_argument(
        "--policy-family",
        choices=sorted(_POLICY_FAMILY_ALIASES.keys()),
        default="greedy",
        help=(
            "Phase 10 broadened policy family. Default: greedy. "
            "Selecting exact_subset or beam_search uses the package-scoped numeric knobs "
            "(--beam-width, --beam-depth, --exact-subset-max-n)."
        ),
    )
    parser.add_argument("--beam-width", type=int, default=4)
    parser.add_argument("--beam-depth", type=int, default=3)
    parser.add_argument("--exact-subset-max-n", type=int, default=6)
    parser.add_argument(
        "--historical-comparison",
        action="store_true",
        help=(
            "Phase 10 Wave 4: emit a HistoricalComparisonReport over the committed "
            "archive-shaped fixtures. Live archive ingestion requires "
            "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST=1; absence keeps the report on the "
            "deterministic-fallback path with structured skip_reason."
        ),
    )
    args = parser.parse_args()

    if args.historical_comparison and not os.environ.get("DT_ENGINE_RUN_HISTORICAL_MEV_BOOST"):
        print(
            "[run_part2_mev_12s] --historical-comparison set but "
            "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST is unset; the harness will only "
            "consume committed deterministic archive-shaped fixtures.",
        )

    print(
        json.dumps(
            run_part2_mev_12s(
                output_dir=args.output_dir,
                fixture_path=args.fixture_path,
                policy_family=args.policy_family,
                beam_width=args.beam_width,
                beam_depth=args.beam_depth,
                exact_subset_max_n=args.exact_subset_max_n,
                historical_comparison=args.historical_comparison,
            ),
            indent=2,
        )
    )
