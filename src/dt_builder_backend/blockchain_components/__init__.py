"""Compatibility namespace for legacy blockchain-component imports.

Canonical ownership lives under ``dt_builder_backend.catalog``,
``dt_builder_backend.catalog.spec``, and ``dt_builder_backend.runtime``.
This package remains only as a compatibility re-export namespace.
"""

__all__ = ["definitions", "governance", "runtime"]
