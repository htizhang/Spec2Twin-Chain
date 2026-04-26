---
name: adversarial-mempool-modeling
description: Operational skill for bounded adversarial-scenario authoring, attack-channel selection, parameter admission, and scoring over a synthetic mempool digital-twin substrate.
---

# Adversarial Mempool Modeling

Use this skill when authoring or reviewing a bounded adversarial-scenario architecture
over a synthetic mempool digital-twin substrate.

Operating stance:
- treat the target as an **adversarial-scenario twin over a synthetic mempool
  substrate**, using deterministic synthetic attack fixtures, not live attack-regime data
- preserve compiler ownership of parameter admission, scoring compilation, and
  runtime authority
- keep all outputs artifact-focused and summary-safe

Required artifact language:
- `AdversarialScenarioArchitecture` for attack class, adversary type, attack-path
  description, detection/defense architecture, observation surface, parameter candidates
  with metadata, scoring plan summary, and guardrail candidates
- `ParameterSurfaceProposal` for bounded adversarial parameter admission
- `GuardrailSpec` for adversarial feasibility and covertness rules
- `ScoringReviewVerdict` for `J_fit`, `J_stab`, and `J_cost` review

Allowed attack channels:
- `tx_pool` — adversary manipulates the pending transaction pool
- `peer_network` — adversary exploits peer-to-peer propagation delays or eclipses
- `block_candidate` — adversary influences block template or ordering
- `validator_timing` — adversary targets attestation or proposal timing
- `replacement_stream` — adversary submits replacement transactions to displace victims

Only channels declared in this list are admissible. Architectures referencing
undeclared channels produce a guardrail violation before evaluation.

Admissible runtime keys:
- `adversarial.adversary_intensity` — normalized attack intensity in [0, 1]
- `adversarial.concealment_strength` — normalized concealment level in [0, 1]
- `adversarial.adversary_budget` — resource ceiling for adversary (compute units)
- `adversarial.attack_channel` — one of the allowed attack channels above
- `adversarial.disruption_magnitude` — observed disruption in the target system
- `adversarial.detectability_score` — composite detectability score in [0, 1]
- `adversarial.attack_cost` — actual adversary resource expenditure
- `adversarial.guardrail_violations` — count of adversarial guardrail violations

Parameter admission rules:
- stable built-in adversarial keys belong in canonical registry space only when the
  repo has a checked-in runtime or scoring consumer
- otherwise keep parameters package-scoped and owner-bound, for example:
  - `adversarial.adversary_intensity` — attack intensity scaling factor
  - `adversarial.concealment_strength` — stealth factor for covert attacks
  - `adversarial.adversary_budget` — maximum resource ceiling for adversary
- every admitted parameter must have bounds, default, type, units, owner, and
  `runtime_config_key`
- package-scoped keys without a checked-in consumer remain optimizer-invisible

Required guardrails:
- `attack_channel` must be one of the declared allowed channels (impossible-state
  guardrail fires for undeclared channels before evaluation begins)
- `adversary_budget` consumed must not exceed the fixture-configured budget ceiling
  (resource-budget guardrail)
- `adversarial.detectability_score <= covertness_threshold` for scenarios classified
  as covert (covertness-threshold guardrail)
- `detection_consistent == True` for scenarios that are deterministic across calls
  (detection-consistency guardrail)
- fixture-configured risk caps remain hard constraints rather than narrative suggestions

Scoring language:
- `J_fit` captures distance between achieved disruption profile and the fixture
  reference disruption profile (scenario-class-specific RMS or deviation metric)
- `J_stab` captures post-attack system stability: latency recovery, queue depth
  after attack, and backpressure oscillation following attack cessation
- `J_cost` captures adversary resource expenditure, defender mitigation cost, and
  computational sweep effort
- keep objectives compiler-ready and keyed to the bounded runtime surface above

Operational review checklist:
1. confirm the attack channel is declared in the allowed list before evaluation
2. keep all fixture data synthetic and deterministic; no real attack-regime data
3. express disruption through `adversarial.disruption_magnitude` and detectability
   through `adversarial.detectability_score`
4. make adversary budget consumption visible through `adversarial.attack_cost`
5. route any optimizer-visible change through a bounded parameter or scoring artifact
   rather than prose-only advice
6. verify impossible-state guardrails fire before evaluation for invalid vectors
