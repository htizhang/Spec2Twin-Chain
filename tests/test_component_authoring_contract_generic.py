from __future__ import annotations

from dt_builder_backend.runtime.custom_components.validator import (
    validate_component_handler_code,
)


def test_non_mev_overlay_uses_same_resource_limits() -> None:
    source = (
        "def run(state, *, rng=None, profile=None, **_):\n"
        "    while True:\n"
        "        break\n"
        "    state.runtime['latency_probe_signal'] = 1.0\n"
        "    return state\n"
    )
    outcome = validate_component_handler_code("latency_probe", source)

    assert outcome.report.valid is False
    assert "while_loops_are_not_allowed" in outcome.report.errors
