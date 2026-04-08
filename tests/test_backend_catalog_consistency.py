from __future__ import annotations

from dt_builder_backend.catalog.registry import validate_catalog_consistency


def test_catalog_consistency_checks_pass() -> None:
    ok, issues = validate_catalog_consistency()

    assert ok is True
    assert issues == []
