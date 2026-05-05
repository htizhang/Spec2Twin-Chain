"""Regression tests for Part 1 runtime-fidelity bugs identified in
the 2026-04-30 codex review of the bottleneck assessment.

Bugs covered:

- mempool.py only reads runtime ``tx_demand``; when the ``market_participants``
  module is not enabled (e.g. Part 1 default), demand stays at the seed value
  (8) regardless of the LLM-authored ``base_tx_per_tick``.
- execution.py:121 collapses ``network_stability=0.0`` to ``1.0`` via the
  ``or 1.0`` fallback, so genuine maximum instability produces zero uncle
  pressure.

Also covers Algorithm 2 outer-loop wiring exposed by the Part 1 wrapper:

- archive exemplars from prior iterations must be serialized into
  ``paper_context.protocol_context_markdown`` so the upper-level LLM sees
  the in-context-learning trajectory described in METHODOLOGY.md §2.3.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

from dt_builder_backend.runtime.engine.state import OrchestratorState
from dt_builder_backend.runtime.handlers import execution as execution_handler
from dt_builder_backend.runtime.handlers import mempool as mempool_handler

from paper_experiments.scripts import run_part1_calibration as part1_runner


def _state(*, config: dict, runtime: dict) -> OrchestratorState:
    state = OrchestratorState()
    state.config.update(config)
    state.runtime.update(runtime)
    return state


def test_mempool_consumes_base_tx_per_tick_when_market_participants_absent() -> None:
    """When ``tx_demand`` is at the node-contract seed (8) and the agents
    module is not enabled, the mempool must still honour the LLM-authored
    ``base_tx_per_tick`` so realised throughput tracks the configured load."""
    state = _state(
        config={"base_tx_per_tick": 250, "mempool_max_size": 10000},
        runtime={"tx_demand": 8, "pending_txs": 0},
    )
    mempool_handler.run(state)
    pending = int(state.runtime["pending_txs"])
    assert pending >= 250, (
        f"mempool pending should reflect base_tx_per_tick (250), got {pending}; "
        "this fails when mempool reads only the runtime tx_demand seed (8)."
    )


def test_mempool_preserves_market_participants_demand_when_higher() -> None:
    """When the agents module is enabled and writes a higher ``tx_demand``
    via ``market_participants.py``, the mempool must respect that runtime
    value rather than falling back to the lower config floor."""
    state = _state(
        config={"base_tx_per_tick": 100, "mempool_max_size": 10000},
        runtime={"tx_demand": 350, "pending_txs": 0},
    )
    mempool_handler.run(state)
    pending = int(state.runtime["pending_txs"])
    assert pending >= 350, (
        f"mempool pending should respect runtime tx_demand (350), got {pending}."
    )


def test_execution_produces_stochastic_block_intervals_when_rng_present() -> None:
    """PoW interblock times follow an exponential distribution; the realised
    DT must reproduce that variance, not produce a constant ``tick *
    block_interval`` cadence (which gives p95 == mean and a zero-variance fit
    against BlockSim baselines)."""
    import random

    rng = random.Random(0)
    timestamps: list[float] = []
    state = _state(
        config={
            "block_interval_sec": 12.42,
            "block_gas_limit": 8_000_000,
            "gas_per_tx": 21_000,
            "fee_per_tx": 1_000,
            "block_size_mb": 1.0,
            "block_reward": 2.0,
            "pow_hash_rate": 1.0,
            "pow_difficulty": 1.0,
        },
        runtime={"pending_txs": 200, "tx_demand": 8, "consensus_allows_block": True},
    )
    for tick in range(40):
        state.tick = tick
        execution_handler.run(state, rng=rng)
        block = state.block_history[-1]
        timestamps.append(float(block["block_timestamp"]))

    intervals = [t2 - t1 for t1, t2 in zip(timestamps, timestamps[1:])]
    assert min(intervals) >= 0.0, "timestamps must be monotonic"
    distinct = len({round(v, 4) for v in intervals})
    assert distinct >= 5, (
        f"interblock intervals should vary (PoW exponential), saw {distinct} "
        f"distinct values across 39 intervals."
    )


def test_execution_produces_uncles_when_network_latency_high() -> None:
    """In PoW, orphan/uncle rate rises with propagation delay relative to
    target block interval. With ``network_latency_ms`` near the block
    interval, the DT must produce uncle blocks (non-zero ``uncle_count_total``
    across a multi-tick run)."""
    import random

    rng = random.Random(0)
    state = _state(
        config={
            "block_interval_sec": 12.42,
            "block_gas_limit": 8_000_000,
            "gas_per_tx": 21_000,
            "fee_per_tx": 1_000,
            "block_size_mb": 1.0,
            "block_reward": 2.0,
            "pow_hash_rate": 1.0,
            "pow_difficulty": 1.0,
            "network_latency_ms": 6000.0,
        },
        runtime={"pending_txs": 200, "tx_demand": 8, "consensus_allows_block": True},
    )
    total_uncles = 0
    for tick in range(40):
        state.tick = tick
        execution_handler.run(state, rng=rng)
        block = state.block_history[-1]
        total_uncles += int(block.get("uncle_count", 0))
    assert total_uncles >= 3, (
        f"uncle_count_total over 40 ticks should be >= 3 with network_latency_ms=6000 "
        f"and block_interval=12.42, got {total_uncles}; PoW orphan rate at this ratio "
        f"is ~38%, so the deterministic round() formula collapses uncles to zero "
        f"unless a stochastic draw is used."
    )


def test_outer_loop_serializes_archive_exemplars_into_protocol_context() -> None:
    """Algorithm 2 / METHODOLOGY.md §2.3: when the Part 1 outer loop runs with
    T > 1, the top-K archive exemplars from prior iterations must reach the
    upper-level LLM via ``paper_context.protocol_context_markdown``. Empty
    archive must be a no-op (preserves the T=1 single-shot byte-stable path)."""
    archive: list[dict] = []
    empty_block = part1_runner._format_exemplar_block(archive, top_k=3)
    assert empty_block == '', (
        'empty archive must serialize to empty string to preserve byte-stable '
        'behaviour for the default T=1 single-shot path.'
    )

    archive = [
        {
            'iteration': 1,
            'fit_error': 0.6891,
            'best_iteration_index': 3,
            'parameter_bounds': {'block_interval_sec': [10.0, 16.0]},
            'dt_kpis': {'tps': 0.52, 'tx_avg_per_block': 8.0, 'uncle_rate': 0.0},
        },
        {
            'iteration': 2,
            'fit_error': 0.3713,
            'best_iteration_index': 2,
            'parameter_bounds': {'block_interval_sec': [11.5, 13.5]},
            'dt_kpis': {'tps': 10.15, 'tx_avg_per_block': 144.0, 'uncle_rate': 0.0},
        },
    ]
    block = part1_runner._format_exemplar_block(archive, top_k=2)
    assert 'Prior iteration archive' in block, (
        'serialized exemplar block must carry the §2.3 anchor heading so the '
        'LLM recognises the in-context-learning trajectory.'
    )
    iter1_idx = block.find('iteration 1')
    iter2_idx = block.find('iteration 2')
    assert iter1_idx >= 0 and iter2_idx >= 0, 'both exemplars must appear'
    assert block.find('0.3713') < block.find('0.6891'), (
        'top-K must sort ascending by fit_error so the best exemplar leads '
        '(smallest J_fit first under the §2.3 scalarized utility).'
    )


def test_part1_wrapper_pins_max_ticks_to_adapter_duration() -> None:
    """The Part 1 single-iteration wrapper must thread the BlockSim adapter's
    ``trace_block_count`` (33 for the canonical Part 1 fixture) into Stage 2
    via ``requirements['max_ticks']``. Without it,
    ``_duration_ticks`` (`optimization/_evaluation.py:14`) falls back to the
    request-native skeleton's compiler default ``duration_ticks=100``, which
    produces a 3x window mismatch against ``baseline_kpis.json`` and inflates
    every count-based KPI in the fit metric."""
    from unittest.mock import MagicMock, patch
    from pathlib import Path
    import tempfile, json

    captured: dict = {}

    def fake_run_stage1(*args, **kwargs):
        compiled = MagicMock()
        compiled.compiled_package = MagicMock()
        result = MagicMock()
        result.authored_package = MagicMock()
        result.compiled_artifacts = compiled
        result.orchestrator_worker = 'replay'
        return result

    def fake_run_stage2(*args, **kwargs):
        captured['extra_requirements'] = kwargs.get('extra_requirements', {})
        result = MagicMock()
        result.summary = {'best_iteration_index': 0, 'best_objectives': {'blocksim_fit_error': 0.5}}
        result.best_simulation = {'blocksim_fit_error': 0.5, 'fit_error_metrics_compared': 10, 'dt_kpis': {}}
        result.package_revisions = {}
        result.final_package = MagicMock()
        result.final_compiled_artifacts = MagicMock()
        return result

    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        adapter_dir = out_dir / 'adapter'
        adapter_dir.mkdir()
        # Minimal adapter outputs the wrapper expects to read by path.
        (adapter_dir / 'baseline_kpis.json').write_text('{}', encoding='utf-8')
        adapter_result = {
            'blocksim_spec_path': str(adapter_dir / 'spec.json'),
            'inputs_config_path': str(adapter_dir / 'cfg.py'),
            'trace_path': str(adapter_dir / 'trace.jsonl'),
            'baseline_kpis_path': str(adapter_dir / 'baseline_kpis.json'),
            'trace_block_count': 33,
        }
        for name in ('spec.json', 'cfg.py', 'trace.jsonl'):
            (adapter_dir / name).write_text('{}', encoding='utf-8')

        cfg_path = REPO_ROOT / 'paper_experiments' / 'config' / 'part1' / 'adapter_config.json'
        config = json.loads(cfg_path.read_text(encoding='utf-8'))
        config['config_path'] = str(cfg_path)

        with (
            patch.object(part1_runner, 'run_stage1_package_pipeline', side_effect=fake_run_stage1),
            patch.object(part1_runner, 'run_stage2_package_pipeline', side_effect=fake_run_stage2),
            patch.object(part1_runner, 'write_authored_package'),
            patch.object(part1_runner, 'write_compiled_package'),
            patch.object(part1_runner, '_run_author_preflight', return_value={}),
            patch.object(part1_runner, 'create_worker_runtime', return_value=MagicMock()),
        ):
            part1_runner._run_single_iteration(
                config=config,
                iter_dir=out_dir,
                adapter_result=adapter_result,
                duration=33,
                stage1_cfg={'worker': 'codex'},
                stage2_cfg={'max_iterations': 1, 'seed': 0},
                skip_calibration=False,
                mode='replay',
                archive=[],
                top_k_exemplars=3,
            )

    assert captured['extra_requirements'].get('max_ticks') == 33, (
        f"max_ticks must be pinned to adapter trace_block_count (33), got "
        f"{captured['extra_requirements'].get('max_ticks')}; without it Stage 2 "
        f"falls through to compiler.py:1058 default of 100."
    )


def test_part1_adapter_preserves_phase11_stage2_budget() -> None:
    """Phase 11 raised the canonical Part 1 Stage 2 budget to B=15.

    Keep the adapter config pinned so future paper runs do not silently
    regress to the earlier B=3 baseline while still claiming the Phase 11
    empirical result envelope.
    """
    import json

    cfg_path = REPO_ROOT / 'paper_experiments' / 'config' / 'part1' / 'adapter_config.json'
    config = json.loads(cfg_path.read_text(encoding='utf-8'))
    assert config['stage2']['max_iterations'] == 15


def test_outer_loop_top_k_zero_emits_no_exemplar_block() -> None:
    """top_k <= 0 disables exemplar feedback entirely (escape hatch for users
    who want T > 1 archive accumulation without LLM context augmentation)."""
    archive = [
        {
            'iteration': 1,
            'fit_error': 0.5,
            'best_iteration_index': 1,
            'parameter_bounds': {},
            'dt_kpis': {},
        }
    ]
    assert part1_runner._format_exemplar_block(archive, top_k=0) == ''
    assert part1_runner._format_exemplar_block(archive, top_k=-1) == ''


def test_execution_treats_network_stability_zero_as_full_instability() -> None:
    """``state.runtime['network_stability'] = 0.0`` represents maximum
    instability and must contribute to ``uncle_count`` / ``stale_probability``.
    The ``or 1.0`` falsy-zero pattern at execution.py:121 incorrectly treats
    0.0 as 'missing' and silently maps it to 1.0 (full stability)."""
    state = _state(
        config={
            "block_interval_sec": 12.42,
            "block_gas_limit": 8_000_000,
            "gas_per_tx": 21_000,
            "fee_per_tx": 1_000,
            "block_size_mb": 1.0,
            "block_reward": 2.0,
            "pow_hash_rate": 1.0,
            "pow_difficulty": 1.0,
        },
        runtime={
            "pending_txs": 200,
            "tx_demand": 8,
            "uncle_pressure": 0.6,
            "network_stability": 0.0,
            "consensus_allows_block": True,
        },
    )
    execution_handler.run(state)
    block = state.block_history[-1] if state.block_history else None
    assert block is not None, "execution handler must produce a block"
    assert block.get("uncle_count", 0) >= 1, (
        f"uncle_count should be >= 1 under maximum instability, got {block.get('uncle_count')}; "
        "fails when network_stability=0.0 collapses to 1.0 via the falsy-or pattern."
    )
    assert block.get("stale_probability", 0.0) > 0.0, (
        f"stale_probability should be > 0 under maximum instability, got {block.get('stale_probability')}."
    )
