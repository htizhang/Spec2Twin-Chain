# Objective-aware parameter-surface discovery

Status: Wave-1 deterministic advisory implementation.

## Purpose

The methodology runtime now has a core discovery service that proposes candidate
`Theta(d)` parameter surfaces from request objectives, scoring intent,
guardrails, capability seeds, component manifests, and registry metadata.
When a generic runtime caller supplies `enabled_capabilities` but no explicit
seed payload, discovery loads matching bundled `app_bundle/seeds/capability-*.json`
payloads so package-scoped candidates are not limited to paper-experiment
harnesses.
Discovery is deliberately distinct from compiler admission:

- **Discovery** says a parameter is relevant enough to report or suggest.
- **Compiler/package admission** remains the only authority that makes a key
  optimizer-visible in `SkeletonContract.parameter_bounds`.

`METHODOLOGY.md` remains the frozen formal target; this document describes the
implementation boundary only.

## Modes

- `off` (default): no discovery computation, no discovery metadata, and no
  prompt/context/guidance changes. Preexisting reports are ignored for runtime
  context purposes. Compile output is invariant to explicit off-mode discovery
  markers: `compile_report` omits `parameter_surface_discovery_report` rather
  than emitting an empty report, and compile-cache keys are byte-identical to
  packages with no discovery metadata.
- `audit`: compute or carry `parameter_surface_discovery_report` as diagnostics
  only. The report must not enter Stage-0 prompts, proposal prompt history,
  methodology feedback context, skeleton inputs, runtime requirements, or
  optimizer inputs.
- `suggest`: compute or carry the report and expose only registry-backed
  canonical suggestions as Stage-0 guidance when canonical evidence guidance is
  absent. Package-scoped candidates stay report-only until compiler admission.
  Supplied reports are sanitized before exposure: package-scoped or unknown
  keys are stripped from canonical guidance fields and hash mismatches are
  recorded as report warnings.

## Hash discipline

Discovery hashes use the same canonical JSON SHA-256 protocol as methodology
runtime prompt-history/methodology-feedback-context hashes. Do not introduce
object-repr, stringified-dict, or unordered hashes for discovery payloads.

Runtime mode control is `metadata["discovery_mode"]`. The longer
`parameter_surface_discovery_mode` key is a namespaced diagnostic emitted in
prompt-bound/runtime diagnostic metadata after mode normalization; it is not a
second mode-control surface. Non-`off` discovery reports are included before
`compile_report["content_hash"]` is computed; explicit `off` discovery markers
are stripped before compile-cache hashing.

The core contract is intentionally small and typed:

```python
@dataclass(frozen=True)
class ObjectiveParameterSurfaceRequest:
    request_text: str = ""
    enabled_modules: tuple[str, ...] = ()
    enabled_capabilities: tuple[str, ...] = ()
    scoring_intent: Mapping[str, Any] | None = None
    objectives: tuple[Any, ...] = ()
    constraints: tuple[Any, ...] = ()
    guardrails: tuple[str, ...] = ()
    evidence_summary_keys: tuple[str, ...] = ()
    baseline_kpis: Mapping[str, Any] | None = None
    component_manifests: tuple[Mapping[str, Any], ...] = ()
    capability_seed_payloads: tuple[Mapping[str, Any], ...] = ()
    raw_requested_bounds: Mapping[str, Any] | None = None
    discovery_mode: str = "off"
    custom_runtime_enabled: bool = False
    metadata: Mapping[str, Any] | None = None

def discover_parameter_surface(
    request: ObjectiveParameterSurfaceRequest,
) -> ParameterSurfaceDiscoveryReport: ...
```

If the same key appears in multiple sources, source precedence is:

1. registry metadata;
2. component manifest discovery metadata;
3. capability seed discovery metadata;
4. raw request/evaluation hints, which can explain rejected audit records but
   cannot select a parameter by themselves.

## Provenance and selection invariant

A Wave-1 candidate can be selected only when it has:

1. at least one objective, metric, guardrail, evidence, or scoring-intent link;
   and
2. an ownership/consumer link from the registry, a capability seed, a component
   manifest, or a built-in evaluator contract.

Request text can raise rejected/audit records, but request text alone cannot
select a parameter or synthesize bounds.

Discovery reports never store raw request text in provenance. Summaries may
record objective/metric/guardrail identifiers, source names, and stable content
hashes only. Prompt-bound suggest-mode copies also remove `provenance_summary`;
full provenance stays in diagnostic/report artifacts, not worker prompt
payloads.

## Report and warning schema

Canonical report shape:

```json
{
  "artifact_kind": "parameter_surface_discovery_report",
  "schema_version": "1.0",
  "discovery_mode": "suggest",
  "suggested_canonical_bounds": {
    "consensus.block_interval_sec": [8.0, 20.0]
  },
  "selected_for_guidance_bounds": {
    "consensus.block_interval_sec": [8.0, 20.0]
  },
  "package_scoped_candidates": {},
  "candidate_records": [
    {
      "raw_key": "consensus.block_interval_sec",
      "effective_key": "consensus.block_interval_sec",
      "source": "registry",
      "classification": "canonical_registry",
      "owner_component": "consensus",
      "bounds": [8.0, 20.0],
      "objective_links": ["throughput", "stability"],
      "runtime_metric_links": ["block_time_avg"],
      "guardrail_links": ["stability"],
      "provenance": {"registry_key": "consensus.block_interval_sec"},
      "selected_for_guidance": true,
      "reason": "objective_surface_match"
    }
  ],
  "rejected_candidates": [],
  "selected_keys": ["consensus.block_interval_sec"],
  "selected_counts": {"canonical": 1, "package_scoped": 0},
  "warnings": [],
  "integrity_status": "generated",
  "provenance_summary": {
    "selection_invariant": "requires_objective_or_metric_or_guardrail_link_and_owner"
  },
  "content_hash": "<canonical-json-sha256>"
}
```

Package-scoped inclusion candidates stay out of canonical guidance:

```json
{
  "artifact_kind": "parameter_surface_discovery_report",
  "schema_version": "1.0",
  "discovery_mode": "audit",
  "suggested_canonical_bounds": {},
  "selected_for_guidance_bounds": {},
  "package_scoped_candidates": {
    "inclusion_fee_cap_eth": {
      "bounds": [0.001, 1.0],
      "default": 0.05,
      "units": "ETH",
      "expected_type": "float",
      "owner_component": "inclusion_policy",
      "source": "component_manifest"
    }
  },
  "candidate_records": [],
  "rejected_candidates": [],
  "selected_keys": ["inclusion_fee_cap_eth"],
  "selected_counts": {"canonical": 0, "package_scoped": 1},
  "warnings": [],
  "integrity_status": "generated",
  "provenance_summary": {
    "selection_invariant": "requires_objective_or_metric_or_guardrail_link_and_owner"
  },
  "content_hash": "<canonical-json-sha256>"
}
```

Compiler cross-check warnings live in both top-level
`compile_report["warnings"]` and, when a report exists,
`compile_report["parameter_surface_discovery_report"]["warnings"]`.
The compiler cross-check warning vocabulary is fixed:

- `discovered_not_admitted:<key>` — discovery selected a key that compiler
  admission did not expose to the optimizer.
- `admitted_without_discovery:<key>` — compiler admission exposed a key that
  discovery did not select.
- `admitted_objective_unlinked:<key>` — a compiler-admitted discovered key lacks
  objective, runtime-metric, or guardrail links.

Sanitization warnings can also appear in the same report `warnings` array before
compiler cross-checking. Wave 1 currently emits
`invalid_parameter_surface_discovery_hash` when a supplied report hash does not
match the canonical JSON SHA-256 payload. In that case, the sanitizer sets
`integrity_status: "hash_mismatch"` and clears canonical prompt-guidance bounds
so the report remains observable but cannot steer prompt-bound parameter
guidance.

## Part 2 compatibility examples

- Congestion/scaling uses registry-backed canonical congestion parameters and
  emits a discovery report matching the existing deterministic harness surface.
- Inclusion policy uses package-scoped candidates from the capability seed /
  component manifest. Its discovery report is audit-compatible and does not
  promote `inclusion_*` keys into the canonical registry.

## Future work

LLM-authored missing-candidate discovery and sensitivity probing are deferred to
a separate ADR. Sensitivity probing should rank already compiler-admitted knobs;
it must not become a bypass around package admission.
