from __future__ import annotations

import pytest

from dt_builder_backend.optimization.hypervolume import exact_hypervolume


def test_exact_hypervolume_handles_2d_union_volume() -> None:
    assert exact_hypervolume([(0.5, 1.0), (1.0, 0.5)]) == pytest.approx(0.75)


def test_exact_hypervolume_handles_3d_points() -> None:
    assert exact_hypervolume([(1.0, 1.0, 1.0)]) == pytest.approx(1.0)
    assert exact_hypervolume([(0.5, 1.0, 1.0), (1.0, 0.5, 1.0)]) == pytest.approx(0.75)


def test_exact_hypervolume_rejects_unsupported_dimensions() -> None:
    with pytest.raises(ValueError, match="supports_only_2d_or_3d"):
        exact_hypervolume([(1.0,)])
    with pytest.raises(ValueError, match="supports_only_2d_or_3d"):
        exact_hypervolume([(1.0, 1.0, 1.0, 1.0)])
