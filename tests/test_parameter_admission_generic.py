from __future__ import annotations

from dt_builder_backend.catalog.parameter_registry import get_parameter_entry
from dt_builder_backend.packages.parameter_admission import build_parameter_admission_result


def _generic_manifest() -> dict[str, object]:
    return {
        "name": "latency_probe",
        "component_spec": {
            "name": "latency_probe",
            "parameters": {
                "latency_probe.sample_window": {
                    "bounds": [1.0, 16.0],
                    "default": 4.0,
                    "type": "int",
                }
            },
        },
        "verifier_verdict": {"verdict": "PASS"},
        "validation_report": {"valid": True},
    }


def test_non_mev_component_parameter_uses_same_admission_modes() -> None:
    audit = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(_generic_manifest(),),
        mode="audit",
        enable_custom_runtime=True,
    )
    admit = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(_generic_manifest(),),
        mode="admit",
        enable_custom_runtime=True,
    )

    assert "latency_probe.sample_window" not in audit.parameter_bounds
    assert "latency_probe.sample_window" in admit.parameter_bounds


def test_non_mev_package_scoped_parameter_does_not_enter_global_registry() -> None:
    key = "latency_probe.sample_window"
    result = build_parameter_admission_result(
        raw_requested_parameter_bounds={},
        canonical_parameter_bounds={},
        component_manifests=(_generic_manifest(),),
        mode="admit",
        enable_custom_runtime=True,
    )

    assert get_parameter_entry(key) is None
    assert key in result.parameter_bounds
