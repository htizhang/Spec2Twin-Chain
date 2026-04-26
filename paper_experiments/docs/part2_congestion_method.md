# Part 2.1a Congestion / Scaling Method

**Status:** deterministic Phase 7 executable slice.

This method note describes the committed 2.1a congestion/scaling experiment
pack. The pack is a synthetic, deterministic congestion-regime mempool DT
realization. It is not a live mainnet gas-spike ingestion path.

## Target system

The target system is Ethereum-style mempool behavior under peak-load regimes:

- high transaction arrival pressure,
- temporary capacity reduction from gas-spike conditions,
- queue-depth growth,
- backpressure activation,
- latency explosion and recovery.

## Evidence and fixtures

The fixture pack lives at:

`paper_experiments/config/part2_congestion/`

It contains:

- `fixture_pack.json`
- `schemas/fixture_pack.schema.json`
- `schemas/congestion_fixture.schema.json`
- `fixtures/peak_load_tps_spike.json`
- `fixtures/gas_spike_trace.json`
- `fixtures/throughput_collapse.json`
- `congestion_reference.json`
- `request_congestion.md`

The fixtures are synthetic and deterministic. They are designed to produce
paper-facing breakdown curves without introducing external data dependencies.
`congestion_reference.json` is loaded on the executable path and supplies the
scoring reference curves used by the evaluator; embedded fixture references are
treated as fixture-local fallbacks.

## Candidate and parameter surface

The deterministic congestion evaluator treats the candidate as a
congestion-regime architecture plus bounded parameters:

- `congestion_traffic_rate_multiplier`
- `congestion_queue_threshold`
- `congestion_backpressure_coeff`
- `congestion_elasticity_exponent`
- `congestion_latency_sensitivity`

These keys are consumed by the congestion evaluator and harness. Additional
LLM-authored congestion parameters should remain package-scoped unless they
gain checked-in runtime/evaluator consumers, capability metadata, and
positive/negative tests.

## Evaluator/oracle

The executable oracle lives under:

`src/dt_builder_backend/congestion/`

Primary APIs:

- `load_fixture_pack()`
- `evaluate_breakdown_curve(fixture, parameters=...)`
- `evaluate_fixture_pack(pack, parameters=...)`

The evaluator computes deterministic per-tick rows containing:

- throughput,
- latency,
- queue depth,
- backpressure signal,
- eviction rate,
- breakdown-threshold estimate.

## Objectives

The harness uses the scoring DSL to expose:

- `J_fit`: RMS throughput-curve deviation from fixture references.
- `J_stab`: latency-oscillation variance plus eviction pressure.
- `J_cost`: deterministic sweep effort for the full fixture pack.

## Guardrails

The committed deterministic guardrails are:

- throughput minimum above the fixture floor,
- queue depth within computational budget,
- no simulation divergence,
- eviction rate within fixture budget.

## Reproducible command

Run:

```powershell
python paper_experiments/scripts/run_part2_congestion.py --output-dir paper_experiments/results/part2_congestion/deterministic_smoke
python paper_experiments/scripts/extract_part2_congestion_results.py paper_experiments/results/part2_congestion/deterministic_smoke
```

Expected high-level result:

- three scenarios,
- `J_fit = 0.0` against deterministic fixture references,
- constraints satisfied,
- guardrails satisfied,
- `breakdown_threshold_tps` emitted in the optimizer summary and extraction
  summary,
- table rows emitted in `breakdown_curve_table.json`.

## Non-goals

- No historical gas-spike ingestion.
- No adversarial scenarios.
- No validator-side or sender-side policy optimization.
- No live network dependency.
