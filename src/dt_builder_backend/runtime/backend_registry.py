"""Code-owned backend registry and resolution helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

CORE_BACKEND = "core"
REGISTERED_BACKENDS: tuple[str, ...] = (CORE_BACKEND,)
_REQUEST_FIELDS: tuple[str, ...] = ("requested_backend", "backend", "execution_backend")


@dataclass(frozen=True)
class BackendResolution:
    """Resolved backend request against the shipped runtime registry."""

    requested_backend: str
    effective_backend: str
    backend_resolution: str
    source: str
    registered_backends: tuple[str, ...] = REGISTERED_BACKENDS

    @property
    def supported(self) -> bool:
        return self.backend_resolution in {"accepted", "default_core"}

    def to_dict(self) -> dict[str, Any]:
        return {
            "requested_backend": self.requested_backend,
            "effective_backend": self.effective_backend,
            "backend_resolution": self.backend_resolution,
            "source": self.source,
            "registered_backends": list(self.registered_backends),
            "supported": self.supported,
        }


def registered_backends() -> tuple[str, ...]:
    """Return the currently registered execution backends."""
    return REGISTERED_BACKENDS


def _mapping_requested_backend(payload: Mapping[str, Any] | None) -> str:
    if not isinstance(payload, Mapping):
        return ""
    for key in _REQUEST_FIELDS:
        candidate = payload.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip().lower()
    return ""


def requested_backend_from_payload(payload: Mapping[str, Any] | None) -> str:
    """Public helper exposing canonical requested-backend extraction logic."""
    return _mapping_requested_backend(payload)


def resolve_backend_request(
    *,
    explicit_requirements: Mapping[str, Any] | None = None,
    compiled_runtime_requirements: Mapping[str, Any] | None = None,
    request_metadata: Mapping[str, Any] | None = None,
) -> BackendResolution:
    """Resolve requested backend using the canonical source-order policy."""

    ordered_sources = (
        ("explicit_input", explicit_requirements),
        ("compiled_package", compiled_runtime_requirements),
        ("request_metadata", request_metadata),
    )
    for source_name, payload in ordered_sources:
        requested = _mapping_requested_backend(payload)
        if not requested:
            continue
        if requested == CORE_BACKEND:
            return BackendResolution(
                requested_backend=requested,
                effective_backend=CORE_BACKEND,
                backend_resolution="accepted",
                source=source_name,
            )
        return BackendResolution(
            requested_backend=requested,
            effective_backend=CORE_BACKEND,
            backend_resolution="unsupported_requested_backend",
            source=source_name,
        )
    return BackendResolution(
        requested_backend="",
        effective_backend=CORE_BACKEND,
        backend_resolution="default_core",
        source="default",
    )


def unsupported_backend_failure(resolution: BackendResolution) -> str | None:
    """Return canonical failure code for unsupported backend requests."""
    if resolution.supported:
        return None
    requested = resolution.requested_backend or "unknown"
    return f"unsupported_requested_backend:{requested}"


__all__ = [
    "BackendResolution",
    "CORE_BACKEND",
    "REGISTERED_BACKENDS",
    "registered_backends",
    "resolve_backend_request",
    "requested_backend_from_payload",
    "unsupported_backend_failure",
]
