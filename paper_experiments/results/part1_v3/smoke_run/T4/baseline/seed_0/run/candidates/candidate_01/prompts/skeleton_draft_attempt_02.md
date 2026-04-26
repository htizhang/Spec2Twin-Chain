Stage: Skeleton Design (candidate 1)

Use these skills as references when useful: $reference-family-evm-pow, $blockchain-mempool-modeling, $blockchain-component-catalog, $evaluation-normalization, $capability-mev-pbs, $blockchain-mev-pbs, $part1-evm-pow-calibration.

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
{"acceptance_rules":{"all_of":["{\"name\":\"enough_blocks_sampled\",\"metric\":\"blocks\",\"op\":\">=\",\"value\":25}","{\"name\":\"block_time_avg_lower\",\"metric\":\"block_time_avg\",\"op\":\">=\",\"value\":12.176909767121505}","{\"name\":\"block_time_avg_upper\",\"metric\":\"block_time_avg\",\"op\":\"<=\",\"value\":18.265364650682255}","{\"name\":\"tps_lower\",\"metric\":\"tps\",\"op\":\">=\",\"value\":7.446881165601002}","{\"name\":\"tps_upper\",\"metric\":\"tps\",\"op\":\"<=\",\"value\":11.170321748401502}"],"any_of":["{\"name\":\"uncle_rate_upper\",\"metric\":\"uncle_rate\",\"op\":\"<=\",\"value\":0.40909090909090906}","{\"name\":\"tx_avg_per_block_band\",\"metric\":\"tx_avg_per_block\",\"op\":\">=\",\"value\":109.91515151515152}"],"notes":["Acceptance bands are numerically derived from attached baseline KPIs rather than placeholders.","Schema limitation: structured acceptance entries are carried as JSON-encoded rule objects."]},"assumptions":["The attached BlockSim artifacts are the authoritative baseline for this candidate.","The canonical evm_pow profile is the only plausible family match.","PoW mining, mempool propagation, fee market, execution gas usage, and uncle behavior should remain coupled during tuning.","The backend can compute `blocksim_fit_error` from emitted canonical KPIs without redefining that metric here.","No custom runtime component is needed for candidate 1 because canonical built-in templates cover the requested behavior.","MEV/PBS capability references are intentionally not enabled because the protocol context explicitly excludes them from this first runnable lane."],"chain_family_hypothesis":"Ethereum-like EVM proof-of-work mempool twin with uncle/stale behavior calibrated to BlockSim-era baseline evidence.","chain_profile":"evm_pow","component_intents":[],"component_selections":[{"component":"network","mode":"builtin_template","notes":"Use built-in P2P propagation template; anchor default latency to BlockSim Bdelay=6.0 sec mapped to 6000 ms.","selection":"canonical_evm_pow_network"},{"component":"mempool","mode":"builtin_template","notes":"Admission, ordering, and backlog behavior stay coupled to propagation and fee inputs for Part 1 calibration.","selection":"canonical_evm_mempool"},{"component":"fee_market","mode":"builtin_template","notes":"Use simple transaction fee surface; avoid PBS or builder-relay auction behavior in this slice.","selection":"canonical_legacy_fee_market"},{"component":"consensus","mode":"builtin_template","notes":"Proof-of-work consensus only; preserve uncle-capable behavior and avoid staking semantics.","selection":"canonical_pow_consensus"},{"component":"mining","mode":"builtin_template","notes":"Model miner competition and stale/uncle outcomes under 3-node PoW baseline.","selection":"canonical_pow_mining"},{"component":"execution","mode":"builtin_template","notes":"EVM-style transaction execution with gas-limited block packing.","selection":"canonical_evm_execution"},{"component":"state","mode":"builtin_template","notes":"Persist committed chain state needed for block and gas accounting.","selection":"canonical_chain_state"},{"component":"telemetry","mode":"builtin_template","notes":"Emit canonical Part 1 KPIs: blocks, block_time_avg, block_time_p95, block_time_p99, tps, tx_total, tx_avg_per_block, total_gas_used, uncle_count_total, uncle_rate, plus backend-computed blocksim_fit_error.","selection":"canonical_kpi_telemetry"}],"constraints":[{"expression":null,"metric":"blocks","name":"enough_blocks_sampled","operator":">=","rationale":"Ensure the simulation produces a minimally useful calibration sample consistent with the 33-block baseline horizon.","severity":"hard","skip_on_error":false,"threshold":25.0},{"expression":null,"metric":"tps","name":"positive_throughput","operator":">=","rationale":"Reject degenerate runs with near-zero transaction throughput.","severity":"hard","skip_on_error":false,"threshold":1.0},{"expression":"dt_kpis.total_gas_used / dt_kpis.blocks","metric":null,"name":"avg_gas_per_block_within_limit","operator":"<=","rationale":"Average gas packed per block should remain at or below the attached BlockSim gas limit anchor.","severity":"hard","skip_on_error":false,"threshold":8000000.0},{"expression":null,"metric":"block_time_avg","name":"block_time_avg_lower_band","operator":">=","rationale":"Derived as 80% of the attached baseline block_time_avg to keep calibration near the observed regime.","severity":"soft","skip_on_error":false,"threshold":12.176909767121504},{"expression":null,"metric":"block_time_avg","name":"block_time_avg_upper_band","operator":"<=","rationale":"Derived as 120% of the attached baseline block_time_avg.","severity":"soft","skip_on_error":false,"threshold":18.265364650682255},{"expression":null,"metric":"tps","name":"tps_lower_band","operator":">=","rationale":"Derived as 80% of the attached baseline TPS.","severity":"soft","skip_on_error":false,"threshold":7.446881165601002},{"expression":null,"metric":"tps","name":"tps_upper_band","operator":"<=","rationale":"Derived as 120% of the attached baseline TPS.","severity":"soft","skip_on_error":false,"threshold":11.170321748401502},{"expression":null,"metric":"uncle_rate","name":"uncle_rate_upper_band","operator":"<=","rationale":"Derived as 150% of the attached baseline uncle_rate to keep stale/uncle behavior in-range for Part 1.","severity":"soft","skip_on_error":false,"threshold":0.40909090909090906}],"derived_metrics":[{"expression":"dt_kpis.total_gas_used / dt_kpis.blocks","name":"avg_gas_per_block"},{"expression":"abs(dt_kpis.block_time_avg - 15.22113720890188) / 15.22113720890188","name":"block_time_avg_rel_error"},{"expression":"abs(dt_kpis.tps - 9.308601457001252) / 9.308601457001252","name":"tps_rel_error"},{"expression":"abs(dt_kpis.uncle_rate - 0.2727272727272727) / 0.2727272727272727","name":"uncle_rate_rel_error"},{"expression":"abs(dt_kpis.tx_avg_per_block - 137.3939393939394) / 137.3939393939394","name":"tx_avg_per_block_rel_error"}],"discrete_choices":[],"enabled_modules":["network","mempool","fee_market","consensus","mining","execution","state","telemetry"],"evidence_confidence":0.95,"metadata":{"notes":["Named reference skills were not available in the session skill list, so this draft uses the provided seed templates, request text, and inspected attachments directly.","Only the supplied attachment files were inspected; unrelated repository files were not read.","Bdelay 6.0 seconds was mapped to `network_latency_ms` default 6000 exactly as required."],"selected_references":["family-evm-pow","evaluation-part1-evm-pow-calibration","blocksim_spec.json","baseline_kpis.json","protocol_context.md","trace_summary.json"]},"objective_specs":[{"direction":"min","expression":null,"fallback_value":1000000000.0,"metric":"blocksim_fit_error","name":"blocksim_fit_error","rationale":"Primary optimization objective for Part 1; backend-computed from canonical KPI overlap and required literally by the request.","target":null,"weight":1.0},{"direction":"max","expression":null,"fallback_value":null,"metric":"tps","name":"tps","rationale":"Fallback throughput objective.","target":null,"weight":0.35},{"direction":"min","expression":null,"fallback_value":null,"metric":"block_time_avg","name":"block_time_avg","rationale":"Fallback latency/block-time objective.","target":null,"weight":0.25},{"direction":"max","expression":null,"fallback_value":null,"metric":"avg_gas_used_per_block","name":"avg_gas_used_per_block","rationale":"Fallback gas-throughput objective.","target":null,"weight":0.25}],"parameter_intents":[{"default_value":12.42,"lower_bound":10.0,"parameter_key":"block_interval_sec","rationale":"Centered on attached BlockSim interval anchor of 12.42 seconds while allowing modest calibration slack.","units":"seconds","upper_bound":16.0},{"default_value":100.0,"lower_bound":1.0,"parameter_key":"pow_hash_rate","rationale":"Canonical PoW throughput driver; attached baseline gives relative miner shares and nominal total 100.0 hash-rate units but not a hard absolute backend scale.","units":"relative_hash_rate","upper_bound":1e+18},{"default_value":null,"lower_bound":1.0,"parameter_key":"pow_difficulty","rationale":"Canonical PoW difficulty control retained for calibration because observed block timing may be co-determined by difficulty and aggregate hash rate.","units":"difficulty_units","upper_bound":1e+18},{"default_value":8000000.0,"lower_bound":7600000.0,"parameter_key":"block_gas_limit","rationale":"Tightly centered on exact attached BlockSim gas-limit anchor of 8,000,000.","units":"gas","upper_bound":8400000.0},{"default_value":137.3939393939394,"lower_bound":100.0,"parameter_key":"base_tx_per_tick","rationale":"Anchored by observed tx_avg_per_block of 137.3939393939394 and sampled block transaction counts roughly 95-160.","units":"transactions_per_tick","upper_bound":220.0},{"default_value":4096.0,"lower_bound":2048.0,"parameter_key":"mempool_max_size","rationale":"Use bounded Part 1 mempool capacity surface from the EVM PoW family seed without introducing extra queue-policy parameters.","units":"transactions","upper_bound":8192.0},{"default_value":6000.0,"lower_bound":5000.0,"parameter_key":"network_latency_ms","rationale":"Derived from BlockSim Bdelay=6.0 seconds, mapped to the runtime latency knob in milliseconds.","units":"milliseconds","upper_bound":7000.0},{"default_value":1000.0,"lower_bound":1000.0,"parameter_key":"fee_per_tx","rationale":"Keep canonical fee-price surface tunable but bounded; trace sample reports zero realized fees so start at the low end.","units":"fee_units_per_transaction","upper_bound":1000000.0},{"default_value":43914.2,"lower_bound":21000.0,"parameter_key":"gas_per_tx","rationale":"Anchored by baseline total_gas_used / tx_total \u2248 43.9k gas per transaction.","units":"gas_per_transaction","upper_bound":80000.0}],"parameter_priors":{},"primary_progress_metric":"blocksim_fit_error","rationale":"The attachments explicitly describe an Ethereum proof-of-work baseline with uncle-capable mining, 3 miners, 12.42 second target interval, 6.0 second block propagation delay, 3.0 second transaction propagation delay, and an 8,000,000 block gas limit. That evidence matches the canonical evm_pow profile and supports a bounded calibration skeleton centered on mempool, network, consensus, mining, execution, fee market, state, and telemetry, with `blocksim_fit_error` as the literal primary progress metric.","redesign_policy":{"allow_repair":true,"allow_structural_redesign":true,"notes":["Stage 2 may use bounded helper redesign, but the outer loop remains the primary owner of structural changes.","Do not introduce PBS, builder-relay, or MEV-boost structure in this Part 1 calibration lane unless the request changes."]},"requested_capabilities":["blocksim_baseline_calibration","ethereum_pow_mempool_modeling","uncle_aware_pow_mining","gas_limit_constrained_execution","kpi_telemetry_for_part1"],"summary":"Optimization-ready SkeletonDraft for Part 1 Ethereum PoW mempool calibration against attached BlockSim baseline.","unresolved_gaps":["The request does not provide a numeric pass/fail threshold for `blocksim_fit_error` itself.","The allowed canonical search surface has no dedicated tx-propagation-delay parameter corresponding directly to BlockSim Tdelay=3.0 seconds.","Absolute miner-level hash-rate parameterization is not fully identified from the attached artifacts beyond a 50/20/30 relative split and nominal total 100.0 trace units.","The trace attachment is a sample summary rather than a full transaction-level history, so deeper mempool queue validation is deferred."]}

Selected seed templates:
- family-evm-pow (family): Reference seed for an EVM proof-of-work twin with Part 1 calibration-ready defaults.
  Catalog refs: profile:evm_pow, component:mining, component:execution
  Notes: Prefer mining and base-fee tuning over staking-specific behavior. | Use canonical parameter keys for Part 1-style calibration: block_interval_sec, pow_hash_rate, pow_difficulty, block_gas_limit, base_tx_per_tick, mempool_max_size, network_latency_ms, fee_per_tx, and gas_per_tx. | When calibrating against BlockSim-era evidence, keep mempool, fee-market, mining, and uncle/stale behavior coupled while leaving blocksim_fit_error as the literal primary progress metric.
- capability-mev-pbs (capability): Adds MEV/PBS references for proposer-builder separation and auction effects.
  Catalog refs: component:mev_pbs
  Notes: Add MEV/PBS only when the request needs auction or builder-relay dynamics.
- evaluation-part1-evm-pow-calibration (evaluation): Part 1 v3 evaluation seed for Ethereum PoW mempool calibration against BlockSim-era evidence.
  Catalog refs: metric:blocksim_fit_error, profile:evm_pow, component:mempool, component:mining
  Notes: Part 1 v3 expects literal primary_progress_metric = blocksim_fit_error and canonical KPI names such as block_time_avg and uncle_rate, not aliases. | Keep acceptance_rules structured as all_of/any_of/notes and derive numeric thresholds from the attached baseline instead of placeholders or prose paragraphs. | Couple mempool calibration to base_tx_per_tick, mempool_max_size, network_latency_ms, fee_per_tx, gas_per_tx, and block_gas_limit before introducing extra components.

Part 1 BlockSim calibration hard rules:
- `primary_progress_metric` MUST be the literal string `blocksim_fit_error`.
- Treat `blocksim_fit_error` as backend-computed from canonical KPI overlap; do not redefine it.
- Only use these canonical KPI names in KPI-referencing objectives, derived metrics, or acceptance rules: blocks, block_time_avg, block_time_p95, block_time_p99, tps, tx_total, tx_avg_per_block, total_gas_used, uncle_count_total, uncle_rate.
- Prefer these canonical parameter keys when proposing the search surface: block_interval_sec, pow_hash_rate, pow_difficulty, block_gas_limit, base_tx_per_tick, mempool_max_size, network_latency_ms, fee_per_tx, gas_per_tx.
- Keep parameter units explicit. In particular, map BlockSim `Bdelay` seconds to `network_latency_ms` by multiplying by 1000.
- Acceptance rules must use structured object form, for example: {"all_of":[{"name":"enough_blocks_sampled","metric":"blocks","op":">=","value":25}],"any_of":[]}.
- Do not emit plain-string acceptance rules such as `blocks >= 25`.
- Inspect the attached BlockSim artifacts when they are provided; use them to set chain profile, modules, and bounds.

RequestPack JSON:

{"attachment_inventory":[{"exists":true,"kind":"blocksim_spec","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1_v3\\smoke_run\\T4\\baseline\\seed_0\\adapter\\blocksim_spec.json"},{"exists":true,"kind":"baseline_kpis","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1_v3\\smoke_run\\T4\\baseline\\seed_0\\adapter\\baseline_kpis.json"},{"exists":true,"kind":"protocol_context","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1_v3\\smoke_run\\T4\\baseline\\seed_0\\attachments\\protocol_context.md"},{"exists":true,"kind":"trace_summary","path":"C:\\Users\\jack9\\OneDrive\\Documents\\dt_builder_research\\paper_experiments\\results\\part1_v3\\smoke_run\\T4\\baseline\\seed_0\\attachments\\trace_summary.json"}],"chain_family_candidates":["evm_pow"],"normalized_problem":"Create a bounded RequestPack for Part 1 calibration of an Ethereum proof-of-work mempool digital twin against the attached BlockSim baseline config `baseline`, preserving the `evm_pow` framing, using the canonical PoW...","requested_outcomes":["Author a compiler-friendly RequestPack for the Part 1 Ethereum PoW mempool calibration lane.","Preserve `evm_pow` as the canonical chain-family framing and avoid staking-specific or PoS behavior.","Use the attached BlockSim anchors precisely for baseline grounding, including interval_sec=12.42, Bdelay=6.0 sec, Tdelay=3.0 sec, block_g..."],"unresolved_gaps":["No explicit numerical acceptance thresholds are provided for per-metric fit; only target anchor values are given.","No target value or threshold is provided for `blocksim_fit_error` itself, only that it must be the primary progress metric."]}

Attachment paths:
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\adapter\blocksim_spec.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\adapter\baseline_kpis.json
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\attachments\protocol_context.md
- C:\Users\jack9\OneDrive\Documents\dt_builder_research\paper_experiments\results\part1_v3\smoke_run\T4\baseline\seed_0\attachments\trace_summary.json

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

reference-family-evm-pow, blockchain-mempool-modeling, blockchain-component-catalog, evaluation-normalization, capability-mev-pbs, blockchain-mev-pbs, part1-evm-pow-calibration