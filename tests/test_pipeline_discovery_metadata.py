from __future__ import annotations

from dt_builder_backend.packages.discovery_requirements import (
    DISCOVERY_DIAGNOSTIC_KEYS,
)
from dt_builder_backend.packages.pipeline import _stage0_benchmark_metadata


def test_stage0_benchmark_metadata_allows_all_canonical_discovery_diagnostics() -> None:
    requirements = {
        key: f"copied-from-requirements:{key}"
        for key in sorted(DISCOVERY_DIAGNOSTIC_KEYS)
    }

    metadata = _stage0_benchmark_metadata(
        benchmark_metadata=None,
        requirements=requirements,
    )

    assert metadata is not None
    for key, value in requirements.items():
        assert metadata[key] == value
