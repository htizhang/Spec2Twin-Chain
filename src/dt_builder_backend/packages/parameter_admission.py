"""Package-scoped parameter admission for compiler-owned optimization surfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

@dataclass(frozen=True)
class PackageScopedParameterSpec:
    """Structured package-scoped custom parameter owned by one component."""

    effective_key: str
    owner_component: str
    runtime_config_key: str
    expected_type: str
    lower_bound: float
    upper_bound: float
    default_value: float
    units: str | None = None
    guardrail_relationship: str | None = None
    optimizer_visible: bool = True
    classification_hint: str = "component_parameter"

    def bounds_tuple(self) -> tuple[float, float]:
        low = float(self.lower_bound)
        high = float(self.upper_bound)
        return (low, high) if high >= low else (high, low)

    def to_parameter_mapping(self) -> dict[str, Any]:
        return {
            "type": self.expected_type,
            "bounds": [float(self.bounds_tuple()[0]), float(self.bounds_tuple()[1])],
            "default": float(self.default_value),
            "units": self.units,
            "runtime_config_key": self.runtime_config_key,
            "guardrail_relationship": self.guardrail_relationship,
            "optimizer_visible": bool(self.optimizer_visible),
            "owner_component": self.owner_component,
            "classification": self.classification_hint,
        }

    def to_dict(self) -> dict[str, Any]:
        payload = self.to_parameter_mapping()
        payload["effective_key"] = self.effective_key
        return payload


@dataclass(frozen=True)
class ParameterAdmissionRecord:
    """Audit row describing how one parameter candidate was treated."""

    raw_key: str
    classification: str
    effective_key: str | None = None
    owner_component: str | None = None
    expected_type: str | None = None
    runtime_config_key: str | None = None
    optimizer_visible: bool = False
    accepted: bool = False
    reason: str = ""
    units: str | None = None
    bounds: tuple[float, float] | None = None
    default_value: float | None = None
    guardrail_relationship: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "raw_key": self.raw_key,
            "classification": self.classification,
            "effective_key": self.effective_key,
            "owner_component": self.owner_component,
            "expected_type": self.expected_type,
            "runtime_config_key": self.runtime_config_key,
            "optimizer_visible": bool(self.optimizer_visible),
            "accepted": bool(self.accepted),
            "reason": self.reason,
            "units": self.units,
            "default_value": self.default_value,
            "guardrail_relationship": self.guardrail_relationship,
        }
        if self.bounds is not None:
            payload["bounds"] = [float(self.bounds[0]), float(self.bounds[1])]
        return payload


@dataclass(frozen=True)
class ParameterAdmissionResult:
    """Normalized optimizer-visible surface plus audit records."""

    parameter_bounds: dict[str, tuple[float, float]]
    records: tuple[ParameterAdmissionRecord, ...]
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameter_bounds": {
                key: [float(bounds[0]), float(bounds[1])]
                for key, bounds in self.parameter_bounds.items()
            },
            "records": [item.to_dict() for item in self.records],
            "warnings": list(self.warnings),
        }


def _normalize_component_parameter_key(raw_key: str, *, owner_component: str) -> str:
    text = str(raw_key or "").strip()
    if not text:
        raise ValueError("component_parameter_key_required")
    return text if "." in text else f"{owner_component}.{text}"


def _float_from_mapping(payload: Mapping[str, Any], *keys: str) -> float | None:
    for key in keys:
        if key not in payload:
            continue
        try:
            return float(payload[key])
        except (TypeError, ValueError):
            return None
    return None


def _text_from_mapping(payload: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = payload.get(key)
        text = str(value or "").strip()
        if text:
            return text
    return None


def _coerce_parameter_mapping(
    value: Any,
    *,
    owner_component: str,
    raw_key: str,
    strict: bool,
) -> PackageScopedParameterSpec | None:
    if not isinstance(value, Mapping):
        if strict:
            raise ValueError(f"component_parameter_spec_invalid:{raw_key}")
        return None
    effective_key = _normalize_component_parameter_key(raw_key, owner_component=owner_component)
    lower = upper = None
    raw_bounds = value.get("bounds")
    if isinstance(raw_bounds, (list, tuple)) and len(raw_bounds) == 2:
        try:
            lower = float(raw_bounds[0])
            upper = float(raw_bounds[1])
        except (TypeError, ValueError):
            lower = upper = None
    if lower is None or upper is None:
        lower = _float_from_mapping(value, "lower_bound", "lower", "min")
        upper = _float_from_mapping(value, "upper_bound", "upper", "max")
    default_value = _float_from_mapping(value, "default", "default_value", "value")
    expected_type = _text_from_mapping(value, "type", "expected_type") or "float"
    runtime_config_key = (
        _text_from_mapping(value, "runtime_config_key", "runtime_key")
        or effective_key
    )
    units = _text_from_mapping(value, "units")
    guardrail_relationship = _text_from_mapping(
        value, "guardrail_relationship", "guardrail", "guardrail_link"
    )
    classification_hint = (
        _text_from_mapping(value, "classification", "kind") or "component_parameter"
    )
    if (
        lower is None
        or upper is None
        or default_value is None
        or not expected_type
        or not runtime_config_key
    ):
        if strict:
            raise ValueError(f"component_parameter_spec_incomplete:{effective_key}")
        return None
    return PackageScopedParameterSpec(
        effective_key=effective_key,
        owner_component=owner_component,
        runtime_config_key=runtime_config_key,
        expected_type=expected_type,
        lower_bound=float(lower),
        upper_bound=float(upper),
        default_value=float(default_value),
        units=units,
        guardrail_relationship=guardrail_relationship,
        optimizer_visible=bool(value.get("optimizer_visible", True)),
        classification_hint=classification_hint,
    )


def normalize_package_scoped_parameter_specs(
    parameters: Mapping[str, Any] | None,
    *,
    owner_component: str,
    strict: bool = False,
) -> tuple[PackageScopedParameterSpec, ...]:
    if not isinstance(parameters, Mapping):
        return tuple()
    specs: list[PackageScopedParameterSpec] = []
    for raw_key, raw_value in dict(parameters).items():
        spec = _coerce_parameter_mapping(
            raw_value,
            owner_component=owner_component,
            raw_key=str(raw_key),
            strict=strict,
        )
        if spec is not None:
            specs.append(spec)
    return tuple(specs)


def parameter_default_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        if "default" in value:
            return value.get("default")
        if "default_value" in value:
            return value.get("default_value")
    return value


def parameter_defaults_from_mapping(parameters: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(parameters, Mapping):
        return {}
    return {str(key): parameter_default_value(value) for key, value in parameters.items()}


def _component_specs_from_manifest(
    component_manifests: Sequence[Mapping[str, Any]],
) -> list[tuple[Mapping[str, Any], PackageScopedParameterSpec]]:
    rows: list[tuple[Mapping[str, Any], PackageScopedParameterSpec]] = []
    for manifest in component_manifests:
        if not isinstance(manifest, Mapping):
            continue
        component_spec = manifest.get("component_spec", {})
        if not isinstance(component_spec, Mapping):
            continue
        owner_component = str(
            component_spec.get("name") or manifest.get("name") or ""
        ).strip()
        if not owner_component:
            continue
        specs = normalize_package_scoped_parameter_specs(
            component_spec.get("parameters", {}),
            owner_component=owner_component,
            strict=False,
        )
        for spec in specs:
            rows.append((manifest, spec))
    return rows


def build_parameter_admission_result(
    *,
    raw_requested_parameter_bounds: Mapping[str, Any] | None,
    canonical_parameter_bounds: Mapping[str, tuple[float, float]] | None,
    component_manifests: Sequence[Mapping[str, Any]] | None,
    mode: str,
    enable_custom_runtime: bool,
) -> ParameterAdmissionResult:
    merged_bounds = {
        str(key): (float(bounds[0]), float(bounds[1]))
        for key, bounds in dict(canonical_parameter_bounds or {}).items()
    }
    records: list[ParameterAdmissionRecord] = []
    warnings: list[str] = []
    normalized_mode = str(mode or "off").strip().lower() or "off"
    from dt_builder_backend.catalog.parameter_registry import get_parameter_entry

    for raw_key, _raw_bounds in dict(raw_requested_parameter_bounds or {}).items():
        text = str(raw_key).strip()
        if not text:
            continue
        entry = get_parameter_entry(text)
        if entry is None:
            records.append(
                ParameterAdmissionRecord(
                    raw_key=text,
                    classification="rejected",
                    accepted=False,
                    reason="parameter_bounds_key_not_consumed",
                )
            )
            continue
        effective_key = str(entry.canonical_key or entry.config_key or text).strip()
        bounds = merged_bounds.get(effective_key)
        records.append(
            ParameterAdmissionRecord(
                raw_key=text,
                classification=(
                    "alias" if effective_key and effective_key != text else "canonical"
                ),
                effective_key=effective_key or None,
                owner_component=str(entry.consuming_node),
                expected_type=str(entry.expected_type),
                runtime_config_key=effective_key or text,
                optimizer_visible=True,
                accepted=True,
                reason="registry_admitted",
                units=entry.units,
                bounds=bounds,
            )
        )

    if normalized_mode == "admit" and not enable_custom_runtime:
        warnings.append("agentic_authoring_admit_requires_enable_custom_runtime")

    for manifest, spec in _component_specs_from_manifest(component_manifests or ()):
        verifier_verdict = dict(manifest.get("verifier_verdict", {}) or {})
        validation_report = dict(manifest.get("validation_report", {}) or {})
        verifier_pass = str(verifier_verdict.get("verdict", "")).strip().upper() == "PASS"
        validation_pass = bool(validation_report.get("valid", False))
        classification = (
            "derived_metric"
            if str(spec.classification_hint).strip().lower()
            in {"derived", "derived_metric", "scoring_only"}
            or not bool(spec.optimizer_visible)
            else "component_parameter"
        )

        accepted = False
        reason = ""
        if classification == "derived_metric":
            reason = "derived_metric_not_optimizer_visible"
        elif normalized_mode != "admit":
            reason = "component_parameters_require_admit_mode"
        elif not enable_custom_runtime:
            reason = "component_parameters_require_custom_runtime"
        elif not verifier_pass or not validation_pass:
            reason = "component_verifier_gate_not_pass"
        elif spec.effective_key in merged_bounds:
            reason = "parameter_key_conflict"
        else:
            accepted = True
            reason = "component_parameter_admitted"
            merged_bounds[spec.effective_key] = spec.bounds_tuple()

        records.append(
            ParameterAdmissionRecord(
                raw_key=spec.effective_key,
                classification=classification,
                effective_key=spec.effective_key,
                owner_component=spec.owner_component,
                expected_type=spec.expected_type,
                runtime_config_key=spec.runtime_config_key,
                optimizer_visible=bool(spec.optimizer_visible),
                accepted=accepted,
                reason=reason,
                units=spec.units,
                bounds=spec.bounds_tuple(),
                default_value=float(spec.default_value),
                guardrail_relationship=spec.guardrail_relationship,
            )
        )

    return ParameterAdmissionResult(
        parameter_bounds=merged_bounds,
        records=tuple(records),
        warnings=tuple(dict.fromkeys(warnings)),
    )


__all__ = [
    "PackageScopedParameterSpec",
    "ParameterAdmissionRecord",
    "ParameterAdmissionResult",
    "build_parameter_admission_result",
    "normalize_package_scoped_parameter_specs",
    "parameter_default_value",
    "parameter_defaults_from_mapping",
]
