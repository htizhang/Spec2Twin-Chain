"""Evaluation-lane helpers for mixed NSGA-II."""

from __future__ import annotations

from typing import Any, Mapping

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract


def _simulation_lane(_: Mapping[str, Any]) -> str:
    return "core"


def _duration_ticks(
    skeleton: SkeletonContract,
    requirements: Mapping[str, Any],
) -> int:
    req_ticks = requirements.get("max_ticks")
    if isinstance(req_ticks, int) and req_ticks > 0:
        return req_ticks
    metadata_ticks = skeleton.metadata.get("duration_ticks")
    if isinstance(metadata_ticks, int) and metadata_ticks > 0:
        return metadata_ticks
    return 100
