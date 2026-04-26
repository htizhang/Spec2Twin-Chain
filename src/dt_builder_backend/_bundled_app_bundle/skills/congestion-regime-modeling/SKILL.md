---
name: congestion-regime-modeling
description: Operational skill for bounded congestion-regime DT authoring, breakdown-curve evaluation, guardrails, and scoring.
---

# Congestion Regime Modeling

Use this skill when authoring or reviewing a bounded congestion-regime mempool
digital twin.

Operating stance:
- treat the target as a **congestion-regime mempool DT** using synthetic
  peak-load fixtures, not live mainnet gas-spike ingestion
- use a direct calibration-twin pattern rather than the validator-policy pattern
- keep all parameter admission and scoring compiler-owned

Required artifact language:
- `CongestionRegimeArchitecture` for load-profile, queue, backpressure, and
  breakdown-curve architecture
- `ParameterSurfaceProposal` for bounded congestion parameter admission
- `GuardrailSpec` for throughput/queue/divergence feasibility rules
- `ScoringReviewVerdict` for `J_fit`, `J_stab`, and `J_cost` review

Allowed runtime keys:
- `congestion_throughput_tps`
- `congestion_latency_ms`
- `congestion_queue_depth_txs`
- `congestion_backpressure_signal`
- `congestion_eviction_rate`
- `congestion_rms_throughput_error`
- `congestion_latency_oscillation_variance`
- `congestion_cost_ms`
- `congestion_diverged`

Parameter-surface guidance:
- stable built-in congestion keys:
  - `congestion_traffic_rate_multiplier`
  - `congestion_queue_threshold`
  - `congestion_backpressure_coeff`
  - `congestion_elasticity_exponent`
  - `congestion_latency_sensitivity`
- custom parameters must remain package-scoped unless there is a checked-in
  evaluator or scoring consumer

Required guardrails:
- `throughput_min >= floor`
- `queue_depth <= computational_budget`
- `no_simulation_divergence`
- eviction/backpressure violations should be surfaced as bounded aggregate
  telemetry, not raw transaction dumps

Scoring language:
- `J_fit` captures RMS deviation from fixture reference breakdown curves
- `J_stab` captures latency oscillation, queue growth, eviction, and unstable
  backpressure after threshold crossing
- `J_cost` captures deterministic full-sweep effort and wall-clock/sweep budget
  pressure

Operational review checklist:
1. keep fixtures synthetic and deterministic
2. express demand, capacity, queue threshold, backpressure, and latency
   elasticity explicitly
3. report result tables as throughput/latency/queue/backpressure curves
4. avoid adversarial scenarios; those belong to a separate adversarial modeling
   surface
5. route optimizer-visible changes through bounded parameters or scoring
   artifacts rather than prose-only hints
