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