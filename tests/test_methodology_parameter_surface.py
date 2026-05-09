from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.methodology.parameter_surface import (
    ObjectiveParameterSurfaceRequest,
    _capability_seed_aliases,
    _normalized_capability_name,
    discover_parameter_surface,
    normalize_discovery_mode,
    sanitize_parameter_surface_discovery_report,
    stable_discovery_hash,
)
from dt_builder_backend.methodology.runtime import _stable_hash


_REPO_ROOT = Path(__file__).resolve().parents[1]
_CONGESTION_KEYS = {
    "congestion_traffic_rate_multiplier",
    "congestion_queue_threshold",
    "congestion_backpressure_coeff",
    "congestion_elasticity_exponent",
    "congestion_latency_sensitivity",
}
_INCLUSION_KEYS = {
    "inclusion_base_fee_multiplier",
    "inclusion_urgency_threshold",
    "inclusion_retry_interval_ms",
    "inclusion_replacement_bump_pct",
    "inclusion_target_horizon_blocks",
    "inclusion_fee_cap_eth",
}


def _seed(name: str) -> dict:
    return json.loads((_REPO_ROOT / "app_bundle" / "seeds" / name).read_text())


def _inclusion_manifest() -> dict:
    seed = _seed("capability-inclusion-policy.json")
    parameters = {}
    for key, spec in seed["draft_seed"]["parameter_bounds"].items():
        parameters[key] = {
            "bounds": [spec["min"], spec["max"]],
            "default": spec["default"],
            "type": spec["type"],
            "units": spec.get("units"),
            "runtime_config_key": key,
            "discovery": spec.get("discovery", {}),
        }
    return {
        "name": "inclusion_policy",
        "component_spec": {"name": "inclusion_policy", "parameters": parameters},
        "verifier_verdict": {"verdict": "PASS"},
        "validation_report": {"valid": True},
    }


def test_normalize_discovery_mode_is_strict_and_default_off() -> None:
    assert normalize_discovery_mode(None) == "off"
    assert normalize_discovery_mode("SUGGEST") == "suggest"
    assert normalize_discovery_mode("audit") == "audit"
    assert normalize_discovery_mode("unknown") == "off"


def test_congestion_discovery_selects_only_objective_linked_registry_keys() -> None:
    request = ObjectiveParameterSurfaceRequest(
        request_text=(
            "Build a congestion-regime mempool DT for peak-load breakdown, "
            "queue-depth stability, latency explosion, and backpressure."
        ),
        enabled_capabilities=("congestion",),
        enabled_modules=("mempool", "network", "execution"),
        scoring_intent={
            "objectives": [
                {"name": "J_fit", "metric": "congestion_breakdown_fit"},
                {"name": "J_stab", "metric": "congestion_queue_depth_txs"},
                {"name": "J_cost", "metric": "runtime_seconds"},
            ],
            "primary_progress_metric": "congestion_breakdown_fit",
        },
        guardrails=("queue_depth_budget", "throughput_floor"),
        raw_requested_bounds={
            "duration_sec": [60, 600],
            "not_a_real_parameter": [1, 2],
        },
        capability_seed_payloads=(_seed("capability-congestion.json"),),
        discovery_mode="suggest",
    )

    report = discover_parameter_surface(request)
    payload = report.to_dict()

    assert set(payload["selected_keys"]) == _CONGESTION_KEYS
    assert set(payload["suggested_canonical_bounds"]) == _CONGESTION_KEYS
    assert set(payload["selected_for_guidance_bounds"]) == _CONGESTION_KEYS
    assert payload["package_scoped_candidates"] == {}
    assert payload["discovery_mode"] == "suggest"
    assert payload["selected_counts"]["canonical"] == 5

    rejected = {item["raw_key"]: item for item in payload["rejected_candidates"]}
    assert rejected["duration_sec"]["reason"] == "non_surface_parameter"
    assert rejected["not_a_real_parameter"]["reason"] == "unknown_parameter"

    for key in _CONGESTION_KEYS:
        record = next(
            item for item in payload["candidate_records"] if item["raw_key"] == key
        )
        assert record["source"] in {"registry", "capability_seed"}
        assert (
            record["objective_links"]
            or record["runtime_metric_links"]
            or record["guardrail_links"]
        )
        assert record["owner_component"] == "congestion"


def test_inclusion_discovery_is_package_scoped_and_not_canonical_guidance() -> None:
    request = ObjectiveParameterSurfaceRequest(
        request_text=(
            "Optimize sender-side inclusion policy with fee bidding, replacement, "
            "urgency tiers, target horizon, and inclusion probability guardrails."
        ),
        enabled_capabilities=("inclusion_policy",),
        enabled_modules=("mempool", "network", "execution"),
        scoring_intent={
            "objectives": [
                {"name": "J_fit", "metric": "inclusion_prob_final"},
                {"name": "J_stab", "metric": "replacement_invalid_count"},
                {"name": "J_cost", "metric": "fee_paid_gwei"},
            ],
            "primary_progress_metric": "inclusion_prob_final",
        },
        guardrails=("target_horizon_blocks", "replacement_invalid_count"),
        component_manifests=(_inclusion_manifest(),),
        capability_seed_payloads=(_seed("capability-inclusion-policy.json"),),
        discovery_mode="audit",
    )

    report = discover_parameter_surface(request)
    payload = report.to_dict()

    assert set(payload["selected_keys"]) == _INCLUSION_KEYS
    assert payload["suggested_canonical_bounds"] == {}
    assert payload["selected_for_guidance_bounds"] == {}
    assert set(payload["package_scoped_candidates"]) == _INCLUSION_KEYS
    assert payload["selected_counts"] == {"canonical": 0, "package_scoped": 6}
    assert all(
        item["classification"] == "package_scoped_candidate"
        for item in payload["candidate_records"]
        if item["raw_key"] in _INCLUSION_KEYS
    )


def test_audit_mode_reports_canonical_bounds_without_guidance_channel() -> None:
    request = ObjectiveParameterSurfaceRequest(
        enabled_capabilities=("congestion",),
        scoring_intent={
            "primary_progress_metric": "congestion_queue_depth_txs",
            "objectives": ["congestion_breakdown"],
        },
        discovery_mode="audit",
    )

    payload = discover_parameter_surface(request).to_dict()

    assert "congestion_queue_threshold" in payload["suggested_canonical_bounds"]
    assert payload["selected_for_guidance_bounds"] == {}


def test_sanitized_report_surfaces_hash_mismatch_integrity_status() -> None:
    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            enabled_capabilities=("congestion",),
            scoring_intent={
                "primary_progress_metric": "congestion_queue_depth_txs",
                "objectives": ["congestion_breakdown"],
            },
            discovery_mode="suggest",
        )
    ).to_dict()
    report["content_hash"] = "not-the-canonical-report-hash"

    sanitized = sanitize_parameter_surface_discovery_report(report)

    assert sanitized is not None
    assert sanitized["integrity_status"] == "hash_mismatch"
    assert "invalid_parameter_surface_discovery_hash" in sanitized["warnings"]


def test_component_manifest_discovery_metadata_precedes_seed_for_same_key() -> None:
    seed = {
        "name": "capability-shared-policy",
        "draft_seed": {
            "requested_capabilities": ["shared_policy"],
            "parameter_bounds": {
                "shared_policy_fee_cap": {
                    "min": 1.0,
                    "max": 2.0,
                    "default": 1.5,
                    "type": "float",
                    "discovery": {
                        "objective_families": ["fee"],
                        "runtime_metrics": ["fee_paid"],
                    },
                }
            },
        },
    }
    manifest = {
        "name": "shared_policy",
        "component_spec": {
            "name": "shared_policy",
            "parameters": {
                "shared_policy_fee_cap": {
                    "bounds": [3.0, 4.0],
                    "default": 3.5,
                    "type": "float",
                    "discovery": {
                        "objective_families": ["fee"],
                        "runtime_metrics": ["fee_paid"],
                    },
                }
            },
        },
    }

    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            enabled_capabilities=("shared_policy",),
            scoring_intent={
                "primary_progress_metric": "fee_paid",
                "objectives": ["fee"],
            },
            capability_seed_payloads=(seed,),
            component_manifests=(manifest,),
            discovery_mode="audit",
        )
    ).to_dict()

    candidate = report["package_scoped_candidates"]["shared_policy_fee_cap"]
    record = next(
        item
        for item in report["candidate_records"]
        if item["effective_key"] == "shared_policy_fee_cap"
    )
    assert candidate["source"] == "component_manifest"
    assert candidate["bounds"] == [3.0, 4.0]
    assert record["source"] == "component_manifest"


def test_registry_discovery_metadata_precedes_manifest_and_seed_for_same_key() -> None:
    seed = {
        "name": "capability-congestion-override",
        "draft_seed": {
            "requested_capabilities": ["congestion"],
            "parameter_bounds": {
                "congestion_queue_threshold": {
                    "min": 1.0,
                    "max": 2.0,
                    "default": 1.5,
                    "type": "float",
                    "discovery": {
                        "objective_families": ["congestion_breakdown"],
                        "runtime_metrics": ["congestion_queue_depth_txs"],
                    },
                }
            },
        },
    }
    manifest = {
        "name": "congestion",
        "component_spec": {
            "name": "congestion",
            "parameters": {
                "congestion_queue_threshold": {
                    "bounds": [3.0, 4.0],
                    "default": 3.5,
                    "type": "float",
                    "discovery": {
                        "objective_families": ["congestion_breakdown"],
                        "runtime_metrics": ["congestion_queue_depth_txs"],
                    },
                }
            },
        },
    }

    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            enabled_capabilities=("congestion",),
            scoring_intent={
                "primary_progress_metric": "congestion_queue_depth_txs",
                "objectives": ["congestion_breakdown"],
            },
            capability_seed_payloads=(seed,),
            component_manifests=(manifest,),
            discovery_mode="suggest",
        )
    ).to_dict()

    record = next(
        item
        for item in report["candidate_records"]
        if item["effective_key"] == "congestion_queue_threshold"
    )
    assert report["suggested_canonical_bounds"]["congestion_queue_threshold"] == [
        100.0,
        5000.0,
    ]
    assert record["source"] == "registry"
    assert record["classification"] == "canonical_registry"


def test_package_scoped_candidates_require_objective_or_metric_links() -> None:
    seed = {
        "name": "capability-fake-congestion",
        "draft_seed": {
            "requested_capabilities": ["congestion"],
            "parameter_bounds": {
                "fake_congestion_queue_limit": {
                    "min": 1.0,
                    "max": 2.0,
                    "default": 1.5,
                    "type": "float",
                }
            },
        },
    }

    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            request_text="congestion queue limit",
            enabled_capabilities=("congestion",),
            capability_seed_payloads=(seed,),
            discovery_mode="suggest",
        )
    ).to_dict()

    assert "fake_congestion_queue_limit" not in report["selected_keys"]
    assert report["package_scoped_candidates"] == {}


def test_request_text_alone_does_not_select_parameter_surface() -> None:
    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            request_text=(
                "congestion queue depth backpressure latency throughput breakdown"
            ),
            discovery_mode="suggest",
        )
    ).to_dict()

    assert report["selected_keys"] == []
    assert report["suggested_canonical_bounds"] == {}
    assert report["package_scoped_candidates"] == {}


def test_discovery_can_load_matching_capability_seed_payloads() -> None:
    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            request_text=(
                "Optimize sender-side transaction inclusion probability with "
                "fee cost and replacement policy guardrails."
            ),
            enabled_capabilities=("inclusion_policy",),
            scoring_intent={
                "primary_progress_metric": "inclusion_prob_final",
                "objectives": ["fee_cost", "sender_policy_stability"],
            },
            discovery_mode="audit",
        )
    ).to_dict()

    assert set(report["selected_keys"]) == _INCLUSION_KEYS
    assert set(report["package_scoped_candidates"]) == _INCLUSION_KEYS


def test_bundled_capability_seed_filename_aliases_match_internal_names() -> None:
    for path in sorted((_REPO_ROOT / "app_bundle" / "seeds").glob("capability-*.json")):
        seed = json.loads(path.read_text())

        filename_alias = _normalized_capability_name(path.stem)
        internal_aliases = _capability_seed_aliases(seed)

        assert filename_alias in internal_aliases


def test_discovery_report_order_and_hash_are_stable() -> None:
    request = ObjectiveParameterSurfaceRequest(
        request_text="Congestion peak-load queue-depth breakdown",
        enabled_capabilities=("congestion",),
        scoring_intent={"primary_progress_metric": "congestion_queue_depth_txs"},
        capability_seed_payloads=(_seed("capability-congestion.json"),),
        discovery_mode="suggest",
    )

    first = discover_parameter_surface(request).to_dict()
    second = discover_parameter_surface(request).to_dict()

    assert first == second
    assert stable_discovery_hash(first) == _stable_hash(first)
