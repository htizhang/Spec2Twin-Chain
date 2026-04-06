"""Stage-1 skeleton validator."""

from __future__ import annotations

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract


def validate_skeleton_contract(contract: SkeletonContract) -> None:
    """Validate Stage-1 contract before Stage-2 handoff."""
    contract.normalize()
    contract.validate()
    if not contract.objectives:
        raise ValueError("SkeletonContract must contain at least one objective.")
