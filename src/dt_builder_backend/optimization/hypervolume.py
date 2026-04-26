"""Bounded exact hypervolume helpers for Phase 2 archive ranking."""

from __future__ import annotations

from typing import Iterable, Sequence


def _normalize_points(points: Iterable[Sequence[float]]) -> list[tuple[float, ...]]:
    normalized: list[tuple[float, ...]] = []
    dimensions: int | None = None
    for raw in points:
        point = tuple(float(value) for value in raw)
        if dimensions is None:
            dimensions = len(point)
        if len(point) != dimensions:
            raise ValueError("hypervolume_points_must_share_dimensionality")
        normalized.append(point)
    if dimensions is None:
        return []
    if dimensions < 2 or dimensions > 3:
        raise ValueError("hypervolume_supports_only_2d_or_3d")
    return normalized


def _exact_hypervolume_recursive(points: Sequence[tuple[float, ...]]) -> float:
    if not points:
        return 0.0
    dimension = len(points[0])
    if dimension == 1:
        return max(point[0] for point in points)
    coordinates = sorted({point[0] for point in points})
    volume = 0.0
    previous = 0.0
    for coordinate in coordinates:
        slice_points = [point[1:] for point in points if point[0] >= coordinate]
        volume += (coordinate - previous) * _exact_hypervolume_recursive(slice_points)
        previous = coordinate
    return volume


def exact_hypervolume(points: Iterable[Sequence[float]]) -> float:
    normalized = _normalize_points(points)
    if not normalized:
        return 0.0
    return _exact_hypervolume_recursive(normalized)


__all__ = ["exact_hypervolume"]
