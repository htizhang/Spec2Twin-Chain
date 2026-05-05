from __future__ import annotations

# ruff: noqa: E402

import argparse
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.experiment_runner import (
    RequestNativeMethodologyInputs,
    run_request_native_methodology_iteration,
)
from dt_builder_backend.interfaces import WorkerRequest, WorkerResponse
from dt_builder_backend.packages import (
    compile_skeleton_package,
    run_preflight,
    write_authored_package,
    write_compiled_package,
)
from dt_builder_backend.packages.pipeline import (
    run_stage1_package_pipeline,
    run_stage2_package_pipeline,
)

try:  # pragma: no cover - import shape depends on execution mode
    from .blocksim_adapter import load_adapter_config, run_adapter
except ImportError:  # pragma: no cover - script execution fallback
    from blocksim_adapter import load_adapter_config, run_adapter

PART1_REQUEST_NATIVE_SKILL_NAMES: tuple[str, ...] = (
    'part1-evm-pow-calibration',
    'reference-family-evm-pow',
    'blockchain-mempool-modeling',
    'blockchain-component-catalog',
    'evaluation-normalization',
)


def _part1_skill_invocations() -> tuple[str, ...]:
    return tuple(f'${name}' for name in PART1_REQUEST_NATIVE_SKILL_NAMES)


def _part1_skill_prompt_block() -> str:
    invocations = ', '.join(_part1_skill_invocations())
    return (
        'Use these Codex skills for this request-native Part 1 run: '
        f'{invocations}. Treat them as the active paper-experiment skill set; '
        'use the Part 1 calibration skill for BlockSim grounding, the EVM-PoW '
        'reference-family skill for protocol defaults, the mempool/component '
        'catalog skills for runtime structure, and evaluation-normalization for '
        'KPI/scoring terminology.'
    )


def _with_part1_skill_requirements(
    requirements: Mapping[str, Any],
) -> dict[str, Any]:
    payload = copy.deepcopy(dict(requirements or {}))
    payload['selected_skill_names'] = list(PART1_REQUEST_NATIVE_SKILL_NAMES)
    payload['selected_skills'] = list(PART1_REQUEST_NATIVE_SKILL_NAMES)
    payload['explicit_skill_invocations'] = list(_part1_skill_invocations())
    return payload


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, dict):
        raise ValueError(f'JSON object required: {path}')
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding='utf-8')


def _deep_merge(base: dict[str, Any], incoming: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in incoming.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, Mapping):
            _deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def _format_exemplar_block(archive: list[dict[str, Any]], top_k: int) -> str:
    """Algorithm 2 / METHODOLOGY.md §2.3: serialize top-K archive exemplars as
    an in-context-learning trajectory the upper-level LLM can attend to.

    Single-objective Part 1 uses J_fit as the scalarized utility, so top-K
    selection reduces to ascending sort by ``blocksim_fit_error``.
    """
    if not archive or top_k <= 0:
        return ''
    ranked = sorted(
        archive,
        key=lambda entry: float(entry.get('fit_error', float('inf'))),
    )[: max(1, int(top_k))]
    lines: list[str] = [
        '',
        '## Prior iteration archive (Algorithm 2 / Section 2.3 exemplars)',
        '',
        'Use the trajectory below to refine the next architecture. Each row '
        'lists what was authored, what NSGA-II calibrated within those bounds, '
        'and the realised fit/KPI gap against BlockSim baseline. Lower '
        'blocksim_fit_error is better.',
        '',
    ]
    for rank, entry in enumerate(ranked, start=1):
        bounds = dict(entry.get('parameter_bounds', {}) or {})
        kpis = dict(entry.get('dt_kpis', {}) or {})
        lines.append(f'### Exemplar {rank} (iteration {entry.get("iteration")})')
        lines.append('')
        lines.append(f'- blocksim_fit_error: {entry.get("fit_error"):.4f}')
        lines.append(f'- best_iteration_index: {entry.get("best_iteration_index")}')
        if bounds:
            bound_lines = ', '.join(
                f'{key}: {tuple(value) if isinstance(value, (list, tuple)) else value}'
                for key, value in sorted(bounds.items())
            )
            lines.append(f'- parameter_bounds authored: {{{bound_lines}}}')
        for kpi_name in (
            'tps',
            'tx_avg_per_block',
            'uncle_rate',
            'block_time_avg',
            'block_time_p95',
        ):
            if kpi_name in kpis:
                lines.append(f'- realised {kpi_name}: {kpis[kpi_name]}')
        lines.append('')
    return '\n'.join(lines)


def _load_resolved_requirements(
    config: Mapping[str, Any],
    output_dir: Path,
    *,
    archive: list[dict[str, Any]] | None = None,
    top_k_exemplars: int = 3,
) -> tuple[dict[str, Any], Path]:
    paths = dict(config.get('paths', {}) or {})
    requirements_path = Path(str(paths['requirements']))
    template_path = Path(str(paths.get('resolved_requirements_template') or requirements_path))
    protocol_context_path = Path(str(paths['protocol_context']))

    base = _read_json(requirements_path)
    resolved = _read_json(template_path) if template_path.exists() else {}
    resolved = _deep_merge(resolved, base)
    paper_context = dict(resolved.get('paper_context', {}) or {})
    base_context = protocol_context_path.read_text(encoding='utf-8')
    exemplar_block = _format_exemplar_block(archive or [], top_k_exemplars)
    paper_context['protocol_context_markdown'] = base_context + exemplar_block
    resolved['paper_context'] = paper_context

    resolved_path = output_dir / 'resolved_requirements.json'
    _write_json(resolved_path, resolved)
    return resolved, resolved_path


def _request_native_attachments(
    *,
    adapter_result: Mapping[str, Any],
    requirements_path: Path,
) -> tuple[str, ...]:
    return (
        str(Path(str(adapter_result['blocksim_spec_path']))),
        str(Path(str(adapter_result['inputs_config_path']))),
        str(Path(str(adapter_result['trace_path']))),
        str(Path(str(adapter_result['baseline_kpis_path']))),
        str(requirements_path),
    )


def _stage1_request_text(
    *,
    resolved_requirements: Mapping[str, Any],
    duration: int | str,
    mode: str,
    skip_calibration: bool,
) -> str:
    paper_context = dict(resolved_requirements.get('paper_context', {}) or {})
    protocol_context = str(paper_context.get('protocol_context_markdown', '')).strip()
    context_block = f"\n\nProtocol context and prior exemplars:\n{protocol_context}" if protocol_context else ''
    reference_summary = _stage1_reference_summary(resolved_requirements)
    skill_prompt = _part1_skill_prompt_block()
    return (
        f'{skill_prompt} '
        'Build a request-native Part 1 Ethereum-PoW BlockSim calibration '
        'SkeletonPackage for the paper_experiments Part 1 benchmark. Use the '
        'attached raw BlockSim specification, trace, baseline KPIs, and resolved '
        'requirements as evidence. Preserve the requested chain_profile, '
        'enabled_modules, parameter_bounds, objectives, constraints, and '
        'primary_progress_metric so Stage 2 can run NSGA-II calibration on the '
        'compiled package. Preserve machine-readable blocksim_reference, '
        'component_overrides, target_kpis, and evaluation_targets in the authored '
        'ProblemFormulation/DesignBrief/scoring intent; do not leave reference '
        'facts only in prose. In particular, retain reference_tx_rate_tps, '
        'reference_sim_time_sec, propagation delays, hash-power split, and all '
        'baseline KPI target names/values. Treat the target as a bounded aggregate '
        'calibration experiment, not an exact BlockSim-equivalent runtime. Do not '
        'introduce PBS/MEV or unsupported custom semantics unless the requirements ask for '
        f'them. mode={mode}; duration={duration}; skip_calibration={bool(skip_calibration)}.'
        f' Reference fact summary: {reference_summary}.'
        f'{context_block}'
    )


def _build_request_manifest(
    *,
    adapter_result: Mapping[str, Any],
    requirements_path: Path,
    attachments: tuple[str, ...],
    request_text: str,
    mode: str,
    output_dir: Path,
    duration: int | str,
    skip_calibration: bool,
) -> Path:
    payload = {
        'pipeline_surface': 'request_native',
        'blocksim_spec': str(adapter_result['blocksim_spec_path']),
        'inputs_config': str(adapter_result['inputs_config_path']),
        'trace': str(adapter_result['trace_path']),
        'baseline_kpis': str(adapter_result['baseline_kpis_path']),
        'requirements': str(requirements_path),
        'attachments': list(attachments),
        'request_text': request_text,
        'duration': duration,
        'skip_calibration': bool(skip_calibration),
        'use_llm': bool(mode == 'author'),
        'selected_skill_names': list(PART1_REQUEST_NATIVE_SKILL_NAMES),
        'selected_skills': list(PART1_REQUEST_NATIVE_SKILL_NAMES),
        'explicit_skill_invocations': list(_part1_skill_invocations()),
    }
    stale_structured_manifest = output_dir / 'structured_stage1_manifest.json'
    if stale_structured_manifest.exists():
        stale_structured_manifest.unlink()
    manifest_path = output_dir / 'request_stage1_manifest.json'
    _write_json(manifest_path, payload)
    return manifest_path


def _stage1_benchmark_metadata(
    *,
    mode: str,
    duration: int | str,
    skip_calibration: bool,
) -> dict[str, Any]:
    return {
        'paper_experiment': 'part1_calibration',
        'pipeline_surface': 'request_native',
        'mode': mode,
        'duration': duration,
        'skip_calibration': bool(skip_calibration),
    }


def _part1_problem_payload(
    *,
    resolved_requirements: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
) -> dict[str, Any]:
    objectives = dict(resolved_requirements.get('objectives', {}) or {})
    if not objectives:
        objectives = {'blocksim_fit_error': 1.0}
    primary_metric = str(
        resolved_requirements.get('primary_progress_metric')
        or next(iter(objectives.keys()), 'blocksim_fit_error')
    )
    constraints = list(resolved_requirements.get('constraints', []) or [])
    return {
        'summary': (
            'Request-native Part 1 BlockSim calibration problem: author a bounded '
            'Ethereum proof-of-work digital-twin package whose Stage 2 optimizer '
            'minimizes aggregate BlockSim fit error against the attached baseline.'
        ),
        'chain_profile': str(resolved_requirements.get('chain_profile', 'evm_pow')),
        'requested_capabilities': [
            'ingest BlockSim artifacts as evidence',
            'preserve authored parameter bounds for calibration',
            'compare digital-twin KPIs with BlockSim baseline KPIs',
        ],
        'enabled_modules': list(resolved_requirements.get('enabled_modules', []) or []),
        'component_overrides': dict(resolved_requirements.get('component_overrides', {}) or {}),
        'parameter_bounds': dict(resolved_requirements.get('parameter_bounds', {}) or {}),
        'discrete_choices': list(resolved_requirements.get('discrete_choices', []) or []),
        'objectives': objectives,
        'constraints': constraints,
        'interaction_template': str(
            resolved_requirements.get('interaction_template') or 'default_timeline'
        ),
        'assumptions': [
            'The attached BlockSim trace and baseline KPIs define the calibration evidence surface.',
            'The runtime remains a bounded aggregate approximation rather than an exact BlockSim-equivalent simulator.',
            'Stage 2 owns numeric calibration; Stage 1 owns request interpretation and package authoring.',
        ],
        'unresolved_gaps': [],
        'evidence_confidence': 0.95,
        'component_intents': [],
        'scoring_intent': {
            'objectives': {
                primary_metric: {
                    'name': primary_metric,
                    'metric': primary_metric,
                    'expression': (
                        'raw.blocksim_fit_error'
                        if primary_metric == 'blocksim_fit_error'
                        else f'dt_kpis.{primary_metric}'
                    ),
                    'weight': float(objectives.get(primary_metric, 1.0) or 1.0),
                    'direction': 'min',
                    'target': primary_metric,
                }
            },
            'primary_progress_metric': primary_metric,
            'constraints': constraints,
            'targets': dict(baseline_kpis),
        },
    }


class _Part1ReplayWorker:
    """Deterministic WorkerClient for replay-mode request-native intake.

    Replay mode must still exercise the request-native Stage-0/Stage-1 surface;
    this worker supplies the same JSON contract a live Codex worker would return
    without requiring credentials or networked model calls.
    """

    def __init__(
        self,
        *,
        resolved_requirements: Mapping[str, Any],
        baseline_kpis: Mapping[str, Any],
    ) -> None:
        self._worker_payload = _part1_problem_payload(
            resolved_requirements=resolved_requirements,
            baseline_kpis=baseline_kpis,
        )
        self._verifier_payload = {
            'verdict': 'PASS',
            'confidence': 0.95,
            'required_fixes': [],
            'strengths': ['Deterministic Part 1 replay payload satisfies request-native intake schema.'],
            'metadata': {'replay': True, 'paper_experiment': 'part1_calibration'},
        }

    def invoke(self, request: WorkerRequest) -> WorkerResponse:
        role = str(request.metadata.get('role', '')).strip()
        if role == 'stage0_evaluation_verifier':
            payload = self._verifier_payload
        else:
            payload = self._worker_payload
        return WorkerResponse(
            worker='part1_replay',
            text=json.dumps(payload, sort_keys=True),
            success=True,
            session_id='part1-replay-session',
            metadata={
                'task_kind': request.task_kind,
                'role': role,
                'replay': True,
            },
        )


def _create_replay_worker_runtime(
    *,
    resolved_requirements: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    runtime_root: Path,
) -> SimpleNamespace:
    return SimpleNamespace(
        worker_name='part1_replay',
        client=_Part1ReplayWorker(
            resolved_requirements=resolved_requirements,
            baseline_kpis=baseline_kpis,
        ),
        bundle_paths=(),
        bundle_manifest_path=None,
        runtime_root=str(runtime_root),
    )


def _duration_value(config: Mapping[str, Any], adapter_result: Mapping[str, Any]) -> int | str:
    duration = (
        dict(config.get('stage1', {}) or {}).get('duration', 'trace_block_count')
    )
    if duration == 'trace_block_count':
        return int(adapter_result.get('trace_block_count', 1) or 1)
    return duration


def _with_duration_requirements(
    requirements: Mapping[str, Any],
    *,
    duration: int | str,
) -> dict[str, Any]:
    hydrated = copy.deepcopy(dict(requirements))
    try:
        duration_ticks = int(duration)
    except (TypeError, ValueError):
        return hydrated
    if duration_ticks <= 0:
        return hydrated
    hydrated['max_ticks'] = duration_ticks
    hydrated['duration_ticks'] = duration_ticks
    hydrated.setdefault('trace_block_count', duration_ticks)
    return hydrated


def _first_present(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def _maybe_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _maybe_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _compact_dict(payload: Mapping[str, Any]) -> dict[str, Any]:
    compact: dict[str, Any] = {}
    for key, value in payload.items():
        if value is None:
            continue
        if isinstance(value, Mapping):
            nested = _compact_dict(value)
            if nested:
                compact[str(key)] = nested
        elif isinstance(value, list):
            filtered = [item for item in value if item is not None]
            if filtered:
                compact[str(key)] = filtered
        else:
            compact[str(key)] = value
    return compact


def _adapter_metadata(adapter_result: Mapping[str, Any]) -> dict[str, Any]:
    metadata_path = adapter_result.get('metadata_path')
    if metadata_path is None:
        return {}
    path = Path(str(metadata_path))
    if not path.exists():
        return {}
    return _read_json(path)


def _hash_power_distribution(*node_sets: Any) -> list[float]:
    for nodes in node_sets:
        if not isinstance(nodes, list):
            continue
        values: list[float] = []
        for item in nodes:
            if not isinstance(item, Mapping):
                continue
            parsed = _maybe_float(item.get('hash_power'))
            if parsed is not None:
                values.append(parsed)
        if values:
            return values
    return []


def _blocksim_reference_payload(
    *,
    adapter_result: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    duration: int | str,
) -> dict[str, Any]:
    spec = _read_json(Path(str(adapter_result['blocksim_spec_path'])))
    metadata = _adapter_metadata(adapter_result)
    raw = dict(spec.get('raw', {}) or {})
    consensus = dict(spec.get('consensus', {}) or {})
    tx_model = dict(spec.get('tx_model', {}) or {})
    simulation = dict(metadata.get('simulation', {}) or {})
    captured = dict(metadata.get('captured_input_config', {}) or {})
    delay_mapping = dict(metadata.get('delay_mapping', {}) or {})

    block_interval_sec = _maybe_float(
        _first_present(
            consensus.get('interval_sec'),
            simulation.get('block_interval_sec'),
            captured.get('Binterval'),
        )
    )
    block_propagation_delay_sec = _maybe_float(
        _first_present(
            consensus.get('block_propagation_delay_sec'),
            simulation.get('block_propagation_delay_sec'),
            raw.get('Bdelay'),
            captured.get('Bdelay'),
        )
    )
    tx_propagation_delay_sec = _maybe_float(
        _first_present(
            tx_model.get('tx_delay_sec'),
            simulation.get('tx_propagation_delay_sec'),
            raw.get('Tdelay'),
            captured.get('Tdelay'),
        )
    )
    network_latency_ms = _maybe_float(delay_mapping.get('network_latency_ms'))
    if network_latency_ms is None and block_propagation_delay_sec is not None:
        network_latency_ms = block_propagation_delay_sec * 1000.0

    return _compact_dict(
        {
            'source': {
                'blocksim_spec_path': str(adapter_result['blocksim_spec_path']),
                'baseline_kpis_path': str(adapter_result['baseline_kpis_path']),
                'trace_path': str(adapter_result['trace_path']),
                'adapter_metadata_path': adapter_result.get('metadata_path'),
            },
            'model': spec.get('model'),
            'consensus': {
                'type': _first_present(consensus.get('type'), 'proof_of_work'),
                'block_interval_sec': block_interval_sec,
                'max_uncles': _maybe_int(
                    _first_present(
                        consensus.get('max_uncles'),
                        simulation.get('max_uncles'),
                        raw.get('Buncles'),
                        captured.get('Buncles'),
                    )
                ),
                'uncle_generations': _maybe_int(
                    _first_present(
                        simulation.get('uncle_generations'),
                        raw.get('Ugenerations'),
                        captured.get('Ugenerations'),
                    )
                ),
                'uncle_reward_eth': _maybe_float(
                    _first_present(
                        simulation.get('uncle_reward_eth'),
                        raw.get('Ureward'),
                        captured.get('Ureward'),
                    )
                ),
                'uncle_inclusion_reward_eth': _maybe_float(
                    _first_present(
                        simulation.get('uncle_inclusion_reward_eth'),
                        raw.get('UIreward'),
                        captured.get('UIreward'),
                    )
                ),
            },
            'network': {
                'block_propagation_delay_sec': block_propagation_delay_sec,
                'tx_propagation_delay_sec': tx_propagation_delay_sec,
                'network_latency_ms': network_latency_ms,
            },
            'transactions': {
                'tx_rate_tps': _maybe_float(
                    _first_present(
                        tx_model.get('rate'),
                        simulation.get('tx_rate_tps'),
                        captured.get('Tn'),
                    )
                ),
                'tx_size_mb': _maybe_float(
                    _first_present(
                        tx_model.get('size_mb'),
                        simulation.get('tx_size_mb'),
                        captured.get('Tsize'),
                    )
                ),
                'tx_technique': _first_present(
                    tx_model.get('technique'),
                    simulation.get('tx_technique'),
                    captured.get('Ttechnique'),
                ),
                'block_gas_limit': _maybe_int(
                    _first_present(
                        tx_model.get('block_gas_limit'),
                        simulation.get('block_gas_limit'),
                        raw.get('Blimit'),
                        captured.get('Blimit'),
                    )
                ),
            },
            'execution': {
                'block_size_mb': _maybe_float(
                    _first_present(
                        spec.get('block_size_mb'),
                        simulation.get('block_size_mb'),
                        captured.get('Bsize'),
                    )
                ),
                'block_reward_eth': _maybe_float(
                    _first_present(
                        simulation.get('block_reward_eth'),
                        raw.get('Breward'),
                        captured.get('Breward'),
                    )
                ),
            },
            'mining': {
                'hash_power_distribution': _hash_power_distribution(
                    raw.get('nodes'),
                    simulation.get('nodes'),
                    captured.get('nodes'),
                ),
            },
            'simulation': {
                'sim_time_sec': _maybe_float(
                    _first_present(
                        spec.get('sim_time_sec'),
                        simulation.get('sim_time_sec'),
                        captured.get('simTime'),
                    )
                ),
                'runs': _maybe_int(
                    _first_present(spec.get('runs'), simulation.get('runs'), captured.get('Runs'))
                ),
                'seed': _maybe_int(_first_present(metadata.get('seed'), simulation.get('seed'))),
                'trace_block_count': _maybe_int(
                    _first_present(adapter_result.get('trace_block_count'), metadata.get('trace_block_count'), duration)
                ),
            },
            'target_kpis': dict(baseline_kpis),
        }
    )


def _reference_component_overrides(reference: Mapping[str, Any]) -> dict[str, Any]:
    consensus = dict(reference.get('consensus', {}) or {})
    network = dict(reference.get('network', {}) or {})
    transactions = dict(reference.get('transactions', {}) or {})
    execution = dict(reference.get('execution', {}) or {})
    mining = dict(reference.get('mining', {}) or {})
    target_kpis = dict(reference.get('target_kpis', {}) or {})
    return _compact_dict(
        {
            'consensus': {
                'component': 'consensus',
                'intent': 'proof_of_work calibration target with aggregate block production and uncle-aware behavior',
                'fixed_context': {
                    'consensus_technique': 'pow',
                    'reference_interval_sec': consensus.get('block_interval_sec'),
                    'reference_max_uncles': consensus.get('max_uncles'),
                    'reference_uncle_generations': consensus.get('uncle_generations'),
                    'reference_uncle_reward_eth': consensus.get('uncle_reward_eth'),
                    'reference_uncle_inclusion_reward_eth': consensus.get('uncle_inclusion_reward_eth'),
                },
            },
            'mempool': {
                'component': 'mempool',
                'intent': 'feed transaction demand from the BlockSim offered transaction rate so throughput KPIs are not only inferred from aggregate targets',
                'fixed_context': {
                    'reference_tx_rate_tps': transactions.get('tx_rate_tps'),
                },
            },
            'execution': {
                'component': 'execution',
                'intent': 'gas-limited transaction inclusion calibrated to baseline throughput',
                'fixed_context': {
                    'reference_block_gas_limit': transactions.get('block_gas_limit'),
                    'reference_block_size_mb': execution.get('block_size_mb'),
                    'reference_tx_size_mb': transactions.get('tx_size_mb'),
                    'reference_block_reward_eth': execution.get('block_reward_eth'),
                },
            },
            'network': {
                'component': 'network',
                'intent': 'preserve propagation-delay evidence needed for uncle/stale activity and mempool convergence',
                'fixed_context': {
                    'reference_block_propagation_delay_sec': network.get('block_propagation_delay_sec'),
                    'reference_tx_delay_sec': network.get('tx_propagation_delay_sec'),
                    'reference_network_latency_ms': network.get('network_latency_ms'),
                },
            },
            'mining': {
                'component': 'mining',
                'intent': 'represent aggregate hash-power competition from the reference miner mix rather than per-node exact replay',
                'fixed_context': {
                    'reference_hash_power_distribution': mining.get('hash_power_distribution'),
                },
            },
            'telemetry': {
                'component': 'telemetry',
                'intent': 'emit KPI outputs comparable to every benchmark target dimension',
                'fixed_context': {
                    'target_kpis': sorted(str(key) for key in target_kpis.keys()),
                    'baseline_kpis': target_kpis,
                },
            },
        }
    )


def _with_blocksim_reference_requirements(
    requirements: Mapping[str, Any],
    *,
    adapter_result: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any],
    duration: int | str,
) -> dict[str, Any]:
    hydrated = copy.deepcopy(dict(requirements))
    reference = _blocksim_reference_payload(
        adapter_result=adapter_result,
        baseline_kpis=baseline_kpis,
        duration=duration,
    )
    hydrated['blocksim_reference'] = reference
    hydrated['target_kpis'] = dict(baseline_kpis)
    hydrated['evaluation_targets'] = {
        'source': 'blocksim_baseline_kpis',
        'primary_progress_metric': str(hydrated.get('primary_progress_metric', 'blocksim_fit_error')),
        'kpi_names': sorted(str(key) for key in baseline_kpis.keys()),
        'kpi_values': dict(baseline_kpis),
    }
    generated_overrides = _reference_component_overrides(reference)
    component_overrides = copy.deepcopy(generated_overrides)
    _deep_merge(component_overrides, dict(hydrated.get('component_overrides', {}) or {}))
    hydrated['component_overrides'] = component_overrides
    return hydrated


def _stage1_reference_summary(resolved_requirements: Mapping[str, Any]) -> str:
    reference = dict(resolved_requirements.get('blocksim_reference', {}) or {})
    simulation = dict(reference.get('simulation', {}) or {})
    transactions = dict(reference.get('transactions', {}) or {})
    network = dict(reference.get('network', {}) or {})
    target_kpis = dict(resolved_requirements.get('target_kpis', {}) or {})
    facts = {
        'reference_tx_rate_tps': transactions.get('tx_rate_tps'),
        'reference_sim_time_sec': simulation.get('sim_time_sec'),
        'reference_trace_block_count': simulation.get('trace_block_count'),
        'reference_block_propagation_delay_sec': network.get('block_propagation_delay_sec'),
        'reference_tx_delay_sec': network.get('tx_propagation_delay_sec'),
        'target_kpi_names': sorted(str(key) for key in target_kpis.keys()),
    }
    compact = _compact_dict(facts)
    return json.dumps(compact, sort_keys=True) if compact else '{}'


def _run_author_preflight(
    *,
    worker: str,
    input_paths: list[str],
    output_dir: Path,
    resolved_requirements: Mapping[str, Any],
) -> dict[str, Any]:
    report = run_preflight(
        worker=worker,
        input_paths=input_paths,
        output_dir=str(output_dir),
        require_worker=True,
        explicit_requirements=resolved_requirements,
        compiled_runtime_requirements={},
    )
    if not bool(report.get('ok', False)):
        raise RuntimeError(
            'part1_author_preflight_failed:'
            + ';'.join(str(item) for item in report.get('failures', []))
        )
    return report


def _write_stage2_outputs(stage2_dir: Path, stage2_result: Any) -> None:
    stage2_dir.mkdir(parents=True, exist_ok=True)
    write_authored_package(stage2_result.final_package, stage2_dir / 'final_package')
    write_compiled_package(stage2_result.final_compiled_artifacts, stage2_dir / 'final_package')

    package_revisions_root = stage2_dir / 'package_revisions'
    for revision, package in sorted(stage2_result.package_revisions.items()):
        revision_dir = package_revisions_root / f'rev_{int(revision)}'
        write_authored_package(package, revision_dir)
        artifacts = (
            stage2_result.final_compiled_artifacts
            if int(revision) == int(stage2_result.final_package.revision)
            else compile_skeleton_package(package)
        )
        write_compiled_package(artifacts, revision_dir)

    best_simulation = dict(stage2_result.best_simulation or {})
    _write_json(stage2_dir / 'summary.json', stage2_result.summary)
    _write_json(stage2_dir / 'best_simulation.json', best_simulation)
    _write_json(stage2_dir / 'dt_kpis.json', dict(best_simulation.get('dt_kpis', {}) or {}))
    (stage2_dir / 'dt_block_history.json').write_text(
        json.dumps(best_simulation.get('dt_block_history', []), indent=2, sort_keys=True),
        encoding='utf-8',
    )


def _run_single_iteration(
    *,
    config: Mapping[str, Any],
    iter_dir: Path,
    adapter_result: Mapping[str, Any],
    duration: int | str,
    stage1_cfg: Mapping[str, Any],
    stage2_cfg: Mapping[str, Any],
    skip_calibration: bool,
    mode: str,
    archive: list[dict[str, Any]],
    top_k_exemplars: int,
) -> dict[str, Any]:
    iter_dir.mkdir(parents=True, exist_ok=True)
    resolved_requirements, resolved_requirements_path = _load_resolved_requirements(
        config,
        iter_dir,
        archive=archive,
        top_k_exemplars=top_k_exemplars,
    )
    resolved_requirements = _with_duration_requirements(
        resolved_requirements,
        duration=duration,
    )
    baseline_kpis = _read_json(Path(str(adapter_result['baseline_kpis_path'])))
    resolved_requirements = _with_blocksim_reference_requirements(
        resolved_requirements,
        adapter_result=adapter_result,
        baseline_kpis=baseline_kpis,
        duration=duration,
    )
    resolved_requirements = _with_part1_skill_requirements(resolved_requirements)
    _write_json(resolved_requirements_path, resolved_requirements)
    attachments = _request_native_attachments(
        adapter_result=adapter_result,
        requirements_path=resolved_requirements_path,
    )
    request_text = _stage1_request_text(
        resolved_requirements=resolved_requirements,
        duration=duration,
        mode=mode,
        skip_calibration=skip_calibration,
    )
    request_manifest_path = _build_request_manifest(
        adapter_result=adapter_result,
        attachments=attachments,
        requirements_path=resolved_requirements_path,
        request_text=request_text,
        mode=mode,
        output_dir=iter_dir,
        duration=duration,
        skip_calibration=skip_calibration,
    )
    benchmark_metadata = _stage1_benchmark_metadata(
        mode=mode,
        duration=duration,
        skip_calibration=skip_calibration,
    )

    author_preflight = None
    if mode == 'author':
        worker_name = str(stage1_cfg.get('worker', 'codex'))
        author_preflight = _run_author_preflight(
            worker=worker_name,
            input_paths=[*attachments, str(request_manifest_path)],
            output_dir=iter_dir,
            resolved_requirements=resolved_requirements,
        )
        worker_runtime = create_worker_runtime(
            worker_name,
            model=str(stage1_cfg.get('model', 'gpt-5.4')),
            reasoning_effort=str(stage1_cfg.get('reasoning_effort', 'high')),
        )
    else:
        worker_runtime = _create_replay_worker_runtime(
            resolved_requirements=resolved_requirements,
            baseline_kpis=baseline_kpis,
            runtime_root=iter_dir,
        )

    stage2_requirements = copy.deepcopy(resolved_requirements)
    stage2_requirements['enable_structural_feedback_loop'] = False
    stage2_requirements['structural_feedback_use_llm'] = False
    workflow_result = run_request_native_methodology_iteration(
        RequestNativeMethodologyInputs(
            request_text=request_text,
            attachments=attachments,
            manifest_path=str(request_manifest_path),
            worker_runtime=worker_runtime,
            requirements=resolved_requirements,
            baseline_kpis=baseline_kpis,
            agentic_authoring_mode='off',
            enable_custom_runtime=False,
            benchmark_metadata=benchmark_metadata,
            stage2_requirements=stage2_requirements,
            max_iterations=int(stage2_cfg.get('max_iterations', 1)),
            seed=int(stage2_cfg.get('seed', 0)),
            redesign_worker=None,
            redesign_context={
                'paper_part1_wrapper': True,
                'pipeline_surface': 'request_native',
                'mode': mode,
                'config_path': str(Path(str(config['config_path']))),
            },
        ),
        stage1_runner=run_stage1_package_pipeline,
        stage2_runner=run_stage2_package_pipeline,
    )
    stage1_result = workflow_result.stage1
    stage2_result = workflow_result.stage2

    stage1_dir = iter_dir / 'stage1'
    write_authored_package(stage1_result.authored_package, stage1_dir)
    write_compiled_package(stage1_result.compiled_artifacts, stage1_dir)

    best_simulation = dict(stage2_result.best_simulation or {})
    if int(best_simulation.get('fit_error_metrics_compared', 0) or 0) <= 0:
        raise RuntimeError('part1_fit_metrics_compared_zero')

    stage2_dir = iter_dir / 'stage2'
    _write_stage2_outputs(stage2_dir, stage2_result)

    return {
        'iter_dir': iter_dir,
        'stage1_dir': stage1_dir,
        'stage2_dir': stage2_dir,
        'stage1_result': stage1_result,
        'stage2_result': stage2_result,
        'best_simulation': best_simulation,
        'resolved_requirements': resolved_requirements,
        'resolved_requirements_path': resolved_requirements_path,
        'request_manifest_path': request_manifest_path,
        'author_preflight': author_preflight,
    }


def run_part1_calibration(
    config_path: str | Path,
    output_dir: str | Path,
    *,
    mode: str = 'replay',
    outer_iterations: int = 1,
    top_k_exemplars: int = 3,
) -> dict[str, Any]:
    config = load_adapter_config(config_path)
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = out_dir / 'adapter'
    adapter_result = run_adapter(config_path, adapter_dir)
    duration = _duration_value(config, adapter_result)
    stage1_cfg = dict(config.get('stage1', {}) or {})
    stage2_cfg = dict(config.get('stage2', {}) or {})
    skip_calibration = bool(stage1_cfg.get('skip_calibration', False))

    iterations_total = max(1, int(outer_iterations))
    archive: list[dict[str, Any]] = []
    iteration_summaries: list[dict[str, Any]] = []
    best_iter_payload: dict[str, Any] | None = None
    best_iter_index: int | None = None

    for t in range(1, iterations_total + 1):
        # Single-shot runs (T=1) keep the legacy flat output layout for
        # backward-compat with prior fixtures and consumers; multi-iteration
        # runs nest each turn so archive exemplars and per-iter artifacts are
        # auditable side-by-side.
        iter_dir = out_dir if iterations_total == 1 else out_dir / f'iter_{t:03d}'
        iter_payload = _run_single_iteration(
            config=config,
            iter_dir=iter_dir,
            adapter_result=adapter_result,
            duration=duration,
            stage1_cfg=stage1_cfg,
            stage2_cfg=stage2_cfg,
            skip_calibration=skip_calibration,
            mode=mode,
            archive=archive,
            top_k_exemplars=top_k_exemplars,
        )

        stage2_result = iter_payload['stage2_result']
        best_simulation = iter_payload['best_simulation']
        fit_error = float(
            best_simulation.get('blocksim_fit_error', float('inf')) or float('inf')
        )
        archive_entry = {
            'iteration': t,
            'fit_error': fit_error,
            'best_iteration_index': stage2_result.summary.get('best_iteration_index'),
            'best_objectives': dict(stage2_result.summary.get('best_objectives', {}) or {}),
            'parameter_bounds': dict(
                iter_payload['resolved_requirements'].get('parameter_bounds', {}) or {}
            ),
            'dt_kpis': dict(best_simulation.get('dt_kpis', {}) or {}),
            'iter_dir': str(iter_payload['iter_dir']),
        }
        archive.append(archive_entry)
        iteration_summaries.append(archive_entry)

        if best_iter_payload is None or fit_error < float(
            best_iter_payload['best_simulation'].get('blocksim_fit_error', float('inf'))
            or float('inf')
        ):
            best_iter_payload = iter_payload
            best_iter_index = t

    assert best_iter_payload is not None
    best_simulation = best_iter_payload['best_simulation']
    best_stage2_result = best_iter_payload['stage2_result']

    manifest = {
        'mode': mode,
        'config_path': str(Path(str(config['config_path']))),
        'outer_iterations': iterations_total,
        'top_k_exemplars': int(top_k_exemplars),
        'best_iter_index': best_iter_index,
        'archive': iteration_summaries,
        'request_manifest_path': str(best_iter_payload['request_manifest_path']),
        'structured_manifest_path': None,
        'resolved_requirements_path': str(best_iter_payload['resolved_requirements_path']),
        'selected_skill_names': list(PART1_REQUEST_NATIVE_SKILL_NAMES),
        'selected_skills': list(PART1_REQUEST_NATIVE_SKILL_NAMES),
        'explicit_skill_invocations': list(_part1_skill_invocations()),
        'adapter': dict(adapter_result),
        'stage1': {
            'output_dir': str(best_iter_payload['stage1_dir']),
            'pipeline_surface': 'request_native',
            'orchestrator_worker': best_iter_payload['stage1_result'].orchestrator_worker,
            'verifier_worker': best_iter_payload['stage1_result'].verifier_worker,
            'use_llm': bool(mode == 'author'),
            'selected_skill_names': list(PART1_REQUEST_NATIVE_SKILL_NAMES),
            'explicit_skill_invocations': list(_part1_skill_invocations()),
        },
        'stage2': {
            'output_dir': str(best_iter_payload['stage2_dir']),
            'best_iteration_index': best_stage2_result.summary.get('best_iteration_index'),
            'best_objectives': best_stage2_result.summary.get('best_objectives'),
            'fit_error_metrics_compared': best_simulation.get('fit_error_metrics_compared'),
            'package_revision_count': len(best_stage2_result.package_revisions),
        },
        'author_preflight': best_iter_payload['author_preflight'],
    }
    manifest_path = out_dir / 'run_manifest.json'
    _write_json(manifest_path, manifest)
    return manifest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Run the Part 1 BlockSim calibration wrapper.')
    parser.add_argument('--config', required=True, help='Path to adapter_config.json')
    parser.add_argument('--output-dir', required=True, help='Destination directory for run artifacts')
    parser.add_argument('--mode', choices=('replay', 'author'), default='replay')
    parser.add_argument(
        '--outer-iterations',
        type=int,
        default=1,
        help='Algorithm 2 / METHODOLOGY.md upper-level iteration count T '
        '(default 1 preserves the prior single-shot behaviour).',
    )
    parser.add_argument(
        '--top-k-exemplars',
        type=int,
        default=3,
        help='Top-K archive exemplars fed back as in-context-learning trajectory '
        'for the next outer iteration (Algorithm 2 / Section 2.3).',
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_part1_calibration(
        args.config,
        args.output_dir,
        mode=str(args.mode),
        outer_iterations=int(args.outer_iterations),
        top_k_exemplars=int(args.top_k_exemplars),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
