Stage: Skeleton Design (candidate 1)

Use these skills as references when useful: $blockchain-component-catalog, $evaluation-normalization, $blockchain-mempool-modeling, $capability-program-runtime, $reference-family-evm-pow, $capability-mev-pbs, $blockchain-mev-pbs.

Author a SkeletonDraft that can be compiled into an optimization-ready DT package.

Requirements:

- choose one canonical chain_profile

- use enabled_modules and component selections to express the system skeleton

- built-in components are references/templates; prefer canonical executable templates unless a novel runtime component is necessary

- parameter_intents must define an explicit tunable search surface

- objective_specs and constraints must be explicit and bounded

- make the evaluation contract explicit via objective_specs, derived_metrics, acceptance_rules, and primary_progress_metric

- stage 2 will tune only the compiled search surface, not raw narrative text

- novel runtime behavior is allowed only through bounded component_intents that can be validated and compiled into package-scoped custom components

- Stage 2 structural redesign is enabled by default as a bounded helper; the outer loop remains the primary owner of structure changes

- use scoring expressions only when necessary; keep them simple and compiler-friendly

- do not use raw.* references in scoring expressions

- if the request lacks numeric target evidence, do not emit targets.* expressions, target-based *_error metrics, or acceptance rules that depend on missing targets

- only reference KPI names that are plausibly supported by the selected chain profile and enabled modules

- if custom runtime behavior is needed, describe it only through component_intents

- when relevant, specify component intent fields such as mode, insert_after/replaces, runtime_prefix, reads, writes, telemetry, invariants, and runtime key contracts

- custom runtime behavior must remain narrow, compiler-friendly, and package-scoped

Compiler feedback from the previous attempt:
acceptance_rule_not_normalizable:{"name":"enough_blocks_sampled","metric":"blocks","op":">=","value":25}

Revise the SkeletonDraft so it compiles against the DT backend. Fix the specific search-surface, objective, constraint, or component-reference issue.

Previous SkeletonDraft JSON:
{"acceptance_rules":{"all_of":["{\"name\":\"enough_blocks_sampled\",\"metric\":\"blocks\",\"op\":\">=\",\"value\":25}","{\"name\":\"positive_tps\",\"metric\":\"tps\",\"op\":\">\",\"value\":0.1}","{\"name\":\"uncle_rate_bounded_above\",\"metric\":\"uncle_rate\",\"op\":\"<=\",\"value\":0.5}"],"any_of":["{\"name\":\"baseline_like_block_count\",\"metric\":\"blocks\",\"op\":\">=\",\"value\":30}","{\"name\":\"baseline_like_mean_block_time\",\"metric\":\"block_time_avg\",\"op\":\"<=\",\"value\":20}"],"notes":["Conditions are encoded as bounded structured-rule payloads inside schema-compatible strings.","Primary ranking still follows blocksim_fit_error."]},"assumptions":["The baseline attachments are authoritative for calibration targets.","A canonical evm_pow template can represent uncle-aware Ethereum-like PoW behavior without custom runtime code.","The optimizer may tune aggregate PoW timing via pow_hash_rate and pow_difficulty even though the miner share split remains fixed by scenario assumption.","The 3-node topology and 50/20/30 miner split are treated as fixed scenario context rather than tunable search keys.","Transaction arrival calibration is adequately approximated through base_tx_per_tick within the chosen engine surface."],"chain_family_hypothesis":"Ethereum-like proof-of-work with EVM execution, PoW mining, uncle handling, and latency-sensitive mempool propagation.","chain_profile":"evm_pow","component_intents":[],"component_selections":[{"component":"network","mode":"template","notes":"Use canonical network template with latency-driven propagation.","selection":"canonical"},{"component":"mempool","mode":"template","notes":"Use canonical mempool template for admission, queuing, and inclusion ordering under PoW propagation delay.","selection":"canonical"},{"component":"consensus","mode":"template","notes":"Use canonical PoW consensus template aligned to evm_pow.","selection":"canonical"},{"component":"mining","mode":"template","notes":"Use canonical mining template with uncle-aware PoW block production.","selection":"canonical"},{"component":"execution","mode":"template","notes":"Use canonical EVM execution template to support gas-accounted transaction inclusion.","selection":"canonical"},{"component":"state","mode":"template","notes":"Use canonical committed-state template for block application outputs.","selection":"canonical"},{"component":"telemetry","mode":"template","notes":"Emit the 10 canonical KPIs required by backend scoring.","selection":"canonical"}],"constraints":[{"expression":null,"metric":"blocks","name":"minimum_blocks_sampled","operator":">=","rationale":"Reject runs with too few blocks for meaningful KPI comparison.","severity":"hard","skip_on_error":false,"threshold":25.0},{"expression":null,"metric":"tps","name":"positive_throughput","operator":">","rationale":"Ensure the calibrated system is processing transactions.","severity":"hard","skip_on_error":false,"threshold":0.1},{"expression":null,"metric":"block_time_avg","name":"bounded_mean_block_time","operator":"<=","rationale":"Keep outcomes within plausible PoW timing bounds and canonical parameter limits.","severity":"hard","skip_on_error":false,"threshold":60.0},{"expression":null,"metric":"uncle_rate","name":"bounded_uncle_rate","operator":"<=","rationale":"Prevent degenerate high-fork regimes inconsistent with the baseline uncle behavior.","severity":"soft","skip_on_error":false,"threshold":0.6}],"derived_metrics":[{"expression":"dt_kpis.tx_total / dt_kpis.blocks","name":"tx_total_per_block"},{"expression":"dt_kpis.total_gas_used / dt_kpis.blocks","name":"gas_used_per_block"},{"expression":"dt_kpis.total_gas_used / dt_kpis.tx_total","name":"gas_used_per_tx"}],"discrete_choices":[{"default":"proof_of_work","key":"consensus_technique","options":["proof_of_work"],"rationale":"The request fixes the family to Ethereum PoW; no alternate discrete consensus branch is needed."}],"enabled_modules":["mempool","consensus","execution","mining","network","state","telemetry"],"evidence_confidence":0.92,"metadata":{"notes":["MEV/PBS seed was not activated because the request does not require proposer-builder separation or auction dynamics.","All KPI references are limited to the 10 canonical names plus backend metric blocksim_fit_error."],"selected_references":["family-evm-pow","evaluation-calibration"]},"objective_specs":[{"direction":"max","expression":null,"fallback_value":0.0,"metric":"blocks","name":"blocks","rationale":"Encourages sufficient sample size close to the baseline run length for stable calibration.","target":"33","weight":0.1},{"direction":"min","expression":null,"fallback_value":null,"metric":"blocksim_fit_error","name":"blocksim_fit_error","rationale":"Default fit objective preserved by the prototype.","target":null,"weight":1.0},{"direction":"max","expression":null,"fallback_value":null,"metric":"tps","name":"tps","rationale":"Fallback throughput objective.","target":null,"weight":0.35},{"direction":"max","expression":null,"fallback_value":null,"metric":"avg_gas_used_per_block","name":"avg_gas_used_per_block","rationale":"Fallback gas-throughput objective.","target":null,"weight":0.25},{"direction":"min","expression":null,"fallback_value":null,"metric":"avg_fees_per_block","name":"avg_fees_per_block","rationale":"Fallback fee-cost objective.","target":null,"weight":0.15}],"parameter_intents":[{"default_value":12.42,"lower_bound":8.0,"parameter_key":"block_interval_sec","rationale":"Center search around BlockSim Binterval=12.42s while allowing moderate calibration slack.","units":"seconds","upper_bound":18.0},{"default_value":6000.0,"lower_bound":3000.0,"parameter_key":"network_latency_ms","rationale":"Center search around mapped BlockSim propagation delay of 6000ms.","units":"ms","upper_bound":9000.0},{"default_value":20.0,"lower_bound":10.0,"parameter_key":"base_tx_per_tick","rationale":"Bound transaction arrival search around BlockSim Tn=20 tx/s.","units":"tx_per_tick","upper_bound":30.0},{"default_value":8000000.0,"lower_bound":6000000.0,"parameter_key":"block_gas_limit","rationale":"Search near BlockSim Blimit=8000000 while preserving realistic Ethereum-like PoW block capacity.","units":"gas","upper_bound":10000000.0},{"default_value":null,"lower_bound":1000000000000.0,"parameter_key":"pow_difficulty","rationale":"Expose PoW timing sensitivity for calibration jointly with block interval and hash rate.","units":"difficulty","upper_bound":1000000000000000.0},{"default_value":null,"lower_bound":1000000000000.0,"parameter_key":"pow_hash_rate","rationale":"Expose aggregate mining intensity needed to reproduce baseline block cadence and uncle behavior.","units":"hash_rate","upper_bound":1e+16},{"default_value":20000.0,"lower_bound":5000.0,"parameter_key":"mempool_max_size","rationale":"Bound mempool capacity high enough to avoid trivial clipping while allowing queue-pressure tuning.","units":"tx","upper_bound":50000.0},{"default_value":1000.0,"lower_bound":1000.0,"parameter_key":"fee_per_tx","rationale":"Allow bounded pricing sensitivity without introducing non-canonical fee-market structure.","units":"wei_like","upper_bound":50000.0},{"default_value":44000.0,"lower_bound":21000.0,"parameter_key":"gas_per_tx","rationale":"Support calibration of total_gas_used and tx_avg_per_block against baseline workload mix.","units":"gas","upper_bound":120000.0}],"parameter_priors":{},"primary_progress_metric":"blocksim_fit_error","rationale":"The request explicitly targets Ethereum proof-of-work calibration against BlockSim artifacts, with mempool-sensitive PoW behavior, uncles enabled, and KPI evaluation driven by backend-computed blocksim_fit_error over the attached 10 canonical KPIs.","redesign_policy":{"allow_repair":true,"allow_structural_redesign":true,"notes":["Prefer parameter retuning first.","Limit structural redesign to allowed seams: mempool, consensus, mining, execution.","Do not introduce MEV/PBS structure unless later evidence requires auction or builder-relay dynamics."]},"requested_capabilities":["PoW mempool calibration","BlockSim baseline matching","EVM execution","Uncle-aware mining","Network latency modeling","Canonical KPI telemetry","NSGA-II parameter search"],"summary":"Optimization-ready SkeletonDraft for calibrating an Ethereum PoW mempool digital twin against BlockSim baseline artifacts using canonical evm_pow templates and a bounded NSGA-II search surface.","unresolved_gaps":["No explicit numeric acceptance threshold for blocksim_fit_error was provided.","Canonical parameter surface does not expose separate per-miner hash-share knobs; the attached 50/20/30 split is therefore assumed fixed in the scenario.","The request does not specify whether fee behavior materially affects the baseline; fee_per_tx is kept low-impact and bounded.","The named skills were referenced by the user but were not available for direct inspection in the visible session skill registry."]}

Selected seed templates:
- family-evm-pow (family): Reference seed for an EVM proof-of-work twin.
  Catalog refs: profile:evm_pow, component:mining, component:execution
  Notes: Prefer mining and base-fee tuning over staking-specific behavior.
- capability-mev-pbs (capability): Adds MEV/PBS references for proposer-builder separation and auction effects.
  Catalog refs: component:mev_pbs
  Notes: Add MEV/PBS only when the request needs auction or builder-relay dynamics.
- evaluation-calibration (evaluation): Biases the draft toward calibration-error-oriented objectives and explicit fit metrics.
  Catalog refs: metric:blocksim_fit_error
  Notes: Prefer explicit calibration metrics and acceptance thresholds tied to observed evidence.

RequestPack JSON:

{"attachment_inventory":[{"exists":true,"kind":"baseline_kpis","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1\\runs\\baseline\\replay\\seed_0\\adapter\\baseline_kpis.json"},{"exists":true,"kind":"blocksim_spec","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1\\runs\\baseline\\replay\\seed_0\\adapter\\blocksim_spec.json"},{"exists":true,"kind":"adapter_metadata","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1\\runs\\baseline\\replay\\seed_0\\adapter\\adapter_metadata.json"}],"chain_family_candidates":["evm_pow","ethereum-like proof_of_work","reference-family-evm-pow"],"normalized_problem":"Create a bounded RequestPack for calibrating an Ethereum proof-of-work mempool digital twin to BlockSim baseline artifacts, using canonical chain profile evm_pow, core modules at minimum (mempool, consensus, execution...","requested_outcomes":["Select chain profile evm_pow.","Enable at minimum the modules mempool, consensus, execution, mining, network, state, and telemetry; optional fee_market may be considered...","Define bounded NSGA-II parameter search ranges informed by the BlockSim baseline, likely around block interval, propagation delay, tx arr..."],"unresolved_gaps":["Precise NSGA-II bounds are requested but no preferred percent-width, fixed-vs-searchable parameter list, or discrete/continuous encoding...","No explicit weighting scheme across the 10 canonical KPIs is given beyond backend-computed blocksim_fit_error."]}

Attachment paths:
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1\runs\baseline\replay\seed_0\adapter\baseline_kpis.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1\runs\baseline\replay\seed_0\adapter\blocksim_spec.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1\runs\baseline\replay\seed_0\adapter\adapter_metadata.json

Reference catalog summary:
Built-in components remain canonical execution templates and compiler anchors.
They are references/templates during authoring, not the only valid authoring path.
Replaceable runtime nodes: mempool, consensus, execution, mining

Shipped chain profiles:
- bitcoin: Bitcoin-like UTXO model with proof-of-work consensus
- bitcoin-reference: Bitcoin reference model profile with configurable arrival and mining distributions
- evm_pos: Ethereum-like EVM with Proof-of-Stake consensus
- evm_pow: Ethereum-like EVM with Proof-of-Work consensus
- solana: Solana Sealevel runtime with parallel execution and proof-of-history
- tendermint: Tendermint/CometBFT consensus with application-specific execution

Canonical component references:
- agents (behavior; deps: network, oracles): Market participant behaviors and decision policies.
- bridges (infrastructure; deps: state): Cross-domain message and asset transport logic.
- consensus (core; deps: network): Block production and finality semantics across consensus families.
- da (infrastructure; deps: execution): Data availability posting and settlement surfaces.
- execution (core; deps: mempool, consensus): State transition execution engine and transaction application.
- fee_market (economics; deps: mempool, execution): Fee mechanism and transaction pricing dynamics.
- governance (protocol; deps: state): On-chain/off-chain governance process and proposal lifecycle.
- ibc (protocol; deps: bridges): Inter-chain communication channels and packet validity.
- l2 (scaling; deps: da, bridges): Layer-2 batch submission and settlement integration.
- mempool (core; deps: network): Transaction pool admission, eviction, and ordering policies.
- mev_pbs (economics; deps: mempool): Builder/proposer interaction and MEV capture surface.
- mining (security; deps: consensus): Proof-of-work mining policy and block proposal economics.
- network (core; deps: none): P2P connectivity and propagation dynamics.
- oracles (infrastructure; deps: network): External data feed ingestion and liveness/freshness controls.
- programs (application; deps: execution): Program/runtime specific application surfaces (for example Solana programs).
- protocols (application; deps: execution, oracles): Higher-level protocol modules (for example DeFi) on top of execution.
- staking (security; deps: consensus): Validator stake lifecycle and slashing surface.
- state (core; deps: execution): Committed chain state and state root progression.
- telemetry (observability; deps: none): Tick-level and aggregate metric emission for evaluation.

Canonical parameter surface:
- Prefer these canonical tunable parameter keys: block_interval_sec, pow_hash_rate, pow_difficulty, block_gas_limit, base_tx_per_tick, mempool_max_size, network_latency_ms, fee_per_tx, gas_per_tx
Canonical parameter bounds:
- block_interval_sec: [1.0, 60.0]
- pow_hash_rate: [1.0, 1e+18]
- pow_difficulty: [1.0, 1e+18]
- block_gas_limit: [1000000.0, 100000000.0]
- base_tx_per_tick: [1.0, 10000.0]
- mempool_max_size: [100.0, 100000.0]
- network_latency_ms: [1.0, 20000.0]
- fee_per_tx: [1000.0, 1000000.0]
- gas_per_tx: [21000.0, 500000.0]
Canonical discrete choices:
- Supported discrete choice keys: consensus_technique
- If a discrete choice is not necessary, leave it empty rather than inventing profile or policy selector keys.
- Default objective ids: blocksim_fit_error
- Allowed replacement seams: mempool, consensus, mining, execution
- Do not invent additional parameter keys unless the backend catalog explicitly supports them.

Selected skills:

blockchain-component-catalog, evaluation-normalization, blockchain-mempool-modeling, capability-program-runtime, reference-family-evm-pow, capability-mev-pbs, blockchain-mev-pbs