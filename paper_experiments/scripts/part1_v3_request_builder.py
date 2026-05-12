from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

try:  # pragma: no cover
    from .part1_matrix import read_json, resolve_repo_path, write_json
except ImportError:  # pragma: no cover
    from part1_matrix import read_json, resolve_repo_path, write_json

DEFAULT_CONFIG_DIR = REPO_ROOT / "paper_experiments" / "config" / "part1_v3"
DEFAULT_TIER_PATH = DEFAULT_CONFIG_DIR / "tiers.json"
DEFAULT_RESULTS_ROOT = REPO_ROOT / "paper_experiments" / "results" / "part1_v3"
DEFAULT_MODEL = "gpt-5.4"
TIER_ORDER = ("T1", "T2", "T3", "T4", "T5", "T6")
CANONICAL_KPIS = (
    "blocks",
    "block_time_avg",
    "block_time_p95",
    "block_time_p99",
    "tps",
    "tx_total",
    "tx_avg_per_block",
    "total_gas_used",
    "uncle_count_total",
    "uncle_rate",
)
_CANONICAL_PARAMETER_TARGETS = {
    "block_interval_sec": ("block_interval_sec", "seconds"),
    "network_latency_ms": ("network_latency_ms", "milliseconds"),
    "block_propagation_delay_sec": ("network_latency_ms", "milliseconds"),
    "base_tx_per_tick": ("base_tx_per_tick", "transactions_per_tick"),
    "tx_rate_tps": ("base_tx_per_tick", "transactions_per_tick"),
    "block_gas_limit": ("block_gas_limit", "gas"),
    "pow_hash_rate": ("pow_hash_rate", "relative_hash_rate"),
    "pow_difficulty": ("pow_difficulty", "difficulty_units"),
}


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _to_positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value > 0 and value.is_integer() else None
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _stage2_duration_requirements(
    *,
    adapter_metadata: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    trace_summary: Mapping[str, Any] | None,
) -> dict[str, int]:
    """Resolve the runtime horizon that Stage 2 must use for comparability."""
    candidate_values = (
        dict(adapter_metadata).get("trace_block_count"),
        dict(baseline_kpis).get("blocks"),
        dict(trace_summary or {}).get("block_count"),
    )
    for value in candidate_values:
        duration_ticks = _to_positive_int(value)
        if duration_ticks is None:
            continue
        return {
            "duration_ticks": duration_ticks,
            "max_ticks": duration_ticks,
            "trace_block_count": duration_ticks,
        }
    return {}


def resolve_config_path(
    path_or_id: str | Path, *, config_dir: str | Path = DEFAULT_CONFIG_DIR
) -> Path:
    raw = Path(str(path_or_id))
    if raw.suffix.lower() == ".json":
        return resolve_repo_path(raw)
    return resolve_repo_path(Path(config_dir) / f"{raw}.json")


def load_tier_profiles(
    path: str | Path = DEFAULT_TIER_PATH,
) -> dict[str, dict[str, Any]]:
    payload = read_json(resolve_repo_path(path))
    tiers = dict(payload.get("tiers", payload) or {})
    return {str(key): dict(value or {}) for key, value in tiers.items()}


def load_experiment_config(
    path_or_id: str | Path, *, config_dir: str | Path = DEFAULT_CONFIG_DIR
) -> dict[str, Any]:
    config_path = resolve_config_path(path_or_id, config_dir=config_dir)
    config = read_json(config_path)
    config["_config_path"] = str(config_path.resolve())
    return config


def _source_paths(config: Mapping[str, Any]) -> dict[str, Path]:
    source_run_root = resolve_repo_path(str(config["source_run_root"]))
    adapter_dir = source_run_root / "adapter"
    protocol_context = resolve_repo_path(str(config["protocol_context_path"]))
    return {
        "source_run_root": source_run_root,
        "baseline_kpis": adapter_dir / "baseline_kpis.json",
        "blocksim_spec": adapter_dir / "blocksim_spec.json",
        "adapter_metadata": adapter_dir / "adapter_metadata.json",
        "trace": adapter_dir / "trace.jsonl",
        "protocol_context": protocol_context,
    }


def _trace_summary(trace_path: Path) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    for raw_line in trace_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        payload = json.loads(line)
        if isinstance(payload, Mapping):
            blocks.append(dict(payload))
    timestamps = [
        float(item["block_timestamp"])
        for item in blocks
        if _to_float(item.get("block_timestamp")) is not None
    ]
    tx_counts = [
        float(item["tx_count"])
        for item in blocks
        if _to_float(item.get("tx_count")) is not None
    ]
    return {
        "block_count": len(blocks),
        "first_block_timestamp": min(timestamps) if timestamps else None,
        "last_block_timestamp": max(timestamps) if timestamps else None,
        "observed_duration_sec": (
            (max(timestamps) - min(timestamps))
            if len(timestamps) >= 2
            else 0.0 if timestamps else None
        ),
        "tx_count_avg": statistics.mean(tx_counts) if tx_counts else None,
    }


def _selected_candidate(run_manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    candidates = list(run_manifest.get("candidates", []) or [])
    for candidate in candidates:
        if isinstance(candidate, Mapping) and bool(candidate.get("selected", False)):
            return dict(candidate)
    if candidates and isinstance(candidates[0], Mapping):
        return dict(candidates[0])
    return {}


def _prior_feedback(
    prior_run_root: str | Path, baseline_kpis: Mapping[str, Any]
) -> dict[str, Any] | None:
    root = resolve_repo_path(prior_run_root)
    best_simulation_path = root / "run" / "optimize" / "best_simulation.json"
    run_manifest_path = root / "run" / "run.json"
    if not best_simulation_path.exists():
        return None
    best_simulation = read_json(best_simulation_path)
    run_manifest = read_json(run_manifest_path) if run_manifest_path.exists() else {}
    dt_kpis = dict(best_simulation.get("dt_kpis", {}) or {})
    kpi_delta: dict[str, dict[str, float | None]] = {}
    for key, target in dict(baseline_kpis).items():
        baseline_value = _to_float(target)
        candidate_value = _to_float(dt_kpis.get(key))
        if baseline_value is None and candidate_value is None:
            continue
        delta_value = None
        if baseline_value is not None and candidate_value is not None:
            delta_value = candidate_value - baseline_value
        kpi_delta[str(key)] = {
            "baseline": baseline_value,
            "candidate": candidate_value,
            "delta": delta_value,
        }
    selected_candidate = _selected_candidate(run_manifest)
    return {
        "source_run_root": str(root.resolve()),
        "source_run_manifest_path": (
            str(run_manifest_path.resolve()) if run_manifest_path.exists() else None
        ),
        "fit_error_metrics_compared": int(
            best_simulation.get("fit_error_metrics_compared", 0) or 0
        ),
        "selected_seed_names": list(selected_candidate.get("seed_names", []) or []),
        "selected_skill_names": list(selected_candidate.get("skill_names", []) or []),
        "kpi_delta": kpi_delta,
    }


def _format_metric_value(value: float | None) -> str:
    if value is None:
        return "n/a"
    rounded = round(float(value), 6)
    if rounded.is_integer():
        return str(int(rounded))
    return str(rounded)


def _kpi_lines(baseline_kpis: Mapping[str, Any]) -> list[str]:
    lines = ["Canonical baseline KPI targets:"]
    for key in CANONICAL_KPIS:
        value = _to_float(dict(baseline_kpis).get(key))
        if value is None:
            continue
        lines.append(f"- {key} = {_format_metric_value(value)}")
    return lines


def _parameter_guidance_lines(
    config: Mapping[str, Any], adapter_metadata: Mapping[str, Any]
) -> list[str]:
    simulation = dict(adapter_metadata.get("simulation", {}) or {})
    keys = list(config.get("parameter_targets", []) or [])
    lines = ["Parameter-surface guidance (keep canonical runtime keys/units):"]
    evidence_only: list[str] = []

    def _resolved_target_value(key: str) -> Any:
        if key == "network_latency_ms":
            direct = _to_float(simulation.get("network_latency_ms"))
            if direct is not None:
                return direct
            delay_seconds = _to_float(simulation.get("block_propagation_delay_sec"))
            return None if delay_seconds is None else delay_seconds * 1000.0
        if key == "base_tx_per_tick":
            direct = _to_float(simulation.get("base_tx_per_tick"))
            if direct is not None:
                return direct
            return _to_float(simulation.get("tx_rate_tps"))
        return simulation.get(key)

    for key in keys:
        value = _resolved_target_value(str(key))
        mapping = _CANONICAL_PARAMETER_TARGETS.get(str(key))
        if mapping is None:
            if value is not None:
                rendered = (
                    json.dumps(value, sort_keys=True)
                    if isinstance(value, (dict, list))
                    else str(value)
                )
                evidence_only.append(f"- {key}: evidence anchor {rendered}")
            continue
        canonical_key, units = mapping
        rendered_value = value
        if rendered_value is None:
            continue
        rendered = (
            json.dumps(rendered_value, sort_keys=True)
            if isinstance(rendered_value, (dict, list))
            else str(rendered_value)
        )
        lines.append(f"- {canonical_key}: target around {rendered} {units}".rstrip())
    if evidence_only:
        lines.extend(
            [
                "",
                "Evidence-only anchors (do not treat these as canonical runtime keys):",
                *evidence_only,
            ]
        )
    return lines


def _runtime_horizon_lines(
    *,
    stage2_requirements: Mapping[str, Any],
    adapter_metadata: Mapping[str, Any],
) -> list[str]:
    max_ticks = _to_positive_int(dict(stage2_requirements).get("max_ticks"))
    if max_ticks is None:
        return []
    sim_time_sec = _to_float(
        dict(dict(adapter_metadata).get("simulation", {}) or {}).get("sim_time_sec")
    )
    lines = [
        "",
        "Stage 2 runtime horizon (hard requirement):",
        f"- max_ticks = {max_ticks}",
        f"- duration_ticks = {max_ticks}",
        "- Treat this as an evaluation/runtime control, not as a tunable model parameter.",
    ]
    if sim_time_sec is not None:
        lines.append(f"- reference_sim_time_sec = {_format_metric_value(sim_time_sec)}")
    return lines


def _canonical_kpi_section() -> list[str]:
    lines = [
        "== CANONICAL KPI VOCABULARY (REQUIRED) ==",
        "",
        "The DT runtime emits exactly these KPI names:",
    ]
    for index, key in enumerate(CANONICAL_KPIS, start=1):
        lines.append(f"{index}. {key}")
    lines.extend(
        [
            "",
            "Hard rules:",
            '- primary_progress_metric MUST be the literal string "blocksim_fit_error".',
            "- objective_specs and acceptance rules must reference only the canonical KPI names above or blocksim_fit_error.",
            "- acceptance_rules must use structured objects with all_of / any_of lists.",
        ]
    )
    return lines


def _acceptance_rule_section() -> list[str]:
    return [
        "",
        "== ACCEPTANCE RULE FORMAT (REQUIRED STRUCTURED SCHEMA) ==",
        "",
        "Use JSON objects of the form {name, metric, op, value}. Do not emit plain-string rules.",
        "Example:",
        '{ "all_of": [ {"name": "enough_blocks_sampled", "metric": "blocks", "op": ">=", "value": 25} ], "any_of": [] }',
    ]


def _prior_feedback_lines(feedback: Mapping[str, Any]) -> list[str]:
    lines = [
        "",
        "Prior best KPI deltas (use this as external feedback, not as a hard constraint):",
        "",
        "| KPI | baseline | prior_best | delta |",
        "|---|---:|---:|---:|",
    ]
    for key in CANONICAL_KPIS:
        entry = dict(dict(feedback.get("kpi_delta", {}) or {}).get(key, {}) or {})
        if not entry:
            continue
        lines.append(
            "| "
            + key
            + " | "
            + _format_metric_value(_to_float(entry.get("baseline")))
            + " | "
            + _format_metric_value(_to_float(entry.get("candidate")))
            + " | "
            + _format_metric_value(_to_float(entry.get("delta")))
            + " |"
        )
    selected_seed_names = list(feedback.get("selected_seed_names", []) or [])
    if selected_seed_names:
        lines.append("")
        lines.append("Previous best seed bundles: " + ", ".join(selected_seed_names))
    return lines


def _outer_loop_lines(feedback: Mapping[str, Any]) -> list[str]:
    selected_skill_names = list(feedback.get("selected_skill_names", []) or [])
    lines = [
        "",
        "Outer-loop history note:",
        "- Reuse the prior best as context but continue authoring a fresh request-native candidate.",
    ]
    if selected_skill_names:
        lines.append(
            "- Previous best explicit skills: " + ", ".join(selected_skill_names)
        )
    return lines


def _request_text(
    *,
    config: Mapping[str, Any],
    tier: str,
    phase: str,
    baseline_kpis: Mapping[str, Any],
    blocksim_spec: Mapping[str, Any],
    adapter_metadata: Mapping[str, Any],
    protocol_context_text: str,
    trace_summary: Mapping[str, Any] | None,
    stage2_requirements: Mapping[str, Any],
    tier_profile: Mapping[str, Any],
    prior_feedback: Mapping[str, Any] | None,
) -> str:
    modules = ", ".join(
        str(item) for item in list(config.get("required_modules", []) or [])
    )
    label = str(config.get("label", config.get("config_id", "part1_v3"))).strip()
    lines = [
        f"Part 1 v3 request-native calibration ({phase}, {tier}) for {label}.",
        "",
        f"Calibrate an Ethereum proof-of-work mempool digital twin against the attached BlockSim evidence for config `{config['config_id']}`.",
        f"Use chain_profile `{config.get('chain_profile', 'evm_pow')}` and include at least these modules: {modules}.",
        "The goal is to minimize blocksim_fit_error while preserving canonical metric comparability against the attached baseline KPI artifact.",
        "",
        "BlockSim evidence summary:",
        f"- model = {blocksim_spec.get('model', 'unknown')}",
        f"- interval_sec = {dict(blocksim_spec.get('consensus', {}) or {}).get('interval_sec')}",
        f"- block_propagation_delay_sec = {dict(blocksim_spec.get('consensus', {}) or {}).get('block_propagation_delay_sec')}",
        f"- tx_rate_tps = {dict(blocksim_spec.get('tx_model', {}) or {}).get('rate')}",
        f"- block_gas_limit = {dict(blocksim_spec.get('tx_model', {}) or {}).get('block_gas_limit')}",
        f"- has_uncles = {dict(blocksim_spec.get('raw', {}) or {}).get('hasUncles')}",
        "",
        "Please propose:",
        "1. A request-native DT skeleton rooted in evm_pow.",
        "2. Parameter bounds for NSGA-II informed by the attached BlockSim artifacts.",
        "3. Objective specs and acceptance rules that preserve canonical KPI comparability.",
        "4. Constraints appropriate for PoW mempool calibration.",
        "",
    ]
    lines.extend(_kpi_lines(baseline_kpis))
    lines.extend(
        _runtime_horizon_lines(
            stage2_requirements=stage2_requirements,
            adapter_metadata=adapter_metadata,
        )
    )
    if bool(tier_profile.get("include_protocol_context", False)):
        lines.extend(
            [
                "",
                "Protocol context excerpt:",
                protocol_context_text.strip(),
            ]
        )
    if trace_summary is not None:
        lines.extend(
            [
                "",
                "Trace summary evidence:",
                f"- block_count = {trace_summary.get('block_count')}",
                f"- observed_duration_sec = {trace_summary.get('observed_duration_sec')}",
                f"- tx_count_avg = {trace_summary.get('tx_count_avg')}",
            ]
        )
    if bool(tier_profile.get("include_seed_guidance", False)):
        suggested_seeds = ", ".join(
            str(item) for item in list(config.get("suggested_seed_names", []) or [])
        )
        lines.extend(
            [
                "",
                "Suggested seed bundles:",
                f"- {suggested_seeds}",
            ]
        )
        lines.extend(_parameter_guidance_lines(config, adapter_metadata))
    if prior_feedback is not None:
        lines.extend(_prior_feedback_lines(prior_feedback))
        if bool(tier_profile.get("include_outer_loop_history", False)):
            lines.extend(_outer_loop_lines(prior_feedback))
    lines.extend([""] + _canonical_kpi_section() + _acceptance_rule_section())
    return "\n".join(lines).strip() + "\n"


def build_request_plan(
    config_path_or_id: str | Path,
    tier: str,
    *,
    seed: int,
    phase: str = "exploratory",
    config_dir: str | Path = DEFAULT_CONFIG_DIR,
    tier_path: str | Path = DEFAULT_TIER_PATH,
    request_dir: str | Path | None = None,
    prior_run_root: str | Path | None = None,
) -> dict[str, Any]:
    tier_name = str(tier).strip().upper()
    if tier_name not in TIER_ORDER:
        raise ValueError(f"unknown_tier:{tier}")
    tier_profiles = load_tier_profiles(tier_path)
    if tier_name not in tier_profiles:
        raise ValueError(f"missing_tier_profile:{tier_name}")
    config = load_experiment_config(config_path_or_id, config_dir=config_dir)
    tier_profile = dict(tier_profiles[tier_name] or {})
    paths = _source_paths(config)
    baseline_kpis = read_json(paths["baseline_kpis"])
    blocksim_spec = read_json(paths["blocksim_spec"])
    adapter_metadata = read_json(paths["adapter_metadata"])
    attachments = [
        str(paths["baseline_kpis"].resolve()),
        str(paths["blocksim_spec"].resolve()),
        str(paths["adapter_metadata"].resolve()),
    ]

    request_root = Path(request_dir).resolve() if request_dir is not None else None
    trace_summary_path: Path | None = None
    prior_feedback_path: Path | None = None
    trace_summary = None
    if bool(tier_profile.get("include_trace_summary", False)):
        trace_summary = _trace_summary(paths["trace"])
        if request_root is not None:
            trace_summary_path = write_json(
                request_root / "trace_summary.json", trace_summary
            )
            attachments.append(str(trace_summary_path.resolve()))
    if bool(tier_profile.get("include_protocol_context", False)):
        attachments.append(str(paths["protocol_context"].resolve()))

    prior_feedback = None
    if (
        bool(tier_profile.get("include_prior_feedback", False))
        and prior_run_root is not None
    ):
        prior_feedback = _prior_feedback(prior_run_root, baseline_kpis)
        if prior_feedback is not None and request_root is not None:
            prior_feedback_path = write_json(
                request_root / "prior_kpi_feedback.json", prior_feedback
            )

    protocol_context_text = (
        paths["protocol_context"].read_text(encoding="utf-8")
        if paths["protocol_context"].exists()
        else ""
    )
    stage2_requirements = _stage2_duration_requirements(
        adapter_metadata=adapter_metadata,
        baseline_kpis=baseline_kpis,
        trace_summary=trace_summary,
    )
    request_text = _request_text(
        config=config,
        tier=tier_name,
        phase=str(phase),
        baseline_kpis=baseline_kpis,
        blocksim_spec=blocksim_spec,
        adapter_metadata=adapter_metadata,
        protocol_context_text=protocol_context_text,
        trace_summary=trace_summary,
        stage2_requirements=stage2_requirements,
        tier_profile=tier_profile,
        prior_feedback=prior_feedback,
    )
    if request_root is not None:
        request_root.mkdir(parents=True, exist_ok=True)
        (request_root / "request_text.md").write_text(request_text, encoding="utf-8")

    tier_index = TIER_ORDER.index(tier_name) + 1
    skill_names = list(config.get("domain_skills", []) or []) if tier_index >= 3 else []
    return {
        "config_id": str(config.get("config_id", "")).strip(),
        "config_path": str(config["_config_path"]),
        "phase": str(phase),
        "tier": tier_name,
        "seed": int(seed),
        "request_text": request_text,
        "attachments": attachments,
        "skill_names": skill_names,
        "candidate_budget": int(tier_profile.get("candidate_budget", 1) or 1),
        "stage2_max_iterations": int(tier_profile.get("stage2_max_iterations", 3) or 3),
        "stage2_requirements": stage2_requirements,
        "repair_attempts": int(tier_profile.get("repair_attempts", 2) or 2),
        "reasoning_effort": str(tier_profile.get("reasoning_effort", "high")),
        "enable_stage2_redesign": bool(
            tier_profile.get("enable_stage2_redesign", False)
        ),
        "model": str(config.get("model", DEFAULT_MODEL)),
        "source_run_root": str(paths["source_run_root"].resolve()),
        "prior_run_root": (
            str(resolve_repo_path(prior_run_root).resolve())
            if prior_run_root is not None
            else None
        ),
        "supporting_artifacts": {
            "trace_summary_path": (
                str(trace_summary_path.resolve())
                if trace_summary_path is not None
                else None
            ),
            "prior_kpi_feedback_path": (
                str(prior_feedback_path.resolve())
                if prior_feedback_path is not None
                else None
            ),
        },
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build a tier-aware Part 1 v3 request-native request bundle."
    )
    parser.add_argument(
        "--config",
        required=True,
        help="Config id or path under paper_experiments/config/part1_v3",
    )
    parser.add_argument("--tier", required=True, choices=TIER_ORDER)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--phase", default="exploratory")
    parser.add_argument("--request-dir", default=None)
    parser.add_argument("--prior-run-root", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    payload = build_request_plan(
        args.config,
        args.tier,
        seed=int(args.seed),
        phase=str(args.phase),
        request_dir=args.request_dir,
        prior_run_root=args.prior_run_root,
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
