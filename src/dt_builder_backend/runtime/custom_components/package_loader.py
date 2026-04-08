"""Package-local compiled custom component loading."""

from __future__ import annotations

import json
from threading import RLock
from typing import Any, Dict, Mapping, Sequence

from dt_builder_backend.interfaces import ComponentSpec, verdict_from_mapping

from .contracts import CustomComponentSpec
from .validator import (
    materialize_custom_component_spec,
    validate_component_handler_code,
)

_LOCK = RLock()
_CACHE: Dict[str, CustomComponentSpec] = {}


def clear_compiled_component_spec_cache() -> None:
    """Clear the compiled component-spec cache used by the package loader."""
    with _LOCK:
        _CACHE.clear()


def _cache_key(payload: Mapping[str, Any]) -> str:
    return json.dumps(dict(payload), sort_keys=True, ensure_ascii=True, default=str)


def _component_spec_from_payload(payload: Mapping[str, Any]) -> ComponentSpec:
    return ComponentSpec(
        name=str(payload.get("name", "")),
        description=str(payload.get("description", "")),
        insert_after=str(payload.get("insert_after", "execution")),
        runtime_prefix=(
            str(payload.get("runtime_prefix"))
            if payload.get("runtime_prefix") is not None
            else None
        ),
        reads=tuple(str(item) for item in payload.get("reads", []) or []),
        writes=tuple(str(item) for item in payload.get("writes", []) or []),
        parameters=dict(payload.get("parameters", {}) or {}),
        telemetry=tuple(str(item) for item in payload.get("telemetry", []) or []),
        invariants=tuple(str(item) for item in payload.get("invariants", []) or []),
        calibration_targets=dict(payload.get("calibration_targets", {}) or {}),
        metadata=dict(payload.get("metadata", {}) or {}),
        mode=str(payload.get("mode", "overlay")),
        replaces=(
            str(payload.get("replaces"))
            if payload.get("replaces") is not None
            else None
        ),
        allowed_state_reads=tuple(
            str(item) for item in payload.get("allowed_state_reads", []) or []
        ),
        allowed_state_writes=tuple(
            str(item) for item in payload.get("allowed_state_writes", []) or []
        ),
        required_runtime_keys=tuple(
            str(item) for item in payload.get("required_runtime_keys", []) or []
        ),
        provided_runtime_keys=tuple(
            str(item) for item in payload.get("provided_runtime_keys", []) or []
        ),
        produced_block_schema=(
            str(payload.get("produced_block_schema"))
            if payload.get("produced_block_schema") is not None
            else None
        ),
    )


def load_compiled_component_specs(
    compiled_components: Sequence[Mapping[str, Any]] | None,
) -> list[CustomComponentSpec]:
    """Materialize package-local runtime specs from compiled component manifests."""
    specs: list[CustomComponentSpec] = []
    for item in compiled_components or []:
        manifest = dict(item)
        key = _cache_key(manifest)
        with _LOCK:
            cached = _CACHE.get(key)
        if cached is not None:
            specs.append(cached)
            continue

        source_code = str(manifest.get("source_code", "")).strip()
        if not source_code:
            raise ValueError("compiled_custom_component_missing_source_code")
        component_spec_payload = manifest.get("component_spec", {})
        if not isinstance(component_spec_payload, Mapping):
            raise ValueError("compiled_custom_component_missing_component_spec")
        verdict_payload = manifest.get("verifier_verdict", {})
        if not isinstance(verdict_payload, Mapping):
            raise ValueError("compiled_custom_component_missing_verifier_verdict")

        component_spec = _component_spec_from_payload(component_spec_payload)
        verdict = verdict_from_mapping(verdict_payload)
        outcome = validate_component_handler_code(
            component_name=component_spec.name,
            source_code=source_code,
            runtime_prefix=component_spec.runtime_prefix,
            dry_run_ticks=3,
            component_spec=component_spec,
            verifier_verdict=verdict,
        )
        if not outcome.report.valid or outcome.handler is None:
            raise ValueError(
                "compiled_custom_component_invalid:"
                + "|".join(str(item) for item in outcome.report.errors)
            )
        spec = materialize_custom_component_spec(
            component_spec=component_spec,
            source_code=source_code,
            validation_outcome=outcome,
            verifier_verdict=verdict,
            metadata=dict(manifest.get("metadata", {}) or {}),
        )
        with _LOCK:
            _CACHE[key] = spec
        specs.append(spec)
    return specs


__all__ = ["clear_compiled_component_spec_cache", "load_compiled_component_specs"]
