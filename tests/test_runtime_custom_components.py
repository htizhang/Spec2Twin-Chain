from __future__ import annotations

from dt_builder_backend.runtime.custom_components.contracts import (
    ComponentValidationOutcome,
    ComponentValidationReport,
    CustomComponentSpec,
)
from dt_builder_backend.runtime.custom_components.package_loader import (
    clear_compiled_component_spec_cache,
    load_compiled_component_specs,
)
from dt_builder_backend.runtime.custom_components.registry import (
    build_runtime_overlay,
    clear_custom_components,
    list_custom_components,
    register_custom_component,
)
from dt_builder_backend.interfaces.contracts import ComponentSpec, VerifierVerdict
import dt_builder_backend.runtime.custom_components.package_loader as package_loader


def test_custom_component_spec_registry_row_is_serializable() -> None:
    spec = CustomComponentSpec(
        name="noop_overlay",
        runtime_prefix="noop_",
        source_code="def run(state, *, rng, profile, **kwargs):\n    return state\n",
        handler=lambda state, *, rng, profile, **kwargs: state,
        metadata={"origin": "test"},
    )

    row = spec.to_registry_row()

    assert row["name"] == "noop_overlay"
    assert row["metadata"]["origin"] == "test"


def test_register_custom_component_uses_registry_row_serialization() -> None:
    clear_custom_components()
    spec = CustomComponentSpec(
        name="noop_overlay",
        runtime_prefix="noop_",
        source_code="def run(state, *, rng, profile, **kwargs):\n    return state\n",
        handler=lambda state, *, rng, profile, **kwargs: state,
        component_spec=ComponentSpec(name="noop_overlay", description="noop"),
        verifier_verdict=VerifierVerdict(verdict="PASS"),
        validation_report=ComponentValidationReport(
            component_name="noop_overlay",
            runtime_prefix="noop_",
            valid=True,
        ),
    )

    register_custom_component(spec, overwrite=True)
    rows = list_custom_components()

    assert rows[0]["name"] == "noop_overlay"


def test_build_runtime_overlay_returns_handlers_and_timeline() -> None:
    spec = CustomComponentSpec(
        name="noop_overlay",
        runtime_prefix="noop_",
        source_code="def run(state, *, rng, profile, **kwargs):\n    return state\n",
        handler=lambda state, *, rng, profile, **kwargs: state,
    )

    overlay = build_runtime_overlay(
        base_handlers={"execution": lambda state, rng, profile: state},
        default_timeline=["execution"],
        specs=[spec],
    )

    assert "noop_overlay" in overlay["handlers"]
    assert overlay["timeline"] == ["execution", "noop_overlay"]


def test_load_compiled_component_specs_cache_can_be_cleared(monkeypatch) -> None:
    clear_compiled_component_spec_cache()

    def fake_run(state, *, rng, profile, **kwargs):
        return state

    outcome = ComponentValidationOutcome(
        report=ComponentValidationReport(
            component_name="noop_overlay",
            runtime_prefix="noop_",
            valid=True,
        ),
        handler=fake_run,
    )
    monkeypatch.setattr(
        package_loader,
        "validate_component_handler_code",
        lambda **kwargs: outcome,
    )

    manifest = {
        "name": "noop_overlay",
        "source_code": "def run(state, *, rng, profile, **kwargs):\n    return state\n",
        "component_spec": {"name": "noop_overlay", "description": "noop"},
        "verifier_verdict": {"verdict": "PASS"},
    }

    specs = load_compiled_component_specs([manifest])
    clear_compiled_component_spec_cache()
    specs_after_clear = load_compiled_component_specs([manifest])

    assert specs[0].name == specs_after_clear[0].name == "noop_overlay"
