from __future__ import annotations

from dt_builder_backend.interfaces.contracts import ComponentSpec
from dt_builder_backend.runtime.custom_components.contracts import (
    ComponentValidationOutcome,
    ComponentValidationReport,
)
import dt_builder_backend.runtime.custom_components.package_loader as package_loader
from dt_builder_backend.runtime.custom_components.package_loader import (
    load_compiled_component_specs,
)
from dt_builder_backend.runtime.custom_components.validator import (
    validate_component_handler_code,
)


def test_validate_component_handler_code_rejects_invalid_signature() -> None:
    spec = ComponentSpec(name="noop_overlay", description="noop")

    outcome = validate_component_handler_code(
        component_name="noop_overlay",
        source_code="def run(state):\n    return state\n",
        component_spec=spec,
        verifier_verdict={"verdict": "PASS"},
        dry_run_ticks=1,
    )

    assert outcome.report.valid is False
    assert "signature_requires_kwonly_rng_and_profile" in outcome.report.errors


def test_load_compiled_component_specs_materializes_when_validator_accepts(
    monkeypatch,
) -> None:
    def fake_run(state, *, rng, profile, **kwargs):
        return state

    report = ComponentValidationReport(
        component_name="noop_overlay",
        runtime_prefix="noop_",
        valid=True,
    )
    outcome = ComponentValidationOutcome(report=report, handler=fake_run)
    monkeypatch.setattr(
        package_loader,
        "validate_component_handler_code",
        lambda **kwargs: outcome,
    )

    manifest = {
        "name": "noop_overlay",
        "source_code": "def run(state, *, rng, profile, **kwargs):\n    return state\n",
        "component_spec": {
            "name": "noop_overlay",
            "description": "noop",
            "runtime_prefix": "noop_",
            "telemetry": ["heartbeat"],
            "provided_runtime_keys": ["heartbeat"],
            "writes": ["runtime.heartbeat"],
            "allowed_state_writes": ["runtime.heartbeat"],
        },
        "verifier_verdict": {"verdict": "PASS"},
        "metadata": {"origin": "test"},
    }

    specs = load_compiled_component_specs([manifest])

    assert len(specs) == 1
    assert specs[0].name == "noop_overlay"
    assert specs[0].metadata["origin"] == "test"


def test_load_compiled_component_specs_rejects_missing_source_code() -> None:
    try:
        load_compiled_component_specs(
            [
                {
                    "component_spec": {"name": "noop_overlay", "description": "noop"},
                    "verifier_verdict": {"verdict": "PASS"},
                }
            ]
        )
    except ValueError as exc:
        assert "compiled_custom_component_missing_source_code" in str(exc)
    else:
        raise AssertionError("expected ValueError for missing source code")
