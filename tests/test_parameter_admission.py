from __future__ import annotations

import json
import pathlib

import pytest

from dt_builder_backend.packages.parameter_admission import (
    build_parameter_admission_result,
    normalize_package_scoped_parameter_specs,
)

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
_CAPABILITY_SEED_PATH = _REPO_ROOT / "app_bundle" / "seeds" / "capability-inclusion-policy.json"

_INCLUSION_PARAM_KEYS = [
    "inclusion_base_fee_multiplier",
    "inclusion_urgency_threshold",
    "inclusion_retry_interval_ms",
    "inclusion_replacement_bump_pct",
    "inclusion_target_horizon_blocks",
    "inclusion_fee_cap_eth",
]


def _component_manifest(
    *,
    name: str = "mev_policy",
    parameters: dict[str, object] | None = None,
    verifier_verdict: str = "PASS",
    valid: bool = True,
) -> dict[str, object]:
    return {
        "name": name,
        "component_spec": {
            "name": name,
            "parameters": parameters or {},
        },
        "verifier_verdict": {"verdict": verifier_verdict},
        "validation_report": {"valid": valid},
    }


def _record_for(result, raw_key: str):
    return next(item for item in result.records if item.raw_key == raw_key)


def test_canonical_parameter_is_admitted_as_registry_key() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={"block_interval_sec": [1.0, 10.0]},
        canonical_parameter_bounds={"block_interval_sec": (1.0, 10.0)},
        component_manifests=(),
        mode="off",
        enable_custom_runtime=False,
    )

    record = _record_for(result, "block_interval_sec")
    assert record.classification == "canonical"
    assert record.accepted is True
    assert record.effective_key == "block_interval_sec"


def test_congestion_registry_parameters_are_admitted_with_validated_bounds() -> None:
    from dt_builder_backend.congestion import validate_congestion_parameter_bounds

    canonical_bounds = validate_congestion_parameter_bounds(
        {
            "congestion_traffic_rate_multiplier": [0.5, 2.0],
            "congestion_queue_threshold": [100.0, 5_000.0],
            "congestion_backpressure_coeff": [0.0, 1.0],
            "congestion_elasticity_exponent": [0.5, 3.0],
            "congestion_latency_sensitivity": [0.1, 5.0],
        }
    )
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds=canonical_bounds,
        canonical_parameter_bounds=canonical_bounds,
        component_manifests=(),
        mode="off",
        enable_custom_runtime=False,
    )

    assert set(result.parameter_bounds) >= set(canonical_bounds)
    for key, expected_bounds in canonical_bounds.items():
        record = _record_for(result, key)
        assert record.classification == "canonical"
        assert record.accepted is True
        assert record.owner_component == "congestion"
        assert record.bounds == expected_bounds


def test_alias_parameter_is_admitted_with_canonical_key() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={"block.block_size_mb": [0.5, 2.0]},
        canonical_parameter_bounds={"block_size_mb": (0.5, 2.0)},
        component_manifests=(),
        mode="off",
        enable_custom_runtime=False,
    )

    record = _record_for(result, "block.block_size_mb")
    assert record.classification == "alias"
    assert record.accepted is True
    assert record.effective_key == "block_size_mb"


def test_component_parameter_requires_owner_bounds_type_default_and_runtime_key() -> None:
    with pytest.raises(ValueError, match="component_parameter_spec_incomplete"):
        normalize_package_scoped_parameter_specs(
            {"search_budget_ms": {"type": "float"}},
            owner_component="mev_policy",
            strict=True,
        )


def test_component_parameter_becomes_optimizer_visible_when_agentic_admission_enabled() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(
            _component_manifest(
                parameters={
                    "mev_policy.search_budget_ms": {
                        "bounds": [100.0, 12000.0],
                        "default": 500.0,
                        "type": "float",
                        "units": "ms",
                    }
                }
            ),
        ),
        mode="admit",
        enable_custom_runtime=True,
    )

    assert "mev_policy.search_budget_ms" in result.parameter_bounds
    record = _record_for(result, "mev_policy.search_budget_ms")
    assert record.classification == "component_parameter"
    assert record.accepted is True


def test_component_parameter_is_audited_but_not_admitted_in_audit_mode() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(
            _component_manifest(
                parameters={
                    "mev_policy.search_budget_ms": {
                        "bounds": [100.0, 12000.0],
                        "default": 500.0,
                        "type": "float",
                    }
                }
            ),
        ),
        mode="audit",
        enable_custom_runtime=True,
    )

    assert "mev_policy.search_budget_ms" not in result.parameter_bounds
    assert _record_for(result, "mev_policy.search_budget_ms").accepted is False


def test_derived_metric_never_enters_parameter_bounds() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(
            _component_manifest(
                parameters={
                    "mev_policy.reward_gap": {
                        "bounds": [0.0, 1.0],
                        "default": 0.1,
                        "type": "float",
                        "classification": "derived_metric",
                        "optimizer_visible": False,
                    }
                }
            ),
        ),
        mode="admit",
        enable_custom_runtime=True,
    )

    assert "mev_policy.reward_gap" not in result.parameter_bounds
    record = _record_for(result, "mev_policy.reward_gap")
    assert record.classification == "derived_metric"
    assert record.accepted is False


def test_rejected_parameter_is_written_to_report() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={"not_a_real_parameter": [1.0, 2.0]},
        canonical_parameter_bounds={},
        component_manifests=(),
        mode="off",
        enable_custom_runtime=False,
    )

    record = _record_for(result, "not_a_real_parameter")
    assert record.classification == "rejected"
    assert record.reason == "parameter_bounds_key_not_consumed"


def test_canonical_only_rollback_rejects_custom_parameter() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(
            _component_manifest(
                parameters={
                    "mev_policy.search_budget_ms": {
                        "bounds": [100.0, 12000.0],
                        "default": 500.0,
                        "type": "float",
                    }
                }
            ),
        ),
        mode="off",
        enable_custom_runtime=True,
    )

    assert "mev_policy.search_budget_ms" not in result.parameter_bounds
    assert _record_for(result, "mev_policy.search_budget_ms").accepted is False


def test_verifier_rejected_component_parameters_do_not_enter_effective_surface() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(
            _component_manifest(
                parameters={
                    "mev_policy.search_budget_ms": {
                        "bounds": [100.0, 12000.0],
                        "default": 500.0,
                        "type": "float",
                    }
                },
                verifier_verdict="FAIL",
                valid=False,
            ),
        ),
        mode="admit",
        enable_custom_runtime=True,
    )

    assert "mev_policy.search_budget_ms" not in result.parameter_bounds
    assert _record_for(result, "mev_policy.search_budget_ms").reason == "component_verifier_gate_not_pass"


# ---------------------------------------------------------------------------
# Wave 3 - inclusion policy package-scoped parameter tests
# ---------------------------------------------------------------------------


def test_inclusion_capability_seed_declares_all_six_package_scoped_parameters() -> None:
    seed = json.loads(_CAPABILITY_SEED_PATH.read_text(encoding="utf-8"))
    parameter_bounds = seed["draft_seed"]["parameter_bounds"]
    for key in _INCLUSION_PARAM_KEYS:
        assert key in parameter_bounds, f"Missing key in parameter_bounds: {key}"


def test_inclusion_package_scoped_parameter_bounds_are_admitted() -> None:
    """Verify the capability seed's parameter_bounds specs are valid for package-scoped admission.

    Package-scoped parameters are admitted via the capability seed's parameter_bounds field,
    not through the canonical registry. This test verifies each spec has a valid structure
    (min <= default <= max, non-empty type and units) so the optimizer can tune them.
    """
    seed = json.loads(_CAPABILITY_SEED_PATH.read_text(encoding="utf-8"))
    parameter_bounds = seed["draft_seed"]["parameter_bounds"]

    for key in _INCLUSION_PARAM_KEYS:
        assert key in parameter_bounds, f"Missing spec in parameter_bounds: {key}"
        spec = parameter_bounds[key]
        lo = spec["min"]
        hi = spec["max"]
        default = spec["default"]
        assert lo <= hi, f"{key}: min ({lo}) must be <= max ({hi})"
        assert lo <= default <= hi, (
            f"{key}: default ({default}) must be in [{lo}, {hi}]"
        )
        assert spec["type"] in ("float", "int"), f"{key}: unexpected type {spec['type']!r}"
        assert spec["units"], f"{key}: units must be non-empty"


def test_inclusion_out_of_bounds_parameter_is_rejected() -> None:
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={"inclusion_base_fee_multiplier": [1.0, 10.0]},
        canonical_parameter_bounds={},
        component_manifests=(),
        mode="off",
        enable_custom_runtime=False,
    )

    record = _record_for(result, "inclusion_base_fee_multiplier")
    assert record.accepted is False
    assert record.classification == "rejected"


def test_inclusion_parameters_are_NOT_in_canonical_registry() -> None:
    from dt_builder_backend.catalog.parameter_registry import all_config_keys

    canonical_keys = all_config_keys()
    for key in _INCLUSION_PARAM_KEYS:
        assert key not in canonical_keys, (
            f"inclusion key '{key}' found in canonical registry; "
            "package-scoped discipline violated — canonical promotion requires "
            "built-in evaluator consumer + positive test + negative test."
        )


# ---------------------------------------------------------------------------
# Wave 3 - adversarial injection package-scoped parameter tests
# ---------------------------------------------------------------------------

_ADVERSARIAL_SEED_PATH = (
    _REPO_ROOT / "app_bundle" / "seeds" / "capability-adversarial-injection.json"
)

_ADVERSARIAL_PARAM_KEYS = [
    "adversary_intensity",
    "concealment_strength",
    "attack_timing_offset_ms",
    "observation_rate",
    "disturbance_amplitude",
    "defense_threshold",
    "detection_sensitivity",
    "adversary_budget",
]

_ADVERSARIAL_RUNTIME_KEYS = [
    "disruption_magnitude",
    "detectability_anomaly_score",
    "attack_cost_consumed",
    "defender_cost",
    "stability_recovery_metric",
    "invalid_state_count",
    "attack_reference_rms_deviation",
    "adversary_budget_remaining",
]


def test_adversarial_parameters_admitted_as_package_scoped_via_capability_seed() -> None:
    """Package-scoped adversarial keys admitted via component_manifests in 'admit' mode."""
    parameters: dict[str, object] = {}
    seed = json.loads(_ADVERSARIAL_SEED_PATH.read_text(encoding="utf-8"))
    for key, spec in seed["draft_seed"]["parameter_bounds"].items():
        parameters[f"adversarial.{key}"] = {
            "bounds": [spec["min"], spec["max"]],
            "default": spec["default"],
            "type": spec["type"],
            "units": spec["units"],
        }

    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(
            _component_manifest(name="adversarial", parameters=parameters),
        ),
        mode="admit",
        enable_custom_runtime=True,
    )

    for key in _ADVERSARIAL_PARAM_KEYS:
        scoped_key = f"adversarial.{key}"
        assert scoped_key in result.parameter_bounds, (
            f"Expected '{scoped_key}' in admitted parameter_bounds"
        )
        record = _record_for(result, scoped_key)
        assert record.accepted is True
        assert record.classification == "component_parameter"


def test_adversarial_parameters_are_NOT_in_canonical_registry() -> None:
    """Adversarial keys must not appear in parameter_registry.py (package-scoped discipline)."""
    registry_path = (
        _REPO_ROOT
        / "src"
        / "dt_builder_backend"
        / "catalog"
        / "parameter_registry.py"
    )
    registry_text = registry_path.read_text(encoding="utf-8")
    for key in _ADVERSARIAL_PARAM_KEYS:
        assert key not in registry_text, (
            f"adversarial key '{key}' found in parameter_registry.py; "
            "package-scoped discipline violated — canonical promotion requires "
            "built-in evaluator consumer + positive test + negative test + "
            "completion-log evidence."
        )


def test_adversarial_parameter_out_of_bounds_rejected() -> None:
    """adversary_intensity submitted bare (not via component manifest in admit mode) is rejected."""
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={"adversary_intensity": [0.0, 1.0]},
        canonical_parameter_bounds={},
        component_manifests=(),
        mode="off",
        enable_custom_runtime=False,
    )

    record = _record_for(result, "adversary_intensity")
    assert record.accepted is False
    assert record.classification == "rejected"


def test_capability_adversarial_injection_seed_runtime_keys_match_evaluator_output() -> None:
    """Seed runtime_keys must exactly equal the keys emitted by AdversaryPolicyEvaluator."""
    seed = json.loads(_ADVERSARIAL_SEED_PATH.read_text(encoding="utf-8"))
    seed_runtime_keys = set(seed["draft_seed"]["runtime_keys"])
    expected_runtime_keys = set(_ADVERSARIAL_RUNTIME_KEYS)
    assert seed_runtime_keys == expected_runtime_keys, (
        f"Seed runtime_keys mismatch.\n"
        f"  In seed but not evaluator: {seed_runtime_keys - expected_runtime_keys}\n"
        f"  In evaluator but not seed: {expected_runtime_keys - seed_runtime_keys}"
    )
